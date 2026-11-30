"""Keyword generation: resolve taxonomy labels to library keywords and build
per-row keyword lists. Behaviour-equivalent port of the legacy
Event_Classifications_Tags_Engine.py pipeline, with data loaded from files.
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence

from .loader import BaseData, CustomerData
from .models import Concept, Config

Row = Sequence[str]
Term = tuple[str, int]  # (keyword, source level)

_TOKENIZE = re.compile(r"[\[\]\(\)\{\}#;:/,\.\-\u2026]")
_AUTO_STRIP = re.compile(r"[\[\]#\u2026;,()]")
_SUFFIX = re.compile(r"\s*(\([A-Z]\)|\[#\]|#)\s*$")


def norm(s: str | None) -> str:
    return re.sub(r"\s+", " ", (s or "").replace("\xa0", " ")).strip()


def compact_key(s: str) -> str:
    return re.sub(r"[\W_]+", "", s.lower())


def plural_variants(key: str) -> tuple[str, ...]:
    if not key:
        return (key,)
    words = key.rsplit(" ", 1)
    last = words[-1]
    alt = last[:-1] if last.endswith("s") else last + "s"
    return (key, (words[0] + " " + alt) if len(words) == 2 else alt)


def comma_head(label: str) -> str:
    """Text before the first comma outside brackets, with a trailing #/[#]/(M) removed.

    "AIRCRAFT UPSET, EXCEEDING NORMAL PITCH ... #" -> "AIRCRAFT UPSET";
    "Temporary Structure (Portable Ladders, Scaffolds etc)" -> "" (comma is inside brackets).
    """
    depth = 0
    for i, ch in enumerate(label):
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth = max(0, depth - 1)
        elif ch == "," and depth == 0:
            head = _SUFFIX.sub("", label[:i]).strip()
            return head if len(head) >= 3 else ""
    return ""


def tolerant_key(label: str) -> str:
    """Overlay matching key: case, spacing and punctuation ignored, trailing #, [#] or (M) dropped."""
    return compact_key(_SUFFIX.sub("", norm(label)).strip())


def tokenize(s: str) -> set[str]:
    s = _TOKENIZE.sub(" ", s.lower().replace("\xa0", " "))
    return {w for w in re.sub(r"\s+", " ", s).strip().split(" ") if w}


