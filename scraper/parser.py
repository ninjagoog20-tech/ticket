"""Liest Verkaufsstarts aus den Ticket-Artikeln von hannover96.de.

Diese Datei greift nicht aufs Internet zu. Sie bekommt HTML und den Spielplan
und gibt Termine zurück. Dadurch lässt sie sich leicht testen.
"""

import logging
import re
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

log = logging.getLogger("ticketalarm")
BERLIN = ZoneInfo("Europe/Berlin")
STANDARD_UHRZEIT = time(10, 0)  # bei 96 üblich, falls im Text keine Uhrzeit steht

MITGLIEDER, HEIMSPIELBESUCHER, FREI = "mitglieder", "heimspielbesucher", "freier_verkauf"

MONATE = {
    "januar": 1, "februar": 2, "märz": 3, "april": 4, "mai": 5, "juni": 6, "juli": 7,
    "august": 8, "september": 9, "oktober": 10, "november": 11, "dezember": 12,
}
WOCHENTAGE = ["montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag", "sonntag"]

# Erkennt z. B. "Mittwoch, den 9. Dezember, ebenfalls um 10 Uhr" oder "13. November 2026".
DATUM = re.compile(
    r"(?:(?P<tag>" + "|".join(WOCHENTAGE) + r")\s*,?\s*(?:(?:den|dem)\s+)?)?"
    r"\b(?P<d>\d{1,2})\.\s*(?P<m>" + "|".join(MONATE) + r")\b(?:\s+(?P<y>20\d\d))?"
    r"(?:\s*,?\s*(?:ebenfalls\s+)?(?:(?:um|ab)\s+)?(?P<h>\d{1,2})(?:[.:](?P<min>\d\d))?\s*Uhr)?",
    re.IGNORECASE,
)

# Wörter in Vereinsnamen, die einen Gegner nicht eindeutig bezeichnen.
ALLGEMEINE_NAMEN = {
    "arminia", "borussia", "dynamo", "eintracht", "energie", "fortuna", "hannover",
    "sportfreunde", "sport", "union", "verein", "wacker", "viktoria", "germania",
}
SPITZNAMEN = {"braunschweig": ["derby"], "nürnberg": ["club"], "karlsruhe": ["ksc"]}


def saubere(text):
    return re.sub(r"\s+", " ", text.replace("\xa0", " ")).strip()


def artikel_links(html, basis="https://www.hannover96.de"):
    """Alle Links auf News-Artikel einer Seite als {url: titel}."""
    links = {}
    for a in BeautifulSoup(html, "html.parser").select('a[href*="/news/details/"]'):
        url = a["href"] if a["href"].startswith("http") else basis + a["href"]
        if url.startswith(basis + "/"):
            links.setdefault(url.split("?")[0].split("#")[0], saubere(a.get_text(" ")))
    return links


def lies_artikel(html):
    """Zerlegt eine Artikelseite in Titel, Vorspann, Text und Datum (None bei unbekanntem Aufbau)."""
    seite = BeautifulSoup(html, "html.parser")
    inhalt = seite.select(".news-detail-content .text-readability") or seite.select(".news-detail-content")
    if not inhalt:
        return None
    for block in inhalt:
        for umbruch in block.select("br"):
            umbruch.replace_with(" . ")  # Zeilenumbruch trennt oft Überschrift und Text
    kopf = seite.select_one('meta[property="og:title"]')
    titel = saubere(kopf["content"] if kopf else seite.title.get_text())
    vorspann = seite.select_one(".news-detail-content__bodytext")
    zeit = seite.select_one(".news-detail-content time") or seite.select_one("time[datetime]")
    veroeffentlicht = None
    if zeit:
        treffer = re.search(r"(\d\d)\.(\d\d)\.(\d{4})", zeit.get("datetime", "") or zeit.get_text())
        if treffer:
            tag, monat, jahr = map(int, treffer.groups())
            veroeffentlicht = date(jahr, monat, tag)
    return {
        "titel": titel,
        "vorspann": saubere(vorspann.get_text(" ")) if vorspann else "",
        # Absatzgrenzen als Satzende behandeln, sonst verschmelzen Überschrift und Text.
        "text": " ".join(
            saubere(absatz.get_text(" ")) + " . "
            for block in inhalt
            for absatz in block.select("p, li, h2, h3, h4")
        ),
        "veroeffentlicht": veroeffentlicht,
    }


