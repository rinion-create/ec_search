# ec-search

Keyword generation and search for event classification taxonomies (L0 > L1 > L2 > L3) used in SM365 / iQSMS occurrence reporting. Replaces `Event_Classifications_Tags_Engine.py`; its xlsx and JS mockup outputs are reproduced byte-for-byte.

## Install

```bash
pip install -e .[dev]        # Python 3.11+, deps: openpyxl, rapidfuzz (pytest for dev)
```

## Layout

```
src/ec_search/
  models.py      Concept, Node, Match, Config
  normalize.py   folding (ä->ae, ß->ss, accents), UK->US, light EN/DE stemming, stopwords
  loader.py      base + customer data files, taxonomy xlsx/csv
  index.py       inverted index over labels + aliases, pair joins, German compound split
  search.py      matching, ranking, search() API
  keywords.py    label -> keyword resolution and row keyword building (legacy-equivalent)
  export.py      reviewer keyword xlsx + JS mockup index
  cli.py         ec-search command
data/
  base/          customer-agnostic library (concepts.jsonl, label_aliases.csv,
                 spelling_uk_us.csv, translations.csv, abbreviations.csv, synonyms.csv,
                 lexicon.json, defaults.json)
  customers/<id>/
    config.json  overrides of base/defaults.json (languages: EN required, DE/ES optional).
                 invalid_values are ADDED to the base list per level; set
                 "inherit_invalid_values": false to use only the customer's own list
    taxonomy.csv node_key + one column per level
    mapping.csv  optional: level,label,concept_id  -> force a label onto a base concept
    aliases.csv  optional: level,label,lang,term   -> extra customer aliases
    synonyms.csv optional: term,synonym            -> customer synonyms, added to the base ones
app/streamlit_app.py  test bench UI
tools/
  migrate_legacy.py   legacy .py -> data/base, value-level verification, report
  audit_keywords.py   audit workbook for a customer
  comply365_gapfill.py  Phase 3 mapping/aliases for the sample taxonomy
tests/
```

## Use

```bash
# new customer
ec-search import-taxonomy taxonomy.xlsx --customer acme      # writes data/customers/acme/taxonomy.csv
# optional: data/customers/acme/config.json, mapping.csv, aliases.csv

ec-search check --customer acme                             # aliases/mapping rows vs taxonomy
ec-search search "Vogelschlag" --customer acme --lang DE --top 10
ec-search search "bird strike" --customer acme --within "Air Safety Report" --json

ec-search export --customer acme --out out/                  # acme_Keywords.xlsx + acme_keyword_index.js
ec-search generate taxonomy.xlsx                             # legacy-compatible run, base data only

python tools/audit_keywords.py --customer acme --out acme_keyword_audit.xlsx
```

```python
from ec_search import search
for m in search("TCAS RA", customer_id="comply365", lang="EN", top_n=5):
    print(m.score, m.tier, m.node.display)
```

## Test bench (Streamlit)

```bash
pip install -e .[ui]
streamlit run app/streamlit_app.py
```

- **Search**: one query, ranked results, the normalised tokens and query variants, and for a selected result the tier, matched field and every keyword on that path.
- **Batch**: paste keywords, one per line (optionally also split on `,` / `;`). Each is searched with the sidebar settings and marked recognised or not; the tab shows the recognition rate, a breakdown by match type, the unrecognised keywords as a copyable list and a CSV download. "Count as recognised" sets how strict that is: any result, all words matched (default; ignores partial matches) or exact words only (ignores typo and prefix matches). "Load test fixtures" loads `tests/fixtures/batch_keywords.txt` (402 reference keywords, A–Z); edit that file to change the list.
- **Browse**: pick any path and see its keywords per language with the level each came from.
- **Add customer**: upload a taxonomy .xlsx, pick the sheet and map its columns to the four levels (pre-filled when headers match), check row/duplicate/level counts and a preview, choose the customer ID and keyword languages, then **Create customer**. Writes `data/customers/<id>/taxonomy.csv` and `config.json`; an existing `mapping.csv` / `aliases.csv` is never touched, and replacing an existing customer's taxonomy needs an explicit tick.
- Excluded paths (top-level or lower-level values in invalid_values) are not indexed, searched, exported or listed in any dropdown; the sidebar shows how many and which values.
- Sidebar: customer, alias language, Kind of Report filter, result count, **Reload data** after editing CSVs, and **Download token list** (Excel, or CSV with every field quoted): every index token, its origin (`word`, or `joined_pair` for two adjacent words written together), field and path counts, levels, languages and up to three example texts.

