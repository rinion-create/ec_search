# Migration report

Source: `Event_Classifications_Tags_Engine.py`

| Level | Keys in source literal | Keys before (runtime) | Keys after | EN before | EN after | DE before | DE after | ES before | ES after |
|---|---|---|---|---|---|---|---|---|---|
| L0 | 22 | 22 | 22 | 104 | 104 | 72 | 72 | 63 | 63 |
| L1 | 141 | 142 | 142 | 734 | 734 | 558 | 558 | 691 | 691 |
| L2 | 331 | 336 | 336 | 1660 | 1660 | 1484 | 1484 | 1251 | 1251 |
| L3 | 4239 | 4253 | 4253 | 18952 | 18952 | 9924 | 9924 | 5573 | 5573 |
| **Total** | 4733 | 4753 | 4753 | 21450 | 21450 | 12038 | 12038 | 7578 | 7578 |

| Table | Before | After |
|---|---|---|
| Label aliases | 31 | 31 |
| UK/US spelling pairs | 146 | 146 |
| Auto-derive translations | 84 | 84 |
| Stopwords EN/DE/ES | 36/47/48 | 36/47/48 |
| Filler words EN/DE/ES | 21/9/21 | 21/9/21 |

Value-level verification: PASSED — every key, term, order and table identical

## Kept verbatim (review separately)
- L1: 1 stub entries created by import-time patches (_ES_SUPPLEMENT/_DE_EXTEND): Training
- L2: 5 stub entries created by import-time patches (_ES_SUPPLEMENT/_DE_EXTEND): Cockpit; Fuelling; Ground; Maintenance; OTHER
- L3: 14 stub entries created by import-time patches (_ES_SUPPLEMENT/_DE_EXTEND): Deportees / INADs / Security Escorts; Drone / UAS / Unmanned Aircraft System encounter while operating in controlled airspace #; Drone / UAS / Unmanned Aircraft System encounter while transiting in U-Space airspace #; Emergency declaration ("MAYDAY" / "PAN") #; Flight Documents incomplete / late / missing; Hard landing #; Loss of communication #; Operation with incorrect altimeter setting #; Overweight Landing #; PED / POS battery bloating / smoking; Rejected Takeoff #; Severe Icing #; Wake turbulence #; Weapon / Ammunition
- L3: 287 source entries with empty EN (123 of them with DE '<label> Sonstiges')

## Corrections applied after verification
- translations.csv: lightning DE 'Beleuchtung' -> 'Blitzschlag'
- translations.csv: runway DE 'Startbahn' -> 'Piste'