class KeywordLibrary:
    """Label -> keyword lookup chain over the base library plus a customer overlay."""

    def __init__(self, base: BaseData, customer: CustomerData | None = None, comma_head: bool = True) -> None:
        self.base = base
        self.use_comma_head = comma_head
        self.levels = base.levels
        self.ci: list[dict[str, str]] = []
        self.compact: list[dict[str, str]] = []
        for d in self.levels:
            ci: dict[str, str] = {}
            cx: dict[str, str] = {}
            for k in d:
                ci.setdefault(k.lower(), k)
                ck = compact_key(k)
                if ck:
                    cx.setdefault(ck, k)
            self.ci.append(ci)
            self.compact.append(cx)
        # Customer overlay: exact label text first, then a tolerant key (see tolerant_key).
        self.mapping: dict[tuple[int, str], str] = {}
        self.aliases: dict[tuple[int, str], dict[str, list[str]]] = {}
        self._map_tol: dict[tuple[int, str], str] = {}
        self._alias_tol: dict[tuple[int, str], dict[str, list[str]]] = {}
        if customer:
            # A row whose text is an existing label targets that label only; other rows also
            # match tolerantly, so "Galley" reaches "GALLEY #" but "GALLEY #" never reaches "GALLEY".
            known = {(lvl, norm(v)) for nd in customer.nodes for lvl, v in enumerate(nd.path) if v}
            for (lvl, label), cid in customer.mapping.items():
                if cid in base.by_id:  # unknown ids are reported by overlay_report, never used
                    self.mapping.setdefault((lvl, norm(label)), cid)
                    if (lvl, norm(label)) not in known:
                        self._map_tol.setdefault((lvl, tolerant_key(label)), cid)
            for (lvl, label), langs in customer.aliases.items():
                targets = [self.aliases.setdefault((lvl, norm(label)), {})]
                if (lvl, norm(label)) not in known:
                    targets.append(self._alias_tol.setdefault((lvl, tolerant_key(label)), {}))
                for target in targets:
                    for lang, terms in langs.items():
                        have = target.setdefault(lang, [])
                        have += [t for t in terms if t.lower() not in {h.lower() for h in have}]

    def _from_level(self, i: int, key: str, lang: str) -> Concept | None:
        d = self.levels[i]
        for cand in plural_variants(key):
            c = d.get(self.ci[i].get(cand.lower(), cand))
            if c and c.keywords.get(lang):
                return c
        for cand in plural_variants(key):
            hit = self.compact[i].get(compact_key(cand))
            if hit and d[hit].keywords.get(lang):
                return d[hit]
        return None

    def _chain(self, order: list[int], key: str, lang: str) -> Concept | None:
        for i in order:
            c = self._from_level(i, key, lang)
            if c:
                return c
        return None

    def trace(self, level: int, value: str, lang: str, last_level: int) -> tuple[list[Concept], str]:
        """Base concepts a label resolves to and how ('' when only auto-derivation applies)."""
        key = norm(value)
        resolved = self.base.label_aliases.get(key, key)
        order = [i for i in [level, *(j for j in range(len(self.levels)) if j != level)] if i < len(self.levels)]
        c = self._chain(order, resolved, lang)
        if c:
            return [c], "label-alias" if resolved != key else ("level" if c.level == level else "other-level")
        head = comma_head(resolved) if self.use_comma_head else ""
        if level != last_level or not value:
            c = self._chain(order, head, lang) if head else None
            return ([c], "comma-head") if c else ([], "")
        stripped = _SUFFIX.sub("", resolved).strip()
        if stripped != resolved:
            c = self._chain(order, stripped, lang)
            if c:
                return [c], "suffix-stripped"
        segs = [s.strip() for s in re.split(r"\s+/\s+", stripped) if s.strip()]
        if len(segs) > 1:
            parts = [c for s in segs if (c := self._chain(order, s, lang))]
            if parts:
                return parts, "composite"
        if head:
            c = self._chain(order, head, lang)
            if c:
                return [c], "comma-head"
        return [], ""

    def base_lookup(self, level: int, value: str, lang: str, last_level: int, auto: bool = True) -> list[str]:
        """The legacy get_kw() chain, without the customer overlay."""
        concepts, _ = self.trace(level, value, lang, last_level)
        if concepts:
            return [t for c in concepts for t in c.keywords[lang]]
        if not auto or level != last_level or not value:
            return []
        key = norm(value)
        resolved = self.base.label_aliases.get(key, key)
        stripped = _SUFFIX.sub("", resolved).strip()
        return self.auto_derive(stripped if stripped != resolved else value, lang)

    def overlay(self, level: int, value: str) -> tuple[str | None, dict[str, list[str]]]:
        """Customer mapping concept and extra aliases for a label (exact text wins over tolerant)."""
        exact, tol = (level, norm(value)), (level, tolerant_key(value))
        cid = self.mapping.get(exact) or self._map_tol.get(tol)
        extra = self.aliases[exact] if exact in self.aliases else self._alias_tol.get(tol, {})
        return cid, extra

    def lookup(self, level: int, value: str, lang: str, last_level: int) -> list[str]:
        concept_id, overlay = self.overlay(level, value)
        kw: list[str] = []
        if concept_id:
            kw = list(self.base.by_id[concept_id].keywords.get(lang, ()))
        if not kw:
            kw = self.base_lookup(level, value, lang, last_level)
        extra = overlay.get(lang, [])
        if extra:
            seen = {t.lower() for t in kw}
            kw = kw + [t for t in extra if t.lower() not in seen]
        return kw

    def auto_derive(self, ec_name: str, lang: str) -> list[str]:
        cleaned = re.sub(r"\s+", " ", _AUTO_STRIP.sub(" ", ec_name)).strip()
        parts = re.split(r"[-\u2013/]", cleaned)
        main = parts[0].strip() if parts else cleaned
        tokens = [w.strip() for w in re.split(r"[\s/\-]+", main.lower()) if w.strip()]
        content = [w for w in tokens if w not in self.base.autoderive_noise and len(w) > 2]
        words = main.split()
        if lang == "EN":
            terms = [" ".join(words[:4])] if words else []
            for abbr in re.findall(r"\b[A-Z]{2,5}\b", ec_name):
                if abbr not in ("DE", "EN", "OR", "AT") and abbr not in terms:
                    terms.append(abbr)
        else:
            mapped = [self.base.translations[w][lang] for w in content
                      if w in self.base.translations and self.base.translations[w].get(lang)]
            terms = [" ".join(mapped[:3])] if mapped else [" ".join(words[:4]) if words else cleaned[:30]]
        out: list[str] = []
        for t in terms:
            for piece in t.split(","):
                piece = piece.strip()
                if piece and piece not in out:
                    out.append(piece)
        return out


