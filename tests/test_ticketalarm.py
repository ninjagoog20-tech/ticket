"""Tests ohne Internet. Start: python -m unittest discover tests"""

import copy
import logging
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

ORDNER = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ORDNER / "scraper"))

import main  # noqa: E402
from benachrichtigung import passt  # noqa: E402
from parser import BERLIN, lies_artikel, schaetze_starts, verkaufsstarts  # noqa: E402
from quellen import ist_ticketartikel  # noqa: E402

logging.disable(logging.CRITICAL)


def spiel(id, gegner, kurz, anpfiff, heim=True, wettbewerb="2. Bundesliga"):
    return {"id": id, "gegner": gegner, "gegner_kurz": kurz, "heim": heim, "wettbewerb": wettbewerb,
            "runde": "1. Spieltag", "anpfiff": datetime.fromisoformat(anpfiff).replace(tzinfo=BERLIN).isoformat()}


PLAN = [
    spiel("1", "FC St. Pauli", "St. Pauli", "2026-10-17T20:30"),
    spiel("2", "Dynamo Dresden", "Dresden", "2026-11-01T13:30"),
    spiel("3", "Energie Cottbus", "Cottbus", "2027-01-23T13:00"),
    spiel("4", "FC St. Pauli", "St. Pauli", "2027-03-07T13:30", heim=False),
]


def seite(titel, *absaetze, datum="14.09.2026"):
    return (f'<html><head><meta property="og:title" content="{titel}"></head><body>'
            f'<div class="news-detail-content"><time datetime="{datum}"></time><div class="text-readability">'
            f'<h1>{titel}</h1>{"".join(f"<p>{a}</p>" for a in absaetze)}</div></div></body></html>')


def starts(titel, *absaetze, datum="14.09.2026"):
    gelesen = verkaufsstarts(lies_artikel(seite(titel, *absaetze, datum=datum)), PLAN, date(2026, 9, 14))
    return {(t["spiel_id"], t["phase"]): (t["start"][:16], t["status"]) for t in gelesen}


