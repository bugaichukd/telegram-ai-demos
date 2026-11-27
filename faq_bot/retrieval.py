"""Small, dependency-free keyword retrieval (BM25) over a markdown FAQ.

Every "## " heading starts a new entry. This is deliberately simple: for a
small business FAQ it is predictable, fast and easy to debug. For a large
knowledge base you would swap in embeddings behind the same `search` API.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path

_WORD = re.compile(r"[\w']+", re.UNICODE)
_STOP = {
    "a", "an", "the", "is", "are", "do", "does", "you", "your", "i", "we", "can",
    "to", "of", "and", "or", "in", "on", "for", "at", "it", "my", "me", "how",
    "what", "when", "please", "have", "be", "with", "this", "that",
}


def _stem(word: str) -> str:
    """Very light plural stemming: allergies -> allergy, cards -> card."""
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def tokenize(text: str) -> list[str]:
    words = (m.lower() for m in _WORD.findall(text))
    return [_stem(w) for w in words if w not in _STOP and len(w) > 1]


@dataclass
class Entry:
    title: str
    body: str


def load_entries(path: str | Path) -> list[Entry]:
    entries: list[Entry] = []
    title, lines = None, []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            if title:
                entries.append(Entry(title, " ".join(lines).strip()))
            title, lines = line[3:].strip(), []
        elif title and not line.startswith("#"):
            lines.append(line.strip())
    if title:
        entries.append(Entry(title, " ".join(lines).strip()))
    return entries


class Index:
    def __init__(self, entries: list[Entry], k1: float = 1.5, b: float = 0.75) -> None:
        self.entries, self.k1, self.b = entries, k1, b
        # Titles count twice: a match in the heading is a strong signal.
        self.docs = [tokenize(e.title) * 2 + tokenize(e.body) for e in entries]
        self.avg = sum(map(len, self.docs)) / max(len(self.docs), 1)
        df: dict[str, int] = {}
        for d in self.docs:
            for t in set(d):
                df[t] = df.get(t, 0) + 1
        n = len(self.docs)
        self.idf = {t: math.log(1 + (n - c + 0.5) / (c + 0.5)) for t, c in df.items()}

    def search(self, query: str, top_k: int = 3, min_score: float = 0.5) -> list[tuple[Entry, float]]:
        q = tokenize(query)
        scored = []
        for entry, doc in zip(self.entries, self.docs):
            score = 0.0
            for t in set(q):
                f = doc.count(t)
                if not f:
                    continue
                norm = f + self.k1 * (1 - self.b + self.b * len(doc) / (self.avg or 1))
                score += self.idf.get(t, 0) * f * (self.k1 + 1) / norm
            if score >= min_score:
                scored.append((entry, score))
        return sorted(scored, key=lambda x: -x[1])[:top_k]
