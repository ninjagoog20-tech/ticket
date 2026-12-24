# Ticketalarm für Hannover 96

Dieses Projekt schickt dir eine Push-Nachricht aufs iPhone, wenn ein Ticketverkauf von Hannover 96 angekündigt wird und bevor er startet. Dazu gehört eine Webseite mit Live-Countdown, die du wie eine App auf den Home-Bildschirm legst.

Alles läuft kostenlos über GitHub. Du brauchst keinen Server und keinen Mac.

Privates Fanprojekt, keine offizielle Seite von Hannover 96.

---

## Einrichtung

Plane etwa 20 Minuten ein. Halte die Reihenfolge ein, dann klappt der erste Lauf sofort.

### 1. GitHub-Konto anlegen

1. Öffne <https://github.com/signup>.
2. Gib E-Mail, Passwort und Benutzernamen ein. Der Benutzername steht später in der Adresse deiner Webseite.
3. Bestätige deine E-Mail-Adresse über die Mail von GitHub.

### 2. Repository anlegen

Ein Repository ist ein Projektordner bei GitHub.

1. Öffne <https://github.com/new>.
2. Trage bei **Repository name** `ticketalarm` ein.
3. Wähle **Public**. Nur bei öffentlichen Repositories sind Actions und Pages kostenlos unbegrenzt nutzbar.
4. Schalte **Add README** ein.
5. Klicke auf **Create repository**.

### 3. ntfy auf dem iPhone einrichten

1. Installiere die App **ntfy** aus dem App Store.
2. Öffne sie und erlaube Mitteilungen.
3. Denk dir ein Thema aus, das niemand erraten kann, zum Beispiel `h96-` und danach 20 zufällige Buchstaben und Ziffern. **Wer das Thema kennt, kann deine Nachrichten lesen und dir welche schicken.** Nimm also nicht das Beispiel und nichts mit deinem Namen.
4. Tippe in der App auf **+**, gib das Thema ein und tippe auf **Subscribe**.

### 4. Thema als Secret hinterlegen

Ein Secret ist ein geheimer Wert, den nur dein Programm lesen kann, obwohl das Repository öffentlich ist.

1. Öffne dein Repository und klicke oben auf **Settings**.
2. Klicke links auf **Secrets and variables**, dann auf **Actions**.
3. Klicke auf **New repository secret**.
4. **Name:** `NTFY_TOPIC` (genau so).
5. **Secret:** dein Thema aus Schritt 3, ohne Leerzeichen und ohne `https://ntfy.sh/`.
6. Klicke auf **Add secret**.

### 5. GitHub Pages aktivieren

1. Klicke in **Settings** links auf **Pages**.
2. Wähle unter **Build and deployment** bei **Source** den Eintrag **GitHub Actions**.

Mehr ist nicht nötig. Nimm nicht „Deploy from a branch“, sonst bleibt der Countdown auf einem alten Stand stehen.

### 6. Dateien hochladen

1. Entpacke die ZIP-Datei auf deinem PC (Rechtsklick, **Alle extrahieren**).
2. Öffne den Ordner, bis du `config.yml`, `docs`, `scraper` und `.github` siehst.
3. Klicke in deinem Repository auf **Code**, dann auf **Add file** und **Upload files**.
4. Markiere im Ordner alles (Strg + A) und ziehe es ins Browserfenster. Ziehe den **Inhalt** des Ordners, nicht den Ordner selbst.
5. Warte, bis alle Dateien in der Liste stehen, und klicke auf **Commit changes**.
6. Prüfe unter **Code**, ob der Ordner `.github` da ist. Fehlt er, klicke auf **Add file**, **Create new file**, gib als Namen `.github/workflows/ticketalarm.yml` ein und füge den Inhalt dieser Datei ein.

Das Hochladen startet den ersten Lauf automatisch.

### 7. Testen

1. Klicke oben auf **Actions**. Falls GitHub fragt, bestätige, dass Workflows laufen dürfen.
2. Klicke links auf **Ticketalarm**, dann rechts auf **Run workflow**.
3. Lass den Haken bei **Testnachricht aufs iPhone senden** gesetzt und klicke auf den grünen Knopf **Run workflow**.
4. Nach ein bis zwei Minuten sollte der Lauf einen grünen Haken haben und auf dem iPhone „Test: Ticketalarm funktioniert“ erscheinen.
5. Klicke auf den Lauf und dann auf **pruefen**. Unter „Termine prüfen und Nachrichten senden“ siehst du alle gefundenen Termine.