class Parser(unittest.TestCase):
    def test_drei_phasen_zwei_spiele(self):
        e = starts(
            "Tickets für St. Pauli und Dresden",
            "Am Samstag, den 17. Oktober, kommt St. Pauli, am Sonntag, den 1. November, um 13.30 Uhr Dresden.",
            "Mitglieder können ab Mittwoch, den 16. September, 10 Uhr, Tickets kaufen.",
            "Am Freitag, den 18. September, 10 Uhr, startet eine weitere Verkaufsphase.",
            "Der freie Verkauf startet am Freitag, den 25. September, ebenfalls um 11.30 Uhr.",
        )
        for nr in "12":
            self.assertEqual(e[nr, "mitglieder"], ("2026-09-16T10:00", "bestätigt"))
            self.assertEqual(e[nr, "heimspielbesucher"], ("2026-09-18T10:00", "bestätigt"))
            self.assertEqual(e[nr, "freier_verkauf"], ("2026-09-25T11:30", "bestätigt"))
        self.assertEqual(len(e), 6)

    def test_verschiedene_termine_je_spiel(self):
        e = starts("Tickets für St. Pauli und Dresden",
                   "Der Ticketverkauf für St. Pauli startet am 16. September, 10 Uhr.",
                   "Mitglieder können für Dresden ab dem 23. September, 10 Uhr, Karten kaufen.")
        self.assertEqual(e["1", "mitglieder"][0], "2026-09-16T10:00")
        self.assertEqual(e["2", "mitglieder"][0], "2026-09-23T10:00")

    def test_fehlender_freier_verkauf_wird_berechnet(self):
        e = starts("Ticketverkauf für Dresden", "Mitglieder können ab 16. September, 10 Uhr, Tickets kaufen.")
        self.assertEqual(e["2", "freier_verkauf"], ("2026-09-18T10:00", "berechnet"))

    def test_kein_freier_verkauf_geplant(self):
        e = starts("Ticketverkauf für Dresden", "Mitglieder können ab 16. September, 10 Uhr, Tickets kaufen.",
                   "Es ist kein freier Verkauf geplant.")
        self.assertEqual(list(e), [("2", "mitglieder")])

    def test_ueberschrift_mit_umbruch(self):
        e = starts("Ticketverkauf für Dresden",
                   "<strong>Für Mitglieder und Besucher</strong><br> Mitglieder können ab 16. September Karten kaufen.")
        self.assertIn(("2", "mitglieder"), e)
        self.assertNotIn(("2", "heimspielbesucher"), e)

    def test_jahreswechsel(self):
        e = starts("Ticketverkauf für Cottbus", "Der freie Verkauf startet am Montag, den 4. Januar, 10 Uhr.",
                   datum="28.12.2026")
        self.assertEqual(e["3", "freier_verkauf"][0], "2027-01-04T10:00")

    def test_rueckspiel(self):
        e = starts("Ticketverkauf für St. Pauli", "Am 7. März geht es nach Hamburg.",
                   "Mitglieder können ab 10. Februar, 10 Uhr, Tickets kaufen.", datum="08.02.2027")
        self.assertIn(("4", "mitglieder"), e)

    def test_kaputte_seiten(self):
        self.assertIsNone(lies_artikel("<html><title>x</title><body>Neues Design</body></html>"))
        self.assertIsNone(lies_artikel(""))
        self.assertEqual(starts("Irgendwas anderes", "Kein Termin, 99. Mai, 31. Februar."), {})

    def test_artikelfilter(self):
        self.assertTrue(ist_ticketartikel("/x/tickets-fuer-darmstadt-ab-montag.html", ""))
        self.assertFalse(ist_ticketartikel("/x/a.html", "Rückrundendauerkarte: Verkauf und Tickets"))

    def test_schaetzung(self):
        e = schaetze_starts(PLAN[2], datetime(2026, 12, 1, tzinfo=BERLIN), 31)
        self.assertEqual([t["start"][:16] for t in e], ["2026-12-23T10:00", "2026-12-25T10:00"])
        self.assertTrue(all(t["status"] == "berechnet" for t in e))
        spaet = schaetze_starts(PLAN[2], datetime(2027, 1, 22, tzinfo=BERLIN), 31)
        self.assertEqual(spaet, [])


class FalschesNtfy:
    """Merkt sich Nachrichten, statt sie zu senden."""

    def __init__(self):
        self.gesendet, self.storniert, self.geht = [], [], True

    def sende(self, titel, text, link="", prioritaet=4, kennung=None, um=None):
        if self.geht:
            self.gesendet.append((titel, um))
        return self.geht

    def storniere(self, kennung):
        self.storniert.append(kennung)
        return True