class KeywordBuilder:
    """Per-row keyword candidates, redundancy filtering, frequency cap, UK/US expansion."""

    def __init__(self, library: KeywordLibrary, config: Config) -> None:
        self.lib = library
        self.cfg = config
        uk = {us: gb for us, gb in library.base.uk_us}
        self._us_to_uk = {k: v for k, v in uk.items() if k != v}
        self._uk_to_us = {v: k for k, v in uk.items() if v != k}
        self._us_re = re.compile(r"\b(" + "|".join(re.escape(k) for k in self._us_to_uk) + r")\b", re.I)
        self._uk_re = re.compile(r"\b(" + "|".join(re.escape(k) for k in self._uk_to_us) + r")\b", re.I) \
            if self._uk_to_us else None
        self._cache: dict[tuple[tuple[str, ...], str], list[Term]] = {}

    def is_invalid_row(self, row: Row) -> bool:
        return any(v and norm(v) in self.cfg.invalid_values.get(i, set()) for i, v in enumerate(row))

    def levels_included(self, row: Row) -> list[bool]:
        n = len(self.cfg.level_names)
        return [i == n - 1 or norm(row[i]) not in self.cfg.invalid_values.get(i, set()) for i in range(n)]

    def levels_label(self, row: Row) -> str:
        inc = self.levels_included(row)
        return ", ".join(name for name, ok in zip(self.cfg.level_names, inc) if ok)

    def _is_redundant(self, term: str, row: Row, lang: str) -> bool:
        toks = tokenize(term)
        core = toks - self.lib.base.filler_only.get(lang, set())
        if not core:
            return True
        if len(core) == 1:
            cov: set[str] = set()
            for v in row:
                if v:
                    cov |= tokenize(v)
            return core <= cov
        return any(v and core <= tokenize(v) for v in row)

    def _enforce_max_words(self, term: str, lang: str) -> str:
        words = term.split()
        if len(words) <= self.cfg.max_words:
            return term
        stop = self.lib.base.stopwords.get(lang, set())
        kept = [w for w in words if w.lower().strip("'") not in stop] or words
        return " ".join(kept[: self.cfg.max_words])

    def candidates(self, row: Row, lang: str) -> list[Term]:
        ck = (tuple(row), lang)
        if ck in self._cache:
            return self._cache[ck]
        inc = self.levels_included(row)
        last = self.cfg.last_level
        by_level = [self.lib.lookup(i, v, lang, last) if inc[i] else [] for i, v in enumerate(row)]
        for i in range(len(row) - 1):
            for j in range(i + 1, len(row)):
                if inc[i] and norm(row[i]) == norm(row[j]):
                    by_level[i] = []
        ordered: list[Term] = []
        seen_l: set[str] = set()
        for level in range(len(by_level) - 1, -1, -1):
            for t in by_level[level]:
                if t.lower() not in seen_l:
                    ordered.append((t, level))
                    seen_l.add(t.lower())
        filtered = [tu for tu in ordered if not self._is_redundant(tu[0], row, lang)]
        if not filtered and ordered and lang != "EN":
            cov: set[str] = set()
            for v in row:
                if v:
                    cov |= tokenize(v)
            filtered = [max(ordered, key=lambda tu: len(tokenize(tu[0]) - cov))]
        final: list[Term] = []
        seen: set[str] = set()
        for t, lvl in filtered:
            tw = self._enforce_max_words(t, lang)
            if tw and tw.lower() not in seen:
                final.append((tw, lvl))
                seen.add(tw.lower())
        self._cache[ck] = final
        return final

    def frequencies(self, rows: Sequence[Row], lang: str) -> Counter[str]:
        freq: Counter[str] = Counter()
        last = self.cfg.last_level
        for row in rows:
            freq.update({t.lower() for t, lvl in self.candidates(row, lang) if lvl == last})
        return freq

    def _spell(self, term: str, pattern: re.Pattern[str], mapping: dict[str, str]) -> str | None:
        out: list[str] = []
        last = 0
        for m in pattern.finditer(term):
            tok = m.group(0)
            rep = mapping.get(tok.lower())
            if rep is None:
                continue
            if tok[0].isupper():
                rep = rep[0].upper() + rep[1:]
            out += [term[last:m.start()], rep]
            last = m.end()
        return "".join(out) + term[last:] if out else None

    def expand_spelling(self, terms: list[Term]) -> list[Term]:
        existing = {t.lower() for t, _ in terms}
        extras: list[Term] = []
        for t, lvl in terms:
            variants = [self._spell(t, self._us_re, self._us_to_uk)]
            if self._uk_re:
                variants.append(self._spell(t, self._uk_re, self._uk_to_us))
            for v in variants:
                if v and v.lower() not in existing:
                    extras.append((v, lvl))
                    existing.add(v.lower())
        return terms + extras

    def row_keywords(self, row: Row, lang: str, freq: Counter[str]) -> list[Term]:
        last = self.cfg.last_level
        result = [(t, lvl) for t, lvl in self.candidates(row, lang)
                  if lvl < last or freq.get(t.lower(), 0) <= self.cfg.max_freq]
        return self.expand_spelling(result) if lang == "EN" else result

    def build(self, rows: Sequence[Row]) -> dict[str, list[list[Term]]]:
        """Keywords for every row and configured language (rows assumed pre-filtered)."""
        out: dict[str, list[list[Term]]] = {}
        for lang in self.cfg.languages:
            freq = self.frequencies(rows, lang)
            out[lang] = [self.row_keywords(r, lang, freq) for r in rows]
        return out