### 8. Webseite auf den Home-Bildschirm

1. Öffne auf dem iPhone in **Safari**: `https://DEIN-BENUTZERNAME.github.io/ticketalarm/`
2. Tippe auf **Teilen** (Quadrat mit Pfeil nach oben).
3. Tippe auf **Zum Home-Bildschirm** und dann auf **Hinzufügen**.

Ab jetzt läuft alles von selbst. Der Zeitplan springt nach dem Hochladen manchmal erst nach bis zu einer Stunde an.

---

## Einstellungen ändern

| Was | Wo |
| --- | --- |
| Was die **Webseite anzeigt** | Schalter auf der Webseite, gelten nur für dieses Gerät |
| Welche **Push-Nachrichten** du bekommst | mit Zwischendienst: auf der Webseite, Knopf „Für Push speichern“ |
| | ohne Zwischendienst: `config.yml` im Repository |

`config.yml` gilt für das Thema aus dem Secret `NTFY_TOPIC`. Trägst du auf der Webseite dasselbe Thema ein, ersetzt die Webseite diese Einstellungen für dich. So kommt nichts doppelt.

So änderst du `config.yml`: Datei im Repository anklicken, Stift-Symbol anklicken, Wert ändern, **Commit changes**. Jede Einstellung ist in der Datei erklärt.

## Push-Einstellungen auf der Webseite (Zwischendienst)

Damit können du und deine Freunde Push-Nachrichten direkt auf der Webseite einstellen. Jedes Gerät hat eigene Einstellungen. Der Dienst läuft im kostenlosen Tarif von Cloudflare.

**Bei Cloudflare**

1. Lege auf <https://dash.cloudflare.com/sign-up> ein kostenloses Konto an.
2. Speicher anlegen: **Workers KV** öffnen, **Create instance**, Name `ticketalarm-profile`, **Create**.
3. Dienst anlegen: **Workers & Pages**, **Create application**, **Start with Hello World!**, Name `ticketalarm`, **Deploy**.
4. **Edit code** anklicken, den vorhandenen Code löschen, den Inhalt von `cloudflare/worker.js` einfügen, **Deploy**.
5. Im Dienst unter **Bindings**: **Add binding**, **KV namespace**, Variable name `PROFILE`, Namespace `ticketalarm-profile`.
6. Im Dienst unter **Settings**, **Variables and Secrets**, zwei Einträge vom Typ **Secret** anlegen:
   - `EINLADUNGSCODE`: ein Code mit mindestens 12 Zeichen, den du deinen Freunden gibst
   - `ABRUF_SCHLUESSEL`: eine lange zufällige Zeichenfolge, die nur du kennst
7. Kopiere die Adresse des Dienstes, sie endet auf `.workers.dev`.

**Bei GitHub**

1. Lege unter **Settings**, **Secrets and variables**, **Actions** das Secret `ABRUF_SCHLUESSEL` mit demselben Wert an.
2. Trage die Adresse in `config.yml` bei `dienst_adresse` zwischen die Anführungszeichen ein.

Die Webseite ist im Dienst fest eingetragen (`SEITE` in `cloudflare/worker.js`). Ändert sich deine Adresse, passe sie dort an.

**Was gespeichert wird:** Thema und Einstellungen liegen bei Cloudflare. Im öffentlichen Repository steht pro Gerät nur ein Hashwert und welche Termine gemeldet wurden. Einzelne Geräte kannst du bei Cloudflare unter **Workers KV** löschen. Änderst du den Einladungscode, bleiben angemeldete Geräte aktiv, brauchen zum Ändern aber den neuen Code.

## Welche Nachrichten kommen?

1. **Sofort**, wenn 96 einen Verkaufsstart ankündigt oder verschiebt.
2. **Erinnerungen** vor dem Start, standardmäßig 24 Stunden, 1 Stunde und 15 Minuten vorher.
3. **Ein Hinweis**, falls das Programm eine Ticket-Meldung findet, aber keinen Termin daraus lesen kann.

„Sofort“ heißt: meist innerhalb einer Stunde. hannover96.de wird etwa alle 30 Minuten abgefragt, und GitHub startet Läufe manchmal verspätet. Die Erinnerungen sind davon kaum betroffen: Sie werden bis zu 12 Stunden vorher mit fester Uhrzeit an ntfy übergeben.

