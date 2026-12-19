"""Call Summarizer: local Whisper turns a call recording into text, then a local
LLM writes the summary, sentiment and action items.

    python -m call_summarizer.make_sample_call      # create a demo recording
    python -m call_summarizer.summarize             # summarize samples/support_call.wav
    python -m call_summarizer.summarize my_call.mp3 --whisper small --device cuda
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from faster_whisper import WhisperModel
from rich.console import Console
from rich.panel import Panel

from common.llm import CHAT_MODEL, chat_json

HERE = Path(__file__).parent
console = Console()

SUMMARY_SYSTEM = """You analyse customer support call transcripts. The transcript has no
speaker labels; work out who is the agent and who is the customer from context.
Return JSON:
{"summary": "3-4 sentence summary",
 "customer_issue": "one line",
 "resolution_status": "resolved | pending | escalated",
 "customer_sentiment": "positive | neutral | negative",
 "key_details": ["amounts, IDs, dates mentioned"],
 "action_items": [{"owner": "agent|customer|team name", "task": "...", "due": "when, or null"}]}
List EVERY promise or next step as its own action item (tickets raised, emails, callbacks,
refunds, things the customer must or must not do)."""


def transcribe(audio: Path, model_size: str, device: str) -> tuple[str, list[dict]]:
    compute = "float16" if device == "cuda" else "int8"
    model = WhisperModel(model_size, device=device, compute_type=compute)
    segments, info = model.transcribe(str(audio), beam_size=5, vad_filter=True)
    segs = [{"start": s.start, "end": s.end, "text": s.text.strip()} for s in segments]
    console.print(f"[dim]Language: {info.language}, duration {info.duration:.0f}s[/]")
    return " ".join(s["text"] for s in segs), segs


def to_markdown(audio: Path, segs: list[dict], result: dict, model_size: str) -> str:
    lines = [
        f"# Call summary – {audio.name}",
        "",
        f"_Whisper `{model_size}` + `{CHAT_MODEL}`, all local_",
        "",
        "## Summary",
        result.get("summary", ""),
        "",
        f"- **Issue:** {result.get('customer_issue')}",
        f"- **Status:** {result.get('resolution_status')}",
        f"- **Customer sentiment:** {result.get('customer_sentiment')}",
        f"- **Key details:** {', '.join(map(str, result.get('key_details', [])))}",
        "",
        "## Action items",
        *[
            f"- [ ] **{a.get('owner')}**: {a.get('task')}" + (f" _(due: {a['due']})_" if a.get("due") else "")
            for a in result.get("action_items", [])
        ],
        "",
        "## Transcript",
        *[f"`{s['start']:05.1f}s` {s['text']}" + "  " for s in segs],
    ]
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("audio", nargs="?", default=str(HERE / "samples" / "support_call.wav"))
    ap.add_argument("--whisper", default="base", help="tiny | base | small | medium")
    ap.add_argument("--device", default="cpu", help="cpu or cuda")
    args = ap.parse_args()

    audio = Path(args.audio)
    if not audio.exists():
        raise SystemExit(f"{audio} not found. Run  python -m call_summarizer.make_sample_call")

    t0 = time.time()
    text, segs = transcribe(audio, args.whisper, args.device)
    t1 = time.time()
    console.print(Panel(text, title=f"Transcript ({t1 - t0:.0f}s)"))

    result = chat_json(f"Transcript:\n{text}", system=SUMMARY_SYSTEM)
    console.print(Panel(json.dumps(result, indent=2), title=f"LLM analysis ({time.time() - t1:.0f}s)"))

    out = audio.with_suffix(".summary.md")
    out.write_text(to_markdown(audio, segs, result, args.whisper), encoding="utf-8")
    console.print(f"Saved: {out}")


if __name__ == "__main__":
    main()
