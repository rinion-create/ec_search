"""Taxonomy upload path: sheet/column mapping in the loader and the app's save step."""
from __future__ import annotations

import json
from pathlib import Path

import openpyxl
import pytest

from ec_search.loader import load_base, load_customer, read_taxonomy_xlsx, workbook_headers
from ec_search.search import Engine

NAMES = ["Kind of Report", "Area of Occurrence", "Type of Occurrence", "Event Classification"]


@pytest.fixture()
def workbook(tmp_path: Path) -> Path:
    wb = openpyxl.Workbook()
    wb.active.title = "Notes"
    wb.active.append(["just a note"])
    ws = wb.create_sheet("Taxonomy")
    ws.append(["Report Type", "Area", "Type", "Event", "Form ID"])
    ws.append(["Ops Report", "Flight", "Environment", "Bird Strike", 1])
    ws.append(["Ops Report", "Flight", "Environment", "Bird Strike", 2])  # duplicate path
    ws.append(["Ops Report", "Flight", "Environment", "Laser Attack", 3])
    ws.append([None, None, None, None, None])
    path = tmp_path / "acme.xlsx"
    wb.save(path)
    return path


def test_headers_and_column_mapping(workbook: Path):
    heads = workbook_headers(workbook)
    assert list(heads) == ["Notes", "Taxonomy"]
    assert heads["Taxonomy"][:4] == ["Report Type", "Area", "Type", "Event"]
    rows = read_taxonomy_xlsx(workbook, NAMES, columns=["Report Type", "Area", "Type", "Event"], sheet="Taxonomy")
    assert len(rows) == 3 and rows[2][3] == "Laser Attack"
    with pytest.raises(ValueError):
        read_taxonomy_xlsx(workbook, NAMES, sheet="Taxonomy")  # default headers absent


def test_save_customer_and_search(workbook: Path, tmp_path: Path, data_dir: Path):
    # Load only the save helper, without executing the Streamlit script.
    src = (Path(__file__).resolve().parents[1] / "app" / "streamlit_app.py").read_text(encoding="utf-8")
    helper = src[src.index("def save_customer"):src.index("\n\n\ndef render_add")]
    ns: dict = {}
    exec("import json\nfrom pathlib import Path\nfrom ec_search.loader import write_taxonomy_csv\n" + helper, ns)

    root = tmp_path / "data"
    (root / "customers").mkdir(parents=True)
    (root / "base").symlink_to(data_dir / "base")
    target = root / "customers" / "acme"
    target.mkdir()
    (target / "aliases.csv").write_text("level,label,lang,term\n3,Laser Attack,EN,green light\n", encoding="utf-8")
    rows = read_taxonomy_xlsx(workbook, NAMES, columns=["Report Type", "Area", "Type", "Event"], sheet="Taxonomy")
    assert ns["save_customer"](rows, NAMES, target, ["EN", "DE"]) == 2
    assert json.loads((target / "config.json").read_text())["languages"] == ["EN", "DE"]
    assert (target / "aliases.csv").is_file()  # untouched
    base = load_base(root)
    eng = Engine(base, load_customer("acme", base, root))
    assert eng.search("bird strike")[0].path[3] == "Bird Strike"
    assert eng.search("green light")[0].path[3] == "Laser Attack"


def test_invalid_values_merge_with_base(base):
    from ec_search.loader import make_config

    assert "Fallback" in make_config(base, {"invalid_values": {}}).invalid_values[0]
    cfg = make_config(base, {"invalid_values": {"0": ["Training Only"]}})
    assert {"Fallback", "Training Only"} <= cfg.invalid_values[0] and "Cosmic" in cfg.invalid_values[1]
    own = make_config(base, {"invalid_values": {"0": ["Training Only"]}, "inherit_invalid_values": False})
    assert own.invalid_values == {0: {"Training Only"}}


def test_excluded_paths_not_indexed(tmp_path: Path, data_dir: Path):
    import csv

    (tmp_path / "base").symlink_to(data_dir / "base")
    cdir = tmp_path / "customers" / "x"
    cdir.mkdir(parents=True)
    (cdir / "config.json").write_text('{"languages": ["EN"], "invalid_values": {}}', encoding="utf-8")
    with (cdir / "taxonomy.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["node_key", *NAMES])
        w.writerow(["A", "Air Safety Report", "Flight", "Env", "Bird Strike"])
        w.writerow(["B", "Fallback", "Flight", "Env", "Bird Strike"])
        w.writerow(["C", "more", "Flight", "Env", "Laser Attack"])
    base = load_base(tmp_path)
    eng = Engine(base, load_customer("x", base, tmp_path))
    assert [n.key for n in eng.nodes] == ["A"] and {n.key for n in eng.excluded} == {"B", "C"}
    assert all(h.path[0] == "Air Safety Report" for h in eng.search("bird strike"))
    assert eng.search("laser") == [] or all(h.node.key == "A" for h in eng.search("laser"))
