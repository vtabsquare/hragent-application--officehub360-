"""Optional LLM wording layer (Gemini by default; swap the _call function to change provider).

Used only to turn facts into a short, human escalation narrative. If it is
disabled, times out, or fails, the deterministic template text is used, so the
LLM can never block or change a decision.
"""
from __future__ import annotations

import json
import time
from typing import Any, Dict, List, Optional

import requests


class LLM:
    def __init__(self, settings, store):
        self.s = settings
        self.store = store

    @property
    def enabled(self) -> bool:
        return bool(self.s.llm_enabled and self.s.gemini_api_key)

    def narrative(self, purpose: str, facts: Dict[str, Any], fallback: str,
                  workflow_id: Optional[str] = None) -> str:
        if not self.enabled:
            return fallback
        prompt = (
            "You write short workplace notifications for managers in an HR system. "
            "Using ONLY the facts below, write 2 sentences (max 60 words), neutral and respectful, no blame, "
            "no speculation about reasons, no markdown. Mention the employee by name and what has already been tried.\n"
            f"Purpose: {purpose}\nFacts (JSON): {json.dumps(facts, default=str)}"
        )
        started = time.perf_counter()
        ok, err, text = False, None, None
        try:
            text = self._call(prompt)
            ok = bool(text)
        except Exception as exc:
            err = f"{type(exc).__name__}: {exc}"
        ms = int((time.perf_counter() - started) * 1000)
        try:
            self.store.log_llm(workflow_id, purpose, self.s.gemini_model, ok, ms, err)
        except Exception:
            pass
        if not ok or not text or len(text) > 600:
            return fallback
        return text.strip()

    def _guarded(self, purpose: str, prompt: str, fallback: str, limit: int) -> str:
        if not self.enabled:
            return fallback
        started = time.perf_counter()
        ok, err, text = False, None, None
        try:
            text = self._call(prompt)
            ok = bool(text)
        except Exception as exc:
            err = f"{type(exc).__name__}: {exc}"
        try:
            self.store.log_llm(None, purpose, self.s.gemini_model, ok, int((time.perf_counter() - started) * 1000), err)
        except Exception:
            pass
        return text.strip() if ok and text and len(text) <= limit else fallback

    def answer_from(self, question: str, passages: List[Dict[str, Any]], fallback: str) -> str:
        """Y4: phrase an answer from HR policy passages only. The model sees the question and the passages,
        never a person's data. If it is off or fails, the best passage is returned as it is."""
        text = "\n\n".join(f"[{p['source']}] {p['text']}" for p in passages)
        prompt = ("Answer the employee's question using ONLY these HR policy passages. Two or three plain sentences. "
                  "If the passages do not answer it, reply exactly: NOT_IN_POLICY.\n"
                  f"Question: {question}\nPassages:\n{text}")
        out = self._guarded("policy_answer", prompt, fallback, 900)
        return fallback if "NOT_IN_POLICY" in out else out

    def reword(self, purpose: str, draft: str) -> str:
        """Phase 5 drafts, only when AGENTS_LLM_DRAFTS is on: tidy the wording of a templated draft. Facts stay."""
        if not getattr(self.s, "llm_drafts", False):
            return draft
        prompt = ("Rewrite this workplace draft so it reads naturally. Keep every fact, number, name and date exactly; "
                  "add nothing. Plain text, no markdown.\n\n" + draft)
        return self._guarded(f"draft_{purpose}", prompt, draft, max(600, 2 * len(draft)))

    def _call(self, prompt: str) -> str:
        url = (f"https://generativelanguage.googleapis.com/v1beta/models/{self.s.gemini_model}:generateContent"
               f"?key={self.s.gemini_api_key}")
        r = requests.post(url, timeout=8, json={
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"maxOutputTokens": 1024},  # these models also count their thinking
        })
        r.raise_for_status()
        data = r.json()
        return data["candidates"][0]["content"]["parts"][0]["text"]
