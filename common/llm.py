"""Tiny client for a local Ollama server (http://localhost:11434).

Everything in this repo runs offline: no API keys, no cloud calls.
"""
from __future__ import annotations

import json
import os
import re

import requests

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
CHAT_MODEL = os.getenv("CHAT_MODEL", "qwen2.5:7b")
EMBED_MODEL = os.getenv("EMBED_MODEL", "nomic-embed-text")


def chat(prompt: str, system: str = "", json_mode: bool = False, temperature: float = 0.1) -> str:
    """Send one prompt to the local LLM and return its text reply."""
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})
    body = {
        "model": CHAT_MODEL,
        "messages": messages,
        "stream": False,
        "options": {"temperature": temperature},
    }
    if json_mode:
        body["format"] = "json"
    r = requests.post(f"{OLLAMA_URL}/api/chat", json=body, timeout=300)
    r.raise_for_status()
    return r.json()["message"]["content"]


def chat_json(prompt: str, system: str = "") -> dict:
    """Like chat(), but forces JSON output and parses it."""
    text = chat(prompt, system=system, json_mode=True)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        if m:
            return json.loads(m.group(0))
        raise


def embed(texts: list[str]) -> list[list[float]]:
    """Return one embedding vector per input text."""
    r = requests.post(
        f"{OLLAMA_URL}/api/embed", json={"model": EMBED_MODEL, "input": texts}, timeout=300
    )
    r.raise_for_status()
    return r.json()["embeddings"]
