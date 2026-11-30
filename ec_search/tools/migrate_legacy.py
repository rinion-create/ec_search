"""Extract all keyword data from the legacy Event_Classifications_Tags_Engine.py
into the data/base/ file format, verify the result is lossless, and write a report.

    python tools/migrate_legacy.py path/to/Event_Classifications_Tags_Engine.py [--data data] [--report out.md]

The legacy module is imported (not run) so its import-time patches
(_ES_SUPPLEMENT, _DE_EXTEND) are applied exactly as the legacy engine sees them.
Data is written verbatim; documented corrections are applied in a separate,
reported step afterwards (CORRECTIONS below).
"""
from __future__ import annotations

import argparse
import ast
import csv
import importlib.util
import json
import re
import sys
from collections import Counter
from pathlib import Path
from types import ModuleType

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from ec_search.loader import load_base  # noqa: E402

LANGS = ("EN", "DE", "ES")

# Applied after the verbatim migration; each entry is reported.
CORRECTIONS: dict[str, dict[str, str]] = {
    "lightning": {"DE": "Blitzschlag"},  # was 'Beleuchtung' (= lighting)
    "runway": {"DE": "Piste"},           # was 'Startbahn' (take-off runway only)
}


def split_terms(s: str | None) -> list[str]:
    return [t.strip() for t in (s or "").split(",") if t.strip()]


def slug(level: int, key: str, used: set[str]) -> str:
    base = f"l{level}." + (re.sub(r"[^a-z0-9]+", "-", key.lower()).strip("-") or "x")
    cid, n = base, 2
    while cid in used:
        cid, n = f"{base}-{n}", n + 1
    used.add(cid)
    return cid


