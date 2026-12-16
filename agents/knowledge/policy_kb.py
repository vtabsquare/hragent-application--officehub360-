"""HR policy knowledge base (11 plan section 10b, catalogue Y4).

* Source: policy documents HR adds (plain text or markdown). None ship with the project.
* Storage: the agents' own store (policy row "kb.documents"), split into passages with the document
  name and date. Never the application's database.
* Search: keyword search (BM25). A language model is optional and only phrases the answer from the
  matching passages; it never sees a person's data.
* Answer: short, with the source quoted. If nothing matches, it says so and points to HR. No guessing.
* Upkeep: HR (L2/L3) adds or retires documents; every change is audited.
"""
from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional

KEY = "kb.documents"
MAX_DOC_CHARS = 200_000
PASSAGE_CHARS = 700
MIN_COVER = 0.5  # share of the question's meaningful words a passage must contain to count as an answer
STOP = set("""a an and are as at be by can do does for from how i if in is it its me my of on or our the to was
what when where which who why will with you your we us this that these those am have has had per any much many""".split())


def _tokens(text: str) -> List[str]:
    return [w for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if w not in STOP and len(w) > 1]


def _stem(w: str) -> str:
    for suf in ("ings", "ing", "ies", "ied", "es", "ed", "s"):
        if len(w) > len(suf) + 2 and w.endswith(suf):
            return w[: -len(suf)] + ("y" if suf in ("ies", "ied") else "")
    return w


def split_passages(text: str) -> List[str]:
    """One passage per section: a new heading starts a new passage, long sections are split at
    paragraphs near PASSAGE_CHARS, and a heading stays attached to the text under it."""
    text = (text or "").replace("\r", "")
    # Pasted documents often put a heading straight under the previous line, with no blank line between:
    # a heading line always starts a new paragraph, so each section stays its own passage.
    text = re.sub(r"\n(?=[ \t]*#)", "\n\n", text)
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    out, cur = [], ""
    for p in paras:
        only_heading = cur.startswith("#") and "\n" not in cur
        if cur and not only_heading and (p.startswith("#") or len(cur) + len(p) > PASSAGE_CHARS):
            out.append(cur.strip())
            cur = ""
        cur = f"{cur}\n\n{p}" if cur else p
    if cur.strip():
        out.append(cur.strip())
    return out


class PolicyKB:
    def __init__(self, rt):
        self.rt = rt

    # ------------------------------------------------------------ documents
    def documents(self, include_retired: bool = False) -> List[Dict[str, Any]]:
        docs = self.rt.store.get_policy(KEY, []) or []
        return [d for d in docs if include_retired or d.get("status") == "active"]

    def _save(self, docs: List[Dict[str, Any]], by: str) -> None:
        self.rt.store.set_policy(KEY, docs, by)

    def add(self, name: str, text: str, effective: Optional[str], by: str) -> Dict[str, Any]:
        name, text = str(name or "").strip()[:120], str(text or "")
        if not name or len(text.strip()) < 20:
            return {"ok": False, "error": "a name and the document text are required"}
        if len(text) > MAX_DOC_CHARS:
            return {"ok": False, "error": f"document too long (max {MAX_DOC_CHARS} characters)"}
        docs = self.rt.store.get_policy(KEY, []) or []
        did = max([d["id"] for d in docs] + [0]) + 1
        # a newer version of the same document retires the old one
        for d in docs:
            if d["name"].lower() == name.lower() and d.get("status") == "active":
                d.update(status="retired", retired_by=by, retired_at=self.rt.now().isoformat())
        doc = {"id": did, "name": name, "effective": (effective or self.rt.now().date().isoformat())[:10],
               "added_by": by, "added_at": self.rt.now().isoformat(), "status": "active",
               "passages": split_passages(text)}
        docs.append(doc)
        self._save(docs, by)
        self.rt.store.audit(by, "kb.add", str(did), {"name": name, "passages": len(doc["passages"])})
        return {"ok": True, "document": self._public(doc)}

    def retire(self, doc_id: int, by: str) -> Dict[str, Any]:
        docs = self.rt.store.get_policy(KEY, []) or []
        d = next((x for x in docs if x["id"] == doc_id and x.get("status") == "active"), None)
        if not d:
            return {"ok": False, "error": "no active document with that id"}
        d.update(status="retired", retired_by=by, retired_at=self.rt.now().isoformat())
        self._save(docs, by)
        self.rt.store.audit(by, "kb.retire", str(doc_id), {"name": d["name"]})
        return {"ok": True}

    @staticmethod
    def _public(d: Dict[str, Any]) -> Dict[str, Any]:
        return {k: d.get(k) for k in ("id", "name", "effective", "added_by", "added_at", "status", "retired_at")} | \
            {"passages": len(d.get("passages") or [])}

    # --------------------------------------------------------------- search
    def search(self, question: str, k: int = 3) -> List[Dict[str, Any]]:
        q = {_stem(w) for w in _tokens(question)}
        if not q:
            return []
        items = [(d, i, p, [_stem(w) for w in _tokens(p)]) for d in self.documents()
                 for i, p in enumerate(d["passages"])]
        if not items:
            return []
        n = len(items)
        avg = sum(len(t) for *_, t in items) / n or 1
        df = {w: sum(1 for *_, t in items if w in t) for w in q}
        scored = []
        for d, i, p, toks in items:
            cover = len(q & set(toks)) / len(q)
            score = 0.0
            for w in q:
                tf = toks.count(w)
                if tf:
                    idf = 1.0 + math.log(1 + (n - df[w] + 0.5) / (df[w] + 0.5))
                    score += idf * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * len(toks) / avg))
            if score > 0:
                scored.append({"score": round(score, 3), "cover": round(cover, 2),
                               "source": f"{d['name']} (effective {d['effective']})",
                               "document_id": d["id"], "passage": i, "text": p})
        scored.sort(key=lambda x: -x["score"])
        return scored[:k]

    def answer(self, question: str) -> Dict[str, Any]:
        question = str(question or "").strip()[:500]
        if not self.documents():
            return {"found": False, "answer": "No HR policy documents have been added yet. Please ask HR.",
                    "sources": []}
        hits = [h for h in self.search(question) if h["cover"] >= MIN_COVER]
        if not hits:
            return {"found": False, "answer": "I could not find this in the HR policy documents. Please ask HR.",
                    "sources": []}
        best = hits[0]
        fallback = best["text"] if len(best["text"]) <= 900 else best["text"][:900].rsplit(" ", 1)[0] + "..."
        text = self.rt.llm.answer_from(question, hits[:2], fallback) if getattr(self.rt, "llm", None) else fallback
        return {"found": True, "answer": text, "sources": [{"source": h["source"], "quote": h["text"][:400]}
                                                            for h in hits[:2]]}
