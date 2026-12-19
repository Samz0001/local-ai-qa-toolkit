"""AI Test Agent: write a test case in plain English; a local LLM drives a real
browser (Playwright) one step at a time, then judges pass/fail and writes a report.

    python -m test_agent.agent                      # run test_agent/tests.txt on the demo app
    python -m test_agent.agent --test "Enter a wrong password and check the error"
    python -m test_agent.agent --url http://localhost:3000 --headed
"""
from __future__ import annotations

import argparse
import functools
import http.server
import json
import re
import threading
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import Page, sync_playwright
from rich.console import Console
from rich.table import Table

from common.llm import CHAT_MODEL, chat_json

HERE = Path(__file__).parent
console = Console()

EXPECT_SYSTEM = """Read a plain-English UI test case. Split it into the ACTIONS to perform
and the final CHECK. Return JSON:
{"steps": ["short imperative step", ...], "expected": "what the page must show at the end"}
Each step must be exactly ONE browser action: "type <value> into <field>", "click <thing>"
or "press Enter". So "log in as A with password B" becomes three steps.
Words like "check", "verify", "see", "make sure" describe the CHECK, never a step.
If the test only checks the page, "steps" is []. Examples:
Test: "search for shoes, open the first result, then go back and check results are listed"
{"steps": ["type shoes into the search box", "click search", "click the first result",
           "click back"], "expected": "The search results list is visible again"}
Test: "verify the footer has a Contact us link"
{"steps": [], "expected": "A link with the text Contact us is visible"}"""

CHECK_WORDS = re.compile(r"^(check|verify|see|ensure|confirm|make sure|assert|look|observe|expect)", re.I)

STEP_SYSTEM = """You control a web browser. Turn ONE test step into ONE browser action,
using the elements visible on the page right now. Return JSON, one of:
{"action": "fill",  "selector": "<from the list>", "value": "<text>"}
{"action": "click", "selector": "<from the list>"}
{"action": "press", "selector": "<from the list>", "value": "Enter"}
Use only selectors from the visible elements list. If the element the step needs is not in
the list, still answer with your best guess of its selector (e.g. "#forgot-link").
For a "wrong" password use "wrongpass1"."""

JUDGE_SYSTEM = """You are a strict QA reviewer. You get the expected result of a test and
the real page state after the test steps ran, including which text APPEARED and which
text DISAPPEARED because of the steps; all_visible_text is everything on the page now. Any newly appeared text like "Invalid ...",
"... is required", "Wrong ..." or "Error ..." counts as an error message.
First write the evidence (quote page text, or say what is missing), then decide.
Return JSON: {"evidence": "...", "passed": true or false}"""


# ---------------------------------------------------------------- demo server
def start_demo_server(port: int = 8765) -> str:
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):  # keep console quiet
            pass

    handler = functools.partial(Quiet, directory=str(HERE / "demo_app"))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{port}/index.html"


# ---------------------------------------------------------------- page helpers
ELEMENTS_JS = """
() => [...document.querySelectorAll('input, button, a, select, textarea')]
  .filter(el => el.offsetWidth || el.offsetHeight)
  .map(el => ({
    selector: el.id ? '#' + el.id : (el.name ? `${el.tagName.toLowerCase()}[name="${el.name}"]` : null),
    tag: el.tagName.toLowerCase(),
    type: el.type || null,
    label: (el.labels && el.labels[0] ? el.labels[0].innerText : el.innerText || '').trim().slice(0, 40),
    placeholder: el.placeholder || null,
    current_value: el.tagName === 'INPUT' ? el.value : null,
  })).filter(e => e.selector)
"""


def visible_lines(page: Page) -> list[str]:
    text = page.evaluate("() => document.body.innerText")
    return [l.strip() for l in text.splitlines() if l.strip()]


def page_state(page: Page, before: list[str]) -> dict:
    after = visible_lines(page)
    return {
        "url": page.url,
        "text_that_appeared": [l for l in after if l not in before],
        "text_that_disappeared": [l for l in before if l not in after],
        "all_visible_text": after[:60],
        "visible_inputs_and_buttons": [
            f"{e['tag']} {e['selector']} ({e['label'] or e['placeholder'] or e['type']})"
            for e in page.evaluate(ELEMENTS_JS)
        ],
        "visible_links": page.evaluate(
            "() => [...document.querySelectorAll('a')].filter(a => a.offsetWidth)"
            ".map(a => a.innerText.trim())"
        ),
    }


def run_action(page: Page, step: dict) -> str:
    action, sel = step.get("action"), step.get("selector", "")
    loc = page.locator(sel).first
    if action == "fill":
        loc.fill(str(step.get("value", "")), timeout=5000)
    elif action == "click":
        loc.click(timeout=5000)
    elif action == "press":
        loc.press(str(step.get("value", "Enter")), timeout=5000)
    else:
        raise ValueError(f"unknown action {action!r}")
    page.wait_for_timeout(300)
    return describe(step)


