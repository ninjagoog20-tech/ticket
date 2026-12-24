"""Holt Daten aus dem Internet: hannover96.de und OpenLigaDB."""

import logging
import re
import time
from datetime import datetime
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

from parser import BERLIN, artikel_links

log = logging.getLogger("ticketalarm")

BASIS = "https://www.hannover96.de"
VORVERKAUF = BASIS + "/tickets/vorverkaufsstarts"
NEWS = BASIS + "/newscenter/news"
OPENLIGA = "https://api.openligadb.de/getmatchdata"
USER_AGENT = "h96-ticketalarm/1.0 (privates, nicht-kommerzielles Hobbyprojekt)"
PAUSE = 1.5  # Sekunden zwischen zwei Abrufen bei hannover96.de

# Kürzel bei OpenLigaDB. Steigt 96 auf oder ab, hier und in config.yml anpassen (z. B. "bl1").
LIGEN = {"2. Bundesliga": "bl2", "DFB-Pokal": "dfb"}

TICKET_ARTIKEL = re.compile(r"ticket|vorverkauf|freie\w* verkauf|verkaufsphase", re.I)
KEIN_SPIEL = re.compile(
    r"dauerkarte|stadionsingen|kurznachrichten|l(ü|ue)ttjes|frauen|u23|u19|gewinnspiel|stadionbesuch|spotlight",
    re.I,
)


class Webseite:
    """Höflicher Zugriff auf hannover96.de: robots.txt, Pausen, eigener User-Agent."""

    def __init__(self):
        self.sitzung = requests.Session()
        self.sitzung.headers["User-Agent"] = USER_AGENT
        self.letzter_abruf = 0.0
        self.robots = RobotFileParser()
        antwort = self._hole(BASIS + "/robots.txt")
        if antwort.status_code < 400:
            self.robots.parse(antwort.text.splitlines())
        elif antwort.status_code < 500:
            self.robots.allow_all = True  # keine robots.txt vorhanden = keine Einschränkung
            self.robots.modified()
        else:
            antwort.raise_for_status()

    def _hole(self, url, **kw):
        time.sleep(max(0.0, self.letzter_abruf + PAUSE - time.monotonic()))
        try:
            return self.sitzung.get(url, timeout=20, **kw)
        finally:
            self.letzter_abruf = time.monotonic()

    def html(self, url, **kw):
        if not self.robots.can_fetch(USER_AGENT, url):
            raise PermissionError(f"robots.txt verbietet {url}")
        antwort = self._hole(url, **kw)
        antwort.raise_for_status()
        antwort.encoding = "utf-8"
        return antwort.text


def ist_ticketartikel(url, titel):
    text = titel + " " + url.rsplit("/", 1)[-1].replace("-", " ")
    return bool(TICKET_ARTIKEL.search(text)) and not KEIN_SPIEL.search(text)


def finde_ticketartikel(web, erster_lauf):
    """Sucht Ticket-Artikel. Gibt ({url: titel}, Anzahl erfolgreicher Quellen) zurück."""
    links, erfolge = {}, 0

    def quelle(name, laden):
        nonlocal erfolge
        try:
            neu = laden()
        except (requests.RequestException, PermissionError, ValueError) as fehler:
            log.error("Quelle '%s' nicht lesbar: %s", name, fehler)
            return
        passend = {u: t for u, t in neu.items() if ist_ticketartikel(u, t)}
        log.info("Quelle '%s': %d Links, davon %d Ticket-Artikel", name, len(neu), len(passend))
        links.update(passend)
        erfolge += 1

    quelle("Vorverkaufsstarts", lambda: artikel_links(web.html(VORVERKAUF)))

    # Das Newscenter lädt seine Liste über ein Suchformular nach. Wir nutzen dieselbe Adresse.
    such_adresse = None

    def newscenter():
        nonlocal such_adresse
        html = web.html(NEWS)
        formular = BeautifulSoup(html, "html.parser").select_one("#a20_newscenter_search_field_form")
        such_adresse = formular and formular.get("action")
        return artikel_links(html)

    quelle("Newscenter", newscenter)
    if not such_adresse:
        log.warning("Suchformular im Newscenter nicht gefunden. Hat sich die Seite geändert?")
        return links, erfolge

    def suche(begriff, versatz):
        feld = "tx_a20ajaxnewscenter_search"
        return artikel_links(web.html(BASIS + such_adresse, params={
            f"{feld}[offset]": versatz, f"{feld}[categoryId]": 0, f"{feld}[searchQuery]": begriff,
        }))

    quelle("Neueste News", lambda: suche("", 0))
    # Beim allerersten Lauf weiter zurückblättern, um laufende Verkäufe zu kennen.
    for versatz in (0, 6, 12) if erster_lauf else (0,):
        quelle(f"Suche 'Ticketverkauf' ab {versatz}", lambda v=versatz: suche("Ticketverkauf", v))
    return links, erfolge


def hole_spielplan(jetzt):
    """Alle Spiele von Hannover 96 in der laufenden Saison. Wirft bei Fehlern eine Ausnahme."""
    saison = jetzt.year if jetzt.month >= 7 else jetzt.year - 1
    spiele = []
    for wettbewerb, kuerzel in LIGEN.items():
        antwort = requests.get(
            f"{OPENLIGA}/{kuerzel}/{saison}/Hannover", timeout=20, headers={"User-Agent": USER_AGENT}
        )
        antwort.raise_for_status()
        for m in antwort.json():
            daheim = m["team1"]["teamName"] == "Hannover 96"
            if not daheim and m["team2"]["teamName"] != "Hannover 96":
                continue
            gegner = m["team2"] if daheim else m["team1"]
            anpfiff = datetime.fromisoformat(m["matchDateTimeUTC"].replace("Z", "+00:00"))
            spiele.append({
                "id": str(m["matchID"]),
                "anpfiff": anpfiff.astimezone(BERLIN).isoformat(),
                "heim": daheim,
                "gegner": gegner["teamName"],
                "gegner_kurz": gegner.get("shortName") or gegner["teamName"],
                "wettbewerb": wettbewerb,
                "runde": m["group"]["groupName"],
            })
    if not spiele:
        raise ValueError(f"OpenLigaDB kennt keine Spiele von Hannover 96 für {saison}")
    return sorted(spiele, key=lambda s: s["anpfiff"])
