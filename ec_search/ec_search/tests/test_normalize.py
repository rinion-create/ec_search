from ec_search.normalize import Normalizer, fold, stem


def test_fold_umlauts_and_accents():
    assert fold("Müdigkeit") == "muedigkeit"
    assert fold("Beinahezusammenstoß") == "beinahezusammenstoss"
    assert fold("Aterrizaje Forzoso Avión") == "aterrizaje forzoso avion"


def test_stem_plurals_and_endings():
    assert stem("batteries") == stem("battery")
    assert stem("engines") == stem("engine")
    assert stem("switches") == stem("switch")
    assert stem("klappen") == stem("klappe")
    assert stem("stoerungen") == stem("stoerung")
    assert stem("status") == "status"


def test_uk_us_and_stopwords():
    n = Normalizer({"the", "in", "im"}, {"tire": "tyre", "pressurization": "pressurisation"})
    assert n.tokens("Tyres") == n.tokens("tires")
    assert n.tokens("pressurisation") == n.tokens("Pressurization")
    assert n.query_tokens("smoke in the cabin") == n.tokens("smoke cabin")
    assert n.query_tokens("the") == n.tokens("the")  # never strip a query to nothing