def describe(step: dict) -> str:
    action, sel = step.get("action"), step.get("selector", "")
    val = f" = {step['value']!r}" if action != "click" and "value" in step else ""
    return f"{action} {sel}{val}"


# ---------------------------------------------------------------- one test
def run_test(page: Page, url: str, test: str, shots: Path, idx: int) -> dict:
    page.goto(url)
    before = visible_lines(page)
    t0 = time.time()

    plan = chat_json(f"Test: {test}", system=EXPECT_SYSTEM)
    # drop "check ..." items the model put into steps: the judge handles those
    steps_plan = [s for s in plan.get("steps", []) if not CHECK_WORDS.match(s.strip())]
    done: list[str] = []
    error = None

    # agent loop: for each step, look at the current page, pick one action, run it
    for n, step in enumerate(steps_plan, 1):
        elements = page.evaluate(ELEMENTS_JS)
        nxt = chat_json(
            f"Step: {step}\n\nPage text now: {visible_lines(page)[:15]}"
            f"\n\nVisible elements now:\n{json.dumps(elements, indent=1)}",
            system=STEP_SYSTEM,
        )
        if nxt.get("selector") not in {e["selector"] for e in elements}:
            error = f"Step {n} '{step}': element {nxt.get('selector')!r} is not on the page"
            break
        try:
            done.append(run_action(page, nxt))
        except Exception as e:  # a failing action is a test failure, not a crash
            error = f"Step {n} '{step}': {describe(nxt)} failed -> {str(e).splitlines()[0]}"
            break

    state = page_state(page, before)
    shot = shots / f"test_{idx}.png"
    page.screenshot(path=str(shot))

    if error:
        verdict = {"passed": False, "evidence": error}
    else:
        verdict = chat_json(
            f"Test case: {test}\nExpected: {plan.get('expected')}\n\n"
            f"Actual page state after the steps:\n{json.dumps(state, indent=1)}",
            system=JUDGE_SYSTEM,
        )
    return {
        "test": test,
        "plan": steps_plan,
        "steps": done,
        "expected": plan.get("expected", ""),
        "passed": bool(verdict.get("passed")),
        "reason": verdict.get("evidence", ""),
        "screenshot": shot.name,
        "seconds": round(time.time() - t0, 1),
    }


# ---------------------------------------------------------------- report
def write_report(results: list[dict], url: str, out: Path) -> Path:
    passed = sum(r["passed"] for r in results)
    lines = [
        "# AI Test Agent – Report",
        "",
        f"- Target: `{url}`",
        f"- Model: `{CHAT_MODEL}` (local, via Ollama)",
        f"- Run at: {datetime.now():%Y-%m-%d %H:%M}",
        f"- Result: **{passed}/{len(results)} passed**",
        "",
    ]
    for i, r in enumerate(results, 1):
        lines += [
            f"## {i}. {'PASS' if r['passed'] else 'FAIL'} – {r['test']}",
            "",
            "Browser actions the agent took:",
            "",
            *([f"1. `{s}`" for s in r["steps"]] or ["- (none, page check only)"]),
            "",
            f"- Expected: {r['expected']}",
            f"- Verdict: {r['reason']}",
            f"- Time: {r['seconds']}s",
            "",
            f"![screenshot]({r['screenshot']})",
            "",
        ]
    path = out / "report.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--url", help="page to test (default: built-in demo login app)")
    ap.add_argument("--test", action="append", help="a test case in plain English (repeatable)")
    ap.add_argument("--file", default=str(HERE / "tests.txt"), help="file with one test per line")
    ap.add_argument("--headed", action="store_true", help="show the browser window")
    args = ap.parse_args()

    url = args.url or start_demo_server()
    tests = args.test or [
        l.strip() for l in Path(args.file).read_text(encoding="utf-8").splitlines()
        if l.strip() and not l.startswith("#")
    ]
    out = HERE / "reports"
    out.mkdir(exist_ok=True)

    results = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not args.headed)
        for i, t in enumerate(tests, 1):
            console.print(f"[bold]Test {i}:[/] {t}")
            context = browser.new_context()  # fresh cookies/storage for every test
            r = run_test(context.new_page(), url, t, out, i)
            context.close()
            console.print(f"  [dim]plan: {r['plan']} | expected: {r['expected']}[/]")
            for s in r["steps"]:
                console.print(f"  [dim]> {s}[/]")
            console.print(("  [green]PASS[/] " if r["passed"] else "  [red]FAIL[/] ") + r["reason"])
            results.append(r)
        browser.close()

    table = Table(title="AI Test Agent results")
    for col in ("#", "Test", "Result", "Actions"):
        table.add_column(col)
    for i, r in enumerate(results, 1):
        table.add_row(str(i), r["test"][:60], "[green]PASS" if r["passed"] else "[red]FAIL", str(len(r["steps"])))
    console.print(table)
    console.print(f"Report: {write_report(results, url, out)}")


if __name__ == "__main__":
    main()