def gegner_namen(spiel):
    """Suchbegriffe, an denen ein Gegner im Text erkannt wird."""
    namen = {spiel["gegner_kurz"].lower()}
    namen |= {w for w in re.findall(r"[^\W\d_]{4,}", spiel["gegner"].lower())}
    namen = {n for n in namen if len(n) >= 4 and n not in ALLGEMEINE_NAMEN}
    for name in list(namen):
        namen.update(SPITZNAMEN.get(name, []))
    return namen


def nennt(text, spiel):
    text = text.lower()
    # Nur am Wortanfang suchen: "Kieler" zählt, "Fanclub" zählt nicht als "Club".
    return any(re.search(r"\b" + re.escape(name), text) for name in gegner_namen(spiel))


def datum_aus(treffer, bezug):
    """Macht aus einem Regex-Treffer ein Datum. Fehlt das Jahr, zählt das nächstgelegene."""
    monat, tag = MONATE[treffer["m"].lower()], int(treffer["d"])
    jahre = [int(treffer["y"])] if treffer["y"] else [bezug.year - 1, bezug.year, bezug.year + 1]
    moeglich = []
    for jahr in jahre:
        try:
            moeglich.append(date(jahr, monat, tag))
        except ValueError:  # z. B. 31. Februar
            pass
    if not moeglich:
        return None
    ergebnis = min(moeglich, key=lambda d: abs((d - bezug).days))
    if treffer["tag"] and WOCHENTAGE[ergebnis.weekday()] != treffer["tag"].lower():
        log.warning("Wochentag passt nicht zum Datum: '%s' (gelesen als %s)", treffer[0], ergebnis)
    return ergebnis


def phase_von(satzteil):
    s = satzteil.lower()
    if re.search(r"freie\w*\s+(\w*verkauf|\w*verkaut)", s):  # "Verkaut": Tippfehler kam real vor
        return FREI
    if re.search(r"(weitere|zweite|nächste)\w* verkaufsphase|besucherinnen|besucher|besucht haben|tageskarten", s):
        return HEIMSPIELBESUCHER
    if re.search(r"mitglied|dauerkarte|vorkaufsrecht|vorverkaufsrecht", s):
        return MITGLIEDER
    if re.search(r"verkauf|tickets?|karten", s) and re.search(r"start|beginn|ab |sichern|erhältlich", s):
        return "start"  # Verkauf beginnt, Phase nicht genannt
    return None


def finde_kandidaten(text, bezug):
    """Sucht alle Stellen, an denen ein Datum zusammen mit einer Verkaufsphase steht."""
    daten = []

    def merken(treffer):
        daten.append(treffer)
        return f"⟦{len(daten) - 1}⟧"

    # Datumsangaben ersetzen: Sonst würde "9. Dezember" als Satzende gelten.
    markiert = DATUM.sub(merken, text)
    kandidaten = []
    for satz in re.split(r"(?<!\d)(?<!\bSt)[.!?]\s+", markiert):  # "St. Pauli" ist kein Satzende
        for teil in re.split(r",\s*(?=ehe\b|bevor\b)|;", satz):
            phase = phase_von(teil)
            for marke in re.finditer(r"⟦(\d+)⟧", teil):
                # "bis zum 28. September" ist ein Ende, kein Start.
                if not phase or re.search(r"\bbis\s+(?:\w+\s+)?(?:den\s+)?$", teil[: marke.start()], re.I):
                    continue
                treffer = daten[int(marke[1])]
                tag = datum_aus(treffer, bezug)
                stunde, minute = int(treffer["h"] or 0), int(treffer["min"] or 0)
                if not tag or stunde > 23 or minute > 59:
                    continue
                kandidaten.append({
                    "phase": phase,
                    "tag": tag,
                    "zeit": time(stunde, minute) if treffer["h"] else None,
                    "satz": satz,
                })
    return kandidaten


def finde_spiele(artikel, spielplan, bezug):
    """Welche Spiele meint der Artikel? Der Titel zählt zuerst, dann der Vorspann."""
    kuenftig = [s for s in spielplan if datetime.fromisoformat(s["anpfiff"]).date() >= bezug]
    for text in (artikel["titel"], artikel["vorspann"]):
        treffer = {}
        for spiel in kuenftig:
            if nennt(text, spiel):
                treffer.setdefault(spiel["gegner"], []).append(spiel)
        if treffer:
            break
    else:
        return []
    genannte_tage = {datum_aus(m, bezug) for m in DATUM.finditer(artikel["vorspann"] + " " + artikel["text"])}
    gewaehlt = []
    for spiele in treffer.values():
        # Hin- und Rückspiel: das Spiel nehmen, dessen Datum im Text steht, sonst das nächste.
        passend = [s for s in spiele if datetime.fromisoformat(s["anpfiff"]).date() in genannte_tage]
        gewaehlt.append((passend or spiele)[0])
    return gewaehlt