def import_legacy(path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location("legacy_engine", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def literal_keys(path: Path) -> list[list[str]]:
    """Keys exactly as written in the KW_CONTENT literal (before import-time patches)."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for n in tree.body:
        if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", None) == "KW_CONTENT":
            return [[k.value for k in d.keys] for d in n.value.elts]  # type: ignore[attr-defined]
    raise ValueError("KW_CONTENT not found")


def legacy_counts(m: ModuleType) -> dict:
    out: dict = {"levels": []}
    for i, d in enumerate(m.KW_CONTENT):
        terms = Counter({lang: sum(len(split_terms(e.get(lang))) for e in d.values()) for lang in LANGS})
        out["levels"].append({"keys": len(d), **terms})
    out.update(label_aliases=len(m.ALIASES), spelling=len(m.UK_SPELLING_MAP),
               translations=len(m._LH_EC_EN_TO_DE),
               stopwords={k: len(v) for k, v in m.STOPWORDS.items()},
               filler={k: len(v) for k, v in m.FILLER_ONLY.items()})
    return out


def write_base(m: ModuleType, base: Path) -> None:
    base.mkdir(parents=True, exist_ok=True)
    used: set[str] = set()
    with (base / "concepts.jsonl").open("w", encoding="utf-8") as fh:
        for level, d in enumerate(m.KW_CONTENT):
            for key, entry in d.items():
                kws = {lang: split_terms(entry.get(lang)) for lang in LANGS if split_terms(entry.get(lang))}
                row = {"id": slug(level, key, used), "level": level, "key": key, "adrep": None, "keywords": kws}
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    def write_csv(name: str, header: list[str], rows: list[list[str]]) -> None:
        with (base / name).open("w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(header)
            w.writerows(rows)

    write_csv("label_aliases.csv", ["label", "canonical"], [[k, v] for k, v in m.ALIASES.items()])
    write_csv("spelling_uk_us.csv", ["us", "uk"], [[k, v] for k, v in m.UK_SPELLING_MAP.items()])
    write_csv("translations.csv", ["en", "de", "es"],
              [[k, v, m._LH_EC_EN_TO_ES.get(k, "")] for k, v in m._LH_EC_EN_TO_DE.items()])
    lex = {"stopwords": {k: sorted(v) for k, v in m.STOPWORDS.items()},
           "filler_only": {k: sorted(v) for k, v in m.FILLER_ONLY.items()},
           "autoderive_noise": sorted(m._AUTO_KW_NOISE)}
    (base / "lexicon.json").write_text(json.dumps(lex, ensure_ascii=False, indent=1), encoding="utf-8")
    defaults = {"level_names": list(m.LEVEL_NAMES), "languages": list(m.LANGUAGES),
                "invalid_values": {str(k): sorted(v) for k, v in m.INVALID_VALUES.items()},
                "max_words": m.MAX_WORDS, "max_freq": m.MAX_FREQ}
    (base / "defaults.json").write_text(json.dumps(defaults, ensure_ascii=False, indent=1), encoding="utf-8")


def verify(m: ModuleType, data: Path) -> list[str]:
    """Reload through the package loader and compare every value with the legacy objects."""
    b = load_base(data)
    errs: list[str] = []
    if len(b.levels) != len(m.KW_CONTENT):
        errs.append("level count differs")
    for i, d in enumerate(m.KW_CONTENT):
        new = b.levels[i]
        if list(new) != list(d):
            errs.append(f"L{i}: key list/order differs")
        for k, e in d.items():
            for lang in LANGS:
                if new[k].terms(lang) != split_terms(e.get(lang)):
                    errs.append(f"L{i} {k!r} {lang} differs")
    if b.label_aliases != m.ALIASES:
        errs.append("label aliases differ")
    if b.uk_us != list(m.UK_SPELLING_MAP.items()):
        errs.append("spelling map differs")
    for k, v in m._LH_EC_EN_TO_DE.items():
        if b.translations.get(k) != {"DE": v, "ES": m._LH_EC_EN_TO_ES.get(k, "")}:
            errs.append(f"translation {k!r} differs")
    if b.stopwords != m.STOPWORDS or b.filler_only != m.FILLER_ONLY or b.autoderive_noise != m._AUTO_KW_NOISE:
        errs.append("lexicon differs")
    if {int(k): set(v) for k, v in b.defaults["invalid_values"].items()} != m.INVALID_VALUES:
        errs.append("invalid values differ")
    return errs


def apply_corrections(base: Path) -> list[str]:
    path = base / "translations.csv"
    with path.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    log: list[str] = []
    for r in rows:
        for lang, new in CORRECTIONS.get(r["en"], {}).items():
            col = lang.lower()
            log.append(f"translations.csv: {r['en']} {lang} '{r[col]}' -> '{new}'")
            r[col] = new
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["en", "de", "es"])
        w.writeheader()
        w.writerows(rows)
    return log


def known_issues(m: ModuleType, literal: list[list[str]]) -> list[str]:
    out = []
    for i, d in enumerate(m.KW_CONTENT):
        stubs = [k for k in d if k not in set(literal[i])]
        if stubs:
            out.append(f"L{i}: {len(stubs)} stub entries created by import-time patches (_ES_SUPPLEMENT/_DE_EXTEND): "
                       + "; ".join(stubs))
    for i, d in enumerate(m.KW_CONTENT):
        no_en = [k for k in literal[i] if not split_terms(d[k].get("EN"))]
        if no_en:
            son = sum(1 for k in no_en if (d[k].get("DE") or "").endswith("Sonstiges"))
            out.append(f"L{i}: {len(no_en)} source entries with empty EN ({son} of them with DE '<label> Sonstiges')")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("legacy", type=Path)
    ap.add_argument("--data", type=Path, default=Path(__file__).resolve().parents[1] / "data")
    ap.add_argument("--report", type=Path)
    ap.add_argument("--no-corrections", action="store_true")
    a = ap.parse_args()

    m = import_legacy(a.legacy)
    literal_k = literal_keys(a.legacy)
    literal = [len(k) for k in literal_k]
    before = legacy_counts(m)
    write_base(m, a.data / "base")
    errs = verify(m, a.data)
    b = load_base(a.data)
    after_levels = [{"keys": len(d), **{lang: sum(len(c.terms(lang)) for c in d.values()) for lang in LANGS}}
                    for d in b.levels]
    fixes = [] if a.no_corrections or errs else apply_corrections(a.data / "base")

    lines = ["# Migration report", "", f"Source: `{a.legacy.name}`", "",
             "| Level | Keys in source literal | Keys before (runtime) | Keys after | "
             "EN before | EN after | DE before | DE after | ES before | ES after |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for i, (bf, af) in enumerate(zip(before["levels"], after_levels)):
        lines.append(f"| L{i} | {literal[i]} | {bf['keys']} | {af['keys']} | {bf['EN']} | {af['EN']} | "
                     f"{bf['DE']} | {af['DE']} | {bf['ES']} | {af['ES']} |")
    tot = lambda rows, k: sum(r[k] for r in rows)  # noqa: E731
    lines.append(f"| **Total** | {sum(literal)} | {tot(before['levels'], 'keys')} | {tot(after_levels, 'keys')} | "
                 + " | ".join(f"{tot(before['levels'], l)} | {tot(after_levels, l)}" for l in LANGS) + " |")
    lines += ["", "| Table | Before | After |", "|---|---|---|",
              f"| Label aliases | {before['label_aliases']} | {len(b.label_aliases)} |",
              f"| UK/US spelling pairs | {before['spelling']} | {len(b.uk_us)} |",
              f"| Auto-derive translations | {before['translations']} | {len(b.translations)} |",
              f"| Stopwords EN/DE/ES | {'/'.join(str(before['stopwords'][l]) for l in LANGS)} | "
              f"{'/'.join(str(len(b.stopwords[l])) for l in LANGS)} |",
              f"| Filler words EN/DE/ES | {'/'.join(str(before['filler'][l]) for l in LANGS)} | "
              f"{'/'.join(str(len(b.filler_only[l])) for l in LANGS)} |", "",
              f"Value-level verification: {'PASSED — every key, term, order and table identical' if not errs else 'FAILED'}"]
    lines += [f"- {e}" for e in errs[:50]]
    lines += ["", "## Kept verbatim (review separately)", *[f"- {x}" for x in known_issues(m, literal_k)],
              "", "## Corrections applied after verification", *([f"- {x}" for x in fixes] or ["- none"])]
    report = "\n".join(lines) + "\n"
    if a.report:
        a.report.write_text(report, encoding="utf-8")
    print(report)
    return 1 if errs else 0


if __name__ == "__main__":
    raise SystemExit(main())
