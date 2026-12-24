"use strict";

/* Zeigt den Countdown und die Terminliste. Die Daten stehen in termine.json,
   die der GitHub-Workflow regelmäßig aktualisiert. */

const SPEICHER = "ticketalarm-einstellungen";
const PUSH_SPEICHER = "ticketalarm-push"; // {id, code, thema, einstellungen}, nur auf diesem Gerät
const LAEUFT_ANZEIGE = 60 * 60 * 1000; // nach dem Start noch 1 Stunde "Der Verkauf läuft" zeigen
const VERALTET = 24 * 60 * 60 * 1000;
const PHASEN = {
  mitglieder: "Mitglieder-Vorverkauf",
  heimspielbesucher: "Fans mit Heimspielbesuch",
  freier_verkauf: "Freier Verkauf",
};

const $ = (id) => document.getElementById(id);
const formular = $("einstellungen");
let daten = null;
let einstellungen = null;
let aktuell = null; // Termin im Countdown
let push = null; // gespeichertes Push-Profil dieses Geräts

// ---------- Zeit: immer Europe/Berlin, egal wo das iPhone gerade ist ----------

const format = (optionen) => {
  const f = new Intl.DateTimeFormat("de-DE", { timeZone: "Europe/Berlin", ...optionen });
  return (wert) => f.format(new Date(wert));
};
const langesDatum = format({ weekday: "long", day: "numeric", month: "long", year: "numeric" });
const kurzesDatum = format({ weekday: "short", day: "2-digit", month: "2-digit" });
const uhrzeit = format({ hour: "2-digit", minute: "2-digit" });

// ---------- Einstellungen ----------

/** Die Werte, nach denen dieses Gerät Push-Nachrichten bekommt, sonst die aus config.yml. */
function pushVorgabe() {
  const p = push?.einstellungen ?? daten.push;
  const passtZurListe = (name) => p.gegner.liste.some((g) => name.toLowerCase().includes(g.toLowerCase()));
  return {
    heimspiele: p.heimspiele,
    auswaertsspiele: p.auswaertsspiele,
    phasen: { ...p.phasen },
    wettbewerbe: { ...p.wettbewerbe },
    geschaetzte: true,
    modus: p.gegner.modus,
    gegner: daten.gegner.filter(passtZurListe),
  };
}

function ladeEinstellungen() {
  const vorgabe = pushVorgabe();
  try {
    const eigene = JSON.parse(localStorage.getItem(SPEICHER));
    if (!eigene) return vorgabe;
    return {
      ...vorgabe,
      ...eigene,
      phasen: { ...vorgabe.phasen, ...eigene.phasen },
      wettbewerbe: { ...vorgabe.wettbewerbe, ...eigene.wettbewerbe },
    };
  } catch {
    return vorgabe; // Speicher gesperrt oder beschädigt
  }
}

function speichere(name, werte) {
  try {
    if (werte) localStorage.setItem(name, JSON.stringify(werte));
    else localStorage.removeItem(name);
  } catch { /* privater Modus: Einstellungen gelten dann nur bis zum Schließen */ }
}

function passt(termin, e) {
  if (!(termin.heim ? e.heimspiele : e.auswaertsspiele)) return false;
  if (!e.phasen[termin.phase] || !e.wettbewerbe[termin.wettbewerb]) return false;
  if (!e.geschaetzte && termin.status === "berechnet") return false;
  return e.modus === "alle" || (e.modus === "nur") === e.gegner.includes(termin.gegner);
}

/** Feldname "phasen.mitglieder" -> Objekt und Schlüssel */
function feld(name) {
  const punkt = name.indexOf(".");
  const gruppe = punkt > 0 ? name.slice(0, punkt) : "";
  return gruppe === "phasen" || gruppe === "wettbewerbe"
    ? [einstellungen[gruppe], name.slice(punkt + 1)]
    : [einstellungen, name];
}

function zeigeEinstellungen() {
  for (const schalter of formular.querySelectorAll('input[role="switch"]')) {
    const [objekt, schluessel] = feld(schalter.name);
    schalter.checked = Boolean(objekt[schluessel]);
  }
  formular.elements.modus.value = einstellungen.modus;
  $("gegner").hidden = einstellungen.modus === "alle";
  $("gegner").replaceChildren(...daten.gegner.map((name) => {
    const kasten = Object.assign(document.createElement("input"), {
      type: "checkbox", name: "gegner", value: name, checked: einstellungen.gegner.includes(name),
    });
    const zeile = document.createElement("label");
    zeile.append(name, kasten);
    return zeile;
  }));
}

