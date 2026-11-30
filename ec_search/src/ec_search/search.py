"""Query matching and ranking.

Tiers (highest first): label > alias_exact > alias > cross > prefix > fuzzy > partial.
  label        every query token found exactly in one classification label
  alias_exact  query equals a keyword alias
  alias        every query token found exactly in one alias
  cross        tokens spread over several labels/aliases of the same path ("galley fire")
  prefix       every token matched, at least one only as a prefix ("turbul")
  fuzzy        every token matched, at least one within edit distance 1-2 ("turbulance")
  partial      only some tokens matched (multi-word queries)
Within a tier, deeper levels win (LEVEL_WEIGHT per level, so an L3 alias outranks an
L1 label), then fields whose length is closest to the query. One result per path.
"""
from __future__ import annotations

from pathlib import Path

from .index import Entry, SearchIndex, split_compound
from .keywords import KeywordBuilder, KeywordLibrary, overlay_report
from .loader import DEFAULT_DATA_DIR, BaseData, CustomerData, load_base, load_customer
from .models import Match, Node
from .normalize import Normalizer

TIER = {"label": 500, "alias_exact": 400, "alias": 380, "prefix": 300, "fuzzy": 200, "partial": 100}
CROSS = {3: 350, 2: 280, 1: 180}  # by weakest token match kind
LEVEL_WEIGHT = 60
PRECISION_WEIGHT = 10
EXACT, PREFIX, FUZZY = 3, 2, 1
PENALTY = {"merge": 0.0, "split": 2.0, "synonym": 3.0, "abbr": 5.0}
MAX_VARIANTS = 16
Variant = tuple[list[str], float, str]  # tokens, score penalty, kind


