"""synonyms.csv: groups of equivalent terms expanded at query time (base + customer)."""
from __future__ import annotations

import csv
from pathlib import Path

from ec_search.loader import load_base, load_customer, read_synonyms
from ec_search.search import Engine

NAMES = ["Kind of Report", "Area of Occurrence", "Type of Occurrence", "Event Classification"]


def make(tmp_path: Path, data_dir: Path, customer_synonyms: str = "") -> Engine:
    (tmp_path / "base").symlink_to(data_dir / "base")
    cdir = tmp_path / "customers" / "s"
    cdir.mkdir(parents=True)
    (cdir / "config.json").write_text('{"languages": ["EN"]}', encoding="utf-8")
    with (cdir / "taxonomy.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["node_key", *NAMES])
        w.writerow(["N1", "FLIGHT", "SAFETY", "PRESSURIZATION", "UNCONTROLLABLE CABIN PRESSURE (DEPRESSURIZATION) #"])
        w.writerow(["N2", "FLIGHT", "SAFETY", "PRESSURIZATION", "OTHER"])
        w.writerow(["N3", "GROUND", "RAMP", "VEHICLES", "TUG COLLISION"])
    if customer_synonyms:
        (cdir / "synonyms.csv").write_text("term,synonym\n" + customer_synonyms, encoding="utf-8")
    base = load_base(tmp_path)
    return Engine(base, load_customer("s", base, tmp_path))


def test_base_synonyms_loaded(base):
    groups = {tuple(g) for g in base.synonyms}
    assert any("decompression" in g and "Dekompression" in g for g in groups)
    assert all(len(g) > 1 for g in base.synonyms)


def test_decompression_reaches_depressurization_label(tmp_path, data_dir):
    eng = make(tmp_path, data_dir)
    for q in ("decompression", "Dekompression", "Druckabfall"):
        hit = eng.search(q)[0]
        assert hit.node.key == "N1" and hit.tier == "label", q
    # synonym hits carry a small penalty, so a direct match of the same kind ranks higher
    assert eng.search("depressurization")[0].score > eng.search("decompression")[0].score


def test_customer_synonyms_and_variant_kind(tmp_path, data_dir):
    eng = make(tmp_path, data_dir, "tug,tow\ntow,pushback tractor\n")
    assert eng.search("pushback tractor collision")[0].node.key == "N3"
    kinds = {k for _, _, k in eng._variants(eng.norm.query_tokens("tow collision"))}
    assert "synonym" in kinds


def test_read_synonyms_chains_rows_and_ignores_blanks(tmp_path):
    p = tmp_path / "synonyms.csv"
    p.write_text("term,synonym\nDecompression,Depressurization\ndecompression,Druckabfall\n"
                 "x,y\nlonely,\n,z\n", encoding="utf-8")
    groups = sorted(sorted(g) for g in read_synonyms(p))
    assert groups == [["Decompression", "Depressurization", "Druckabfall"], ["x", "y"]]