formular.addEventListener("submit", (e) => e.preventDefault());
formular.addEventListener("change", ({ target }) => {
  if (!daten) return;
  if (target.name === "modus") {
    einstellungen.modus = target.value;
    $("gegner").hidden = target.value === "alle";
  } else if (target.name === "gegner") {
    einstellungen.gegner = [...formular.querySelectorAll('input[name="gegner"]:checked')].map((k) => k.value);
  } else {
    const [objekt, schluessel] = feld(target.name);
    objekt[schluessel] = target.checked;
  }
  speichere(SPEICHER, einstellungen);
  zeigeTermine();
});

$("zuruecksetzen").addEventListener("click", () => {
  speichere(SPEICHER, null);
  einstellungen = pushVorgabe();
  zeigeEinstellungen();
  zeigeTermine();
});

// ---------- Anzeige ----------

const spielname = (t) => (t.heim ? `Hannover 96 – ${t.gegner}` : `${t.gegner} – Hannover 96`);
const ort = (t) => (t.heim ? "Heimspiel" : "Auswärtsspiel");

function pushHinweis(t) {
  if (daten.dienst && !push) return "Push-Nachrichten sind auf diesem Gerät noch nicht eingerichtet.";
  if (!passt(t, { ...pushVorgabe(), geschaetzte: true })) return "Für diesen Termin bekommst du keine Push-Nachrichten.";
  const quelle = push?.einstellungen ?? daten.push;
  if (t.status === "bestätigt" || quelle.berechnete_termine_melden) return "Push-Nachrichten sind für diesen Termin an.";
  return "Du bekommst eine Push-Nachricht, sobald 96 den Termin bestätigt.";
}

function listeneintrag(t) {
  const element = (tag, text, klasse) => {
    const e = document.createElement(tag);
    e.textContent = text;
    if (klasse) e.className = klasse;
    return e;
  };
  const zeit = element("time", kurzesDatum(t.start));
  zeit.dateTime = t.start;
  zeit.append(element("span", `${uhrzeit(t.start)} Uhr`));
  const text = document.createElement("div");
  text.append(
    element("strong", spielname(t)),
    element("p", PHASEN[t.phase]),
    element("p", `${ort(t)}, ${t.wettbewerb}`),
  );
  if (t.status === "berechnet") text.append(element("p", "Geschätzter Termin", "marke"));
  const zeile = document.createElement("li");
  zeile.append(zeit, text);
  return zeile;
}

function zeigeTermine() {
  const jetzt = Date.now();
  const offen = daten.termine
    .filter((t) => passt(t, einstellungen))
    .filter((t) => {
      const start = Date.parse(t.start);
      // Eine Schätzung kann nicht "laufen", nur ein bestätigter Verkauf.
      return start > jetzt || (t.status === "bestätigt" && start > jetzt - LAEUFT_ANZEIGE);
    });

  aktuell = offen[0] ?? null;
  $("laden").hidden = true;
  $("inhalt").hidden = !aktuell;
  $("leer").hidden = Boolean(aktuell);
  $("naechster").classList.toggle("geschaetzt", !aktuell || aktuell.status === "berechnet");

  if (aktuell) {
    const geschaetzt = aktuell.status === "berechnet";
    $("status").textContent = geschaetzt ? "Geschätzter Termin, noch nicht von 96 bestätigt" : "Bestätigter Termin";
    $("spiel").textContent = spielname(aktuell);
    $("phase").textContent = `${PHASEN[aktuell.phase]}, ${ort(aktuell)}, ${aktuell.wettbewerb}`;
    $("start").textContent = `${geschaetzt ? "Etwa " : ""}${langesDatum(aktuell.start)}, ${uhrzeit(aktuell.start)} Uhr`
      + (!geschaetzt && !aktuell.uhrzeit_bestaetigt ? " (Uhrzeit nicht genannt, 10 Uhr ist üblich)" : "");
    $("push").textContent = pushHinweis(aktuell);
    $("quelle").href = aktuell.url;
    $("quelle").textContent = geschaetzt ? "Vorverkaufsseite von 96" : "Meldung von 96 lesen";
  }

  $("liste").replaceChildren(...offen.slice(1).map(listeneintrag));
  $("liste-leer").hidden = offen.length > 1;

  const ohneSchaetzung = ({ geschaetzte, ...rest }) => JSON.stringify({ ...rest, gegner: rest.modus === "alle" ? [] : [...rest.gegner].sort() });
  $("abweichung").hidden = (daten.dienst && !push) || ohneSchaetzung(einstellungen) === ohneSchaetzung(pushVorgabe());
  tick();
}

