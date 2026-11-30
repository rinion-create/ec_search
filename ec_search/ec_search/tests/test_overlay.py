"""Customer overlay matching: exact label first, tolerant fallback, and the data check."""
from __future__ import annotations

import csv
from pathlib import Path

import pytest

from ec_search.keywords import overlay_report
from ec_search.loader import load_base, load_customer
from ec_search.search import Engine

NAMES = ["Kind of Report", "Area of Occurrence", "Type of Occurrence", "Event Classification"]
PATHS = [
    ("N1", "CABIN", "SAFETY", "FIRE/SMOKE/SMELL", "GALLEY #"),
    ("N2", "CABIN", "EQUIPMENT", "GALLEY EQUIPMENT", "GALLEY"),
    ("N3", "CABIN", "SAFETY", "FIRE/SMOKE/SMELL", "LAVATORY (M)"),
    ("N4", "CABIN", "SAFETY", "FIRE/SMOKE/SMELL", "PED #"),
]


def make(tmp_path: Path, data_dir: Path, aliases: str, mapping: str = "") -> tuple:
    (tmp_path / "base").symlink_to(data_dir / "base")
    cdir = tmp_path / "customers" / "t"
    cdir.mkdir(parents=True)
    (cdir / "config.json").write_text('{"languages": ["EN", "DE"]}', encoding="utf-8")
    with (cdir / "taxonomy.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["node_key", *NAMES])
        w.writerows(PATHS)
    (cdir / "aliases.csv").write_text("level,label,lang,term\n" + aliases, encoding="utf-8")
    if mapping:
        (cdir / "mapping.csv").write_text("level,label,concept_id\n" + mapping, encoding="utf-8")
    base = load_base(tmp_path)
    cust = load_customer("t", base, tmp_path)
    return Engine(base, cust), overlay_report(cust, base)


def keys(engine: Engine, q: str) -> list[str]:
    return [h.node.key for h in engine.search(q) if h.tier != "partial"]


def test_tolerant_row_applies_without_suffix(tmp_path, data_dir):
    eng, rep = make(tmp_path, data_dir, "3,lavatory,EN,loo fire\n2,fire/smoke/smell,DE,Brand\n")
    assert keys(eng, "loo fire") == ["N3"]
    assert {r["status"] for r in rep} == {"tolerant"}


def test_exact_row_wins_over_tolerant(tmp_path, data_dir):
    eng, rep = make(tmp_path, data_dir, "3,GALLEY #,EN,oven\n3,Galley,EN,trolley cart\n")
    assert "N1" in keys(eng, "oven") and "N2" not in keys(eng, "oven")
    # 'Galley' row: exact for N2's label "GALLEY"? no — case differs, so tolerant; N1 has its own exact row.
    assert keys(eng, "trolley cart") == ["N2"]
    by_label = {r["label"]: r["status"] for r in rep}
    assert by_label == {"GALLEY #": "exact", "Galley": "tolerant"}


def test_tolerant_multi_and_unmatched_reported(tmp_path, data_dir):
    eng, rep = make(tmp_path, data_dir,
                    "3,galley,EN,kitchen unit\n3,Gally,EN,x\n2,GALLEY #,EN,y\n",
                    mapping="3,PED,l3.does-not-exist\n")
    assert set(keys(eng, "kitchen unit")) == {"N1", "N2"}
    st = {(r["file"], r["label"]): r for r in rep}
    assert st[("aliases.csv", "galley")]["status"] == "tolerant-multi"
    assert st[("aliases.csv", "Gally")]["status"] == "unmatched"
    assert st[("aliases.csv", "GALLEY #")]["hint"] == "label exists at L3"
    assert st[("mapping.csv", "PED")]["status"] == "unknown-concept"
    assert eng.search("pedestrian")  is not None  # unknown concept is ignored, not a crash