def verkaufsstarts(artikel, spielplan, heute):
    """Gibt [{spiel_id, phase, start, status, uhrzeit_bestaetigt}] für einen Artikel zurück."""
    bezug = artikel["veroeffentlicht"] or heute
    spiele = finde_spiele(artikel, spielplan, bezug)
    if not spiele:
        return []
    volltext = artikel["vorspann"] + " . " + artikel["text"]
    kandidaten = finde_kandidaten(volltext, bezug)
    anpfiffe = {datetime.fromisoformat(s["anpfiff"]).replace(tzinfo=None) for s in spielplan}
    ergebnis = []
    for spiel in spiele:
        anpfiff = datetime.fromisoformat(spiel["anpfiff"])
        andere = [s for s in spiele if s is not spiel]
        phasen = {}
        for k in kandidaten:
            if k["tag"] >= anpfiff.date() or (k["zeit"] and datetime.combine(k["tag"], k["zeit"]) in anpfiffe):
                continue  # das ist ein Spieltermin, kein Verkaufsstart
            if any(nennt(k["satz"], a) for a in andere) and not nennt(k["satz"], spiel):
                continue  # der Satz gilt nur für ein anderes Spiel des Artikels
            phasen.setdefault(k["phase"], []).append(k)
        # Angaben mit Uhrzeit sind am genauesten, danach zählt der früheste Tag.
        beste = {p: min(ks, key=lambda k: (k["zeit"] is None, k["tag"])) for p, ks in phasen.items()}
        ohne_phase = beste.pop("start", None)
        if ohne_phase and MITGLIEDER in beste:
            # "beginnt am 5. August, um 10 Uhr" ergänzt eine fehlende Uhrzeit vom selben Tag.
            if ohne_phase["tag"] == beste[MITGLIEDER]["tag"] and ohne_phase["zeit"]:
                beste[MITGLIEDER] = ohne_phase
        elif ohne_phase:
            if all(ohne_phase["tag"] < k["tag"] for k in beste.values()):
                beste[MITGLIEDER] = ohne_phase  # der erste Verkaufstag gehört immer den Mitgliedern
        for phase, k in beste.items():
            ergebnis.append({
                "spiel_id": spiel["id"],
                "phase": phase,
                "start": datetime.combine(k["tag"], k["zeit"] or STANDARD_UHRZEIT, BERLIN).isoformat(),
                "status": "bestätigt",
                "uhrzeit_bestaetigt": k["zeit"] is not None,
            })
        # Nur Vorverkauf genannt: freien Verkauf nach dem üblichen Muster (+2 Tage) schätzen.
        kein_freier = re.search(r"kein\w*\s+freie", volltext, re.I)
        if set(beste) == {MITGLIEDER} and not kein_freier:
            k = beste[MITGLIEDER]
            tag = k["tag"] + timedelta(days=2)
            if tag < anpfiff.date():
                ergebnis.append({
                    "spiel_id": spiel["id"],
                    "phase": FREI,
                    "start": datetime.combine(tag, k["zeit"] or STANDARD_UHRZEIT, BERLIN).isoformat(),
                    "status": "berechnet",
                    "uhrzeit_bestaetigt": False,
                })
    return ergebnis


def schaetze_starts(spiel, jetzt, tage_vorher):
    """Fallback ohne Artikel: Mitglieder an einem Mittwoch 10 Uhr, freier Verkauf zwei Tage später."""
    anpfiff = datetime.fromisoformat(spiel["anpfiff"]).astimezone(BERLIN)
    tag = anpfiff.date() - timedelta(days=tage_vorher)
    tag += timedelta(days=(2 - tag.weekday() + 3) % 7 - 3)  # nächstgelegener Mittwoch
    # Schätzung verstrichen, aber noch nichts angekündigt: auf den nächsten Mittwoch schieben.
    while datetime.combine(tag, STANDARD_UHRZEIT, BERLIN) <= jetzt:
        tag += timedelta(days=7)
    ergebnis = []
    for phase, versatz in ((MITGLIEDER, 0), (FREI, 2)):
        start = datetime.combine(tag + timedelta(days=versatz), STANDARD_UHRZEIT, BERLIN)
        if start.date() < anpfiff.date():
            ergebnis.append({
                "spiel_id": spiel["id"], "phase": phase, "start": start.isoformat(),
                "status": "berechnet", "uhrzeit_bestaetigt": False,
            })
    return ergebnis
