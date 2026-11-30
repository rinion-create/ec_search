"""Read the base keyword library, customer data and source taxonomy workbooks."""
from __future__ import annotations

import csv
import hashlib
import json
import os
import warnings
from dataclasses import dataclass, field
from pathlib import Path

from .models import Concept, Config, Node

DEFAULT_DATA_DIR = Path(os.environ.get("EC_SEARCH_DATA", Path(__file__).resolve().parents[2] / "data"))


@dataclass(slots=True)
class BaseData:
    levels: list[dict[str, Concept]]
    by_id: dict[str, Concept]
    label_aliases: dict[str, str]
    uk_us: list[tuple[str, str]]
    translations: dict[str, dict[str, str]]
    stopwords: dict[str, set[str]]
    filler_only: dict[str, set[str]]
    autoderive_noise: set[str]
    abbreviations: dict[str, list[str]]
    defaults: dict
    synonyms: list[list[str]] = field(default_factory=list)


@dataclass(slots=True)
class CustomerData:
    id: str
    config: Config
    nodes: list[Node]
    mapping: dict[tuple[int, str], str] = field(default_factory=dict)
    aliases: dict[tuple[int, str], dict[str, list[str]]] = field(default_factory=dict)
    synonyms: list[list[str]] = field(default_factory=list)


