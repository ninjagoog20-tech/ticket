"""Entscheidet, welche Push-Nachrichten fällig sind, und sendet sie über ntfy.

Erinnerungen übergeben wir bis zu 12 Stunden im Voraus an ntfy, mit fester
Zustellzeit. So kommen sie pünktlich, auch wenn GitHub den Zeitplan verzögert.
"""

import hashlib
import logging
from datetime import date, datetime, timedelta

import requests

from parser import BERLIN, WOCHENTAGE

log = logging.getLogger("ticketalarm")

SHOP = "https://www.ticket-onlineshop.com/ols/h96/"
VORPLANEN = timedelta(hours=12)
PHASEN = {
    "mitglieder": "Mitglieder-Vorverkauf",
    "heimspielbesucher": "Fans mit Heimspielbesuch",
    "freier_verkauf": "Freier Verkauf",
}


class Ntfy:
    def __init__(self, thema, token="", server="https://ntfy.sh"):
        self.thema, self.server = thema, server
        self.kopf = {"Authorization": f"Bearer {token}"} if token else {}

    def sende(self, titel, text, link=SHOP, prioritaet=4, kennung=None, um=None):
        """Sendet sofort oder, mit 'um', zu einem festen Zeitpunkt. True bei Erfolg."""
        daten = {
            "topic": self.thema, "title": titel, "message": text, "tags": ["ticket"],
            "priority": prioritaet, "click": link,
            "actions": [{"action": "view", "label": "Zum Ticketshop", "url": SHOP}],
        }
        if kennung:
            daten["sequence_id"] = kennung
        if um:
            daten["delay"] = str(int(um.timestamp()))
        return self._anfrage("POST", self.server, json=daten)

    def storniere(self, kennung):
        return self._anfrage("DELETE", f"{self.server}/{self.thema}/{kennung}")

    def _anfrage(self, methode, url, **kw):
        try:
            antwort = requests.request(methode, url, headers=self.kopf, timeout=20, **kw)
        except requests.RequestException as fehler:
            # Nur den Fehlertyp loggen: Die Meldung könnte das geheime Thema enthalten.
            log.error("ntfy nicht erreichbar (%s). Nächster Versuch beim nächsten Lauf.", type(fehler).__name__)
            return False
        if antwort.status_code >= 400:
            log.error("ntfy meldet Fehler %s. Nächster Versuch beim nächsten Lauf.", antwort.status_code)
            return False
        return True


# ---------- Filter und Ruhezeiten ----------

def passt(termin, cfg):
    """Entspricht der Termin den Einstellungen aus config.yml?"""
    if not cfg["heimspiele" if termin["heim"] else "auswaertsspiele"]:
        return False
    if not cfg["phasen"].get(termin["phase"]) or not cfg["wettbewerbe"].get(termin["wettbewerb"]):
        return False
    modus, liste = cfg["gegner"]["modus"], cfg["gegner"]["liste"]
    genannt = any(name.lower() in termin["gegner"].lower() for name in liste)
    return modus == "alle" or (modus == "nur") == genannt


def ruhe_ende(zeitpunkt, ruhe):
    """Ende der Ruhezeit, falls der Zeitpunkt hineinfällt, sonst None."""
    if not ruhe["aktiv"] or ruhe["von"] == ruhe["bis"]:
        return None
    lokal = zeitpunkt.astimezone(BERLIN)
    uhr = lokal.time()
    ueber_nacht = ruhe["von"] > ruhe["bis"]
    drin = (uhr >= ruhe["von"] or uhr < ruhe["bis"]) if ueber_nacht else ruhe["von"] <= uhr < ruhe["bis"]
    if not drin:
        return None
    tag = lokal.date() + timedelta(days=1 if ueber_nacht and uhr >= ruhe["von"] else 0)
    return datetime.combine(tag, ruhe["bis"], BERLIN)


# ---------- Texte ----------

def spielname(t):
    return f"Hannover 96 – {t['gegner']}" if t["heim"] else f"{t['gegner']} – Hannover 96"


def zeit_text(t):
    d = datetime.fromisoformat(t["start"]).astimezone(BERLIN)
    text = f"{WOCHENTAGE[d.weekday()].capitalize()}, {d:%d.%m.%Y}, {d:%H:%M} Uhr"
    if t["status"] == "berechnet":
        return text + " (nur geschätzt)"
    return text if t["uhrzeit_bestaetigt"] else text + " (Uhrzeit nicht genannt, 10 Uhr ist üblich)"


def dauer_text(minuten):
    if minuten < 1:
        return "jetzt"
    if minuten % 60:
        if minuten > 120:
            return f"in {round(minuten / 60)} Stunden"
        return "in 1 Minute" if minuten == 1 else f"in {minuten} Minuten"
    stunden = minuten // 60
    return "in 1 Stunde" if stunden == 1 else f"in {stunden} Stunden"


# ---------- Sofortmeldungen ----------

def melde_neue(termine, gemeldet, ntfy):
    """Meldet neu angekündigte oder verschobene Verkaufsstarts. Gibt die gemeldeten Termine zurück."""
    artikel = {}
    for t in termine:
        if t["status"] == "bestätigt" and gemeldet.get(t["id"]) != t["start"]:
            artikel.setdefault(t["url"], []).append(t)
    erledigt = []
    for url, neue in artikel.items():
        geaendert = any(t["id"] in gemeldet for t in neue)
        namen = list(dict.fromkeys(t["gegner_kurz"] for t in neue))
        titel = ("Verkaufsstart geändert: " if geaendert else "Neuer Verkaufsstart: ") + " und ".join(namen)
        zeilen = []
        for spiel in dict.fromkeys(spielname(t) for t in neue):
            zeilen.append(spiel)
            zeilen += [f"• {PHASEN[t['phase']]}: {zeit_text(t)}" for t in neue if spielname(t) == spiel]
        if ntfy.sende(titel, "\n".join(zeilen) + f"\n\nTickets: {SHOP}", link=url):
            log.info("Gemeldet: %s", titel)
            for t in neue:
                gemeldet[t["id"]] = t["start"]
            erledigt += neue
    return erledigt


