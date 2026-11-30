"""Interactive test bench for ec_search.

    pip install -e .[ui]
    streamlit run app/streamlit_app.py

Tabs:
  Search  one query: ranked results, how the query was read, why a result matched
  Batch   many queries with optional expected classification -> pass/fail table, CSV export
  Browse  pick any classification and see every keyword attached to it, per language and level
  Add customer  upload a taxonomy .xlsx, map its columns, preview and save as a new customer
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ec_search.loader import (  # noqa: E402
    DEFAULT_DATA_DIR, load_base, make_config, read_taxonomy_xlsx, workbook_headers, write_taxonomy_csv,
)
from ec_search.search import EXACT, FUZZY, PREFIX, Engine  # noqa: E402

TIER_HELP = {
    "label": "every query word found exactly in one classification label",
    "alias_exact": "query equals a keyword alias",
    "alias": "every query word found exactly in one alias",
    "cross": "words spread over several labels/aliases of the same path",
    "prefix": "every word matched, at least one only as the start of a word",
    "fuzzy": "every word matched, at least one with a typo (1–2 letters off)",
    "partial": "only some query words matched",
}
KIND_NAME = {EXACT: "exact", PREFIX: "prefix", FUZZY: "fuzzy"}

st.set_page_config(page_title="EC Search test bench", page_icon="🔎", layout="wide")


@st.cache_resource(show_spinner="Building index…")
def get_engine(customer: str, data_dir: str) -> Engine:
    return Engine.load(customer, Path(data_dir))


def customers(data_dir: Path) -> list[str]:
    cdir = data_dir / "customers"
    return sorted(p.name for p in cdir.iterdir() if (p / "taxonomy.csv").is_file()) if cdir.is_dir() else []


def level_names(engine: Engine) -> list[str]:
    return engine.builder.cfg.level_names


def results_frame(engine: Engine, hits) -> pd.DataFrame:
    names = level_names(engine)
    return pd.DataFrame([{
        "#": i, "Score": h.score, "Tier": h.tier, "Matched on": h.matched, "Level": f"L{h.level}",
        **{n: h.path[j] for j, n in enumerate(names)}, "Key": h.node.key,
    } for i, h in enumerate(hits, 1)])


def explain(engine: Engine, query: str) -> tuple[list[str], list[str], list[tuple[list[str], float]]]:
    raw = engine.norm.raw_tokens(query)
    dropped = [t for t in raw if t in engine.norm.stopwords] if len(raw) > 1 else []
    toks = engine.norm.query_tokens(query)
    return toks, dropped, engine._variants(toks) if toks else []


def token_table(engine: Engine, toks: list[str]) -> pd.DataFrame:
    rows = []
    for t in toks:
        exp = engine._expand(t)
        by_kind = {k: [v for v, kk in exp if kk == k] for k in (EXACT, PREFIX, FUZZY)}
        rows.append({
            "Token": t,
            "Exact": "yes" if by_kind[EXACT] else "no",
            "Prefix matches": f"{len(by_kind[PREFIX])}: " + ", ".join(by_kind[PREFIX][:8]) if by_kind[PREFIX] else "",
            "Typo matches": ", ".join(by_kind[FUZZY][:8]),
            "Indexed fields": sum(len(engine.index.postings.get(v, ())) for v, _ in exp),
        })
    return pd.DataFrame(rows)


def origin(engine: Engine, tok: str) -> str:
    """word = appears as-is in a label or keyword (split German compound parts are always
    existing words); joined_pair = two adjacent words written together ("de icing" -> "deicing")."""
    return "word" if tok in engine.index.vocab else "joined_pair"


def token_list(engine: Engine) -> pd.DataFrame:
    """One row per index token: where it occurs and how often."""
    idx = engine.index
    rows = []
    for tok in idx.sorted_vocab:
        fields = [idx.fields[f] for f in idx.postings[tok]]
        nodes: set[int] = set()
        for f in fields:
            nodes.update(f.nodes)
        rows.append({
            "token": tok,
            "origin": origin(engine, tok),
            "fields": len(fields),
            "label_fields": sum(f.kind == "label" for f in fields),
            "alias_fields": sum(f.kind == "alias" for f in fields),
            "paths": len(nodes),
            "levels": ";".join(f"L{lv}" for lv in sorted({f.level for f in fields})),
            "languages": ";".join(sorted({f.lang for f in fields if f.lang})),
            "examples": " | ".join(list(dict.fromkeys(f.text for f in fields))[:3]),
        })
    return pd.DataFrame(rows)


@st.cache_data(show_spinner="Preparing token list…")
def token_csv(customer: str, data_dir: str) -> bytes:
    """Comma-separated, every field in double quotes, UTF-8 with BOM so Excel keeps umlauts."""
    import csv

    return token_list(get_engine(customer, data_dir)).to_csv(
        index=False, quoting=csv.QUOTE_ALL).encode("utf-8-sig")


@st.cache_data(show_spinner="Preparing token list…")
def token_xlsx(customer: str, data_dir: str) -> bytes:
    import io

    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        token_list(get_engine(customer, data_dir)).to_excel(xw, index=False, sheet_name="Tokens")
        ws = xw.sheets["Tokens"]
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
        for col, width in zip("ABCDEFGHI", [22, 14, 8, 12, 12, 8, 12, 11, 70]):
            ws.column_dimensions[col].width = width
    return buf.getvalue()


def node_keywords(engine: Engine, idx: int) -> pd.DataFrame:
    rows = []
    for lang, per_node in engine.keywords.items():
        for term, lvl in per_node[idx]:
            rows.append({"Lang": lang, "Keyword": term, "From level": f"L{lvl}",
                         "Label at that level": engine.nodes[idx].path[lvl]})
    return pd.DataFrame(rows)


# ── sidebar ──────────────────────────────────────────────────────────────────
if "pending_customer" in st.session_state:  # set by the Add customer tab before a rerun
    st.session_state["customer"] = st.session_state.pop("pending_customer")

engine: Engine | None = None
lang = within = None
top_n = 15
with st.sidebar:
    st.header("Settings")
    data_dir = Path(st.text_input("Data directory", str(DEFAULT_DATA_DIR)))
    custs = customers(data_dir)
    if not custs:
        st.warning("No customers yet. Add one in the Add customer tab.")
        customer = ""
    else:
        if st.session_state.get("customer") not in custs:
            st.session_state["customer"] = custs[0]
        customer = st.selectbox("Customer", custs, key="customer")
        engine = get_engine(customer, str(data_dir))
        langs = engine.builder.cfg.languages
        lang_choice = st.selectbox("Alias language", ["All", *langs],
                                   help="Labels are always searched. A language limits aliases to it plus EN.")
        lang = None if lang_choice == "All" else lang_choice
        l0_values = sorted({n.path[0] for n in engine.nodes})
        within_choice = st.selectbox(level_names(engine)[0], ["All", *l0_values])
        within = None if within_choice == "All" else within_choice
        top_n = st.slider("Results", 5, 50, 15)
        st.caption(f"{len(engine.nodes):,} paths · {len(engine.index.fields):,} indexed fields · "
                   f"{len(engine.index.postings):,} tokens"
                   + (f" · {len(engine.excluded):,} excluded" if engine.excluded else ""))
        if engine.excluded:
            with st.expander("Excluded values"):
                ex = Counter(next((f"L{i}: {v}" for i, v in enumerate(n.path)
                                   if v in engine.builder.cfg.invalid_values.get(i, set())), "?")
                             for n in engine.excluded)
                st.caption("\n".join(f"- {k} ({c} paths)" for k, c in sorted(ex.items())))
        checks = engine.overlay_checks
        if checks:
            bad = [r for r in checks if r["status"] in ("unmatched", "unknown-concept")]
            multi = [r for r in checks if r["status"] == "tolerant-multi"]
            if bad:
                st.warning(f"{len(bad)} mapping/alias label(s) match nothing in the taxonomy and are ignored.")
            if multi:
                st.info(f"{len(multi)} alias/mapping label(s) apply to several taxonomy labels.")
            with st.expander(f"Customer data check ({len(checks)} labels)", expanded=bool(bad)):
                order = {"unknown-concept": 0, "unmatched": 1, "tolerant-multi": 2, "overridden": 3,
                         "tolerant": 4, "exact": 5}
                df = pd.DataFrame(sorted(checks, key=lambda r: (order[r["status"]], r["file"], r["level"])))
                st.dataframe(df[["status", "file", "level", "label", "matched", "hint", "detail"]],
                             hide_index=True, width="stretch", height=260)
                st.caption("exact = label text identical · tolerant = matched ignoring case, punctuation "
                           "and a trailing #, [#] or (M) · overridden = those labels have their own exact row.")
        st.markdown("Download token list")
        c1, c2 = st.columns(2)
        c1.download_button("Excel", token_xlsx(customer, str(data_dir)), f"{customer}_index_tokens.xlsx",
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                           help="Every normalised token in the search index with field/path counts, "
                                "levels, languages and example texts.")
        c2.download_button("CSV", token_csv(customer, str(data_dir)), f"{customer}_index_tokens.csv",
                           "text/csv", help="Comma-separated, every field in double quotes, UTF-8.")
    if st.button("Reload data", help="Rebuild after editing CSV/JSON data files"):
        get_engine.clear()
        token_csv.clear()
        token_xlsx.clear()
        st.rerun()

tab_search, tab_batch, tab_browse, tab_add = st.tabs(["Search", "Batch", "Browse", "Add customer"])


def need_engine() -> bool:
    if engine is None:
        st.info("Add a customer first (Add customer tab).")
        return False
    return True


# ── search ────────────────────────────────────────────────────────────────────
def render_search(engine: Engine) -> None:
    query = st.text_input("Query", placeholder="e.g. Vogelschlag, tcas ra, turbulance, galley fire",
                          key="query")
    if query.strip():
        t0 = time.perf_counter()
        hits = engine.search(query, lang, top_n, within)
        ms = (time.perf_counter() - t0) * 1000
        st.caption(f"{len(hits)} result(s) in {ms:.1f} ms")
        if hits:
            df = results_frame(engine, hits)
            event = st.dataframe(df, hide_index=True, width="stretch", on_select="rerun",
                                 selection_mode="single-row", key="results",
                                 column_config={"Score": st.column_config.NumberColumn(format="%.1f")})
            sel = event.selection.rows if event and event.selection else []
            pick = hits[sel[0]] if sel else hits[0]
            st.subheader("Why this result" if sel else "Why the top result")
            st.markdown(f"**{pick.node.display}**  \n"
                        f"Tier **{pick.tier}** — {TIER_HELP.get(pick.tier, '')}.  \n"
                        f"Matched on *{pick.matched}* at L{pick.level}"
                        + (f" ({pick.lang} alias)" if pick.lang else "") + ".")
            idx = next(i for i, n in enumerate(engine.nodes) if n.key == pick.node.key)
            kw = node_keywords(engine, idx)
            if lang:
                kw = kw[kw["Lang"].isin({lang, "EN"})]
            st.dataframe(kw, hide_index=True, width="stretch", height=280)
        else:
            st.info("No matches. Check the token table below: a token with no exact, prefix or typo "
                    "match is not in the index for this customer.")

        toks, dropped, variants = explain(engine, query)
        with st.expander("How the query was read", expanded=not hits):
            st.markdown("Normalised tokens: " + (" ".join(f"`{t}`" for t in toks) or "—")
                        + (f"  \nStopwords dropped: {', '.join(dropped)}" if dropped else ""))
            if toks:
                st.dataframe(token_table(engine, toks), hide_index=True, width="stretch")
            if len(variants) > 1:
                st.markdown("Query variants tried (penalty subtracted from score):")
                st.dataframe(pd.DataFrame([{"Variant": " ".join(v), "From": k, "Penalty": p}
                                           for v, p, k in variants]),
                             hide_index=True, width="stretch")
    with st.expander("Ranking tiers"):
        st.dataframe(pd.DataFrame([{"Tier": k, "Meaning": v} for k, v in TIER_HELP.items()]),
                     hide_index=True, width="stretch")
        st.caption("Score = tier base + 60 per level of the matched field (deeper wins) + up to 10 for "
                   "how closely the field length fits the query.")


# ── batch ─────────────────────────────────────────────────────────────────────
RECOGNITION = {
    "Any result": set(TIER_HELP),
    "All words matched (ignore partial)": set(TIER_HELP) - {"partial"},
    "Exact words only (ignore typo, prefix, partial)": {"label", "alias_exact", "alias", "cross"},
}


def parse_batch(text: str, split_commas: bool) -> tuple[list[tuple[str, str | None, str | None]], int]:
    """Lines -> unique (keyword, expected, lang) items and the number of duplicates dropped."""
    items: list[tuple[str, str | None, str | None]] = []
    seen: set[str] = set()
    dupes = 0
    for line in (ln.strip() for ln in text.splitlines()):
        if not line:
            continue
        parts = [p.strip() for p in line.split("|")]
        expected = parts[1] if len(parts) > 1 and parts[1] else None
        q_lang = parts[2].upper() if len(parts) > 2 and parts[2] else None
        queries = re.split(r"[;,]", parts[0]) if split_commas and len(parts) == 1 else [parts[0]]
        for q in (x.strip() for x in queries):
            if not q:
                continue
            key = f"{q.casefold()}|{expected}|{q_lang}"
            if key in seen:
                dupes += 1
                continue
            seen.add(key)
            items.append((q, expected, q_lang))
    return items, dupes


def render_batch(engine: Engine) -> None:
    st.markdown("Paste keywords, one per line. Each is searched with the sidebar settings and counted as "
                "**recognised** if it returns a match of the selected kind.")
    fixtures = ROOT / "tests" / "fixtures" / "batch_keywords.txt"
    c1, c2, c3 = st.columns([2, 2, 1])
    mode = c1.selectbox("Count as recognised", list(RECOGNITION), index=1,
                        help="Any result: anything at all comes back. All words matched: every word of the "
                             "keyword matched something (typos and word starts allowed). Exact words only: "
                             "every word matched exactly — the strictest test of the keyword data.")
    split_commas = c2.checkbox("Also split lines on , and ;", value=False,
                               help="For pasting comma-separated keyword lists from the keyword workbook.")
    pass_at = c3.number_input("Expected within top", 1, 50, 3)
    if fixtures.is_file() and st.button("Load test fixtures",
                                        help=f"Loads {fixtures.name}: the reference keyword list, A–Z"):
        words = [w.strip() for w in fixtures.read_text(encoding="utf-8").splitlines() if w.strip()]
        st.session_state["batch_text"] = "\n".join(sorted(dict.fromkeys(words), key=str.casefold))
    text = st.text_area("Keywords", height=220, key="batch_text",
                        placeholder="airprox\nVogelschlag\ntyre burst\nlaser attack")
    if st.button("Run batch", type="primary") and text.strip():
        items, dupes = parse_batch(text, split_commas)
        allowed = RECOGNITION[mode]
        rows = []
        for q, expected, q_lang in items:
            hits = engine.search(q, q_lang or lang, max(top_n, pass_at, 50), within)
            good = [h for h in hits if h.tier in allowed]
            best = good[0] if good else (hits[0] if hits else None)
            rank = None
            if expected:
                e = expected.casefold()
                rank = next((i for i, h in enumerate(hits, 1)
                             if e in (p.casefold() for p in h.path) or e in h.node.display.casefold()), None)
            rows.append({
                "Keyword": q, "Recognised": "yes" if good else "no",
                "Match type": best.tier if best else "", "Matched on": best.matched if best else "",
                "Top classification": best.node.display if best else "(no match)",
                "Paths matched": f"{len(good)}+" if len(good) >= 50 else len(good),
                "Score": best.score if best else None, "Lang": q_lang or lang or "All",
                "Expected": expected or "",
                "Expected rank": str(rank) if rank else ("—" if expected else ""),
                "Expected result": ("pass" if rank and rank <= pass_at else "FAIL") if expected else "",
            })
        st.session_state["batch_result"] = (pd.DataFrame(rows), dupes, mode, customer)

    if st.session_state.get("batch_result", (None,) * 4)[3] != customer:
        return  # nothing run yet, or results belong to another customer
    df, dupes, used_mode, _ = st.session_state["batch_result"]
    n = len(df)
    rec = int((df["Recognised"] == "yes").sum())
    m = st.columns(4)
    m[0].metric("Keywords", n)
    m[1].metric("Recognised", rec)
    m[2].metric("Not recognised", n - rec)
    m[3].metric("Recognition rate", f"{rec / n:.1%}" if n else "—")
    st.caption(f"Counted as recognised: {used_mode}." + (f" {dupes} duplicate line(s) ignored." if dupes else ""))
    graded = df[df["Expected"] != ""]
    if len(graded):
        passed = int((graded["Expected result"] == "pass").sum())
        st.metric("Expected classification found", f"{passed} / {len(graded)} ({passed / len(graded):.1%})")

    breakdown = (df[df["Recognised"] == "yes"]["Match type"].value_counts()
                 .rename_axis("Match type").reset_index(name="Keywords"))
    if len(breakdown):
        breakdown["Share of all keywords"] = (breakdown["Keywords"] / n).map("{:.1%}".format)
        breakdown["Meaning"] = breakdown["Match type"].map(TIER_HELP)
        st.dataframe(breakdown, hide_index=True, width="stretch")

    only_missing = st.checkbox("Show only keywords that were not recognised")
    cols = [c for c in df.columns if len(graded) or not c.startswith("Expected")]
    view = df[df["Recognised"] == "no"] if only_missing else df
    st.dataframe(view[cols], hide_index=True, width="stretch",
                 column_config={"Score": st.column_config.NumberColumn(format="%.1f")})
    missing = df.loc[df["Recognised"] == "no", "Keyword"].tolist()
    if missing:
        with st.expander(f"Not recognised ({len(missing)}) — copy list"):
            st.code("\n".join(missing), language=None)
    import csv
    st.download_button("Download results (CSV)",
                       df[cols].to_csv(index=False, quoting=csv.QUOTE_ALL).encode("utf-8-sig"),
                       f"{customer}_batch_results.csv", "text/csv")


# ── browse ────────────────────────────────────────────────────────────────────
def render_browse(engine: Engine) -> None:
    pool = [i for i, n in enumerate(engine.nodes) if not within or n.path[0] == within]
    choice = st.selectbox("Classification", pool, format_func=lambda i: engine.nodes[i].display,
                          index=None, placeholder="Type to filter paths…")
    if choice is not None:
        node = engine.nodes[choice]
        st.caption(f"Key {node.key}")
        kw = node_keywords(engine, choice)
        langs = engine.builder.cfg.languages
        cols = st.columns(len(langs))
        for col, lg in zip(cols, langs):
            sub = kw[kw["Lang"] == lg].drop(columns="Lang")
            col.markdown(f"**{lg}** — {len(sub)} keywords")
            col.dataframe(sub, hide_index=True, width="stretch", height=420)
        st.caption("These are the keywords the generator emits for this path (after redundancy filtering, "
                   "the 3-word cap and the L3 frequency cap) — the same set that feeds the search index "
                   "and the JS mockup.")


# ── add customer ─────────────────────────────────────────────────────────────
ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,39}$")


def save_customer(rows: list[tuple[str, ...]], names: list[str], target: Path, langs: list[str],
                  exclude_l0: list[str] | None = None) -> int:
    """Write taxonomy.csv and merge settings into config.json; mapping/aliases are left untouched.

    exclude_l0 are customer-specific top-level values to exclude, on top of the base defaults
    (which are always inherited, see loader.make_config).
    """
    n = write_taxonomy_csv(rows, names, target / "taxonomy.csv")
    cfg_path = target / "config.json"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.is_file() else {}
    cfg["languages"] = langs
    inv = {k: v for k, v in cfg.get("invalid_values", {}).items() if v and k != "0"}
    if exclude_l0:
        inv["0"] = sorted(exclude_l0)
    if inv:
        cfg["invalid_values"] = inv
    else:
        cfg.pop("invalid_values", None)
    cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return n


def render_add(data_dir: Path) -> None:
    st.markdown("Upload a taxonomy workbook. Only the four level columns are read; other columns "
                "(form IDs etc.) are ignored. Nothing is saved until you press **Create customer**.")
    up = st.file_uploader("Taxonomy workbook", type=["xlsx", "xlsm"], key="tax_upload")
    if up is None:
        return
    base = load_base(data_dir)
    names = make_config(base).level_names
    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as fh:
        fh.write(up.getvalue())
        tmp = Path(fh.name)
    try:
        sheets = workbook_headers(tmp)
    except Exception as exc:  # corrupt or non-xlsx content
        st.error(f"Could not read the workbook: {exc}")
        return

    # Prefer the sheet with the most level-name headers, then the one with the most columns.
    default_sheet = max(sheets, key=lambda n: (sum(x in sheets[n] for x in names), len(sheets[n])))
    sheet = st.selectbox("Sheet", list(sheets), index=list(sheets).index(default_sheet))
    headers = sheets[sheet]
    if not headers:
        st.error("This sheet has no header row.")
        return
    st.markdown("Column for each level (pre-selected where the header matches):")
    cols = st.columns(len(names))
    chosen = []
    for col, name in zip(cols, names):
        guess = headers.index(name) if name in headers else min(len(chosen), len(headers) - 1)
        if name not in headers and len(headers) < len(names):
            guess = 0
        chosen.append(col.selectbox(name, headers, index=guess, key=f"col_{sheet}_{name}"))
    if len(set(chosen)) != len(chosen):
        st.error("Each level needs a different column.")
        return

    try:
        rows = read_taxonomy_xlsx(tmp, names, columns=chosen, sheet=sheet)
    except ValueError as exc:
        st.error(str(exc))
        return
    paths = [tuple(" ".join(v.replace("\xa0", " ").split()) for v in r) for r in rows]
    unique = list(dict.fromkeys(paths))
    base_inv = make_config(base).invalid_values
    dupes = len(paths) - len(unique)
    blank_l3 = sum(1 for p in unique if not p[-1])
    m = st.columns(4 + len(names))
    m[0].metric("Rows", f"{len(rows):,}")
    m[1].metric("Unique paths", f"{len(unique):,}")
    m[2].metric("Duplicates dropped", dupes)
    m[3].metric(f"Empty {names[-1]}", blank_l3)
    for i, name in enumerate(names):
        m[4 + i].metric(f"L{i} values", len({p[i] for p in unique if p[i]}))
    if blank_l3:
        st.warning(f"{blank_l3} path(s) have no {names[-1]}; they are kept but cannot be returned as a "
                   "full classification.")
    st.dataframe(pd.DataFrame(unique[:200], columns=names), hide_index=True, width="stretch", height=260)
    if len(unique) > 200:
        st.caption(f"Showing 200 of {len(unique):,} paths.")
    top = Counter(p[0] for p in unique).most_common()
    st.caption("Paths per " + names[0] + ": " + ", ".join(f"{k} ({v})" for k, v in top))

    st.divider()
    l0_counts = Counter(p[0] for p in unique)
    base_hits = {v: c for v, c in l0_counts.items() if v in base_inv.get(0, set())}
    other_hits = sum(1 for p in unique if any(p[i] in base_inv.get(i, set()) for i in range(1, len(names))))
    if base_hits or other_hits:
        st.markdown("**Excluded by base defaults** (always applied): "
                    + ", ".join(f"{v} ({c})" for v, c in sorted(base_hits.items()))
                    + (f"; plus {other_hits} path(s) via lower-level values" if other_hits else ""))
    stem = re.sub(r"[^a-z0-9]+", "-", Path(up.name).stem.lower()).strip("-")[:40] or "customer"
    cid = st.text_input("Customer ID", value=stem,
                        help="Folder name under data/customers/: lowercase letters, digits, - and _.")
    langs = st.multiselect("Keyword languages", ["EN", "DE", "ES"], default=["EN", "DE"],
                           help="EN is always included. DE and ES are optional per customer.")
    langs = ["EN", *[x for x in ("DE", "ES") if x in langs]]
    target = data_dir / "customers" / cid
    exists = (target / "taxonomy.csv").is_file()
    prev_cfg = json.loads((target / "config.json").read_text(encoding="utf-8")) \
        if (target / "config.json").is_file() else {}
    choices = sorted(v for v in l0_counts if v not in base_hits)
    exclude_l0 = st.multiselect(
        f"Also exclude these {names[0]} values", choices,
        default=[v for v in prev_cfg.get("invalid_values", {}).get("0", []) if v in choices],
        format_func=lambda v: f"{v} ({l0_counts[v]})",
        help="Customer-specific exclusions, saved to config.json. Excluded paths are not indexed, "
             "searched, exported or shown in the dropdowns.")
    excluded = sum(1 for p in unique if p[0] in base_hits or p[0] in exclude_l0) + other_hits
    st.caption(f"{len(unique) - excluded:,} paths will be searchable, {excluded:,} excluded.")
    overwrite = False
    if exists:
        overwrite = st.checkbox(f"'{cid}' already exists: replace its taxonomy.csv "
                                "(config languages are updated; mapping.csv and aliases.csv are kept)")
    valid = bool(ID_RE.match(cid))
    if not valid:
        st.error("Customer ID: 2–40 characters, lowercase letters, digits, '-' or '_', starting with a "
                 "letter or digit.")
    if st.button("Create customer", type="primary", disabled=not valid or (exists and not overwrite)):
        n = save_customer(rows, names, target, langs, exclude_l0)
        tmp.unlink(missing_ok=True)
        get_engine.clear()
        token_csv.clear()
        token_xlsx.clear()
        st.session_state["pending_customer"] = cid
        st.session_state["flash"] = (f"Saved {n:,} paths to {target / 'taxonomy.csv'} and selected "
                                     f"'{cid}'. Base keywords apply immediately; add mapping.csv / "
                                     "aliases.csv in that folder for customer-specific terms.")
        st.rerun()


# ── layout ───────────────────────────────────────────────────────────────────
if "flash" in st.session_state:
    st.success(st.session_state.pop("flash"))
with tab_search:
    if need_engine():
        render_search(engine)
with tab_batch:
    if need_engine():
        render_batch(engine)
with tab_browse:
    if need_engine():
        render_browse(engine)
with tab_add:
    render_add(data_dir)