function tick() {
  if (!aktuell) return;
  const rest = Date.parse(aktuell.start) - Date.now();
  if (rest <= -LAEUFT_ANZEIGE || (rest <= 0 && aktuell.status === "berechnet")) {
    zeigeTermine(); // weiter zum nächsten Termin
    return;
  }
  $("uhr").hidden = rest <= 0;
  $("laeuft").hidden = rest > 0;
  const sekunden = Math.max(0, Math.ceil(rest / 1000));
  const zwei = (n) => String(n).padStart(2, "0");
  $("tage").textContent = Math.floor(sekunden / 86400);
  $("stunden").textContent = zwei(Math.floor(sekunden / 3600) % 24);
  $("minuten").textContent = zwei(Math.floor(sekunden / 60) % 60);
  $("sekunden").textContent = zwei(sekunden % 60);
}

// ---------- Push-Profil beim Zwischendienst ----------

const pushFormular = $("push-formular");

function zufall(bytes) {
  return [...crypto.getRandomValues(new Uint8Array(bytes))].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function ladePush() {
  try {
    push = JSON.parse(localStorage.getItem(PUSH_SPEICHER));
  } catch {
    push = null;
  }
}

function zeigePush() {
  $("push-bereich").hidden = !daten.dienst;
  $("erklaerung-dienst").hidden = !daten.dienst;
  $("erklaerung-config").hidden = Boolean(daten.dienst);
  $("push-stand").textContent = push
    ? "Push ist auf diesem Gerät eingerichtet. Nach Änderungen bitte wieder speichern."
    : "Jedes Gerät bekommt eigene Einstellungen. Auf dem iPhone zuerst die Seite zum Home-Bildschirm hinzufügen und dort einrichten.";
  $("push-extra").hidden = !push;
}

/** Füllt das Formular einmal beim Öffnen, damit laufende Eingaben nicht überschrieben werden. */
function fuellePush() {
  const f = pushFormular.elements;
  const e = push?.einstellungen;
  const zeiten = e?.vorwarnzeiten ?? daten.push.vorwarnzeiten;
  for (const kasten of pushFormular.querySelectorAll('[name="vorwarnzeit"]')) {
    kasten.checked = zeiten.includes(Number(kasten.value));
  }
  f.geschaetzte_push.checked = e?.berechnete_termine_melden ?? false;
  f.ruhe.checked = e?.ruhezeiten.aktiv ?? true;
  f.von.value = e?.ruhezeiten.von ?? "23:00";
  f.bis.value = e?.ruhezeiten.bis ?? "07:00";
  f.thema.value = push?.thema ?? `h96-${zufall(10)}`;
  f.code.value = push?.code ?? "";
}

function pushMeldung(text) {
  $("push-meldung").textContent = text;
  $("push-meldung").hidden = !text;
}

async function frageDienst(methode, inhalt) {
  let antwort;
  try {
    antwort = await fetch(`${daten.dienst}/profil`, {
      method: methode,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(inhalt),
    });
  } catch {
    throw new Error("Der Dienst ist nicht erreichbar. Versuche es später noch einmal.");
  }
  if (!antwort.ok) {
    const { fehler } = await antwort.json().catch(() => ({}));
    throw new Error(fehler || `Der Dienst meldet Fehler ${antwort.status}.`);
  }
}

/** Sperrt die Knöpfe während einer Anfrage und zeigt Ergebnis oder Fehler. */
async function mitKnopfsperre(aktion) {
  const knoepfe = pushFormular.querySelectorAll("button");
  knoepfe.forEach((k) => { k.disabled = true; });
  try {
    pushMeldung(await aktion());
  } catch (fehler) {
    pushMeldung(fehler.message);
  } finally {
    knoepfe.forEach((k) => { k.disabled = false; });
  }
}

pushFormular.addEventListener("submit", (ereignis) => {
  ereignis.preventDefault();
  const f = pushFormular.elements;
  const profil = {
    id: push?.id ?? zufall(16),
    code: f.code.value.trim(),
    thema: f.thema.value.trim(),
    einstellungen: {
      heimspiele: einstellungen.heimspiele,
      auswaertsspiele: einstellungen.auswaertsspiele,
      phasen: einstellungen.phasen,
      wettbewerbe: einstellungen.wettbewerbe,
      gegner: { modus: einstellungen.modus, liste: einstellungen.modus === "alle" ? [] : einstellungen.gegner },
      vorwarnzeiten: [...pushFormular.querySelectorAll('[name="vorwarnzeit"]:checked')].map((k) => Number(k.value)),
      ruhezeiten: { aktiv: f.ruhe.checked, von: f.von.value, bis: f.bis.value },
      berechnete_termine_melden: f.geschaetzte_push.checked,
    },
  };
  mitKnopfsperre(async () => {
    await frageDienst("PUT", profil);
    const neu = push?.thema !== profil.thema;
    push = JSON.parse(JSON.stringify(profil)); // Kopie: spätere Schalteränderungen sollen auffallen
    speichere(PUSH_SPEICHER, push);
    speichere(SPEICHER, einstellungen);
    zeigePush();
    zeigeTermine();
    return neu
      ? "Gespeichert. Zur Bestätigung bekommst du eine Push-Nachricht, meist in 10 bis 30 Minuten, in der Ruhezeit erst danach. Kommt nichts an, vergleiche das Thema in der ntfy-App."
      : "Gespeichert. Die Einstellungen gelten ab der nächsten Prüfung, meist in 10 bis 30 Minuten.";
  });
});

$("abmelden").addEventListener("click", () => mitKnopfsperre(async () => {
  await frageDienst("DELETE", { id: push.id, code: push.code });
  push = null;
  speichere(PUSH_SPEICHER, null);
  zeigePush();
  zeigeTermine();
  return "Push ist aus. Schon geplante Erinnerungen der nächsten 12 Stunden können noch kommen.";
}));

$("kopieren").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText($("thema").value);
    $("kopieren").textContent = "Kopiert";
    setTimeout(() => { $("kopieren").textContent = "Kopieren"; }, 2000);
  } catch {
    $("thema").select(); // Kopieren gesperrt: Text markieren, dann von Hand kopieren
  }
});

