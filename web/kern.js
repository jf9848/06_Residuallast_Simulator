/* Rechenkern im Browser. Gleiche Methode wie simulation.py; tests/test_web.py vergleicht beide. */
(function (global) {
  "use strict";
  const DT = 0.25;

  /* g = min(max(r - lam, 0), p) auf [a, b) mit Summe(g) = summe */
  function einebnen(r, a, b, p, summe, g) {
    const n = b - a;
    if (summe <= 0) { g.fill(0, a, b); return; }
    if (summe >= p * n) { g.fill(p, a, b); return; }
    let lo = Infinity, hi = -Infinity;
    for (let i = a; i < b; i++) { if (r[i] < lo) lo = r[i]; if (r[i] > hi) hi = r[i]; }
    lo -= p;
    const eps = 1e-10 * Math.max(1, p);
    for (let k = 0; k < 100 && hi - lo > eps; k++) {
      const lam = (lo + hi) / 2;
      let s = 0;
      for (let i = a; i < b; i++) { const x = r[i] - lam; if (x > 0) s += x < p ? x : p; }
      if (s > summe) lo = lam; else hi = lam;
    }
    const lam = (lo + hi) / 2;
    let s = 0, frei = 0;
    for (let i = a; i < b; i++) {
      const x = r[i] - lam, y = x > 0 ? (x < p ? x : p) : 0;
      g[i] = y; s += y; if (y > 0 && y < p) frei++;
    }
    if (frei) {
      const d = (summe - s) / frei;
      for (let i = a; i < b; i++) if (g[i] > 0 && g[i] < p) g[i] = Math.min(p, Math.max(0, g[i] + d));
    }
  }

  /* Einsatz eines BHKW-Parks. speicherH = null: unbegrenzt verschiebbar (Biomethan). */
  function einsatz(r, pMax, energie, speicherH) {
    const n = r.length, g = new Float64Array(n), stand = new Float64Array(n);
    if (!(energie > 0)) return { g, stand, voll: 0 };
    const zu = energie / n;
    if (pMax * DT < zu * (1 - 1e-9)) throw new Error("Leistung reicht nicht für die Energiemenge.");
    if (speicherH === null) { einebnen(r, 0, n, pMax, energie / DT, g); return { g, stand: null, voll: null }; }
    const voll = speicherH * zu / DT, tol = 1e-9 * Math.max(energie, 1);
    const stapel = [[0, n, voll / 2, voll / 2]];
    while (stapel.length) {
      const [a, b, sa, sb] = stapel.pop();
      einebnen(r, a, b, pMax, (sa - sb + zu * (b - a)) / DT, g);
      let s = sa, wo = -1, max = tol, grenze = 0;
      for (let i = a; i < b - 1; i++) {
        s += zu - g[i] * DT;
        if (s - voll > max) { max = s - voll; wo = i; grenze = voll; }
        if (-s > max) { max = -s; wo = i; grenze = 0; }
      }
      if (wo >= 0) stapel.push([a, wo + 1, sa, grenze], [wo + 1, b, grenze, sb]);
    }
    for (let i = 0, s = voll / 2; i < n; i++) { s += zu - g[i] * DT; stand[i] = s; }
    return { g, stand, voll };
  }

  function entpacke(b64) {
    const roh = typeof atob === "function" ? atob(b64) : Buffer.from(b64, "base64").toString("binary");
    const u = new Uint16Array(roh.length / 2);
    for (let i = 0; i < u.length; i++) u[i] = roh.charCodeAt(2 * i) | (roh.charCodeAt(2 * i + 1) << 8);
    return u;
  }

  function profil(p) {
    const w = entpacke(p.wind), s = entpacke(p.pv), l = entpacke(p.netzlast), h = entpacke(p.wasser), n = p.n;
    const wind = new Float64Array(n), pv = new Float64Array(n), netzlast = new Float64Array(n), wasser = new Float64Array(n);
    let summe = 0;
    for (let i = 0; i < n; i++) { wind[i] = w[i] / p.cf; pv[i] = s[i] / p.cf; netzlast[i] = l[i] / p.last; wasser[i] = h[i] / p.ws; summe += netzlast[i]; }
    return { jahr: p.jahr, n, stunden: n * DT, wind, pv, netzlast, wasser, wasserMittel: wasser.reduce((a, b) => a + b, 0) / n, mwh: summe * DT };
  }

  /* Summen der Region. bm_max: Biomethan höchstens so viel, wie die Förderung in Stunden zulässt; begrenzt nur die Laufzeit */
  function zone(daten, auswahl) {
    const z = { wind: 0, pv: 0, bg_mw: 0, bg_mwh: 0, bm_mw: 0, bm_mwh: 0, bm_max: 0, ew: 0, wind_n: 0, pv_n: 0, bg_n: 0, bm_n: 0,
      bg_n0: 0, bg_mw0: 0, bm_n0: 0, bm_mw0: 0, we_n: 0, we_mw: 0, wa: 0, we: 0 }, felder = Object.keys(z);
    z.gwh = 0; z.la = 0;
    for (const i of auswahl) {
      const k = daten.kreise[i];
      for (const f of felder) z[f] += k[f];
      if (k.gwh === null) z.la += k.la / 1e6; else z.gwh += k.gwh;
    }
    z.ewGesamt = daten.ew;
    z.bm_gefoerdert = z.bm_max; z.bm_max = Math.max(z.bm_mwh, z.bm_max);
    return z;
  }

  /* Zone mit geänderter Gasmenge (1 = unverändert). Die vorhandenen Motoren bleiben. Biomethan läuft höchstens
     so lange, wie gefördert wird; für mehr Biomethan kommt deshalb Leistung dazu. */
  function menge(z, biogas, biomethan) {
    return { ...z, bg_mwh: z.bg_mwh * biogas, bm_mwh: z.bm_mwh * biomethan, bm_mw: z.bm_mw * Math.max(1, z.bm_mwh > 0 ? z.bm_mwh * biomethan / z.bm_max : 1) };
  }

  /* In wie viele getrennte Teile zerfällt die Auswahl? (Kreise oder Gemeinden, verbunden über gemeinsame Grenzen) */
  function teile(daten, auswahl) {
    const offen = new Set(auswahl);
    let n = 0;
    while (offen.size) {
      const rand = [offen.values().next().value];
      offen.delete(rand[0]); n++;
      while (rand.length) for (const j of daten.kreise[rand.pop()].nb) if (offen.delete(j)) rand.push(j);
    }
    return n;
  }

  /* Last, Wind, Sonne, weitere Erneuerbare und Stromlücke der Region. z.wa, z.we: mittlere Leistung 2025 von Wasserkraft und übrigen */
  function grundlage(p, z) {
    const f = z.la + z.gwh * 1000 / p.mwh, luecke = new Float64Array(p.n);
    let last = 0, wind = 0, pv = 0, weitere = 0;
    for (let i = 0; i < p.n; i++) {
      const l = p.netzlast[i] * f, w = p.wind[i] * z.wind, s = p.pv[i] * z.pv, e = p.wasser[i] * z.wa + z.we;
      luecke[i] = l - w - s - e; weitere += e; last += l; wind += w; pv += s;
    }
    return { luecke, anteil: f, last: last * DT, wind: wind * DT, pv: pv * DT, weitere: weitere * DT };
  }

  function kennzahlen(r) {
    let max = -Infinity, wann = 0, plus = 0, minus = 0, unter = 0;
    for (let i = 0; i < r.length; i++) {
      if (r[i] > max) { max = r[i]; wann = i; }
      if (r[i] >= 0) plus += r[i]; else { minus -= r[i]; unter++; }
    }
    return { max, wann, plus: plus * DT, minus: minus * DT, stundenUnterNull: unter * DT };
  }

  /* Anteil des Strombedarfs, den Sonne, Wind, Biogas und Biomethan decken. k = Kennzahlen der Stromlücke, last in MWh.
     zeitgleich: nur Strom, der in derselben Viertelstunde gebraucht wird. bilanz: Jahressumme einschließlich Überschuss. */
  function deckung(k, last) {
    return last > 0 ? { zeitgleich: 1 - k.plus / last, bilanz: 1 - (k.plus - k.minus) / last } : null;
  }

  /* Ein Lauf. laufzeit null = wie heute (Menge / vorhandene Leistung) */
  function simuliere(p, z, basis, laufzeitBiogas, speicherH, laufzeitBiomethan) {
    const leistung = (e, mw, h) => e <= 0 ? 0 : Math.max(h ? e / h : mw, e / p.stunden);
    const pg = leistung(z.bg_mwh, z.bg_mw, laufzeitBiogas), pm = leistung(z.bm_mwh, z.bm_mw, laufzeitBiomethan);
    const bg = einsatz(basis.luecke, pg, z.bg_mwh, speicherH);
    const zwischen = basis.luecke.map((x, i) => x - bg.g[i]);
    const bm = einsatz(zwischen, pm, z.bm_mwh, null);
    const rest = zwischen.map((x, i) => x - bm.g[i]);
    const stetig = (z.bg_mwh + z.bm_mwh) / p.stunden;
    return { biogas: bg.g, speicher: bg.stand, voll: bg.voll, biomethan: bm.g, rest, stetig, pBiogas: pg, pBiomethan: pm,
      ueberbauung: z.bg_mwh > 0 ? pg * p.stunden / z.bg_mwh : null };
  }

  /* Große Batteriespeicher, gleiche Methode wie batterie() in simulation.py: erst kleinste größte Lücke, dann möglichst
     wenig fehlender Strom. leistung > 0 liefert, < 0 lädt. */
  const WIRKUNGSGRAD = 0.85;
  function batterie(r, pMax, kap) {
    const n = r.length, halb = kap / 2, f = Math.sqrt(WIRKUNGSGRAD), lade = f * DT, liefere = DT / f;
    const g = new Float64Array(n), stand = new Float64Array(n).fill(halb);
    let spitze = -Infinity;
    for (let i = 0; i < n; i++) if (r[i] > spitze) spitze = r[i];
    if (!(pMax > 0 && kap > 0) || spitze <= 0) return { g, stand, rest: Float64Array.from(r), geladen: 0, geliefert: 0 };
    /* Mindestfüllstand, damit die Lücke später nie über grenze steigt */
    const bedarf = (grenze, ausNetz) => {
      const s = new Float64Array(n + 1); s[n] = halb;
      for (let i = n - 1; i >= 0; i--) {
        const x = r[i]; let w;
        if (x > grenze) { w = s[i + 1] + (x - grenze) * liefere; if (w > kap) { if (ausNetz) return null; w = kap; } }
        else if (ausNetz) w = Math.max(0, s[i + 1] - Math.min(pMax, grenze - x) * lade);
        else w = x < 0 ? Math.max(0, s[i + 1] - Math.min(pMax, -x) * lade) : s[i + 1];
        s[i] = w;
      }
      return !ausNetz || s[0] <= halb ? s : null;
    };
    let oben = spitze, unten = Math.max(0, spitze - pMax);
    while (oben - unten > 1e-5 * Math.max(1, spitze)) { const m = (unten + oben) / 2; if (bedarf(m, true)) oben = m; else unten = m; }
    const muss = bedarf(oben, true), soll = bedarf(oben, false), platz = new Float64Array(n + 1); platz[n] = halb;
    for (let i = n - 1; i >= 0; i--) platz[i] = Math.min(kap, platz[i + 1] + Math.min(pMax, Math.max(r[i], 0)) * liefere);
    let s = halb, geladen = 0, geliefert = 0;
    for (let i = 0; i < n; i++) {
      const x = r[i]; let y;
      if (s < muss[i + 1] && x <= oben) y = -Math.min(pMax, oben - x, Math.max((muss[i + 1] - s) / lade, Math.min(-x, (platz[i + 1] - s) / lade)));
      else if (x < 0) y = -Math.max(0, Math.min(pMax, -x, (platz[i + 1] - s) / lade));
      else y = Math.min(pMax, x, Math.max(x - oben, (s - Math.max(muss[i + 1], Math.min(soll[i + 1], platz[i + 1]))) / liefere, 0));
      s -= y > 0 ? y * liefere : y * lade;
      if (y > 0) geliefert += y * DT; else geladen -= y * DT;
      g[i] = y; stand[i] = s;
    }
    return { g, stand, rest: Float64Array.from(r, (x, i) => x - g[i]), geladen, geliefert };
  }

  const kern = { DT, WIRKUNGSGRAD, batterie, einsatz, profil, zone, menge, teile, grundlage, kennzahlen, deckung, simuliere };
  if (typeof module !== "undefined" && module.exports) module.exports = kern; else global.RL_KERN = kern;
})(typeof window !== "undefined" ? window : globalThis);
