"""Ticketalarm für Hannover 96: Termine lesen, speichern und melden.

Aufruf:
    python scraper/main.py                 normaler Lauf (fragt 96 nur ab, wenn das Intervall um ist)
    python scraper/main.py --sofort        fragt auf jeden Fall ab
    python scraper/main.py --test-push     schickt zusätzlich eine Testnachricht
"""

import argparse
import json
import logging
import os
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path

import requests
import yaml

from benachrichtigung import Ntfy, erinnere, melde_neue, melde_unklare, passt, ruhe_ende
from parser import BERLIN, lies_artikel, schaetze_starts, verkaufsstarts
from quellen import VORVERKAUF, Webseite, finde_ticketartikel, hole_spielplan

log = logging.getLogger("ticketalarm")
ORDNER = Path(__file__).resolve().parent.parent
CONFIG, STATE, TERMINE = ORDNER / "config.yml", ORDNER / "state.json", ORDNER / "docs" / "termine.json"

MAX_ARTIKEL = 10                       # Obergrenze an Artikel-Abrufen pro Lauf
ARTIKEL_ERNEUT = timedelta(hours=6)    # Artikel mit offenen Terminen auf Änderungen prüfen
SPIELPLAN_ERNEUT = timedelta(hours=12)


# ---------- Dateien ----------