// ---------- Daten laden ----------

function warne(text) {
  $("warnung").textContent = text;
  $("warnung").hidden = !text;
}

async function lade() {
  const erstesMal = !daten;
  try {
    const antwort = await fetch(`termine.json?t=${Date.now()}`, { cache: "no-store" });
    if (!antwort.ok) throw new Error(`HTTP ${antwort.status}`);
    daten = await antwort.json();
  } catch {
    warne("Termine konnten nicht geladen werden. Prüfe deine Internetverbindung.");
    if (!daten) $("laden").textContent = "Keine Daten.";
    return;
  }
  if (erstesMal) {
    ladePush();
    fuellePush();
  }
  einstellungen = ladeEinstellungen();
  zeigePush();
  zeigeEinstellungen();
  zeigeTermine();
  const stand = daten.stand && Date.parse(daten.stand);
  $("stand").textContent = stand ? `Zuletzt geprüft: ${kurzesDatum(stand)}, ${uhrzeit(stand)} Uhr.` : "";
  warne(!stand || Date.now() - stand > VERALTET
    ? "Die Termine wurden seit über 24 Stunden nicht aktualisiert. Prüfe auf GitHub den Reiter Actions."
    : "");
}

// Link zum Bearbeiten von config.yml aus der Adresse ableiten: name.github.io/repo/
if (location.hostname.endsWith(".github.io")) {
  const besitzer = location.hostname.split(".")[0];
  const repo = location.pathname.split("/")[1] || location.hostname;
  $("config-link").href = `https://github.com/${besitzer}/${repo}/edit/main/config.yml`;
}

lade();
setInterval(tick, 1000);
setInterval(lade, 5 * 60 * 1000);
document.addEventListener("visibilitychange", () => { if (!document.hidden) lade(); });
