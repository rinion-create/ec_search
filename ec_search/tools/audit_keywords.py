"""Build the keyword audit workbook for one customer.

    python tools/audit_keywords.py --customer comply365 [--out audit.xlsx] [--data data]

One row per classification node at every level (L0, L0>L1, L0>L1>L2, full path)
with the keywords attached to that node's own label:
  Source  base      keywords come from the base library only
          new       keywords come from the customer's aliases.csv only
          base+new  both
          auto      no base concept; terms are auto-derived from the label (review)
          none      no keywords at all (gap)
Notes name the base concept and how it was resolved, flag thin L3 coverage
(< MIN_L3 EN or DE terms) and aliases shared by more than MAX_SHARE labels.
"""
from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from ec_search.keywords import KeywordLibrary, norm  # noqa: E402
from ec_search.loader import DEFAULT_DATA_DIR, load_base, load_customer, node_key  # noqa: E402

MIN_L3 = 5
MAX_SHARE = 3
LANGS = ("EN", "DE")


@dataclass
class LabelInfo:
    terms: dict[str, list[str]]
    base: dict[str, list[str]]
    new: dict[str, list[str]]
    source: str
    concepts: list[str]
    method: str


def resolve(lib: KeywordLibrary, level: int, label: str, last: int) -> LabelInfo:
    cid_over, extra = lib.overlay(level, label)
    base_t: dict[str, list[str]] = {}
    concepts: list[str] = []
    method = ""
    auto = False
    for lang in LANGS:
        cid = cid_over
        if cid and lib.base.by_id[cid].keywords.get(lang):
            base_t[lang] = list(lib.base.by_id[cid].keywords[lang])
            concepts.append(cid)
            method = method or "customer mapping"
            continue
        found, how = lib.trace(level, label, lang, last)
        if found:
            base_t[lang] = [t for c in found for t in c.keywords[lang]]
            concepts += [c.id for c in found]
            method = method or how
        else:
            base_t[lang] = lib.base_lookup(level, label, lang, last)  # auto-derivation or []
            auto = auto or bool(base_t[lang])
    new = {lang: list(extra.get(lang, [])) for lang in LANGS}
    terms: dict[str, list[str]] = {}
    for lang in LANGS:
        seen: set[str] = set()
        terms[lang] = [t for t in base_t[lang] + new[lang] if not (t.lower() in seen or seen.add(t.lower()))]
    has_base = bool(concepts)
    has_new = any(new.values())
    source = ("base+new" if has_base and has_new else "base" if has_base else "new" if has_new
              else "auto" if auto else "none")
    return LabelInfo(terms, base_t, new, source, list(dict.fromkeys(concepts)), method)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--customer", required=True)
    ap.add_argument("--data", type=Path, default=DEFAULT_DATA_DIR)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()

    base = load_base(a.data)
    cust = load_customer(a.customer, base, a.data)
    lib = KeywordLibrary(base, cust, cust.config.comma_head_lookup)
    last = cust.config.last_level
    names = cust.config.level_names

    # Ordered node list: parents before children, taxonomy order otherwise.
    nodes: list[tuple[str, ...]] = []
    seen: set[tuple[str, ...]] = set()
    for n in cust.nodes:
        for depth in range(1, len(n.path) + 1):
            p = n.path[:depth]
            if p not in seen:
                seen.add(p)
                nodes.append(p)
    labels = {(len(p) - 1, p[-1]) for p in nodes}
    info = {lv: resolve(lib, lv[0], lv[1], last) for lv in sorted(labels)}

    # Alias sharing: distinct labels per (level, lang, term).
    share: dict[tuple[int, str, str], set[str]] = defaultdict(set)
    for (lvl, label), li in info.items():
        for lang in LANGS:
            for t in li.terms[lang]:
                share[(lvl, lang, t.lower())].add(label)
    ambiguous = {k: v for k, v in share.items() if len(v) > MAX_SHARE}

    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = "Audit"
    hdr = ["L0", "L1", "L2", "L3", "Key", "EN Keywords", "DE Keywords", "Source", "Notes"]
    hfont = Font(name="Arial", bold=True, color="FFFFFF", size=10)
    hfill = PatternFill("solid", fgColor="1F4E78")
    nfont = Font(name="Arial", size=10)
    wrap = Alignment(vertical="top", wrap_text=True)
    fills = {"new": "E2EFDA", "base+new": "FFF2CC", "auto": "FCE4D6", "none": "F8CBAD"}

    def header(sheet, cols: list[str], widths: list[int]) -> None:
        for c, h in enumerate(cols, 1):
            cell = sheet.cell(row=1, column=c, value=h)
            cell.font, cell.fill = hfont, hfill
            cell.alignment = Alignment(vertical="center", wrap_text=True)
            sheet.column_dimensions[get_column_letter(c)].width = widths[c - 1]
        sheet.freeze_panes = "A2"

    header(ws, hdr, [22, 24, 28, 38, 15, 60, 60, 10, 50])
    thin_count = 0
    for r, p in enumerate(nodes, 2):
        lvl = len(p) - 1
        li = info[(lvl, p[-1])]
        notes: list[str] = []
        if li.concepts:
            notes.append(f"base: {', '.join(li.concepts)} ({li.method})")
        if li.source == "auto":
            notes.append("auto-derived from label — review")
        if li.source == "none":
            notes.append("GAP — no keywords")
        if lvl == last:
            ne, nd = len(li.terms["EN"]), len(li.terms["DE"])
            short = [f"{n} {lang}" for n, lang in ((ne, "EN"), (nd, "DE")) if n < MIN_L3]
            if short:
                notes.append(f"thin: {' / '.join(short)} (target ≥{MIN_L3})")
                thin_count += 1
        amb = [f"'{t}' ({len(share[(lvl, lang, t.lower())])} labels)" for lang in LANGS for t in li.terms[lang]
               if (lvl, lang, t.lower()) in ambiguous]
        if amb:
            notes.append("shared >3: " + "; ".join(dict.fromkeys(amb)))
        full = (*p, *[""] * (len(names) - len(p)))
        row = [*full, node_key(full), ", ".join(li.terms["EN"]), ", ".join(li.terms["DE"]), li.source,
               " | ".join(notes)]
        for c, v in enumerate(row, 1):
            cell = ws.cell(row=r, column=c, value=v)
            cell.font, cell.alignment = nfont, wrap
            if c == 8 and li.source in fills:
                cell.fill = PatternFill("solid", fgColor=fills[li.source])
    last_row = len(nodes) + 1
    ws.auto_filter.ref = f"A1:I{last_row}"

    am = wb.create_sheet("Shared aliases")
    header(am, ["Level", "Lang", "Alias", "Labels sharing it", "Count", "Source"], [8, 7, 32, 90, 8, 10])
    rows = sorted(ambiguous.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    for r, ((lvl, lang, t), labs) in enumerate(rows, 2):
        src = "new" if any(t in (x.lower() for x in info[(lvl, lab)].new[lang]) for lab in labs) else "base"
        for c, v in enumerate([f"L{lvl}", lang, t, "; ".join(sorted(labs)), len(labs), src], 1):
            am.cell(row=r, column=c, value=v).font = nfont

    sm = wb.create_sheet("Summary", 0)
    header(sm, ["Metric", "L0", "L1", "L2", "L3", "Total"], [44, 10, 10, 10, 10, 10])
    level_crit = [  # COUNTIFS criteria selecting the rows of each level on the Audit sheet
        'Audit!$A:$A,"<>",Audit!$B:$B,""',
        'Audit!$B:$B,"<>",Audit!$C:$C,""',
        'Audit!$C:$C,"<>",Audit!$D:$D,""',
        'Audit!$D:$D,"<>"',
    ]
    metrics = [("Classification nodes", None)] + [(f"Source = {s}", s) for s in
                                                  ("base", "base+new", "new", "auto", "none")]
    for r, (label, src) in enumerate(metrics, 2):
        sm.cell(row=r, column=1, value=label).font = nfont
        for c, crit in enumerate(level_crit, 2):
            f = f"=COUNTIFS({crit})" if src is None else f'=COUNTIFS({crit},Audit!$H:$H,"{src}")'
            sm.cell(row=r, column=c, value=f).font = nfont
        sm.cell(row=r, column=6, value=f"=SUM(B{r}:E{r})").font = Font(name="Arial", size=10, bold=True)
    r = len(metrics) + 3
    extra = [
        ("Distinct labels", [sum(1 for k in info if k[0] == lv) for lv in range(len(names))]),
        ("New EN aliases (distinct labels)", [sum(len(li.new["EN"]) for k, li in info.items() if k[0] == lv)
                                              for lv in range(len(names))]),
        ("New DE aliases (distinct labels)", [sum(len(li.new["DE"]) for k, li in info.items() if k[0] == lv)
                                              for lv in range(len(names))]),
        ("Labels mapped via customer mapping.csv", [sum(1 for k in lib.mapping if k[0] == lv)
                                                    for lv in range(len(names))]),
        ("Aliases shared by >3 labels", [sum(1 for k in ambiguous if k[0] == lv) for lv in range(len(names))]),
    ]
    for i, (label, vals) in enumerate(extra):
        sm.cell(row=r + i, column=1, value=label).font = nfont
        for c, v in enumerate(vals, 2):
            sm.cell(row=r + i, column=c, value=v).font = Font(name="Arial", size=10, color="0000FF")
        sm.cell(row=r + i, column=6, value=f"=SUM(B{r + i}:E{r + i})").font = Font(name="Arial", size=10, bold=True)
    rr = r + len(extra) + 1
    for i, lang in enumerate(LANGS):
        sm.cell(row=rr + i, column=1, value=f"L3 paths with fewer than {MIN_L3} {lang} terms").font = nfont
        sm.cell(row=rr + i, column=5,
                value=f'=COUNTIFS(Audit!$D:$D,"<>",Audit!$I:$I,"*thin:*{lang}*")').font = nfont
    rr += 1
    notes = ["Rows 2–7 are formulas over the Audit sheet; blue figures are computed by tools/audit_keywords.py.",
             "Source colours on Audit: green = new, yellow = base+new, orange = auto, red = none.",
             "Alias sharing counts distinct labels at the same level and language, not paths."]
    for i, t in enumerate(notes):
        sm.cell(row=rr + 2 + i, column=1, value=t).font = Font(name="Arial", size=9, italic=True)

    out = a.out or Path.cwd() / f"{a.customer}_keyword_audit.xlsx"
    wb.save(out)
    by_src: dict[str, int] = defaultdict(int)
    for k, li in info.items():
        by_src[li.source] += 1
    print(f"{out}\n  {len(nodes)} nodes, {len(info)} distinct labels, sources {dict(by_src)}, "
          f"thin L3 paths {thin_count}, shared aliases {len(ambiguous)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