def _csv(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        return []
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def read_synonyms(path: Path) -> list[list[str]]:
    """synonyms.csv (term,synonym) -> groups of equivalent terms.

    Each row declares two terms equivalent; rows sharing a term (case-insensitive) join one
    group, so "decompression,depressurization" + "decompression,Druckabfall" make all three
    interchangeable. Single-term rows are ignored.
    """
    parent: dict[str, str] = {}
    first: dict[str, str] = {}  # casefolded -> spelling as first written

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for r in _csv(path):
        a, b = (r.get("term") or "").strip(), (r.get("synonym") or "").strip()
        if not a or not b:
            continue
        for t in (a, b):
            parent.setdefault(t.casefold(), t.casefold())
            first.setdefault(t.casefold(), t)
        parent[find(a.casefold())] = find(b.casefold())
    groups: dict[str, list[str]] = {}
    for k in first:
        groups.setdefault(find(k), []).append(first[k])
    return [g for g in groups.values() if len(g) > 1]


def load_base(data_dir: Path = DEFAULT_DATA_DIR) -> BaseData:
    base = data_dir / "base"
    by_id: dict[str, Concept] = {}
    levels: list[dict[str, Concept]] = []
    with (base / "concepts.jsonl").open(encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            row = json.loads(line)
            c = Concept(row["id"], int(row["level"]), row["key"],
                        {k: tuple(v) for k, v in row.get("keywords", {}).items()}, row.get("adrep"))
            while len(levels) <= c.level:
                levels.append({})
            levels[c.level][c.key] = c
            by_id[c.id] = c
    lex = json.loads((base / "lexicon.json").read_text(encoding="utf-8"))
    abbr: dict[str, list[str]] = {}
    for r in _csv(base / "abbreviations.csv"):
        abbr.setdefault(r["abbr"].strip().lower(), []).append(r["expansion"].strip())
    return BaseData(
        levels=levels,
        by_id=by_id,
        label_aliases={r["label"]: r["canonical"] for r in _csv(base / "label_aliases.csv")},
        uk_us=[(r["us"], r["uk"]) for r in _csv(base / "spelling_uk_us.csv")],
        translations={r["en"]: {"DE": r["de"], "ES": r["es"]} for r in _csv(base / "translations.csv")},
        stopwords={k: set(v) for k, v in lex["stopwords"].items()},
        filler_only={k: set(v) for k, v in lex["filler_only"].items()},
        autoderive_noise=set(lex["autoderive_noise"]),
        abbreviations=abbr,
        defaults=json.loads((base / "defaults.json").read_text(encoding="utf-8")),
        synonyms=read_synonyms(base / "synonyms.csv"),
    )


def make_config(base: BaseData, overrides: dict | None = None) -> Config:
    """Base defaults overlaid with a customer config.

    invalid_values are merged per level (base + customer), so a customer config can add
    exclusions without dropping the base ones. Set "inherit_invalid_values": false to use
    only the customer's own list.
    """
    o = dict(overrides or {})
    data = {**base.defaults, **o}
    if o.get("inherit_invalid_values", True) and "invalid_values" in o:
        merged = {str(k): set(v) for k, v in base.defaults.get("invalid_values", {}).items()}
        for k, v in o["invalid_values"].items():
            merged.setdefault(str(k), set()).update(v)
        data["invalid_values"] = {k: sorted(v) for k, v in merged.items()}
    return Config.from_dict(data)


def node_key(path: tuple[str, ...]) -> str:
    return "EC-" + hashlib.sha1("\x1f".join(path).encode("utf-8")).hexdigest()[:10]


def load_customer(customer_id: str, base: BaseData, data_dir: Path = DEFAULT_DATA_DIR) -> CustomerData:
    cdir = data_dir / "customers" / customer_id
    if not cdir.is_dir():
        raise FileNotFoundError(f"customer data not found: {cdir}")
    cfg_path = cdir / "config.json"
    config = make_config(base, json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.is_file() else None)
    nodes = [Node(r["node_key"], tuple(r[name] for name in config.level_names))
             for r in _csv(cdir / "taxonomy.csv")]
    mapping = {(int(r["level"]), r["label"]): r["concept_id"] for r in _csv(cdir / "mapping.csv")}
    aliases: dict[tuple[int, str], dict[str, list[str]]] = {}
    for r in _csv(cdir / "aliases.csv"):
        terms = aliases.setdefault((int(r["level"]), r["label"]), {}).setdefault(r["lang"], [])
        if r["term"] not in terms:
            terms.append(r["term"])
    return CustomerData(customer_id, config, nodes, mapping, aliases, read_synonyms(cdir / "synonyms.csv"))


def cell_to_str(v: object) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _open_workbook(path: Path):
    import openpyxl

    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message="Print area cannot be set", category=UserWarning)
        return openpyxl.load_workbook(path, read_only=True, data_only=True)


def _clean_header(v: object) -> str:
    return " ".join(cell_to_str(v).replace("\xa0", " ").split())


def workbook_headers(path: Path) -> dict[str, list[str]]:
    """Sheet name -> first-row headers (non-empty), for column mapping in tools and UIs."""
    wb = _open_workbook(path)
    try:
        out: dict[str, list[str]] = {}
        for ws in wb.worksheets:
            first = next(ws.iter_rows(max_row=1, values_only=True), ())
            out[ws.title] = [h for h in (_clean_header(c) for c in first) if h]
        return out
    finally:
        wb.close()


def read_taxonomy_xlsx(path: Path, level_names: list[str], columns: list[str] | None = None,
                       sheet: str | None = None) -> list[tuple[str, ...]]:
    """Read the level columns (by header) from a sheet; keeps raw cell text and file order.

    columns: header to use for each level, in level order (default: the level names).
    sheet:   sheet title (default: the first sheet).
    """
    wb = _open_workbook(path)
    try:
        ws = wb[sheet] if sheet else wb.worksheets[0]
        it = ws.iter_rows(values_only=True)
        headers = [_clean_header(c) for c in next(it, ())]
        wanted = columns or level_names
        if len(wanted) != len(level_names):
            raise ValueError(f"expected {len(level_names)} columns, got {len(wanted)}")
        missing = [n for n in wanted if n not in headers]
        if missing:
            raise ValueError(f"required column(s) {missing} not found; available: {headers}")
        idx = [headers.index(n) for n in wanted]
        rows: list[tuple[str, ...]] = []
        for row in it:
            vals = tuple(cell_to_str(row[i]) if i < len(row) else "" for i in idx)
            if any(v.strip() for v in vals):
                rows.append(vals)
        return rows
    finally:
        wb.close()


def write_taxonomy_csv(rows: list[tuple[str, ...]], level_names: list[str], path: Path) -> int:
    """Write unique paths with stable node keys; returns the number of rows written."""
    path.parent.mkdir(parents=True, exist_ok=True)
    seen: set[tuple[str, ...]] = set()
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["node_key", *level_names])
        for r in rows:
            p = tuple(" ".join(v.replace("\xa0", " ").split()) for v in r)
            if p not in seen:
                seen.add(p)
                w.writerow([node_key(p), *p])
    return len(seen)