## Customer overlay matching (mapping.csv, aliases.csv)

A row's `label` is matched against the taxonomy in two steps:

1. **Exact text** (spacing collapsed). A row whose text is an existing label applies to that label only,
   so `GALLEY #` and `GALLEY` can be targeted separately.
2. **Tolerant**, for rows whose text is not an existing label: case, spacing and punctuation are ignored
   and a trailing `#`, `[#]` or `(M)` is dropped. `3,Galley,EN,oven` therefore reaches `GALLEY #`,
   `Galley (M)` etc. A label with its own exact row is never reached tolerantly.

`ec-search check --customer <id>` (and the "Customer data check" in the app sidebar) lists every row as
exact, tolerant, tolerant-multi (applies to several labels), overridden, unmatched (with a hint if the
label exists at another level) or unknown-concept. Unmatched rows and unknown concept ids are ignored;
the command exits 1 if there are any.

## Synonyms (query time)

`data/base/synonyms.csv` (and optionally `data/customers/<id>/synonyms.csv`) has two columns,
`term,synonym`. Each row makes two terms interchangeable; rows that share a term join one group, so

```
decompression,depressurization
decompression,Druckabfall
```

lets a search for any of the three also try the other two. Matching is case-insensitive and uses the
same normalisation as everything else (umlauts, UK/US spelling, plurals), and terms can be phrases.
Synonyms are applied to the query only: they don't change the generated keywords, the JS mockup or the
legacy comparison. A synonym hit scores 3 points below the same match on the original word, so a
direct hit still wins a tie. Synonyms bridge languages, so the sidebar language filter does not stop a
German query reaching an English label through a synonym. The base file ships with 58 groups
(EN/DE). The "How the query was read" panel lists each variant with its source
(query, merge, split, synonym, abbr).

Unlike `label_aliases.csv` (which renames taxonomy labels to base concept keys before keyword lookup),
synonyms act on what the user types.

## Resolution order (per label, per language)

1. customer `mapping.csv` concept
2. base chain (legacy `get_kw`): label alias -> exact/case-insensitive -> singular/plural -> punctuation-insensitive -> other levels -> at L3: strip `(M)`/`#`, composite "A / B" -> **text before the first comma** (all levels; commas inside brackets are ignored, so "AIRCRAFT UPSET, EXCEEDING NORMAL PITCH … #" resolves as "AIRCRAFT UPSET") -> auto-derivation at L3. The comma step is not in the legacy script; set `"comma_head_lookup": false` in a customer's config.json for strict legacy behaviour.
3. customer `aliases.csv` terms appended

## Ranking

label > alias_exact > alias > cross (tokens across levels of one path) > prefix > fuzzy (edit distance 1–2) > partial. +60 per level (deeper wins), +≤10 for length closeness. One result per path. Abbreviation expansion, adjacent-token merge ("de icing" ↔ "deicing") and compound split ("Treibstoffleck" -> "treibstoff" + "leck") run as query variants with small penalties.

## Tests

```bash
pytest -q
# full legacy equivalence (optional):
LEGACY_ENGINE=Event_Classifications_Tags_Engine.py LEGACY_TAXONOMY=x.xlsx \
LEGACY_KEYWORDS=x_Keywords.xlsx LEGACY_INDEX=x_keyword_index.js pytest -q
```

## Known data issues (kept verbatim from legacy, see MIGRATION_REPORT.md)

- 20 stub entries created by legacy import-time patches (ES/DE only).
- 287 L3 entries with empty EN (123 with DE "<label> Sonstiges").
- Base DE coverage is thin (~2.3 terms per L3 key); the audit flags L3 paths below 5 EN/DE terms.