def melde_unklare(artikel, gemeldet, ntfy, jetzt):
    """Weist einmalig auf Ticket-Artikel hin, aus denen kein Termin gelesen werden konnte."""
    for url, a in artikel.items():
        alter = jetzt.date() - date.fromisoformat(a["veroeffentlicht"])
        if a["termine"] or alter > timedelta(days=3) or f"hinweis|{url}" in gemeldet:
            continue
        if ntfy.sende(
            "Ticket-Meldung bitte selbst ansehen",
            f"{a['titel']}\n\nDaraus konnte kein Verkaufsstart gelesen werden.", link=url, prioritaet=3,
        ):
            gemeldet[f"hinweis|{url}"] = jetzt.isoformat()


# ---------- Erinnerungen ----------

def plane(termine, cfg, jetzt):
    """Berechnet alle Erinnerungen: {schluessel: {um, start, titel, text}}."""
    gruppen = {}  # Gleiche Phase zur gleichen Zeit (z. B. zwei Heimspiele) = eine Nachricht
    for t in termine:
        if t["status"] == "bestätigt" or cfg["berechnete_termine_melden"]:
            gruppen.setdefault((t["phase"], t["start"]), []).append(t)
    plan = {}
    for (phase, start_text), gruppe in gruppen.items():
        start = datetime.fromisoformat(start_text)
        zeiten = {}
        for vorlauf in sorted(cfg["vorwarnzeiten"], reverse=True):
            um = start - timedelta(minutes=vorlauf)
            um = ruhe_ende(um, cfg["ruhezeiten"]) or um
            if um < start:  # sonst läge die Erinnerung nach dem Start
                zeiten[um] = vorlauf  # gleiche Zeit nach Verschiebung: nur einmal senden
        for um, vorlauf in zeiten.items():
            plan[f"{phase}|{start_text}|{vorlauf}"] = {
                "um": um, "start": start, "gruppe": gruppe, "phase": phase,
            }
    return plan


def nachricht(eintrag, um):
    minuten = round((eintrag["start"] - um).total_seconds() / 60)
    geschaetzt = eintrag["gruppe"][0]["status"] == "berechnet"
    titel = f"{'Geschätzt: ' if geschaetzt else ''}{PHASEN[eintrag['phase']]} startet {dauer_text(minuten)}"
    spiele = "\n".join(spielname(t) for t in eintrag["gruppe"])
    return titel, f"{spiele}\n{zeit_text(eintrag['gruppe'][0])}\n\nTickets: {SHOP}"


def erinnere(termine, cfg, erinnerungen, ntfy, jetzt, gerade_gemeldet):
    """Gleicht geplante Erinnerungen mit dem ab, was schon an ntfy übergeben wurde."""
    plan = plane(termine, cfg, jetzt)

    # 1. Übergebene Erinnerungen zurückziehen, die nicht mehr stimmen (Termin oder Einstellung geändert).
    for schluessel, alt in list(erinnerungen.items()):
        if schluessel not in plan and datetime.fromisoformat(alt["um"]) > jetzt:
            if ntfy.storniere(alt["kennung"]):
                log.info("Erinnerung zurückgezogen: %s", schluessel)
                del erinnerungen[schluessel]

    # 2. Kommende Erinnerungen mit fester Zustellzeit übergeben.
    verpasst = {}
    for schluessel, e in plan.items():
        if e["start"] <= jetzt or e["um"] > jetzt + VORPLANEN:
            continue
        # ntfy verlangt mindestens 10 Sekunden Vorlauf; was knapper ist, gilt als verpasst.
        if e["um"] <= jetzt + timedelta(seconds=30):
            if schluessel not in erinnerungen:
                verpasst.setdefault((e["phase"], e["start"]), []).append((schluessel, e))
            continue
        titel, text = nachricht(e, e["um"])
        pruefsumme = hashlib.sha256(f"{e['um']}{titel}{text}".encode()).hexdigest()[:12]
        if erinnerungen.get(schluessel, {}).get("pruefsumme") == pruefsumme:
            continue
        kennung = "h96-" + hashlib.sha256(schluessel.encode()).hexdigest()[:16]
        # Gleiche Kennung ersetzt bei ntfy eine ältere Fassung.
        if ntfy.sende(titel, text, prioritaet=5, kennung=kennung, um=e["um"]):
            log.info("Erinnerung geplant für %s: %s", e["um"].astimezone(BERLIN).strftime("%d.%m. %H:%M"), schluessel)
            erinnerungen[schluessel] = {"um": e["um"].isoformat(), "kennung": kennung, "pruefsumme": pruefsumme}

    # 3. Verpasste Erinnerungen: höchstens eine nachholen, und nur außerhalb der Ruhezeit.
    if ruhe_ende(jetzt, cfg["ruhezeiten"]):
        return
    frisch = {(t["phase"], datetime.fromisoformat(t["start"])) for t in gerade_gemeldet}
    for gruppe, eintraege in verpasst.items():
        # Wurde der Start gerade erst gemeldet, wäre eine zweite Nachricht doppelt.
        if gruppe in frisch or ntfy.sende(*nachricht(eintraege[0][1], jetzt), prioritaet=5):
            for schluessel, _ in eintraege:
                erinnerungen[schluessel] = {"um": jetzt.isoformat(), "kennung": "", "pruefsumme": ""}
