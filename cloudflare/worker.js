/* Zwischendienst für den Ticketalarm (Cloudflare Worker, kostenloser Tarif).

   Er speichert pro Person ein Profil: ntfy-Thema und Push-Einstellungen.
   - Die Webseite legt Profile an, ändert und löscht sie (nur mit Einladungscode).
   - Das Skript bei GitHub holt alle Profile ab (nur mit Abrufschlüssel).

   Im Cloudflare-Dashboard einzustellen:
     PROFILE            KV-Namespace (Binding)
     EINLADUNGSCODE     Secret, den Code bekommen deine Freunde
     ABRUF_SCHLUESSEL   Secret, derselbe Wert wie das Secret bei GitHub */

const SEITE = "https://ninjagoog20-tech.github.io"; // nur diese Webseite darf den Dienst nutzen
const MAX_PROFILE = 50;
const MAX_BYTES = 5000;

const PHASEN = ["mitglieder", "heimspielbesucher", "freier_verkauf"];
const WETTBEWERBE = ["2. Bundesliga", "DFB-Pokal"];

export default {
  async fetch(anfrage, env) {
    const kopf = {
      "Access-Control-Allow-Origin": env.SEITE || SEITE,
      "Access-Control-Allow-Methods": "PUT, DELETE, OPTIONS",
      "Access-Control-Allow-Headers": "Content-Type",
      "Access-Control-Max-Age": "86400",
      "Cache-Control": "no-store",
    };
    const antwort = (status, daten) => Response.json(daten, { status, headers: kopf });

    try {
      if (anfrage.method === "OPTIONS") return new Response(null, { status: 204, headers: kopf });
      const pfad = new URL(anfrage.url).pathname;

      if (pfad === "/profile" && anfrage.method === "GET") {
        const schluessel = (anfrage.headers.get("Authorization") || "").replace(/^Bearer /, "");
        if (!(await gleich(schluessel, env.ABRUF_SCHLUESSEL))) return antwort(401, { fehler: "Kein Zugriff" });
        return antwort(200, await alleProfile(env));
      }

      if (pfad === "/profil" && ["PUT", "DELETE"].includes(anfrage.method)) {
        const text = await anfrage.text();
        if (text.length > MAX_BYTES) return antwort(413, { fehler: "Anfrage zu groß" });
        const daten = JSON.parse(text);
        if (!(await gleich(daten?.code, env.EINLADUNGSCODE))) {
          return antwort(401, { fehler: "Der Einladungscode stimmt nicht." });
        }
        if (!/^[0-9a-f]{32}$/.test(daten.id)) return antwort(400, { fehler: "Ungültige Kennung" });
        const name = "p:" + (await hash(daten.id)); // die Kennung selbst wird nicht gespeichert

        if (anfrage.method === "DELETE") {
          await env.PROFILE.delete(name);
          return antwort(200, { ok: true });
        }
        const profil = pruefe(daten);
        if (!(await env.PROFILE.get(name)) && (await env.PROFILE.list({ prefix: "p:" })).keys.length >= MAX_PROFILE) {
          return antwort(409, { fehler: "Es sind schon zu viele Geräte angemeldet." });
        }
        await env.PROFILE.put(name, JSON.stringify(profil));
        return antwort(200, { ok: true });
      }
      return antwort(404, { fehler: "Nicht gefunden" });
    } catch (fehler) {
      if (fehler instanceof Ungueltig || fehler instanceof SyntaxError) {
        return antwort(400, { fehler: fehler instanceof Ungueltig ? fehler.message : "Ungültige Daten" });
      }
      console.error(fehler);
      return antwort(500, { fehler: "Interner Fehler" });
    }
  },
};

async function alleProfile(env) {
  const { keys } = await env.PROFILE.list({ prefix: "p:" });
  const profile = await Promise.all(keys.map(async ({ name }) => ({
    ...(await env.PROFILE.get(name, "json")),
    kennung: name.slice(2),
  })));
  return profile.filter((p) => p.thema); // gerade gelöschte überspringen
}

class Ungueltig extends Error {}

/** Übernimmt nur bekannte Felder mit gültigen Werten. */
function pruefe({ thema, einstellungen: e }) {
  const verlange = (bedingung, was) => { if (!bedingung) throw new Ungueltig(`Ungültig: ${was}`); };
  const anAus = (objekt, namen, was) => Object.fromEntries(namen.map((n) => {
    verlange(typeof objekt?.[n] === "boolean", `${was} ${n}`);
    return [n, objekt[n]];
  }));
  const uhr = (wert) => typeof wert === "string" && /^([01]\d|2[0-3]):[0-5]\d$/.test(wert);

  verlange(typeof thema === "string" && /^[A-Za-z0-9_-]{10,64}$/.test(thema), "ntfy-Thema (10 bis 64 Zeichen)");
  verlange(e && typeof e === "object", "Einstellungen");
  verlange(["alle", "nur", "ausser"].includes(e.gegner?.modus), "Gegner-Auswahl");
  verlange(Array.isArray(e.gegner.liste) && e.gegner.liste.length <= 60
    && e.gegner.liste.every((g) => typeof g === "string" && g && g.length <= 60), "Gegner-Liste");
  verlange(Array.isArray(e.vorwarnzeiten) && e.vorwarnzeiten.length <= 10
    && e.vorwarnzeiten.every((v) => Number.isInteger(v) && v > 0 && v <= 10080), "Vorwarnzeiten");
  verlange(uhr(e.ruhezeiten?.von) && uhr(e.ruhezeiten?.bis), "Ruhezeiten");
  return {
    thema,
    einstellungen: {
      ...anAus(e, ["heimspiele", "auswaertsspiele", "berechnete_termine_melden"], "Schalter"),
      phasen: anAus(e.phasen, PHASEN, "Phase"),
      wettbewerbe: anAus(e.wettbewerbe, WETTBEWERBE, "Wettbewerb"),
      gegner: { modus: e.gegner.modus, liste: e.gegner.liste },
      vorwarnzeiten: e.vorwarnzeiten,
      ruhezeiten: { ...anAus(e.ruhezeiten, ["aktiv"], "Ruhezeiten"), von: e.ruhezeiten.von, bis: e.ruhezeiten.bis },
    },
  };
}

async function hash(text) {
  const bytes = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(bytes)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

/** Vergleicht über Hashwerte, damit die Antwortzeit nichts über das Geheimnis verrät. */
async function gleich(eingabe, geheimnis) {
  if (typeof eingabe !== "string" || !geheimnis) return false; // fehlendes Secret = niemand kommt rein
  return (await hash(eingabe)) === (await hash(geheimnis));
}