class Ablauf(unittest.TestCase):
    def setUp(self):
        self.cfg = main.lade_config()
        self.ntfy = FalschesNtfy()
        self.state = {"spielplan": {"stand": "2099-01-01T00:00:00+00:00", "spiele": copy.deepcopy(PLAN)},
                      "artikel": {}, "gemeldet": {}, "erinnerungen": {}}
        self.artikel("2026-09-16T10:00:00+02:00")

    def artikel(self, start, spiele=("2",)):
        self.state["artikel"]["u"] = {
            "titel": "t", "veroeffentlicht": "2026-09-10", "gefunden": "2026-09-10T00:00:00+02:00",
            "termine": [{"spiel_id": s, "phase": "mitglieder", "start": start, "status": "bestätigt",
                         "uhrzeit_bestaetigt": True} for s in spiele]}

    def lauf(self, zeit):
        jetzt = datetime.fromisoformat(zeit).replace(tzinfo=BERLIN)
        self.state["letzter_abruf"] = jetzt.isoformat()  # kein Internet im Test
        vorher = len(self.ntfy.gesendet)
        main.lauf(self.cfg, self.state, self.ntfy, jetzt)
        return self.ntfy.gesendet[vorher:]

    def test_alle_nachrichten_genau_einmal(self):
        zeit, alle = datetime(2026, 9, 14, 12, 4), []
        while zeit < datetime(2026, 9, 17):
            alle += self.lauf(zeit.isoformat())
            zeit += timedelta(minutes=10)
        self.assertEqual([t for t, _ in alle], [
            "Neuer Verkaufsstart: Dresden",
            "Mitglieder-Vorverkauf startet in 24 Stunden",
            "Mitglieder-Vorverkauf startet in 1 Stunde",
            "Mitglieder-Vorverkauf startet in 15 Minuten"])
        self.assertEqual([u.strftime("%d. %H:%M") for _, u in alle[1:]], ["15. 10:00", "16. 09:00", "16. 09:45"])

    def test_zwei_spiele_eine_nachricht(self):
        self.artikel("2026-09-16T10:00:00+02:00", ("1", "2"))
        self.assertEqual(self.lauf("2026-09-14T12:00"), [("Neuer Verkaufsstart: St. Pauli und Dresden", None)])

    def test_verschobener_termin(self):
        self.lauf("2026-09-16T08:00")
        self.artikel("2026-09-18T10:00:00+02:00")
        neu = self.lauf("2026-09-16T08:10")
        self.assertEqual(neu[0][0], "Verkaufsstart geändert: Dresden")
        self.assertEqual(len(self.ntfy.storniert), 2)

    def test_ruhezeit(self):
        # Nachts geht nichts sofort raus. Vorgeplantes für den nächsten Tag ist erlaubt.
        self.assertEqual([t for t, um in self.lauf("2026-09-14T23:30") if um is None], [])
        self.assertEqual(self.lauf("2026-09-15T07:04")[0][0], "Neuer Verkaufsstart: Dresden")

    def test_erinnerung_in_ruhezeit_wird_verschoben(self):
        self.artikel("2026-09-16T07:30:00+02:00")
        geplant = [(t, u) for t, u in self.lauf("2026-09-15T20:00") if u]
        self.assertEqual([(t, u.strftime("%H:%M")) for t, u in geplant], [
            ("Mitglieder-Vorverkauf startet in 30 Minuten", "07:00"),
            ("Mitglieder-Vorverkauf startet in 15 Minuten", "07:15")])

    def test_verpasste_erinnerung_wird_nachgeholt(self):
        self.state["gemeldet"]["2-mitglieder"] = "2026-09-16T10:00:00+02:00"
        self.assertEqual(self.lauf("2026-09-16T09:50"), [("Mitglieder-Vorverkauf startet in 10 Minuten", None)])
        self.assertEqual(self.lauf("2026-09-16T09:55"), [])

    def test_ntfy_ausfall_wird_nachgeholt(self):
        self.ntfy.geht = False
        self.lauf("2026-09-14T12:00")
        self.ntfy.geht = True
        self.assertEqual(len(self.lauf("2026-09-14T12:10")), 1)

    def test_berechnete_termine_ohne_push(self):
        self.state["artikel"] = {}
        self.assertEqual(self.lauf("2026-09-15T09:00"), [])

    # --- mehrere Empfänger über den Zwischendienst ---

    def profil(self, thema, **werte):
        return {"kennung": "k" + thema, "thema": thema, "einstellungen": {"vorwarnzeiten": [60], **werte}}

    def lauf_mit(self, profile, zeit="2026-09-14T12:00"):
        jetzt = datetime.fromisoformat(zeit).replace(tzinfo=BERLIN)
        self.state["letzter_abruf"] = jetzt.isoformat()
        self.ntfy.thema = "eigenes-thema"
        self.andere = getattr(self, "andere", {})
        main.lauf(self.cfg, self.state, self.ntfy, jetzt, profile=profile,
                  ntfy_fabrik=lambda thema: self.andere.setdefault(thema, FalschesNtfy()))

    def test_jeder_bekommt_nur_seine_auswahl(self):
        profile = [self.profil("freund-a"), self.profil("freund-b", heimspiele=False), {"thema": "kaputt"},
                   self.profil("freund-c", vorwarnzeiten="Unsinn")]
        self.lauf_mit(profile)
        self.lauf_mit(profile, "2026-09-14T12:10")
        self.assertEqual(len(self.ntfy.gesendet), 1)
        gruss = ("Push ist eingerichtet", None)
        self.assertEqual(self.andere["freund-a"].gesendet, [gruss, ("Neuer Verkaufsstart: Dresden", None)])
        self.assertEqual(self.andere["freund-b"].gesendet, [gruss])
        self.assertNotIn("freund", str(self.state))  # state.json ist öffentlich

    def test_dienst_ausfall_behaelt_eigene_einstellungen(self):
        self.cfg["dienst_adresse"] = "https://x"
        self.lauf_mit([self.profil("eigenes-thema", heimspiele=False)])
        self.lauf_mit(None, "2026-09-14T12:10")
        self.assertEqual([t for t, _ in self.ntfy.gesendet], ["Push ist eingerichtet"])
        self.lauf_mit([], "2026-09-14T12:20")  # abgemeldet: wieder config.yml
        self.assertEqual(len(self.ntfy.gesendet), 2)

    def test_dienst_ausfall_vergisst_niemanden(self):
        profile = [self.profil("freund-a")]
        self.lauf_mit(profile)
        self.lauf_mit(None, "2026-09-14T12:10")
        self.lauf_mit(profile, "2026-09-14T12:20")
        self.assertEqual(len(self.andere["freund-a"].gesendet), 2)
        self.lauf_mit([], "2026-09-14T12:30")
        self.assertEqual(self.state["profile"], {})

    def test_unklare_meldung_genau_einmal(self):
        self.state["artikel"]["u"]["termine"] = []
        self.state["artikel"]["u"]["veroeffentlicht"] = "2026-09-13"
        self.assertEqual(self.lauf("2026-09-14T12:00"), [("Ticket-Meldung bitte selbst ansehen", None)])
        self.assertEqual(self.lauf("2026-09-14T12:10"), [])

    def test_ausfall_der_webseite(self):
        class Kaputt:
            def __init__(self):
                raise main.requests.ConnectionError("offline")
        jetzt = datetime(2026, 9, 14, 12, tzinfo=BERLIN)
        termine = main.lauf(self.cfg, self.state, None, jetzt, sofort=True, web_fabrik=Kaputt)
        self.assertTrue(any(t["status"] == "bestätigt" for t in termine))
        self.assertNotIn("letzter_erfolg", self.state)


