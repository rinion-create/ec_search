"""Gap-fill data for the comply365 sample taxonomy (Phase 3).

Writes data/customers/comply365/mapping.csv and aliases.csv. MAPPING links labels
the base resolver does not find to an existing base concept; ALIASES adds new
EN/DE terms where the base has no concept or is thin.
"""
from __future__ import annotations

import csv
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "data" / "customers" / "comply365"

MAPPING: dict[tuple[int, str], str] = {
    (0, "General Safety Concern"): "l0.common-safety-report",
    (0, "Health & Safety Report"): "l0.health-and-safety-report",
    (1, "Hazardous Substances"): "l3.hazardous-toxic-substances",
    (1, "Bomb Threat"): "l3.bomb-threat-unlawful-interference",
    (2, "Environmental - Weather"): "l3.weather",
    (2, "Environmental - Wildlife/Bird Strike"): "l3.bird-strike",
    (2, "Aircraft Ground Damage"): "l1.aircraft-damage",
    (2, "Aircraft Servicing"): "l2.servicing",
    (2, "Human Factors/Confidential Report"): "l3.human-factors",
    (2, "Air Conditioning & Pressurization"): "l1.ata-21-air-conditioning-pressurisation-system",
    (2, "Autoflight"): "l3.autoflight-system",
    (2, "Communication Systems"): "l1.ata-23-communications",
    (2, "Defective Component"): "l2.component",
    (2, "Electrics"): "l1.ata-24-electrical-power",
    (2, "Fire Protection/Detection"): "l1.ata-26-fire-protection",
    (2, "Hydraulics"): "l1.ata-29-hydraulic-power",
    (2, "Ice/Rain Protection"): "l1.ata-30-ice-rain-protection",
    (2, "Instruments"): "l1.ata-31-instruments",
    (2, "Oxygen Equipment"): "l1.ata-35-oxygen",
    (2, "Pneumatics"): "l1.ata-36-pneumatics",
    (2, "Safety/Emergency Equipment"): "l1.cabin-safety-emergency-equipment",
    (2, "Sensor Failure"): "l1.ata-22-sensor-failure",
    (2, "Structures"): "l1.ata-51-ata-57-structure",
    (2, "Water/Waste"): "l1.ata-38-water-waste",
    (2, "Windows"): "l1.ata-56-windows",
    (2, "CAMO - Maintenance Planning"): "l1.maintenance-planning",
    (2, "Bomb Threat"): "l3.bomb-threat-unlawful-interference",
    (3, "Take-off Clearance Canceled"): "l3.take-off-clearance-cancelled",
    (3, "Return to Stand - Other"): "l3.return-to-stand",
    (3, "Uncommanded Autopilot (A/P) Disconnect"): "l3.uncommand-autopilot-a-p-disconnect",
    (3, "Fire Fighting - Other"): "l3.fire-fighting",
}

