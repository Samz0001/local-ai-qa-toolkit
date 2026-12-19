"""Document Verification Checker: OCR + local LLM read a (dummy) ID card, then rule
checks flag mismatches against the application and signs of image tampering.

    python -m doc_verifier.make_samples          # create dummy cards first
    python -m doc_verifier.verifier              # verify all samples
    python -m doc_verifier.verifier card.jpg --application app.json
"""
from __future__ import annotations

import argparse
import io
import json
import re
from datetime import date, datetime
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops
from rapidfuzz import fuzz
from rapidocr_onnxruntime import RapidOCR
from rich.console import Console
from rich.table import Table

from common.llm import chat_json

HERE = Path(__file__).parent
console = Console()
_ocr = None

EXTRACT_SYSTEM = """You extract fields from OCR text of an identity card.
Return JSON with keys: "name", "dob" (as YYYY-MM-DD), "gender", "id_number", "address".
Use null for anything not present. Copy values exactly as printed, do not guess or fix them."""

ID_PATTERN = re.compile(r"^DK-(\d{4})-(\d{4})-(\d)$")


# ---------------------------------------------------------------- 1. OCR
def ocr_lines(path: Path) -> list[str]:
    global _ocr
    _ocr = _ocr or RapidOCR()
    result, _ = _ocr(str(path))
    # sort top-to-bottom, then left-to-right so "Label: value" rows stay together
    boxes = sorted(result or [], key=lambda r: (round(r[0][0][1] / 20), r[0][0][0]))
    return [text for _, text, _ in boxes]


# ---------------------------------------------------------------- 2. LLM extraction
def extract_fields(lines: list[str]) -> dict:
    return chat_json("OCR text (one item per line):\n" + "\n".join(lines), system=EXTRACT_SYSTEM)


# ---------------------------------------------------------------- 3. tampering (Error Level Analysis)
def ela_score(path: Path, quality: int = 75, block: int = 16) -> tuple[float, tuple[int, int], Image.Image]:
    """Error Level Analysis on brightness. Re-save the JPEG at the issuing quality and
    measure how much each 16x16 block changes. Untouched areas were already compressed
    at that quality and barely change; areas painted in later change a lot.
    Returns (score = worst block's mean change, (x, y) of that block, heatmap)."""
    orig = Image.open(path).convert("RGB")
    buf = io.BytesIO()
    orig.save(buf, "JPEG", quality=quality)
    resaved = Image.open(buf).convert("L")
    diff = np.abs(np.asarray(orig.convert("L"), dtype=np.float32) - np.asarray(resaved, dtype=np.float32))
    h, w = diff.shape[0] // block * block, diff.shape[1] // block * block
    blocks = diff[:h, :w].reshape(h // block, block, w // block, block).mean(axis=(1, 3))
    y, x = np.unravel_index(np.argmax(blocks), blocks.shape)
    heat = Image.fromarray(np.uint8(np.clip(blocks * 40, 0, 255))).resize(orig.size, Image.NEAREST)
    return float(blocks.max()), (int(x * block), int(y * block)), heat


# ---------------------------------------------------------------- 4. rule checks
def parse_date(s: str | None) -> date | None:
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(str(s).strip(), fmt).date()
        except (ValueError, TypeError):
            pass
    return None


def id_checksum_ok(id_number: str) -> bool:
    m = ID_PATTERN.match(id_number or "")
    if not m:
        return False
    digits = m.group(1) + m.group(2)
    return sum((i + 1) * int(d) for i, d in enumerate(digits)) % 10 == int(m.group(3))


def norm_name(s: str | None) -> str:
    return re.sub(r"[^a-z]", "", str(s or "").lower())  # OCR often drops spaces


def run_checks(fields: dict, application: dict | None, ela: float, ela_at: tuple, ela_limit: float) -> list[tuple[str, bool, str]]:
    checks = []
    for key in ("name", "dob", "id_number"):
        checks.append((f"{key} present", bool(fields.get(key)), str(fields.get(key))))

    idn = (fields.get("id_number") or "").replace(" ", "")
    checks.append(("ID number format", bool(ID_PATTERN.match(idn)), idn))
    checks.append(("ID checksum digit", id_checksum_ok(idn), "demo weighted mod-10 checksum"))

    dob = parse_date(fields.get("dob"))
    if dob:
        age = (date.today() - dob).days // 365
        checks.append(("DOB not in future", dob <= date.today(), str(dob)))
        checks.append(("Applicant is 18+", age >= 18, f"age {age}"))

    if application:
        a, b = norm_name(fields.get("name")), norm_name(application["name"])
        sim = fuzz.ratio(a, b)
        checks.append(("Name matches application", a == b, f"similarity {sim:.0f}% (form: '{application['name']}')"))
        checks.append(("DOB matches application", dob == parse_date(application.get("dob")), f"card {dob} vs form {application.get('dob')}"))
        checks.append(("ID matches application", idn == application.get("id_number"), f"form {application.get('id_number')}"))

    checks.append(("No image tampering (ELA)", ela < ela_limit, f"ELA score {ela:.1f} (limit {ela_limit})" + (f", suspicious area at x={ela_at[0]}, y={ela_at[1]}" if ela >= ela_limit else "")))
    return checks


def verify(path: Path, application: dict | None, ela_limit: float) -> dict:
    lines = ocr_lines(path)
    fields = extract_fields(lines)
    ela, ela_at, heat = ela_score(path)
    heat.save(path.with_name(path.stem + ".ela.png"))
    checks = run_checks(fields, application, ela, ela_at, ela_limit)
    failed = [c for c in checks if not c[1]]
    status = "PASS" if not failed else ("TAMPERED" if any("tamper" in c[0] or "checksum" in c[0] for c in failed) else "MISMATCH")

    table = Table(title=f"{path.name}  ->  {status}")
    table.add_column("Check")
    table.add_column("Result")
    table.add_column("Detail")
    for name, ok, detail in checks:
        table.add_row(name, "[green]ok" if ok else "[red]FLAG", detail)
    console.print(f"[dim]Extracted by LLM: {json.dumps(fields)}[/]")
    console.print(table)
    return {"file": path.name, "status": status, "fields": fields, "flags": [c[0] for c in failed]}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("image", nargs="?", help="card image (default: all samples)")
    ap.add_argument("--application", help="JSON with what the applicant typed (name, dob, id_number)")
    ap.add_argument("--ela-limit", type=float, default=4.0, help="tampering threshold")
    args = ap.parse_args()

    if args.image:
        jobs = [(Path(args.image), args.application and json.loads(Path(args.application).read_text()))]
    else:
        samples = HERE / "samples"
        if not samples.exists():
            raise SystemExit("No samples yet: run  python -m doc_verifier.make_samples")
        jobs = [
            (p, json.loads(p.with_name(p.stem + ".application.json").read_text()))
            for p in sorted(samples.glob("card_*.jpg"))
        ]
    results = [verify(p, app, args.ela_limit) for p, app in jobs]
    (HERE / "samples" / "results.json").write_text(json.dumps(results, indent=2))
    for r in results:
        console.print(f"[bold]{r['file']}[/]: {r['status']}  {', '.join(r['flags'])}")


if __name__ == "__main__":
    main()
