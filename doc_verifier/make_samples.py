"""Generate DUMMY identity cards + application data for testing the verifier.

All names, numbers and addresses are made up. Cards are stamped SPECIMEN and use a
fictional "Demo KYC ID" layout, not any real government document.

    python -m doc_verifier.make_samples
"""
from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).parent
OUT = HERE / "samples"


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    for path in (f"C:/Windows/Fonts/{name}", f"/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


def check_digit(digits: str) -> str:
    """Demo checksum: weighted sum (1,2,3...) mod 10."""
    return str(sum((i + 1) * int(d) for i, d in enumerate(digits)) % 10)


def make_id(base: str) -> str:  # base = 8 digits -> "DK-1234-5678-C"
    return f"DK-{base[:4]}-{base[4:]}-{check_digit(base)}"


def draw_card(p: dict) -> Image.Image:
    img = Image.new("RGB", (900, 560), (236, 243, 250))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, 900, 90], fill=(30, 64, 120))
    d.text((30, 22), "DEMO KYC IDENTITY CARD", font=font("arialbd.ttf", 38), fill="white")
    d.rectangle([40, 130, 250, 380], fill=(200, 210, 225), outline=(120, 130, 150), width=2)
    d.text((95, 240), "PHOTO", font=font("arial.ttf", 30), fill=(120, 130, 150))
    f, fb = font("arial.ttf", 28), font("arialbd.ttf", 28)
    rows = [("Name", p["name"]), ("Date of Birth", p["dob"]), ("Gender", p["gender"]),
            ("ID No", p["id_number"]), ("Address", p["address"])]
    y = 130
    for label, value in rows:
        d.text((290, y), f"{label}:", font=fb, fill=(40, 40, 40))
        d.text((500, y), value, font=f, fill=(20, 20, 20))
        y += 55
    d.text((40, 480), "SPECIMEN - DUMMY DATA FOR TESTING ONLY", font=font("arialbd.ttf", 26), fill=(190, 30, 30))
    return img


def save_jpeg(img: Image.Image, path: Path, quality: int = 75) -> None:
    img.save(path, "JPEG", quality=quality)


def main() -> None:
    OUT.mkdir(exist_ok=True)
    people = {
        # 1. everything matches
        "card_genuine": (
            {"name": "Rahul Verma", "dob": "14/08/1996", "gender": "Male",
             "id_number": make_id("48213907"), "address": "12 MG Road, Pune"},
            {"name": "Rahul Verma", "dob": "1996-08-14", "id_number": make_id("48213907")},
        ),
        # 2. applicant typed different details than the card shows
        "card_mismatch": (
            {"name": "Priya Sharma", "dob": "03/02/1999", "gender": "Female",
             "id_number": make_id("77120456"), "address": "45 Lake View, Indore"},
            {"name": "Priya Sharmaa", "dob": "1998-02-03", "id_number": make_id("77120456")},
        ),
        # 3. card image edited after it was issued (DOB pasted over, bad ID checksum)
        "card_tampered": (
            {"name": "Amit Kumar", "dob": "21/11/2010", "gender": "Male",
             "id_number": "DK-5531-2290-0", "address": "8 Station Road, Jaipur"},
            {"name": "Amit Kumar", "dob": "2001-11-21", "id_number": "DK-5531-2290-0"},
        ),
    }
    for name, (card, application) in people.items():
        path = OUT / f"{name}.jpg"
        save_jpeg(draw_card(card), path)
        if name == "card_tampered":
            # simulate a forger: reopen the issued JPEG, paint over DOB with a new value
            img = Image.open(path).convert("RGB")
            d = ImageDraw.Draw(img)
            d.rectangle([495, 183, 760, 222], fill=(240, 246, 252))
            d.text((500, 185), "21/11/2001", font=font("times.ttf", 30), fill=(10, 10, 10))
            save_jpeg(img, path, quality=95)
        (OUT / f"{name}.application.json").write_text(json.dumps(application, indent=2))
        print("wrote", path)


if __name__ == "__main__":
    main()