# (level, label): (EN terms, DE terms)
ALIASES: dict[tuple[int, str], tuple[list[str], list[str]]] = {
    (0, "General Safety Concern"): (
        ["safety concern", "hazard report", "safety observation", "voluntary safety report"],
        ["Sicherheitsbedenken", "Gefahrenmeldung", "Sicherheitsbeobachtung", "freiwillige Meldung"]),
    (0, "Health & Safety Report"): (
        ["workplace safety", "occupational safety", "work accident"],
        ["Arbeitssicherheit", "Arbeitsunfall", "Unfallmeldung"]),
    (0, "OCC Safety Report"): (
        ["operations control report", "OCC report", "ops control occurrence", "dispatch occurrence", "crew control report"],
        ["OCC Meldung", "Betriebsleitstelle", "Flugbetriebszentrale", "Dispatch Meldung", "Einsatzsteuerung"]),
    (1, "Cargo Safety"): (
        ["cargo handling safety", "freight safety", "cargo occurrence", "air freight", "cargo warehouse"],
        ["Frachtsicherheit", "Frachtabfertigung", "Luftfracht", "Frachtvorfall", "Frachtlager"]),
    (1, "OCC Safety"): (
        ["operations control", "ops control", "flight operations centre", "dispatch"],
        ["Betriebssteuerung", "Flugbetriebssteuerung", "Leitstelle", "Dispatch"]),
    (1, "Boilers/Pressure Vessels"): (
        ["boiler", "pressure vessel", "compressed air tank", "gas cylinder", "autoclave"],
        ["Kessel", "Druckbehälter", "Druckluftbehälter", "Gasflasche", "Dampfkessel"]),
    (1, "Building"): (
        ["building defect", "premises", "facility damage", "hangar building", "office building"],
        ["Gebäude", "Gebäudeschaden", "Räumlichkeiten", "Hangargebäude", "Bürogebäude"]),
    (1, "Electrical Safety"): (
        ["electric shock", "electrocution", "live wire", "exposed wiring", "faulty socket", "electrical hazard"],
        ["Stromschlag", "elektrischer Schlag", "freiliegende Kabel", "defekte Steckdose", "Elektrogefahr"]),
    (1, "Elevating Devices"): (
        ["forklift", "scissor lift", "hoist", "aerial work platform", "cherry picker", "building elevator"],
        ["Aufzug", "Hebebühne", "Gabelstapler", "Scherenhebebühne", "Hebezeug", "Arbeitsbühne"]),
    (1, "Hazardous Substances"): (
        ["chemical exposure", "toxic fumes", "COSHH", "solvent", "chemical spill", "asbestos"],
        ["Gefahrstoff", "Chemikalien", "Chemikalienexposition", "giftige Dämpfe", "Lösungsmittel", "Asbest"]),
    (1, "Levels of Sound"): (
        ["noise exposure", "excessive noise", "hearing protection", "loud noise", "decibel"],
        ["Lärm", "Lärmbelastung", "Gehörschutz", "Lautstärke", "Dezibel"]),
    (1, "Materials Handling"): (
        ["manual handling", "lifting injury", "heavy lifting", "back strain", "carrying loads"],
        ["manuelle Handhabung", "schweres Heben", "Rückenverletzung", "Lastenhandhabung", "Tragen von Lasten"]),
    (1, "Protection Equipment & Other Preventative Measures"): (
        ["PPE", "personal protective equipment", "safety shoes", "high-vis vest", "protective gloves", "ear defenders"],
        ["PSA", "persönliche Schutzausrüstung", "Sicherheitsschuhe", "Warnweste", "Schutzhandschuhe"]),
    (1, "Sanitation"): (
        ["hygiene", "washroom", "toilet facilities", "cleanliness", "sanitary facilities"],
        ["Hygiene", "Sanitäranlagen", "Waschraum", "Sauberkeit", "Toilettenanlage"]),
    (1, "Temporary Structure (Portable Ladders, Scaffolds etc)"): (
        ["ladder", "scaffold", "scaffolding", "fall from height", "step ladder", "work at height"],
        ["Leiter", "Gerüst", "Baugerüst", "Absturz", "Stehleiter", "Arbeiten in der Höhe"]),
    (1, "Tools & Machinery"): (
        ["machinery", "power tool", "machine guard", "rotating parts", "workshop machine", "hand tool injury"],
        ["Maschinen", "Elektrowerkzeug", "Maschinenschutz", "Werkstattmaschine", "Handwerkzeug"]),
    (1, "Violence in the Workplace"): (
        ["workplace violence", "assault on staff", "threat against employee", "harassment", "aggression towards staff"],
        ["Gewalt am Arbeitsplatz", "Übergriff auf Mitarbeiter", "Bedrohung Mitarbeiter", "Belästigung", "Aggression"]),
    (1, "Bomb Threat"): (
        ["bomb hoax", "IED", "explosive device"],
        ["Sprengsatz", "Bombenalarm", "Sprengstoff"]),
    (1, "Flight Security"): (
        ["aviation security", "AVSEC", "inflight security", "aircraft security", "unlawful interference"],
        ["Luftsicherheit", "AVSEC", "Sicherheit an Bord", "unrechtmäßiger Eingriff", "Flugzeugsicherung"]),
    (1, "Ground Security"): (
        ["airport security", "ramp security", "airside security", "terminal security", "security breach"],
        ["Flughafensicherheit", "Vorfeldsicherheit", "Sicherheitsbereich", "Terminalsicherheit", "Sicherheitsverstoß"]),
    (2, "Environmental - Other External"): (
        ["external threat", "external hazard", "external influence"],
        ["äußere Einflüsse", "externe Gefahr", "Fremdeinwirkung"]),
    (2, "Environmental - Weather"): (
        ["adverse weather", "severe weather", "meteorological conditions", "WX"],
        ["Wetter", "Unwetter", "Wetterbedingungen", "Schlechtwetter"]),
    (2, "Environmental - Wildlife/Bird Strike"): (
        ["wildlife hazard", "animal strike", "wildlife"],
        ["Wildtier", "Tierschlag", "Wildtiergefahr"]),
    (2, "Access to Aircraft"): (
        ["boarding stairs", "airstairs", "passenger steps", "aircraft access", "jet bridge"],
        ["Fluggasttreppe", "Treppe", "Zugang zum Flugzeug", "Fluggastbrücke"]),
    (2, "Aircraft Ground Damage"): (
        ["ground damage", "ramp damage", "GSE collision", "ground collision"],
        ["Bodenschaden", "Vorfeldschaden", "Kollision am Boden", "Rampenschaden"]),
    (2, "Aircraft Handling"): (
        ["ground handling", "ramp handling", "turnaround", "below wing"],
        ["Bodenabfertigung", "Vorfeldabfertigung", "Flugzeugabfertigung", "Turnaround"]),
    (2, "Aircraft Loading/Unloading"): (
        ["loading", "unloading", "offloading", "baggage loading", "hold loading", "load error"],
        ["Beladung", "Entladung", "Gepäckverladung", "Frachtraumbeladung", "Ladefehler"]),
    (2, "Aircraft Servicing"): (
        ["catering", "aircraft cleaning", "water servicing", "lavatory servicing", "refuelling"],
        ["Catering", "Flugzeugreinigung", "Wasserservice", "Toilettenservice", "Betankung"]),
    (2, "Human Factors/Confidential Report"): (
        ["confidential report", "just culture", "anonymous report"],
        ["vertrauliche Meldung", "anonyme Meldung", "Just Culture", "menschlicher Faktor"]),
    (2, "Air Conditioning & Pressurization"): (
        ["ATA 21", "cabin altitude", "pack failure"],
        ["Kabinendruck", "Druckverlust", "Pack Ausfall"]),
    (2, "Autoflight"): (
        ["ATA 22", "autothrust", "autopilot fault"],
        ["Autopilot Störung", "Flugregelung", "Autoschub"]),
    (2, "Communication Systems"): (
        ["ATA 23", "radio failure", "interphone"],
        ["Funkausfall", "Kommunikationssystem", "Bordsprechanlage"]),
    (2, "Defective Component"): (
        ["defective part", "faulty component", "unserviceable part", "component failure"],
        ["defektes Bauteil", "fehlerhaftes Teil", "Bauteilausfall", "unbrauchbares Teil"]),
    (2, "Electrics"): (
        ["ATA 24", "electrical fault", "power loss"],
        ["Elektrik", "Elektrikfehler", "Stromausfall"]),
    (2, "Fire Protection/Detection"): (
        ["ATA 26", "fire warning", "fire loop"],
        ["Feuerwarnung", "Brandmelder", "Feuermeldeschleife"]),
    (2, "Hydraulics"): (
        ["ATA 29", "hydraulic leak", "hydraulic loss"],
        ["Hydraulik", "Hydraulikverlust", "Hydraulikleck"]),
    (2, "Ice/Rain Protection"): (
        ["ATA 30", "window heat", "wiper"],
        ["Enteisung", "Scheibenheizung", "Scheibenwischer"]),
    (2, "Instruments"): (
        ["ATA 31", "display failure", "indication fault"],
        ["Instrumente", "Anzeigefehler", "Displayausfall"]),
    (2, "Oxygen Equipment"): (
        ["ATA 35", "oxygen bottle", "PBE"],
        ["Sauerstoffmaske", "Sauerstoffflasche", "Atemschutzhaube"]),
    (2, "Pneumatics"): (
        ["ATA 36", "bleed leak", "bleed fault"],
        ["Zapfluftleck", "Pneumatik", "Zapfluftfehler"]),
    (2, "Safety/Emergency Equipment"): (
        ["fire extinguisher", "life vest", "ELT", "emergency equipment fault"],
        ["Notausrüstung", "Feuerlöscher", "Schwimmweste", "Notsender"]),
    (2, "Sensor Failure"): (
        ["pitot failure", "AOA sensor", "probe heat"],
        ["Pitotrohr", "Anstellwinkelsensor", "Sondenheizung"]),
    (2, "Structures"): (
        ["ATA 51-57", "crack", "corrosion", "dent"],
        ["Struktur", "Riss", "Korrosion", "Delle"]),
    (2, "Water/Waste"): (
        ["ATA 38", "toilet blocked", "water leak"],
        ["Toilette verstopft", "Wasserleck", "Abwasser"]),
    (2, "Windows"): (
        ["ATA 56", "cracked windscreen", "window crack"],
        ["Fensterriss", "Windschutzscheibe gerissen", "Scheibe gesprungen"]),
    (2, "CAMO - Contracts"): (
        ["maintenance contract", "supplier contract", "service level agreement", "contracted maintenance"],
        ["Wartungsvertrag", "Lieferantenvertrag", "Dienstleistungsvertrag", "Fremdinstandhaltung"]),
    (2, "CAMO - Incorrect Data"): (
        ["incorrect maintenance data", "wrong records", "data entry error", "airworthiness records", "mod status"],
        ["falsche Wartungsdaten", "fehlerhafte Aufzeichnungen", "Dateneingabefehler", "Lufttüchtigkeitsaufzeichnungen"]),
    (2, "CAMO - Maintenance Documentation"): (
        ["maintenance documentation", "task card error", "AMM error", "technical documentation", "manual error"],
        ["Wartungsdokumentation", "Arbeitskarte fehlerhaft", "Handbuchfehler", "technische Dokumentation"]),
    (2, "CAMO - Procedures"): (
        ["CAME", "CAMO procedure", "engineering procedure", "procedure deviation"],
        ["CAMO Verfahren", "Verfahrensabweichung", "Engineering Verfahren"]),
    (2, "Cargo Trucking"): (
        ["road feeder service", "RFS", "truck transport", "cargo truck"],
        ["Luftfrachtersatzverkehr", "LKW Transport", "Straßentransport Fracht", "Trucking"]),
    (2, "Accident"): (
        ["workplace accident", "serious injury", "fatality"],
        ["Arbeitsunfall", "schwere Verletzung", "Todesfall"]),
    (2, "Hazard"): (
        ["unsafe condition", "potential risk", "hazard identification"],
        ["Gefährdung", "Gefahrenquelle", "unsicherer Zustand"]),
    (2, "Incident"): (
        ["minor injury", "first aid case", "workplace incident"],
        ["leichte Verletzung", "Erste Hilfe", "Arbeitsplatzvorfall"]),
    (2, "Non-Safety"): (
        ["improvement suggestion", "suggestion", "non-safety improvement"],
        ["Verbesserungsvorschlag", "Anregung"]),
    (2, "Logistics"): (
        ["spare parts", "stores", "inventory", "parts shipping"],
        ["Ersatzteile", "Lager", "Lagerbestand", "Teileversand"]),
    (2, "Maintenance Event"): (
        ["maintenance error", "MEDA", "maintenance occurrence", "installation error"],
        ["Wartungsfehler", "Instandhaltungsereignis", "Einbaufehler"]),
    (2, "Crew Control"): (
        ["crew scheduling", "crew planning", "rostering", "crewing"],
        ["Crew Einsatzplanung", "Dienstplan", "Besatzungsplanung", "Crewing"]),
    (2, "Flight Dispatch and Ops Control"): (
        ["flight dispatch", "flight planning", "dispatcher", "ops control"],
        ["Flugdispatch", "Flugplanung", "Flugdienstberatung", "Dispatcher"]),
    (2, "Operations Coordination"): (
        ["ops coordination", "flight following", "movement control", "flight tracking"],
        ["Betriebskoordination", "Flugverfolgung", "Flugüberwachung"]),
    (2, "Bomb Threat"): (
        ["bomb hoax", "IED", "explosive device"],
        ["Sprengsatz", "Bombenalarm", "Sprengstoff"]),
    (2, "Access to Aircraft/Airport"): (
        ["unauthorized access", "airside access", "security breach", "perimeter breach"],
        ["unbefugter Zutritt", "Sicherheitsverletzung", "Zugang Sicherheitsbereich"]),
    (2, "Procedures"): (
        ["security procedure", "security lapse", "prohibited items"],
        ["Sicherheitsverfahren", "Sicherheitsfehler", "verbotene Gegenstände"]),
    (2, "Suspicious Objects"): (
        ["suspicious item", "unattended bag", "suspicious package", "unattended baggage"],
        ["verdächtiger Gegenstand", "herrenloses Gepäck", "verdächtiges Paket"]),
    (2, "Screening"): (
        ["security screening", "x-ray screening", "baggage screening", "security check"],
        ["Sicherheitskontrolle", "Röntgenkontrolle", "Gepäckkontrolle"]),
    (3, "Take-off Clearance Canceled"): (
        ["takeoff clearance canceled", "take-off clearance revoked", "ATC cancelled takeoff",
         "stop takeoff instruction", "clearance cancelled on runway"],
        ["Startfreigabe widerrufen", "Startfreigabe annulliert", "Startfreigabe aufgehoben", "Start abgebrochen ATC"]),
    (3, "Ground Proximity"): (
        ["ground proximity warning", "GPWS warning", "EGPWS alert", "terrain warning", "pull up warning",
         "TAWS alert", "sink rate warning", "too low terrain", "CFIT risk", "terrain closure"],
        ["Bodenannäherungswarnung", "GPWS Warnung", "Geländewarnung", "Pull Up Warnung", "Sinkrate Warnung",
         "Bodennähe"]),
    (3, "Return to Stand - Other"): (
        ["return to gate", "back to stand", "taxi back", "return to parking position", "return to blocks"],
        ["Rückkehr zur Parkposition", "Rückkehr zum Gate", "zurück zur Position", "Rückrollen"]),
    (3, "Uncommanded Autopilot (A/P) Disconnect"): (
        ["autopilot dropped out", "AP trip off", "autopilot kicked off", "unexpected autopilot disengagement",
         "uncommanded AP disengage", "A/P disconnect"],
        ["Autopilot ungewollt abgeschaltet", "Autopilot Abschaltung", "AP Trennung", "Autopilot ausgefallen"]),
    (3, "Fire Fighting - Other"): (
        ["other fire fighting", "firefighting procedure", "extinguisher discharged", "onboard fire response"],
        ["Brandbekämpfung sonstiges", "Feuerlöscher eingesetzt", "Löscheinsatz an Bord"]),
}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / "mapping.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["level", "label", "concept_id"])
        for (lvl, label), cid in MAPPING.items():
            w.writerow([lvl, label, cid])
    n = 0
    with (OUT / "aliases.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["level", "label", "lang", "term"])
        for (lvl, label), (en, de) in ALIASES.items():
            for lang, terms in (("EN", en), ("DE", de)):
                for t in terms:
                    w.writerow([lvl, label, lang, t])
                    n += 1
    print(f"mapping.csv: {len(MAPPING)} rows, aliases.csv: {n} rows")


if __name__ == "__main__":
    main()
