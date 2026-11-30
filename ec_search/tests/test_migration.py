"""Migration integrity.

Always: the base library holds exactly the row counts reported by the migration.
Optional (set env vars): value-level comparison with the legacy module, and
byte-level comparison of generator output with the legacy script's output.
    LEGACY_ENGINE=path/to/Event_Classifications_Tags_Engine.py
    LEGACY_TAXONOMY=taxonomy.xlsx LEGACY_KEYWORDS=taxonomy_Keywords.xlsx LEGACY_INDEX=taxonomy_keyword_index.js
"""
from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

import pytest

from ec_search.export import generate, mockup_entries, write_keywords_xlsx, write_mockup_js
from ec_search.keywords import KeywordBuilder, KeywordLibrary
from ec_search.loader import load_base, make_config, read_taxonomy_xlsx

EXPECTED = {  # level: (keys, EN, DE, ES) — from MIGRATION_REPORT.md
    0: (22, 104, 72, 63),
    1: (142, 734, 558, 691),
    2: (336, 1660, 1484, 1251),
    3: (4253, 18952, 9924, 5573),
}


def test_base_library_counts(base):
    for level, (keys, en, de, es) in EXPECTED.items():
        d = base.levels[level]
        assert len(d) == keys
        assert sum(len(c.terms("EN")) for c in d.values()) == en
        assert sum(len(c.terms("DE")) for c in d.values()) == de
        assert sum(len(c.terms("ES")) for c in d.values()) == es
    assert len(base.label_aliases) == 31 and len(base.uk_us) == 146 and len(base.translations) == 84


def test_concept_ids_unique(base):
    ids = [c.id for d in base.levels for c in d.values()]
    assert len(ids) == len(set(ids))


@pytest.mark.skipif(not os.environ.get("LEGACY_ENGINE"), reason="LEGACY_ENGINE not set")
def test_value_level_against_legacy(data_dir):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
    import migrate_legacy as mig

    legacy = mig.import_legacy(Path(os.environ["LEGACY_ENGINE"]))
    errs = [e for e in mig.verify(legacy, data_dir) if not e.startswith("translation ")]
    assert errs == []
    b = load_base(data_dir)
    changed = {k for k, v in legacy._LH_EC_EN_TO_DE.items() if b.translations[k]["DE"] != v}
    assert changed <= set(mig.CORRECTIONS)


@pytest.mark.skipif(not os.environ.get("LEGACY_KEYWORDS"), reason="LEGACY_KEYWORDS not set")
def test_generator_output_identical_to_legacy(base, tmp_path):
    import openpyxl

    cfg = make_config(base)
    builder = KeywordBuilder(KeywordLibrary(base), cfg)
    kept, res = generate(builder, read_taxonomy_xlsx(Path(os.environ["LEGACY_TAXONOMY"]), cfg.level_names))
    write_keywords_xlsx(builder, kept, res, tmp_path / "k.xlsx")
    write_mockup_js(mockup_entries(builder, kept, res), tmp_path / "i.js")
    old = list(openpyxl.load_workbook(os.environ["LEGACY_KEYWORDS"]).active.iter_rows(values_only=True))
    new = list(openpyxl.load_workbook(tmp_path / "k.xlsx").active.iter_rows(values_only=True))
    assert old == new

    def body(p: str | Path) -> list[str]:
        return [ln for ln in Path(p).read_text(encoding="utf-8").split("\n") if not ln.startswith("//")]

    assert body(os.environ["LEGACY_INDEX"]) == body(tmp_path / "i.js")
