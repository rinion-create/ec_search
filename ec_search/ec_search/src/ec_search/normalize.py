"""Search-side text normalisation, applied identically to index and query.

Pipeline: NFKC + casefold -> umlaut/eszett folding (ä->ae, ß->ss) -> accent
folding -> split on non-alphanumerics -> UK->US spelling -> light EN/DE stemming.
Stopwords are removed from queries only (never from indexed text).
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable

_UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})
_SPLIT = re.compile(r"[^0-9a-z]+")


def fold(text: str) -> str:
    """Lowercase, fold umlauts to their two-letter form and strip accents."""
    text = unicodedata.normalize("NFKC", text).casefold().translate(_UMLAUTS)
    text = unicodedata.normalize("NFKD", text)
    return "".join(c for c in text if not unicodedata.combining(c))


def stem(tok: str) -> str:
    """Light, deterministic EN/DE suffix stripping (plurals and -e/-en endings)."""
    if len(tok) <= 3 or not tok.isalpha():
        return tok
    if tok.endswith("ies") and len(tok) > 4:
        return tok[:-3] + "y"
    if tok.endswith(("sses", "ches", "shes", "xes")):
        tok = tok[:-2]
    elif tok.endswith("s") and not tok.endswith(("ss", "us", "is")):
        tok = tok[:-1]
    if len(tok) > 5:
        if tok.endswith("en"):
            tok = tok[:-2]
        elif tok.endswith("e"):
            tok = tok[:-1]
    return tok


class Normalizer:
    def __init__(self, stopwords: Iterable[str], uk_to_us: dict[str, str]) -> None:
        self.stopwords = {fold(w) for w in stopwords}
        self._uk = {fold(k): fold(v) for k, v in uk_to_us.items() if k != v}
        self._uk_stem = {stem(k): stem(v) for k, v in self._uk.items()}
        self.stop_stems = {self._token(w) for w in self.stopwords}

    def _token(self, raw: str) -> str:
        raw = self._uk.get(raw, raw)
        s = stem(raw)
        return self._uk_stem.get(s, s)

    def raw_tokens(self, text: str) -> list[str]:
        return [t for t in _SPLIT.split(fold(text)) if t]

    def tokens(self, text: str) -> list[str]:
        return [self._token(t) for t in self.raw_tokens(text)]

    def query_tokens(self, text: str) -> list[str]:
        raw = self.raw_tokens(text)
        content = [t for t in raw if t not in self.stopwords]
        return [self._token(t) for t in (content or raw)]