class Engine:
    def __init__(self, base: BaseData, customer: CustomerData) -> None:
        cfg = customer.config
        self.builder = KeywordBuilder(KeywordLibrary(base, customer, cfg.comma_head_lookup), cfg)
        self.nodes: list[Node] = [n for n in customer.nodes if not self.builder.is_invalid_row(n.path)]
        self.overlay_checks = overlay_report(customer, base)  # mapping/aliases rows vs taxonomy
        self.excluded: list[Node] = [n for n in customer.nodes if self.builder.is_invalid_row(n.path)]
        keywords = self.builder.build([n.path for n in self.nodes])
        self.keywords = keywords  # lang -> per-node [(term, source level)], exposed for tooling
        entries: list[Entry] = []
        for i, node in enumerate(self.nodes):
            entries += [(label, lvl, "label", None, i) for lvl, label in enumerate(node.path) if label]
            for lang, rows in keywords.items():
                entries += [(term, lvl, "alias", lang, i) for term, lvl in rows[i]]
        stop = set().union(*(base.stopwords.get(lang, set()) for lang in cfg.languages))
        self.norm = Normalizer(stop, dict(base.uk_us))
        self.index = SearchIndex(entries, self.norm)
        # Query-time substitutions: abbreviation -> expansion (one way), synonym group (all ways).
        self.subs: dict[tuple[str, ...], list[tuple[list[str], str]]] = {}
        for abbr, expansions in base.abbreviations.items():
            for e in expansions:
                self._add_sub(self.norm.tokens(abbr), self.norm.tokens(e), "abbr")
        for group in base.synonyms + customer.synonyms:
            forms = list(dict.fromkeys(tuple(self.norm.tokens(t)) for t in group if self.norm.tokens(t)))
            for a in forms:
                for b in forms:
                    if a != b:
                        self._add_sub(list(a), list(b), "synonym")

    def _add_sub(self, src: list[str], dst: list[str], kind: str) -> None:
        if src and dst and src != dst:
            subs = self.subs.setdefault(tuple(src), [])
            if (dst, kind) not in subs:
                subs.append((dst, kind))

    @classmethod
    def load(cls, customer_id: str, data_dir: Path | None = None) -> Engine:
        data_dir = data_dir or DEFAULT_DATA_DIR
        base = load_base(data_dir)
        return cls(base, load_customer(customer_id, base, data_dir))

    def _expand(self, tok: str) -> list[tuple[str, int]]:
        out = [(tok, EXACT)] if tok in self.index.postings else []
        if len(tok) >= 3:
            out += [(v, PREFIX) for v in self.index.prefix(tok)]
        have = {v for v, _ in out}
        out += [(v, FUZZY) for v in self.index.fuzzy(tok) if v not in have]
        return out

    def _variants(self, toks: list[str]) -> list[Variant]:
        vocab = self.index.postings
        out: list[Variant] = [(toks, 0.0, "query")]
        merged: list[str] = []
        i = 0
        while i < len(toks):
            if i + 1 < len(toks) and toks[i] + toks[i + 1] in vocab:
                merged.append(toks[i] + toks[i + 1])
                i += 2
            else:
                merged.append(toks[i])
                i += 1
        if merged != toks:
            out.append((merged, PENALTY["merge"], "merge"))
        split: list[str] = []
        for t in toks:
            parts = None if t in vocab else split_compound(t, self.index.vocab)
            split.extend(parts or [t])
        if split != toks:
            out.append((split, PENALTY["split"], "split"))
        seen = {tuple(v) for v, _, _ in out}
        for src in [toks] + ([split] if split != toks else []):
            for n in range(min(4, len(src)), 0, -1):  # longest phrase first
                for i in range(len(src) - n + 1):
                    for dst, kind in self.subs.get(tuple(src[i:i + n]), []):
                        v = src[:i] + dst + src[i + n:]
                        if tuple(v) not in seen:
                            seen.add(tuple(v))
                            out.append((v, PENALTY[kind] + (PENALTY["split"] if src is split else 0.0), kind))
        return out[:MAX_VARIANTS]

    def _score(self, toks: list[str], allowed: set[str] | None) -> dict[int, tuple]:
        m = len(toks)
        per_tok: list[dict[int, int]] = []
        for t in toks:
            d: dict[int, int] = {}
            for v, kind in self._expand(t):
                for fid in self.index.postings.get(v, ()):
                    if d.get(fid, 0) < kind:
                        d[fid] = kind
            per_tok.append(d)
        best: dict[int, tuple] = {}
        spread: dict[int, list[tuple[int, int, str]]] = {}
        for fid in set().union(*per_tok):
            f = self.index.fields[fid]
            if allowed and f.kind == "alias" and f.lang not in allowed:
                continue
            kinds = [d.get(fid, 0) for d in per_tok]
            hit: tuple | None = None
            if all(kinds):
                weakest = min(kinds)
                if weakest == EXACT:
                    tier = "label" if f.kind == "label" else (
                        "alias_exact" if f.phrase == tuple(toks) else "alias")
                else:
                    tier = "prefix" if weakest == PREFIX else "fuzzy"
                score = TIER[tier] + LEVEL_WEIGHT * f.level + PRECISION_WEIGHT * min(1.0, m / len(f.phrase))
                hit = (score, tier, f.text, f.level, f.kind, f.lang)
            for n in f.nodes:
                if hit and (n not in best or hit[0] > best[n][0]):
                    best[n] = hit
                if m > 1:
                    sp = spread.setdefault(n, [(0, -1, "")] * m)
                    for i, k in enumerate(kinds):
                        if k and (k, f.level) > sp[i][:2]:
                            sp[i] = (k, f.level, f.text)
        for n, sp in spread.items():
            got = [x for x in sp if x[0]]
            level = max(x[1] for x in got)
            if len(got) == m:
                score, tier = CROSS[min(x[0] for x in got)] + LEVEL_WEIGHT * level, "cross"
            else:
                score, tier = TIER["partial"] * sum(x[0] for x in got) / (EXACT * m) + 10 * level, "partial"
            if n not in best or score > best[n][0]:
                best[n] = (score, tier, " + ".join(dict.fromkeys(x[2] for x in got)), level, "mixed", None)
        return best

    def search(self, query: str, lang: str | None = None, top_n: int = 10,
               within: str | None = None) -> list[Match]:
        """Rank paths for *query*. lang limits aliases to that language plus EN;
        within limits results to one top-level value (e.g. the report type chosen)."""
        toks = self.norm.query_tokens(query)
        if not toks:
            return []
        allowed = {lang.upper(), "EN"} if lang else None
        best: dict[int, tuple] = {}
        for variant, penalty, _ in self._variants(toks):
            for n, hit in self._score(variant, allowed).items():
                hit = (hit[0] - penalty, *hit[1:])
                if n not in best or hit[0] > best[n][0]:
                    best[n] = hit
        if within:
            top = within.casefold().strip()
            best = {n: h for n, h in best.items() if self.nodes[n].path[0].casefold() == top}
        ranked = sorted(best.items(), key=lambda kv: (-kv[1][0], self.nodes[kv[0]].display))
        return [Match(self.nodes[n], round(s, 2), tier, text, lvl, kind, lng)
                for n, (s, tier, text, lvl, kind, lng) in ranked[:top_n]]


_ENGINES: dict[tuple[str, str], Engine] = {}


def get_engine(customer_id: str, data_dir: Path | None = None) -> Engine:
    key = (str(data_dir or DEFAULT_DATA_DIR), customer_id)
    if key not in _ENGINES:
        _ENGINES[key] = Engine.load(customer_id, data_dir)
    return _ENGINES[key]


def search(query: str, customer_id: str, lang: str | None = None, top_n: int = 10,
           within: str | None = None, data_dir: Path | None = None) -> list[Match]:
    """Ranked classification matches for a reporter's query."""
    return get_engine(customer_id, data_dir).search(query, lang, top_n, within)
