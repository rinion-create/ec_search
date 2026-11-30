"""Inverted index over classification labels and keyword aliases.

Each distinct (kind, level, lang, normalised text) becomes one Field linked to
every node that carries it, so an L1 label shared by 300 paths is scored once.
Matchable tokens per field = its normalised tokens + adjacent-pair joins
("de icing" -> "deicing") + German compound parts ("triebwerksbrand" ->
"triebwerk", "brand").
"""
from __future__ import annotations

from bisect import bisect_left
from collections.abc import Iterable
from dataclasses import dataclass

from rapidfuzz import process
from rapidfuzz.distance import Levenshtein

from .normalize import Normalizer

Entry = tuple[str, int, str, str | None, int]  # text, level, kind, lang, node index


@dataclass(slots=True)
class Field:
    text: str
    level: int
    kind: str
    lang: str | None
    tokens: frozenset[str]
    phrase: tuple[str, ...]
    nodes: list[int]


def split_compound(tok: str, vocab: set[str]) -> tuple[str, str] | None:
    """Split a long token into two known tokens (longest head first, optional linking 's')."""
    if len(tok) < 8:
        return None
    for i in range(len(tok) - 4, 3, -1):
        head, tail = tok[:i], tok[i:]
        if tail not in vocab:
            continue
        if head in vocab:
            return head, tail
        if head.endswith("s") and len(head) > 4 and head[:-1] in vocab:
            return head[:-1], tail
    return None


class SearchIndex:
    def __init__(self, entries: Iterable[Entry], normalizer: Normalizer) -> None:
        self.norm = normalizer
        groups: dict[tuple[str, int, str | None, tuple[str, ...]], tuple[str, list[str], list[int]]] = {}
        for text, level, kind, lang, node in entries:
            toks = normalizer.tokens(text)
            if not toks:
                continue
            gk = (kind, level, lang, tuple(toks))
            if gk not in groups:
                groups[gk] = (text, toks, [])
            groups[gk][2].append(node)
        self.vocab: set[str] = {t for _, toks, _ in groups.values() for t in toks}
        self.fields: list[Field] = []
        self.postings: dict[str, list[int]] = {}
        stop = normalizer.stop_stems
        for (kind, level, lang, _), (text, toks, nodes) in groups.items():
            extra = {a + b for a, b in zip(toks, toks[1:])}
            for t in toks:
                parts = split_compound(t, self.vocab)
                if parts:
                    extra.update(parts)
            content = tuple(t for t in toks if t not in stop) or tuple(toks)
            fid = len(self.fields)
            self.fields.append(Field(text, level, kind, lang, frozenset(toks) | extra, content,
                                     list(dict.fromkeys(nodes))))
            for t in set(toks) | extra:
                self.postings.setdefault(t, []).append(fid)
        self.sorted_vocab = sorted(self.postings)
        self._fuzzy_vocab = [t for t in self.sorted_vocab if len(t) >= 3]

    def prefix(self, tok: str, limit: int = 300) -> list[str]:
        out: list[str] = []
        i = bisect_left(self.sorted_vocab, tok)
        while i < len(self.sorted_vocab) and self.sorted_vocab[i].startswith(tok) and len(out) < limit:
            if self.sorted_vocab[i] != tok:
                out.append(self.sorted_vocab[i])
            i += 1
        return out

    def fuzzy(self, tok: str, limit: int = 20) -> list[str]:
        if len(tok) < 4 or tok.isdigit():
            return []
        max_d = 1 if len(tok) < 8 else 2
        hits = process.extract(tok, self._fuzzy_vocab, scorer=Levenshtein.distance,
                               score_cutoff=max_d, limit=limit)
        return [h[0] for h in hits if h[0] != tok]
