from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from ec_search.loader import load_base, load_customer
from ec_search.search import Engine

QUERIES = json.loads((Path(__file__).parent / "fixtures" / "queries.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", QUERIES, ids=[c["q"] for c in QUERIES])
def test_reporter_queries(engine, case):
    hits = engine.search(case["q"], lang=case["lang"], top_n=3)
    found = [h.path[case["level"]] for h in hits]
    assert case["expect"] in found, f"{case['q']!r} ({case['note']}): got {found}"


def test_ranking_prefers_deeper_and_label(engine):
    hits = engine.search("fuel leak", top_n=5)
    assert hits[0].tier == "label" and hits[0].level == 3
    assert [h.score for h in hits] == sorted((h.score for h in hits), reverse=True)


def test_results_are_unique_paths(engine):
    keys = [h.node.key for h in engine.search("fire", top_n=50)]
    assert len(keys) == len(set(keys))


def test_lang_filter_excludes_other_language_aliases(engine):
    # a customer DE alias with no synonym entry: found only when DE aliases are searched
    assert engine.search("Fremdinstandhaltung", lang="DE")
    assert not engine.search("Fremdinstandhaltung", lang="EN")


def test_within_filter(engine):
    hits = engine.search("bird strike", top_n=20, within="Maintenance Safety Report")
    assert hits and all(h.path[0] == "Maintenance Safety Report" for h in hits)


def test_empty_and_nonsense_queries(engine):
    assert engine.search("") == []
    assert engine.search("   ") == []
    assert engine.search("qqqqzzzz") == []


def test_customer_agnostic_overlay(tmp_path: Path, data_dir: Path):
    """A minimal synthetic customer: mapping and node-local aliases drive matching."""
    (tmp_path / "base").symlink_to(data_dir / "base")
    cdir = tmp_path / "customers" / "demo"
    cdir.mkdir(parents=True)
    (cdir / "config.json").write_text('{"languages": ["EN"]}', encoding="utf-8")
    with (cdir / "taxonomy.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["node_key", "Kind of Report", "Area of Occurrence", "Type of Occurrence", "Event Classification"])
        w.writerow(["N1", "Ops Report", "Flight", "Environment", "Wildlife Hit"])
        w.writerow(["N2", "Ops Report", "Flight", "Environment", "Odd Weather Thing"])
    (cdir / "mapping.csv").write_text("level,label,concept_id\n3,Wildlife Hit,l3.birdstrike-damage\n", encoding="utf-8")
    (cdir / "aliases.csv").write_text("level,label,lang,term\n3,Odd Weather Thing,EN,sky goblin\n", encoding="utf-8")
    base = load_base(tmp_path)
    eng = Engine(base, load_customer("demo", base, tmp_path))
    assert eng.search("bird strike")[0].node.key == "N1"
    assert eng.search("sky goblin")[0].node.key == "N2"


def test_every_comply365_label_has_curated_keywords(data_dir):
    """Phase 3 gap-fill: every label resolves to a base concept or customer aliases (no auto-derivation)."""
    from ec_search.keywords import KeywordLibrary, norm

    base = load_base(data_dir)
    cust = load_customer("comply365", base, data_dir)
    lib = KeywordLibrary(base, cust)
    gaps = set()
    for node in cust.nodes:
        for lvl, label in enumerate(node.path):
            key = (lvl, norm(label))
            if key in lib.mapping or key in lib.aliases or lib.trace(lvl, label, "EN", 3)[0]:
                continue
            gaps.add(key)
    assert gaps == set()