def overlay_report(customer: CustomerData, base: BaseData) -> list[dict[str, object]]:
    """Check every mapping.csv / aliases.csv label against the customer's taxonomy.

    status: exact          label text matches exactly
            tolerant       matches one label after ignoring case, punctuation and #/[#]/(M)
            tolerant-multi matches several labels that way; the row applies to all of them
            overridden     its tolerant matches all have their own exact row in the same file
            unmatched      matches no label at that level (hint names other levels where it exists)
            unknown-concept  mapping.csv concept_id is not in the base library
    """
    labels: dict[int, set[str]] = {}
    for n in customer.nodes:
        for lvl, v in enumerate(n.path):
            if v:
                labels.setdefault(lvl, set()).add(norm(v))
    tol_index: dict[tuple[int, str], set[str]] = {}
    for lvl, vals in labels.items():
        for v in vals:
            tol_index.setdefault((lvl, tolerant_key(v)), set()).add(v)
    out: list[dict[str, object]] = []
    sources = [("mapping.csv", {k: v for k, v in customer.mapping.items()}),
               ("aliases.csv", {k: sum(len(t) for t in v.values()) for k, v in customer.aliases.items()})]
    for fname, rows in sources:
        exact_keys = {(lvl, norm(lb)) for lvl, lb in rows}
        for (lvl, label), info in rows.items():
            lab = norm(label)
            row: dict[str, object] = {"file": fname, "level": lvl, "label": label, "matched": "", "hint": "",
                                      "detail": info if fname == "mapping.csv" else f"{info} term(s)"}
            if fname == "mapping.csv" and info not in base.by_id:
                row["status"] = "unknown-concept"
                row["hint"] = "concept_id not found in data/base/concepts.jsonl"
            elif lab in labels.get(lvl, set()):
                row["status"], row["matched"] = "exact", lab
            else:
                hits = sorted(m for m in tol_index.get((lvl, tolerant_key(lab)), set())
                              if (lvl, m) not in exact_keys)
                if hits:
                    row["status"] = "tolerant" if len(hits) == 1 else "tolerant-multi"
                    row["matched"] = "; ".join(hits)
                elif tol_index.get((lvl, tolerant_key(lab))):
                    row["status"] = "overridden"
                    row["hint"] = "every matching label has its own exact row"
                else:
                    row["status"] = "unmatched"
                    elsewhere = sorted(f"L{o}" for o in labels
                                       if o != lvl and (o, tolerant_key(lab)) in tol_index)
                    row["hint"] = f"label exists at {', '.join(elsewhere)}" if elsewhere else "no such label"
            out.append(row)
    return out
