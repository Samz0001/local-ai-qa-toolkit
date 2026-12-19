"""Duplicate Bug Finder: paste a new bug report, get the most similar existing bugs
(embeddings + cosine similarity), plus an LLM verdict: duplicate, related or new.

    python -m bug_finder.finder "Login nahi ho raha after changing password"
    python -m bug_finder.finder --demo           # runs a few sample reports
"""
from __future__ import annotations

import argparse
import csv
import hashlib
from pathlib import Path

import numpy as np
from rich.console import Console
from rich.table import Table

from common.llm import EMBED_MODEL, chat_json, embed

HERE = Path(__file__).parent
BUGS_CSV = HERE / "bugs.csv"
INDEX = HERE / ".index.npz"
console = Console()

COMPARE_SYSTEM = """You are a senior QA triage engineer. Compare a NEW report with ONE
existing bug. Answer each question with true or false, judging the meaning, not exact words.
Return JSON:
{"is_feature_request": does the NEW report ask for a new feature instead of describing broken behaviour?,
 "same_area": are both about the same screen or feature?,
 "same_symptom": does the same wrong thing happen (e.g. crash, wrong total, login fails)?,
 "same_trigger": is it caused by the same user action or condition?,
 "reason": "one sentence"}"""


def bug_text(b: dict) -> str:
    return f"{b['title']}. {b['description']} (component: {b['component']})"


def load_bugs() -> list[dict]:
    with open(BUGS_CSV, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def load_index(bugs: list[dict]) -> np.ndarray:
    """Embed every bug once and cache it; rebuild only if bugs.csv changes."""
    digest = hashlib.md5((EMBED_MODEL + BUGS_CSV.read_text(encoding="utf-8")).encode()).hexdigest()
    if INDEX.exists():
        data = np.load(INDEX)
        if str(data["digest"]) == digest:
            return data["vectors"]
    console.print(f"[dim]Embedding {len(bugs)} bugs with {EMBED_MODEL}...[/]")
    vecs = np.array(embed(["search_document: " + bug_text(b) for b in bugs]), dtype=np.float32)
    vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)
    np.savez(INDEX, vectors=vecs, digest=digest)
    return vecs


def search(report: str, bugs: list[dict], vecs: np.ndarray, k: int = 3) -> list[tuple[dict, float]]:
    q = np.array(embed(["search_query: " + report])[0], dtype=np.float32)
    q /= np.linalg.norm(q)
    scores = vecs @ q
    top = np.argsort(-scores)[:k]
    return [(bugs[i], float(scores[i])) for i in top]


def triage(report: str, matches: list[tuple[dict, float]]) -> dict:
    """Ask the LLM small yes/no questions about the best match, then decide in code.
    Small local models are far more reliable at this than at a one-shot verdict."""
    best, score = matches[0]
    a = chat_json(f"NEW report:\n{report}\n\nEXISTING bug {best['id']}:\n{bug_text(best)}",
                  system=COMPARE_SYSTEM)
    if a.get("is_feature_request"):
        verdict = "new"
    elif a.get("same_symptom") and a.get("same_trigger"):
        verdict = "duplicate"
    elif a.get("same_area") or score >= 0.7:
        verdict = "related"
    else:
        verdict = "new"
    return {"verdict": verdict, "bug_id": best["id"] if verdict != "new" else None,
            "reason": a.get("reason", ""), "answers": a}


def check(report: str, bugs: list[dict], vecs: np.ndarray) -> dict:
    matches = search(report, bugs, vecs)
    verdict = triage(report, matches)

    table = Table(title=f"Similar bugs for: {report[:70]}")
    for col in ("Bug", "Similarity", "Status", "Title"):
        table.add_column(col)
    for b, s in matches:
        table.add_row(b["id"], f"{s:.2f}", b["status"], b["title"])
    console.print(table)
    color = {"duplicate": "red", "related": "yellow", "new": "green"}.get(verdict.get("verdict"), "white")
    console.print(
        f"[bold {color}]Verdict: {str(verdict.get('verdict')).upper()}[/]"
        f" {verdict.get('bug_id') or ''} – {verdict.get('reason', '')}\n"
    )
    return verdict


DEMO_REPORTS = [
    "Changed my password using the reset link but now I can't log in with the new one",
    "Android app closes by itself when I try to set a big photo as my avatar",
    "Two discount applications happen if user clicks coupon apply button fast",
    "Add a dark theme toggle to the reports page",
]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("report", nargs="?", help="the new bug report text")
    ap.add_argument("--demo", action="store_true", help="run sample reports")
    args = ap.parse_args()

    bugs = load_bugs()
    vecs = load_index(bugs)
    reports = DEMO_REPORTS if args.demo or not args.report else [args.report]
    for r in reports:
        check(r, bugs, vecs)


if __name__ == "__main__":
    main()