## Bestätigt oder berechnet?

- **Bestätigt:** Der Termin steht in einer Meldung von hannover96.de. Der Countdown ist exakt.
- **Berechnet:** 96 hat noch nichts angekündigt. Das Programm schätzt: Mitglieder an einem Mittwoch um 10 Uhr, etwa 31 Tage vor Heimspielen und 21 Tage vor Auswärtsspielen, freier Verkauf zwei Tage später. Verstreicht der geschätzte Tag ohne Ankündigung, rückt die Schätzung um eine Woche weiter. Dafür kommen standardmäßig keine Push-Nachrichten.

Dauerkarten und Freundschaftsspiele werden nicht gemeldet.

## Wenn etwas nicht klappt

| Problem | Lösung |
| --- | --- |
| Keine Testnachricht, Lauf ist grün | Thema in der App und im Secret vergleichen (Groß- und Kleinschreibung zählt). In den iPhone-Einstellungen Mitteilungen für ntfy erlauben. |
| Im Lauf steht „Secret NTFY_TOPIC fehlt“ | Schritt 4 wiederholen, der Name muss genau stimmen. |
| Im Lauf steht „ntfy meldet Fehler 429“ | Zu viele Nachrichten von derselben GitHub-Adresse, die du dir mit anderen teilst. Das Programm versucht es beim nächsten Lauf erneut. Passiert es oft: kostenloses Konto auf ntfy.sh anlegen, dort einen Access Token erzeugen und als zweites Secret `NTFY_TOKEN` speichern. |
| Der Teil „webseite“ ist rot | Schritt 5 prüfen: Source muss **GitHub Actions** sein. Dann den Lauf erneut starten. |
| „Profile der Webseite nicht ladbar“ | `ABRUF_SCHLUESSEL` muss bei GitHub und Cloudflare genau gleich sein, `dienst_adresse` muss stimmen. |
| Webseite: „Der Dienst ist nicht erreichbar“ | Adresse in `config.yml` und `SEITE` in `worker.js` prüfen. |
| „config.yml ist fehlerhaft“ | Die Meldung nennt die Stelle. Meist fehlt ein Leerzeichen nach dem Doppelpunkt. |
| Webseite meldet alte Daten | Unter **Actions** nachsehen. GitHub schaltet Zeitpläne ab, wenn 60 Tage nichts im Repository passiert. Dann dort auf **Enable workflow** klicken. |

Lade `state.json` später nicht noch einmal hoch. Darin steht, was schon gemeldet wurde.

---

## Aufbau

```
ticketalarm/
├── .github/workflows/ticketalarm.yml   Zeitplan und Ablauf bei GitHub
├── config.yml                          deine Einstellungen
├── scraper/
│   ├── main.py                         Hauptprogramm
│   ├── quellen.py                      ruft hannover96.de und OpenLigaDB ab
│   ├── parser.py                       liest Verkaufsstarts aus den Artikeln
│   └── benachrichtigung.py             Filter, Ruhezeiten, Push über ntfy
├── cloudflare/worker.js                Zwischendienst für Push-Einstellungen
├── docs/                               die Webseite
│   ├── index.html, style.css, app.js
│   ├── manifest.json, icon-*.png
│   └── termine.json                    wird automatisch geschrieben
├── state.json                          Gedächtnis: was wurde schon gemeldet?
├── tests/test_ticketalarm.py           automatische Tests
└── requirements.txt                    benötigte Python-Bibliotheken
```

**Rücksicht auf hannover96.de:** höchstens alle 30 Minuten vier Übersichtsabrufe mit Pausen dazwischen, keine Abfragen nachts, jeder Artikel nur bei Bedarf. Das Programm beachtet die `robots.txt` (Stand Dezember 2026 gibt es keine) und nennt sich im User-Agent. Gespeichert werden nur Überschrift, Termine und Link, keine Artikeltexte oder Bilder.

**Auf- oder Abstieg:** In `scraper/quellen.py` bei `LIGEN`, in `scraper/main.py` bei `wettbewerbe`, in `config.yml` und in `docs/index.html` den Namen der Liga anpassen.

**Lokal testen:**

```
pip install -r requirements.txt
python -m unittest discover tests
python scraper/main.py --sofort
```
