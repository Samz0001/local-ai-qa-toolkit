# Local AI QA Toolkit

Four small AI projects for QA and operations work. They all run **100% offline** with
Python and a local LLM through [Ollama](https://ollama.com): no API keys, no cloud calls,
and no real customer data (every sample here is dummy data).

| # | Project | What it does | AI techniques |
|---|---------|--------------|---------------|
| 1 | [AI Test Agent](#1-ai-test-agent-playwright) | Write a UI test in plain English; an LLM agent drives a real browser and reports pass/fail | LLM agent loop, tool use, LLM-as-judge |
| 2 | [Document Verification Checker](#2-document-verification-checker) | Reads a dummy ID card, flags mismatches with the application and signs of image tampering | OCR, LLM extraction, rule checks, Error Level Analysis |
| 3 | [Duplicate Bug Finder](#3-duplicate-bug-finder) | Paste a new bug report; finds similar existing bugs and says duplicate / related / new | Embeddings, semantic search, LLM triage |
| 4 | [Call Summarizer](#4-call-summarizer) | Turns a call recording into a summary, sentiment and action items | Speech-to-text (Whisper), LLM summarization |

Tested on Windows 11 with an RTX 3050 (8 GB) using `qwen2.5:7b` for chat and
`nomic-embed-text` for embeddings.

## Setup

```bash
# 1. Ollama models
ollama pull qwen2.5:7b
ollama pull nomic-embed-text

# 2. Python 3.10+
python -m venv .venv
.venv\Scripts\activate          # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
python -m playwright install chromium
```

Run every command from the repo root. Optional environment variables:
`OLLAMA_URL` (default `http://localhost:11434`), `CHAT_MODEL` (default `qwen2.5:7b`),
`EMBED_MODEL` (default `nomic-embed-text`).

---

## 1. AI Test Agent (Playwright)

```bash
python -m test_agent.agent                                     # runs test_agent/tests.txt
python -m test_agent.agent --test "admin username ke saath wrong password daalo, error check karo"
python -m test_agent.agent --url http://localhost:3000 --headed   # your own app, visible browser
```

How it works:

1. **Planner** – the LLM splits the English test into single browser steps and the expected result.
2. **Agent loop** – for each step it reads the elements currently visible on the page and picks one
   Playwright action (`fill`, `click`, `press`). Selectors are checked against the real page, so the
   model cannot click something that is not there.
3. **Judge** – after the steps, the LLM compares the expected result with the actual page
   (text that appeared/disappeared, visible inputs and links) and gives a verdict with evidence.
4. **Report** – Markdown report with every action, verdict and a screenshot per test.

Result on the bundled demo login app ([full report](test_agent/reports/report.md)):

| Test (plain English) | Agent's actions | Result |
|---|---|---|
| Enter username admin and a wrong password, click login, check an error is shown | fill username, fill password `wrongpass1`, click login | PASS |
| Log in with admin / admin123 and check the welcome message appears | fill, fill, click | PASS |
| Click login without filling anything, check it says username is required | click login | PASS |
| Log in as admin, then log out, check the login form is shown again | fill, fill, click login, click logout | PASS |
| Check that a "Forgot password" link is present | (page check only) | **FAIL** – the link really is missing: the agent caught a gap in the app |

## 2. Document Verification Checker

```bash
python -m doc_verifier.make_samples     # creates 3 dummy "SPECIMEN" cards + application data
python -m doc_verifier.verifier         # verifies all samples
python -m doc_verifier.verifier my_card.jpg --application my_application.json
```

Pipeline: **OCR** (RapidOCR, ONNX) → **LLM** pulls out name, DOB, ID number, address as JSON →
**rule checks**: required fields, ID format + checksum digit, DOB not in the future, age 18+,
name/DOB/ID match the application form → **Error Level Analysis** re-compresses the JPEG and
finds regions that were edited after the original save.

| Sample | What is wrong with it | Verdict |
|---|---|---|
| `card_genuine.jpg` | nothing | PASS |
| `card_mismatch.jpg` | applicant typed "Priya Sharmaa" and a different birth year | MISMATCH (name, DOB) |
| `card_tampered.jpg` | DOB painted over after issue (minor made to look 18+), bad ID checksum | TAMPERED (ELA, checksum) |

<p>
<img src="doc_verifier/samples/card_tampered.jpg" width="45%" alt="Tampered dummy card">
<img src="doc_verifier/samples/card_tampered.ela.png" width="45%" alt="ELA heatmap highlighting the edited date of birth">
</p>

The ELA heatmap (right) lights up exactly where the date of birth was edited.

> All cards are generated, stamped SPECIMEN and use a fictional layout. This is a learning
> project, not a production KYC system.

## 3. Duplicate Bug Finder

```bash
python -m bug_finder.finder --demo
python -m bug_finder.finder "Login nahi ho raha after changing password"
```

- 30 sample bugs in [`bug_finder/bugs.csv`](bug_finder/bugs.csv) are embedded once with
  `nomic-embed-text` and cached (re-embedded automatically when the CSV changes).
- A new report is embedded and ranked by cosine similarity (top 3 shown).
- The LLM answers small yes/no questions about the best match (same area? same symptom?
  same trigger? feature request?) and the code turns those into a verdict. This was much more
  reliable than asking a local model for the verdict in one shot.

| New report | Best match | Verdict |
|---|---|---|
| Changed my password using the reset link but now I can't log in with the new one | BUG-101 (0.80) | DUPLICATE |
| Android app closes by itself when I try to set a big photo as my avatar | BUG-102 (0.73) | DUPLICATE |
| Two discount applications happen if user clicks coupon apply button fast | BUG-115 (0.80) | DUPLICATE |
| Add a dark theme toggle to the reports page | BUG-105 (0.71) | NEW (feature request) |

## 4. Call Summarizer

```bash
python -m call_summarizer.make_sample_call     # Windows: builds a fake support call with 2 TTS voices
python -m call_summarizer.summarize            # summarizes call_summarizer/samples/support_call.wav
python -m call_summarizer.summarize my_call.mp3 --whisper small --device cuda
```

**faster-whisper** (local Whisper) transcribes the audio → the LLM returns summary, issue,
status, sentiment, key details (amounts, transaction IDs, dates) and action items with owner
and due date. Output is saved as Markdown: [sample summary](call_summarizer/samples/support_call.summary.md).

On the 83-second sample call: transcription ~7 s on CPU (`base` model), analysis ~7 s, and the
model found all three follow-ups (payments team refund in 48 h, confirmation email today,
callback on Thursday).

---

## Project layout

```
common/llm.py          shared Ollama client (chat, JSON mode, embeddings)
test_agent/            AI test agent + demo login app + reports
doc_verifier/          sample generator + verifier
bug_finder/            bug database (CSV) + finder
call_summarizer/       sample call generator + summarizer
```
