"""ec-search command line.

  ec-search search "bird strike" --customer comply365 [--lang DE] [--top 10] [--within L0] [--json]
  ec-search import-taxonomy taxonomy.xlsx --customer comply365
  ec-search check --customer comply365                          (mapping/aliases rows vs taxonomy)
  ec-search export --customer comply365 [--out DIR]
  ec-search generate taxonomy.xlsx [OUTPUT.xlsx] [--customer ID]   (legacy-compatible run)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .export import generate, mockup_entries, write_keywords_xlsx, write_mockup_js
from .keywords import KeywordBuilder, KeywordLibrary, overlay_report
from .loader import DEFAULT_DATA_DIR, load_base, load_customer, make_config, read_taxonomy_xlsx, write_taxonomy_csv
from .search import get_engine


def _search(a: argparse.Namespace) -> int:
    hits = get_engine(a.customer, a.data).search(a.query, a.lang, a.top, a.within)
    if a.json:
        print(json.dumps([{"node_key": h.node.key, "path": list(h.path), "score": h.score, "tier": h.tier,
                           "matched": h.matched, "level": h.level} for h in hits], ensure_ascii=False, indent=1))
        return 0
    if not hits:
        print("no matches")
    for i, h in enumerate(hits, 1):
        print(f"{i:>2}. {h.node.display}\n    {h.score:.1f}  {h.tier}  L{h.level}  '{h.matched}'")
    return 0


PROBLEMS = {"unmatched", "unknown-concept", "tolerant-multi"}


def _check(a: argparse.Namespace) -> int:
    base = load_base(a.data)
    rows = overlay_report(load_customer(a.customer, base, a.data), base)
    if not rows:
        print("no mapping.csv / aliases.csv rows")
        return 0
    for r in sorted(rows, key=lambda r: (r["status"] not in PROBLEMS, r["file"], r["level"], r["label"])):
        flag = "!" if r["status"] in PROBLEMS else " "
        extra = f" -> {r['matched']}" if r["matched"] and r["status"] != "exact" else ""
        hint = f"  ({r['hint']})" if r["hint"] else ""
        print(f"{flag} {r['status']:15} {r['file']:12} L{r['level']} {r['label']}{extra}{hint}")
    bad = sum(r["status"] in {"unmatched", "unknown-concept"} for r in rows)
    print(f"\n{len(rows)} rows, {bad} not applied, "
          f"{sum(r['status'] == 'tolerant-multi' for r in rows)} applied to several labels")
    return 1 if bad else 0


def _import(a: argparse.Namespace) -> int:
    base = load_base(a.data)
    cdir = a.data / "customers" / a.customer
    cfg_path = cdir / "config.json"
    cfg = make_config(base, json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.is_file() else None)
    rows = read_taxonomy_xlsx(a.xlsx, cfg.level_names)
    n = write_taxonomy_csv(rows, cfg.level_names, cdir / "taxonomy.csv")
    print(f"{len(rows)} source rows -> {n} unique classification paths in {cdir / 'taxonomy.csv'}")
    return 0


def _run(builder: KeywordBuilder, rows: list, xlsx: Path, js: Path) -> None:
    kept, results = generate(builder, rows)
    write_keywords_xlsx(builder, kept, results, xlsx)
    entries = mockup_entries(builder, kept, results)
    write_mockup_js(entries, js)
    print(f"{len(kept)} rows ({len(rows) - len(kept)} skipped as invalid)\n  {xlsx}\n  {js} ({len(entries)} entries)")
    for lang in builder.cfg.languages:
        sizes = [len(r) for r in results[lang]]
        avg = sum(sizes) / len(sizes) if sizes else 0
        print(f"  [{lang}] avg keywords/row {avg:.2f} | empty rows {sizes.count(0)} | single-keyword rows {sizes.count(1)}")


def _export(a: argparse.Namespace) -> int:
    base = load_base(a.data)
    cust = load_customer(a.customer, base, a.data)
    builder = KeywordBuilder(KeywordLibrary(base, cust, cust.config.comma_head_lookup), cust.config)
    out = a.out or Path.cwd()
    _run(builder, [n.path for n in cust.nodes], out / f"{a.customer}_Keywords.xlsx",
         out / f"{a.customer}_keyword_index.js")
    return 0


def _generate(a: argparse.Namespace) -> int:
    base = load_base(a.data)
    cust = load_customer(a.customer, base, a.data) if a.customer else None
    cfg = cust.config if cust else make_config(base)
    builder = KeywordBuilder(KeywordLibrary(base, cust, cfg.comma_head_lookup), cfg)
    out = a.output or a.xlsx.with_name(a.xlsx.stem + "_Keywords.xlsx")
    stem = out.stem.removesuffix("_Keywords")
    _run(builder, read_taxonomy_xlsx(a.xlsx, cfg.level_names), out, out.with_name(stem + "_keyword_index.js"))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="ec-search", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, default=DEFAULT_DATA_DIR, help="data directory")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search", help="search a customer taxonomy")
    s.add_argument("query")
    s.add_argument("--customer", required=True)
    s.add_argument("--lang", choices=["EN", "DE", "ES"], type=str.upper)
    s.add_argument("--top", type=int, default=10)
    s.add_argument("--within", help="limit to one top-level value, e.g. 'Air Safety Report'")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=_search)
    c = sub.add_parser("check", help="verify mapping.csv / aliases.csv labels against the taxonomy")
    c.add_argument("--customer", required=True)
    c.set_defaults(fn=_check)
    i = sub.add_parser("import-taxonomy", help="xlsx -> data/customers/<id>/taxonomy.csv")
    i.add_argument("xlsx", type=Path)
    i.add_argument("--customer", required=True)
    i.set_defaults(fn=_import)
    e = sub.add_parser("export", help="keyword xlsx + JS mockup index for a customer")
    e.add_argument("--customer", required=True)
    e.add_argument("--out", type=Path)
    e.set_defaults(fn=_export)
    g = sub.add_parser("generate", help="legacy-compatible run on a taxonomy workbook")
    g.add_argument("xlsx", type=Path)
    g.add_argument("output", type=Path, nargs="?")
    g.add_argument("--customer")
    g.set_defaults(fn=_generate)
    a = ap.parse_args(argv)
    try:
        return a.fn(a)
    except (FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
