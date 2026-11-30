"""Lookup fallback: text before the first top-level comma."""
from __future__ import annotations

from ec_search.keywords import KeywordLibrary, comma_head

UPSET = "AIRCRAFT UPSET, EXCEEDING NORMAL PITCH ATTITUDE, BANK ANGLE, OR AIRSPEED INAPPROPRIATE FOR THE CONDITIONS #"


def test_comma_head_rules():
    assert comma_head(UPSET) == "AIRCRAFT UPSET"
    assert comma_head("Bird strike (M), with damage") == "Bird strike"
    assert comma_head("Temporary Structure (Portable Ladders, Scaffolds etc)") == ""  # comma inside brackets
    assert comma_head("No comma here #") == ""
    assert comma_head("AB, too short head") == ""


def test_long_label_resolves_via_comma_head(base):
    lib = KeywordLibrary(base)
    concepts, how = lib.trace(3, UPSET, "EN", 3)
    assert how == "comma-head" and [c.id for c in concepts] == ["l3.aircraft-upset"]
    assert "alpha floor" in lib.lookup(3, UPSET, "EN", 3)
    # upper levels use it too
    assert lib.trace(1, "Aircraft Upset, any phase", "EN", 3)[1] == "comma-head"


def test_comma_head_can_be_disabled(base):
    lib = KeywordLibrary(base, comma_head=False)
    assert lib.trace(3, UPSET, "EN", 3) == ([], "")


def test_config_flag(base):
    from ec_search.loader import make_config

    assert make_config(base).comma_head_lookup is True
    assert make_config(base, {"comma_head_lookup": False}).comma_head_lookup is False