class Einstellungen(unittest.TestCase):
    def lade(self, text):
        with tempfile.TemporaryDirectory() as ordner:
            pfad = Path(ordner) / "c.yml"
            pfad.write_text(text, encoding="utf-8")
            return main.lade_config(pfad)

    def test_filter(self):
        t = {"heim": True, "phase": "mitglieder", "wettbewerb": "DFB-Pokal", "gegner": "FC St. Pauli"}
        for text, erwartet in [
            ("", True), ("heimspiele: aus", False), ("auswaertsspiele: false", True),
            ("phasen: {mitglieder: false}", False), ("wettbewerbe: {DFB-Pokal: false}", False),
            ("gegner: {modus: nur, liste: [pauli]}", True), ("gegner: {modus: nur, liste: [Kiel]}", False),
            ("gegner: {modus: ausser, liste: [pauli]}", False), ("gegner: {modus: ausser, liste: [Kiel]}", True),
        ]:
            self.assertEqual(passt(t, self.lade(text)), erwartet, text)

    def test_uhrzeit_ohne_anfuehrungszeichen(self):
        cfg = self.lade("ruhezeiten: {von: 23:00, bis: 07:00}")
        self.assertEqual((cfg["ruhezeiten"]["von"].hour, cfg["ruhezeiten"]["bis"].hour), (23, 7))

    def test_fehler_werden_erklaert(self):
        for text in ("heimspiele: vielleicht", "vorwarnzeiten: 60", "ruhezeiten: {von: abends}",
                     "gegner: {modus: manche}"):
            with self.assertRaises(ValueError, msg=text):
                self.lade(text)


if __name__ == "__main__":
    unittest.main()