def lade_json(pfad, ersatz):
    try:
        return json.loads(pfad.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return ersatz
    except ValueError:
        log.error("%s ist beschädigt und wird neu angelegt.", pfad.name)
        return ersatz


def speichere_json(pfad, daten):
    """Schreibt nur bei Änderungen, damit im Repo keine leeren Commits entstehen."""
    neu = json.dumps(daten, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    if not pfad.exists() or pfad.read_text(encoding="utf-8") != neu:
        vorlaeufig = pfad.with_suffix(".tmp")
        vorlaeufig.write_text(neu, encoding="utf-8", newline="\n")
        vorlaeufig.replace(pfad)


# ---------- Einstellungen ----------

def schalter(wert, name):
    """Versteht true/false und auch an/aus oder ja/nein."""
    if isinstance(wert, bool):
        return wert
    text = str(wert).strip().lower()
    if text in ("an", "ja", "on", "true"):
        return True
    if text in ("aus", "nein", "off", "false"):
        return False
    raise ValueError(f"'{name}' muss true oder false sein, nicht '{wert}'")


def uhrzeit(wert, name):
    if isinstance(wert, int):  # YAML liest 23:00 ohne Anführungszeichen als Zahl 1380
        wert = f"{wert // 60:02d}:{wert % 60:02d}"
    try:
        return datetime.strptime(str(wert).strip(), "%H:%M").time()
    except ValueError:
        raise ValueError(f"'{name}' muss eine Uhrzeit wie \"23:00\" sein, nicht '{wert}'") from None


def lade_config(pfad=CONFIG):
    roh = yaml.safe_load(pfad.read_text(encoding="utf-8")) or {}
    phasen, wettbewerbe = roh.get("phasen") or {}, roh.get("wettbewerbe") or {}
    gegner, ruhe = roh.get("gegner") or {}, roh.get("ruhezeiten") or {}
    modus = str(gegner.get("modus", "alle")).lower()
    if modus not in ("alle", "nur", "ausser"):
        raise ValueError(f"'gegner: modus' muss alle, nur oder ausser sein, nicht '{modus}'")
    vorwarnzeiten = roh.get("vorwarnzeiten")
    vorwarnzeiten = [1440, 60, 15] if vorwarnzeiten is None else vorwarnzeiten
    if not isinstance(vorwarnzeiten, list) or not all(type(v) is int and v > 0 for v in vorwarnzeiten):
        raise ValueError("'vorwarnzeiten' muss eine Liste ganzer Zahlen sein, z. B. [1440, 60, 15]")
    schaetzung = roh.get("schaetzung") or {}
    return {
        "heimspiele": schalter(roh.get("heimspiele", True), "heimspiele"),
        "auswaertsspiele": schalter(roh.get("auswaertsspiele", True), "auswaertsspiele"),
        "phasen": {p: schalter(phasen.get(p, True), p)
                   for p in ("mitglieder", "heimspielbesucher", "freier_verkauf")},
        "wettbewerbe": {w: schalter(wettbewerbe.get(w, True), w) for w in ("2. Bundesliga", "DFB-Pokal")},
        "gegner": {"modus": modus, "liste": [str(g) for g in gegner.get("liste") or []]},
        "vorwarnzeiten": vorwarnzeiten,
        "ruhezeiten": {
            "aktiv": schalter(ruhe.get("aktiv", True), "ruhezeiten: aktiv"),
            "von": uhrzeit(ruhe.get("von", "23:00"), "ruhezeiten: von"),
            "bis": uhrzeit(ruhe.get("bis", "07:00"), "ruhezeiten: bis"),
        },
        "berechnete_termine_melden": schalter(
            roh.get("berechnete_termine_melden", False), "berechnete_termine_melden"),
        "abruf_intervall_minuten": max(10, int(roh.get("abruf_intervall_minuten", 30))),
        "schaetzung": {
            "tage_heim": int(schaetzung.get("tage_heim", 31)),
            "tage_auswaerts": int(schaetzung.get("tage_auswaerts", 21)),
            "tage_voraus": int(schaetzung.get("tage_voraus", 60)),
        },
    }


# ---------- Abruf ----------

def aktualisiere_spielplan(state, jetzt):
    plan = state["spielplan"]
    if plan.get("spiele") and jetzt - datetime.fromisoformat(plan["stand"]) < SPIELPLAN_ERNEUT:
        return
    try:
        state["spielplan"] = {"stand": jetzt.isoformat(), "spiele": hole_spielplan(jetzt)}
        log.info("Spielplan geladen: %d Spiele", len(state["spielplan"]["spiele"]))
    except (requests.RequestException, ValueError, KeyError, TypeError) as fehler:
        log.error("Spielplan nicht ladbar, nutze den gespeicherten: %s", fehler)


def muss_gelesen_werden(artikel, titel, jetzt):
    if artikel is None:
        return True
    if titel and artikel["titel_in_liste"] and titel != artikel["titel_in_liste"]:
        return True  # 96 ändert die Überschrift, wenn sich etwas tut
    if jetzt - datetime.fromisoformat(artikel["geprueft"]) < ARTIKEL_ERNEUT:
        return False
    if any(datetime.fromisoformat(t["start"]) > jetzt for t in artikel["termine"]):
        return True
    gefunden = datetime.fromisoformat(artikel["gefunden"])
    return not artikel["termine"] and jetzt - gefunden < timedelta(days=3)


def aktualisiere_artikel(state, web, jetzt):
    """Liest neue und offene Ticket-Artikel. True, wenn mindestens eine Quelle erreichbar war."""
    if not state["spielplan"].get("spiele"):
        log.error("Ohne Spielplan lassen sich Artikel nicht zuordnen. Neuer Versuch beim nächsten Abruf.")
        return False
    artikel = state["artikel"]
    links, erfolge = finde_ticketartikel(web, erster_lauf=not artikel)
    offen = {u: "" for u in artikel if u not in links}
    faellig = [(u, t) for u, t in {**links, **offen}.items() if muss_gelesen_werden(artikel.get(u), t, jetzt)]
    for url, titel in faellig[:MAX_ARTIKEL]:
        alt = artikel.get(url, {})
        try:
            inhalt = lies_artikel(web.html(url))
            if inhalt is None:
                raise ValueError("Aufbau der Artikelseite nicht erkannt")
            termine = verkaufsstarts(inhalt, state["spielplan"].get("spiele", []), jetzt.date())
        except Exception as fehler:  # noqa: BLE001 - ein kaputter Artikel darf die übrigen nicht aufhalten
            log.error("Artikel nicht lesbar: %s (%s)", url, fehler)
            continue
        if not termine and alt.get("termine"):
            log.warning("Artikel enthält keine Termine mehr, behalte die alten: %s", url)
            termine = alt["termine"]
        log.info("Artikel gelesen: %s -> %d Termine", inhalt["titel"], len(termine))
        datum = inhalt["veroeffentlicht"] or jetzt.date()
        hinweis = alt.get("hinweis")
        if not termine:
            log.warning("Kein Verkaufsstart erkannt, bitte selbst ansehen: %s", url)
            if not hinweis and jetzt.date() - datum <= timedelta(days=3):
                hinweis = "offen"  # wird als Push gemeldet, damit kein Verkauf untergeht
        artikel[url] = {
            "titel": inhalt["titel"],
            "titel_in_liste": titel or alt.get("titel_in_liste", ""),
            "veroeffentlicht": datum.isoformat(),
            "gefunden": alt.get("gefunden", jetzt.isoformat()),
            "geprueft": jetzt.isoformat(),
            "termine": termine,
            "hinweis": hinweis,
        }
    return erfolge > 0


# ---------- Termine zusammenstellen ----------

def baue_termine(state, cfg, jetzt):
    """Führt Artikel und Schätzungen zu einer sortierten Liste zusammen."""
    spiele = {s["id"]: s for s in state["spielplan"].get("spiele", [])
              if datetime.fromisoformat(s["anpfiff"]) > jetzt}
    gefunden = {}  # (spiel, phase) -> Termin; neuere Artikel überschreiben ältere
    for url, a in sorted(state["artikel"].items(), key=lambda x: (x[1]["veroeffentlicht"], x[1]["gefunden"])):
        for t in a["termine"]:
            schluessel = (t["spiel_id"], t["phase"])
            # Eine Schätzung verdrängt nie einen bestätigten Termin.
            if t["status"] == "bestätigt" or gefunden.get(schluessel, {}).get("status") != "bestätigt":
                gefunden[schluessel] = {**t, "url": url}
    bekannt = {spiel_id for spiel_id, _ in gefunden}
    grenze = jetzt + timedelta(days=cfg["schaetzung"]["tage_voraus"])
    for s in spiele.values():
        if s["id"] not in bekannt and datetime.fromisoformat(s["anpfiff"]) <= grenze:
            tage = cfg["schaetzung"]["tage_heim" if s["heim"] else "tage_auswaerts"]
            for t in schaetze_starts(s, jetzt, tage):
                gefunden[(s["id"], t["phase"])] = {**t, "url": VORVERKAUF}
    termine = []
    for (spiel_id, phase), t in gefunden.items():
        # Gerade gestartete Verkäufe bleiben einen Tag drin, damit die Webseite "läuft" zeigen kann.
        if spiel_id in spiele and datetime.fromisoformat(t["start"]) > jetzt - timedelta(days=1):
            s = spiele[spiel_id]
            termine.append({
                "id": f"{spiel_id}-{phase}", "phase": phase, "start": t["start"], "status": t["status"],
                "uhrzeit_bestaetigt": t["uhrzeit_bestaetigt"], "url": t["url"],
                **{k: s[k] for k in ("gegner", "gegner_kurz", "heim", "wettbewerb", "runde", "anpfiff")},
            })
    return sorted(termine, key=lambda t: (t["start"], t["id"]))


def raeume_auf(state, jetzt):
    """Entfernt alte Einträge, damit state.json klein bleibt."""
    alt = (jetzt - timedelta(days=30)).isoformat()
    state["erinnerungen"] = {k: v for k, v in state["erinnerungen"].items()
                             if datetime.fromisoformat(v["um"]) > datetime.fromisoformat(alt)}
    state["gemeldet"] = {k: v for k, v in state["gemeldet"].items()
                         if datetime.fromisoformat(v) > datetime.fromisoformat(alt)}
    grenze = (jetzt.date() - timedelta(days=200)).isoformat()
    state["artikel"] = {u: a for u, a in state["artikel"].items() if a["veroeffentlicht"] > grenze}


# ---------- Ablauf ----------

def lauf(cfg, state, ntfy, jetzt, sofort=False, web_fabrik=Webseite):
    """Ein kompletter Durchgang. Gibt die aktuelle Terminliste zurück."""
    letzter = state.get("letzter_abruf")
    # 2 Minuten Toleranz, sonst rutscht der Abruf wegen Sekundenabweichungen einen Lauf weiter.
    abstand = timedelta(minutes=cfg["abruf_intervall_minuten"] - 2)
    faellig = not letzter or jetzt - datetime.fromisoformat(letzter) >= abstand
    nachts = ruhe_ende(jetzt, cfg["ruhezeiten"]) is not None
    if sofort or (faellig and not nachts):
        aktualisiere_spielplan(state, jetzt)
        try:
            if aktualisiere_artikel(state, web_fabrik(), jetzt):
                state["letzter_erfolg"] = jetzt.isoformat()
        except requests.RequestException as fehler:
            log.error("hannover96.de nicht erreichbar: %s", fehler)
        state["letzter_abruf"] = jetzt.isoformat()
    else:
        log.info("Kein Abruf nötig (%s).", "Ruhezeit" if nachts else f"letzter Abruf {letzter}")

    termine = baue_termine(state, cfg, jetzt)
    aktiv = [t for t in termine if passt(t, cfg) and datetime.fromisoformat(t["start"]) > jetzt]
    log.info("%d Termine, davon %d kommend und passend zu config.yml", len(termine), len(aktiv))
    if ntfy:
        neu = []
        if not nachts:
            neu = melde_neue(aktiv, state["gemeldet"], ntfy)
            melde_unklare(state["artikel"], ntfy)
        erinnere(aktiv, cfg, state["erinnerungen"], ntfy, jetzt, neu)
    else:
        log.warning("Secret NTFY_TOPIC fehlt, es werden keine Nachrichten gesendet.")
    raeume_auf(state, jetzt)
    return termine


def fuer_webseite(termine, state, cfg):
    spiele = state["spielplan"].get("spiele", [])
    return {
        "stand": state.get("letzter_erfolg"),
        "termine": termine,
        "gegner": sorted({s["gegner"] for s in spiele}),
        # Vorgabe für die Schalter der Webseite, damit sie zu den Push-Nachrichten passen
        "push": {k: cfg[k] for k in
                 ("heimspiele", "auswaertsspiele", "phasen", "wettbewerbe", "gegner", "berechnete_termine_melden")},
    }


def main():
    argumente = argparse.ArgumentParser(description="Ticketalarm für Hannover 96")
    argumente.add_argument("--sofort", action="store_true", help="auch vor Ablauf des Intervalls abrufen")
    argumente.add_argument("--test-push", action="store_true", help="eine Testnachricht senden")
    opt = argumente.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    if os.environ.get("GITHUB_ACTIONS"):  # Warnungen und Fehler auf der Übersichtsseite des Laufs zeigen
        logging.addLevelName(logging.WARNING, "::warning::")
        logging.addLevelName(logging.ERROR, "::error::")
    logging.basicConfig(level=logging.INFO, stream=sys.stdout, format="%(levelname)-7s %(message)s")

    try:
        cfg = lade_config()
    except (OSError, ValueError, TypeError, yaml.YAMLError) as fehler:
        log.error("config.yml ist fehlerhaft: %s", fehler)
        return 1
    thema = os.environ.get("NTFY_TOPIC", "").strip()
    ntfy = Ntfy(thema, os.environ.get("NTFY_TOKEN", "").strip()) if thema else None

    state = {"spielplan": {}, "artikel": {}, "gemeldet": {}, "erinnerungen": {}, **lade_json(STATE, {})}
    try:
        termine = lauf(cfg, state, ntfy, datetime.now(BERLIN), opt.sofort)
        speichere_json(TERMINE, fuer_webseite(termine, state, cfg))
    finally:
        speichere_json(STATE, state)  # auch bei Fehlern, sonst würde doppelt gemeldet

    for t in termine:
        log.info("  %s | %-17s | %-10s | %s %s", t["start"][:16], t["phase"], t["status"],
                 "Heim    " if t["heim"] else "Auswärts", t["gegner"])
    if opt.test_push:
        if not ntfy or not ntfy.sende("Test: Ticketalarm funktioniert",
                                      "Diese Nachricht kommt von deinem Hannover-96-Ticketalarm."):
            log.error("Testnachricht konnte nicht gesendet werden.")
            return 1
        log.info("Testnachricht gesendet.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
