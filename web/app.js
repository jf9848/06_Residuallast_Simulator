/* Oberfläche. Gerechnet wird in kern.js, Daten liegen in daten/. Keine Cookies, keine fremden Server. */
{
  "use strict";
  const K = window.RL_KERN, D = window.RL_DATEN, $ = (id) => document.getElementById(id);
  const NS = "http://www.w3.org/2000/svg", WOCHE = 7 * 96;
  const zahl = (x, st = 0) => Number(x).toLocaleString("de-DE", { minimumFractionDigits: st, maximumFractionDigits: st });
  const gerundet = (x) => zahl(x, x && Math.abs(x) < 10 ? 1 : 0);
  const mw = (x) => Math.abs(x) >= 0.0005 && Math.abs(x) < 0.9995 ? `${zahl(x * 1000)} kW` : `${gerundet(x)} MW`;
  const gwh = (mwh) => Math.abs(mwh) >= 0.5 && Math.abs(mwh) < 999.5 ? `${zahl(mwh)} MWh` : `${gerundet(mwh / 1000)} GWh`;
  const datum = (ms, opt) => new Intl.DateTimeFormat("de-DE", { timeZone: "Europe/Berlin", ...opt }).format(ms);
  const sicher = (t) => String(t).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
  const S = { wahl: new Set(), jahr: D.jahre.includes(2024) ? 2024 : D.jahre.at(-1), start: 0, folge: "max", ebene: "k", neu: false, batt: false };
  const profile = {};
  let P, Z0, Z, B, L, G, M = null, BATT = [0, 0, 0, 0, 0, 0, 0, 0, 0], lauf = 0;
  /* P Wetterjahr, Z0 Region heute, Z mit geänderter Gasmenge, B ohne Biogas, L Biogas nach Bedarf, G gleichmäßig,
     M zusätzlich große Batterien (null = nicht gewählt), BATT Speicher der Region */

  /* ---------- Ebene: Landkreise oder Gemeinden ---------- */
  const EBENEN = { k: { daten: D, eine: "ein Kreis", viele: "Kreise", ein: "einen Kreis" }, g: { daten: null, eine: "eine Gemeinde", viele: "Gemeinden", ein: "eine Gemeinde" } };
  const E = () => EBENEN[S.ebene], R = () => E().daten;

  /* ---------- Karte ---------- */
  const karte = $("karte"), GRENZE = 330;                  // ab dieser Kartenbreite (von 1000) sind Gemeinden zu klein zum Antippen
  const gruppe = () => karte.appendChild(document.createElementNS(NS, "g"));
  const gKreise = gruppe(), gGemeinden = gruppe();
  function pfad(k, i, art, ziel) {
    const p = document.createElementNS(NS, "path"), t = document.createElementNS(NS, "title");
    p.setAttribute("d", k.d); p.dataset[art] = i; t.textContent = k.name; p.append(t); ziel.append(p);
    return p;
  }
  const kreisPfade = D.kreise.map((k, i) => pfad(k, i, "k", gKreise)), kasten = kreisPfade.map((p) => p.getBBox());
  const gemPfade = [], gemGruppe = [];                     // je Kreis erst gezeichnet, wenn er zu sehen ist
  let sicht = [0, 0, D.breite, D.hoehe];
  function zeige(v) { sicht = v; karte.setAttribute("viewBox", v.map((x) => x.toFixed(1)).join(" ")); gemeindenZeichnen(); }
  function gemeindenZeichnen() {
    const g = S.ebene === "g" && EBENEN.g.daten, [x, y, w, h] = sicht, mit = new Set(g ? [...S.wahl].map((i) => g.kreise[i].kreis) : []);
    karte.classList.toggle("fern", !!g && w > GRENZE);
    kasten.forEach((b, i) => {
      const da = !!g && (mit.has(i) || w <= GRENZE && b.x < x + w * 1.1 && b.x + b.width > x - w * .1 && b.y < y + h * 1.1 && b.y + b.height > y - h * .1);
      if (da && !gemGruppe[i]) {
        gemGruppe[i] = document.createElementNS(NS, "g");
        for (const j of g.jeKreis[i]) gemPfade[j] = pfad(g.kreise[j], j, "g", gemGruppe[i]);
        gGemeinden.append(gemGruppe[i]); faerbe();
      }
      if (gemGruppe[i]) gemGruppe[i].style.display = da ? "" : "none";
      kreisPfade[i].style.display = da ? "none" : "";
    });
  }
  function faerbe() {
    const d = R(), nb = new Set([...S.wahl].flatMap((i) => d.kreise[i].nb)), art = (i) => S.wahl.has(i) ? "wahl" : nb.has(i) ? "nachbar" : "";
    kreisPfade.forEach((p, i) => p.setAttribute("class", S.ebene === "k" ? art(i) : ""));
    if (S.ebene === "g") gemPfade.forEach((p, i) => p.setAttribute("class", art(i)));
  }
  function skaliere(f, mx = 0.5, my = 0.5) {
    const [x, y, w, h] = sicht, nw = Math.min(D.breite * 1.4, Math.max(S.ebene === "g" ? 24 : 60, w * f)), nh = h * nw / w;
    zeige([x + (w - nw) * mx, y + (h - nh) * my, nw, nh]);
  }
  function aufKasten(kaesten, rand) {
    const x0 = Math.min(...kaesten.map((b) => b.x)), y0 = Math.min(...kaesten.map((b) => b.y));
    const x1 = Math.max(...kaesten.map((b) => b.x + b.width)), y1 = Math.max(...kaesten.map((b) => b.y + b.height));
    const s = Math.max(x1 - x0, y1 - y0) * rand;
    zeige([(x0 + x1 - s) / 2, (y0 + y1 - s) / 2, s, s]);
  }
  function aufAuswahl() {
    const w = [...S.wahl];
    if (S.ebene === "k") return aufKasten(w.map((i) => kasten[i]), 1.9);
    aufKasten(w.map((i) => kasten[R().kreise[i].kreis]), 1.2);   // zeichnet die Gemeinden, danach genau zoomen
    aufKasten(w.map((i) => gemPfade[i].getBBox()), w.length > 1 ? 1.5 : 3.5);
  }
  $("nah").onclick = () => skaliere(1 / 1.5); $("fern").onclick = () => skaliere(1.5);
  $("alles").onclick = () => zeige([0, 0, D.breite, D.hoehe]); $("auswahl-zoom").onclick = aufAuswahl;

  /* Ziehen mit der Maus, Ziehen und Zoomen mit zwei Fingern. Ein Finger scrollt weiter die Seite. */
  const finger = new Map(); let gezogen = false;
  karte.onpointerdown = (e) => { finger.set(e.pointerId, [e.clientX, e.clientY]); if (finger.size === 1) gezogen = false; };
  karte.onpointermove = (e) => {
    const alt = finger.get(e.pointerId);
    if (!alt || e.pointerType === "touch" && finger.size < 2) return;
    const m = sicht[2] / karte.clientWidth, dx = e.clientX - alt[0], dy = e.clientY - alt[1];
    if (!gezogen && Math.hypot(dx, dy) < 5) return;
    if (!gezogen) { gezogen = true; karte.setPointerCapture(e.pointerId); }
    const andere = [...finger].find(([id]) => id !== e.pointerId)?.[1], n = finger.size;
    finger.set(e.pointerId, [e.clientX, e.clientY]);
    zeige([sicht[0] - dx * m / n, sicht[1] - dy * m / n, sicht[2], sicht[3]]);
    if (andere) { const k = karte.getBoundingClientRect(), f = Math.hypot(alt[0] - andere[0], alt[1] - andere[1]) / Math.max(10, Math.hypot(e.clientX - andere[0], e.clientY - andere[1])); skaliere(f, ((e.clientX + andere[0]) / 2 - k.left) / k.width, ((e.clientY + andere[1]) / 2 - k.top) / k.height); }
  };
  karte.onpointerup = karte.onpointercancel = (e) => finger.delete(e.pointerId);

  const infoText = () => S.ebene === "k" ? "Tippe auf einen Kreis, um ihn hinzuzufügen oder zu entfernen. Mehrere Kreise müssen aneinandergrenzen."
    : "Tippe auf eine Gemeinde, um sie hinzuzufügen oder zu entfernen. Aus der Ferne siehst du Kreise: Ein Tipp darauf zoomt hinein.";
  karte.onpointerover = (e) => {
    const q = e.target.dataset || {}, k = q.g ? EBENEN.g.daten.kreise[q.g] : D.kreise[q.k];
    $("kreisinfo").textContent = k ? `${k.name}: ${mw(k.wind)} Wind, ${mw(k.pv)} Sonne, ${mw(k.we_mw)} weitere Erneuerbare, ${mw(k.bg_mw + k.bm_mw)} Biogas und Biomethan` : infoText();
  };
  karte.onpointerleave = (e) => { finger.delete(e.pointerId); $("kreisinfo").textContent = infoText(); };
  karte.onclick = (e) => {
    const q = e.target.dataset || {};
    if (gezogen) { gezogen = false; return; }
    if (S.ebene === "g" && q.k) return aufKasten([kasten[q.k]], 1.15);
    const i = q.g ?? q.k;
    if (i !== undefined) schalte(+i);
  };

  function meldung(text, knopf, tun) {
    const m = $("meldung"); m.textContent = text || "";
    if (knopf) { const b = document.createElement("button"); b.type = "button"; b.textContent = knopf; b.onclick = () => { meldung(); tun(); }; m.append(document.createElement("br"), b); }
  }
  function schalte(i) {
    const d = R(), k = d.kreise[i], neu = new Set(S.wahl);
    const vonVorn = () => { S.wahl = new Set([i]); regionNeu(); if (S.ebene === "k") aufAuswahl(); };
    meldung();
    if (S.neu) { S.neu = false; return vonVorn(); }
    if (neu.has(i)) {
      neu.delete(i);
      if (!neu.size) return meldung(`Mindestens ${E().eine} muss gewählt bleiben.`);
      if (K.teile(d, neu) > K.teile(d, S.wahl)) return meldung(`Ohne ${k.name} würde deine Region in zwei Teile zerfallen. Entferne zuerst ${E().ein} am Rand.`);
    } else {
      if (!k.nb.some((j) => neu.has(j))) return meldung(`${k.name} grenzt nicht an deine Region.`, `Neu beginnen mit ${k.name}`, vonVorn);
      neu.add(i);
    }
    S.wahl = neu; regionNeu();
  }
  $("von-vorn").onclick = () => { S.neu = true; meldung(`Tippe auf der Karte auf ${E().ein} oder benutze die Suche. Deine bisherige Auswahl wird dann ersetzt.`); };

  const treffer = (t) => { t = t.trim().toLowerCase(); return t ? R().kreise.flatMap((k, i) => k.name.toLowerCase().includes(t) ? [i] : []) : []; };
  $("feld").oninput = () => { $("liste").innerHTML = treffer($("feld").value).sort((a, b) => R().kreise[a].name.length - R().kreise[b].name.length).slice(0, 30).map((i) => `<option value="${sicher(R().kreise[i].name)}">`).join(""); };
  $("suche").onsubmit = (e) => {
    e.preventDefault();
    const d = R(), t = $("feld").value, alle = treffer(t), genau = alle.filter((i) => d.kreise[i].name.toLowerCase() === t.trim().toLowerCase()), teil = genau.length ? genau : alle;
    if (teil.length !== 1) return meldung(teil.length ? `Mehrere Treffer: ${teil.slice(0, 5).map((i) => d.kreise[i].name).join(", ")}${teil.length > 5 ? " und weitere" : ""}. Bitte genauer eingeben.` : `Unter diesem Namen gibt es ${S.ebene === "k" ? "keinen Kreis" : "keine Gemeinde"}.`);
    if (S.wahl.has(teil[0]) && !S.neu) return meldung(`${d.kreise[teil[0]].name} ist schon in deiner Region.`);
    $("feld").value = ""; schalte(teil[0]);
    if (S.wahl.has(teil[0])) aufAuswahl();
  };

  function ladeSkript(datei, fertig, fehler) {
    const s = document.createElement("script");
    s.src = `daten/${datei}`; s.onload = fertig; s.onerror = fehler; document.head.append(s);
  }
  function gemeindenAuspacken() {
    const { felder, zeilen } = window.RL_GEMEINDEN, nr = new Map(D.kreise.map((k, i) => [k.ags, i])), jeKreis = D.kreise.map(() => []);
    const liste = zeilen.map((z, j) => { const g = Object.fromEntries(felder.map((f, i) => [f, z[i]])); g.kreis = nr.get(g.ags.slice(0, 5)); jeKreis[g.kreis].push(j); return g; });
    delete window.RL_GEMEINDEN;
    EBENEN.g.daten = { kreise: liste, ew: D.ew, jeKreis };
  }
  function wechsle(zu) {
    if (zu === "g" && !EBENEN.g.daten) {
      meldung("Die Gemeinden werden geladen …");
      return ladeSkript("gemeinden.js", () => { gemeindenAuspacken(); meldung(); wechsle(zu); }, () => { meldung("Die Gemeinden konnten nicht geladen werden. Lade die Seite neu und versuche es noch einmal."); $("ebene-k").checked = true; });
    }
    if (zu === S.ebene || !$(`ebene-${zu}`).checked) return;
    const g = EBENEN.g.daten, wahl = [...S.wahl];
    S.wahl = new Set(zu === "g" ? wahl.flatMap((i) => g.jeKreis[i]) : wahl.map((i) => g.kreise[i].kreis));   // gleiche Region, andere Einteilung
    S.ebene = zu; S.neu = false; meldung(); $("feld").value = ""; $("liste").innerHTML = "";
    $("such-text").textContent = zu === "k" ? "Landkreis oder Stadt suchen" : "Gemeinde suchen";
    $("feld").placeholder = zu === "k" ? "zum Beispiel Borken" : "zum Beispiel Ahaus";
    $("kreisinfo").textContent = infoText();
    regionNeu(); aufAuswahl();
  }
  for (const e of ["k", "g"]) $(`ebene-${e}`).onchange = () => wechsle(e);

  /* ---------- Einstellungen ---------- */
  $("jahr").innerHTML = D.jahre.map((j) => `<option${j === S.jahr ? " selected" : ""}>${j}</option>`).join("");
  const heute = { bg: 0, bm: 0 };                          // mittlere Laufzeit der vorhandenen Motoren mit der Ausgangsmenge
  const EINSP = D.einspeisung;
  function bedarfHinweis() {
    const g = [...new Set([...S.wahl].map((i) => R().kreise[i].ags.slice(0, 5)))].filter((a) => D.geheim.includes(a)).map(kreisName), t = [];
    if (g.length) t.push(`Der Stromverbrauch der Industrie ist hier geheim und deshalb geschätzt: ${g.join(", ")}.`);
    if (S.ebene === "g") t.push("Der Strombedarf einzelner Gemeinden ist nur grob nach Einwohnern aus dem Wert des Kreises geschätzt. Große Betriebe können ihn stark verändern.");
    $("bedarf-hinweis").textContent = t.join(" "); $("bedarf-hinweis").hidden = !t.length;
  }
  const kreisName = (a) => D.kreise.find((k) => k.ags === a).name;
  $("geheim-text").textContent = `Für ${D.geheim.length} Kreise ist der Verbrauch der Industrie geheim. Er ist dort nach der Zahl der Erwerbstätigen geschätzt: ${D.geheim.map(kreisName).join(", ")}.`;
  function regionNeu() {
    const d = R(), n = S.wahl.size;
    faerbe();
    const knoepfe = [...S.wahl].map((i) => `<li><button type="button" data-i="${i}" aria-label="${sicher(d.kreise[i].name)} entfernen">${sicher(d.kreise[i].name)} ×</button></li>`).join("");
    $("gewaehlt").innerHTML = n > 10 ? `<details><summary>${n} ${E().viele} gewählt</summary><ul>${knoepfe}</ul></details>` : `<ul>${knoepfe}</ul>`;
    bedarfHinweis();
    BATT = [0, 0, 0, 0, 0, 0, 0, 0, 0];                    // je Klasse Anzahl, MW, MWh: bis 30 kWh, bis 1 MWh, größer
    for (const i of S.wahl) (window.RL_WEITERE?.speicher[d.kreise[i].ags] || []).forEach((x, j) => { BATT[j] += x; });
    $("batterie-an").disabled = !BATT[6];
    $("batterie-an-text").textContent = BATT[6] ? `In der Region: ${zahl(BATT[6])} Speicher über 1 MWh, zusammen ${mw(BATT[7])} und ${mwh(BATT[8])}. Sie laufen nach Biogas und Biomethan.` : "In dieser Region gibt es keine Batteriespeicher über 1 MWh.";
    Z0 = K.zone(d, S.wahl);
    heute.bg = Z0.bg_mwh > 0 ? Z0.bg_mwh / Z0.bg_mw : 0; heute.bm = Z0.bm_mwh > 0 ? Z0.bm_mwh / Z0.bm_mw : 0;
    for (const f of ["biogas", "biogas-m"]) $(f).disabled = !heute.bg;
    for (const f of ["biomethan", "biomethan-m"]) $(f).disabled = !heute.bm;
    if (heute.bg) $("biogas").min = Math.min(1000, Math.floor(heute.bg * 0.8));
    if (heute.bm) { $("biomethan").max = Math.round(Z0.bm_max / Z0.bm_mw); $("biomethan").min = Math.min(300, Math.floor(heute.bm * 0.8)); }
    S.bg = null; S.bm = null;                              // null = Motoren wie heute
    mengeNeu(); anlagen(); herleitung();
    lade();
  }
  const anteil = (id) => 1 + $(id).value / 100;
  function mengeNeu() { Z = K.menge(Z0, anteil("biogas-m"), anteil("biomethan-m")); }
  $("gewaehlt").onclick = (e) => { const b = e.target.closest("button"); if (b) schalte(+b.dataset.i); };
  $("jahr").onchange = () => { S.jahr = +$("jahr").value; S.folge = "max"; lade(); };
  $("batterie-an").onchange = () => { S.batt = $("batterie-an").checked; rechne(); };
  let uhr;
  const spaeter = () => { beschrifte(); clearTimeout(uhr); uhr = setTimeout(rechne, 90); };
  $("speicher").oninput = spaeter;
  $("biogas").oninput = () => { S.bg = +$("biogas").value; spaeter(); };
  $("biomethan").oninput = () => { S.bm = +$("biomethan").value; spaeter(); };
  $("biogas-m").oninput = $("biomethan-m").oninput = () => { mengeNeu(); spaeter(); };
  $("heute").onclick = () => { S.batt = $("batterie-an").checked = false; $("biogas-m").value = 0; $("biomethan-m").value = 0; regionNeu(); };
  const stunden = () => P ? P.stunden : 8760;
  const leistung = (e, vorhanden, h) => e > 0 ? Math.max(h ? e / h : vorhanden, e / stunden()) : 0;   // wie in kern.js
  const fach = (u) => u > 50 ? "mehr als 50-fach" : `${zahl(u, 1)}-fach`;   // darüber speisen die Motoren praktisch nichts ein
  const faktor = (p, h) => Math.abs(p / h - 1) < 0.02 ? "wie heute" : `${zahl(p / h, 1)}-mal so viel wie heute`;
  const prozent = (x) => x ? `${x > 0 ? "+" : "−"}${Math.abs(x)} %` : "unverändert";
  /* Überbauung des Anlagenparks = Leistung aller Biogas- und Biomethan-Motoren / Leistung bei Dauerbetrieb */
  function indikator(pg, pm, T) {
    const e = Z.bg_mwh + Z.bm_mwh, p = pg + pm, u = p * T / e, e0 = Z0.bg_mwh + Z0.bm_mwh, u0 = e0 > 0 ? (leistung(Z0.bg_mwh, Z0.bg_mw) + leistung(Z0.bm_mwh, Z0.bm_mw)) * T / e0 : 0;
    $("indikator").hidden = !(e > 0);
    $("ueber-region").innerHTML = e > 0 ? `<b>In deiner Region</b> würden für die ganze Menge an Biogas und Biomethan ${mw(e / T)} genügen, wenn die Motoren rund um die Uhr liefen. Eingestellt sind ${mw(p)}. ${u > 50 ? "Die Motoren liefern fast nichts, die Überbauung ist deshalb rechnerisch sehr groß." : `Das ist eine <b>${zahl(u, 1)}-fache Überbauung</b>. Dieselbe Zahl ergibt sich aus den Stunden im Jahr geteilt durch die mittlere Laufzeit: ${zahl(T)} ÷ ${zahl(e / p)} = ${zahl(u, 1)}.`}` : ohne("Biogas- oder Biomethan", Z0.bg_n + Z0.bm_n);
    if (!(e > 0)) return;
    const x = (v) => Math.min(100, Math.max(0, Math.log(v) / Math.log(10) * 100));   // gleiche Abstände je Verdopplung, 1- bis 10-fach
    $("ind-zahl").textContent = u > 50 ? "über 50-fach" : fach(u);
    $("ind-text").textContent = `Eingestellt sind ${mw(p)}. Bei Betrieb rund um die Uhr würden ${mw(e / T)} genügen.`;
    $("ind-skala").innerHTML = `<div class="spur"><i style="width:${x(u)}%"></i>${u0 ? `<s style="left:${x(u0)}%"></s>` : ""}</div>` + [1, 2, 4, 8].map((v) => `<span style="left:${x(v)}%">${v}-fach</span>`).join("");
    $("ind-teile").innerHTML = [["Biogas", Z.bg_mwh, pg], ["Biomethan", Z.bm_mwh, pm]].filter((q) => q[1] > 0).map(([n, a, b]) => `<span>${n} <b>${fach(b * T / a)}</b></span>`).join("") + (u0 ? `<span><s></s>heute <b>${fach(u0)}</b></span>` : "");
  }
  /* Hinweis, wenn es in der Region keine elektrische Energiemenge gibt */
  const ohne = (name, n) => n ? `Für die ${name}-Motoren dieser Region gibt es ${EINSP} keine gemeldete Einspeisung. Deshalb gibt es hier nichts einzustellen.` : `In dieser Region sind keine ${name}-Motoren in Betrieb.`;
  function beschrifte() {
    const pg = leistung(Z.bg_mwh, Z.bg_mw, S.bg), pm = leistung(Z.bm_mwh, Z.bm_mw, S.bm), T = stunden();
    $("speicher-o").textContent = `${$("speicher").value} Stunden`;
    for (const [f, h, e, p, gewaehlt, p0] of [["biogas", heute.bg, Z.bg_mwh, pg, S.bg, Z0.bg_mw], ["biomethan", heute.bm, Z.bm_mwh, pm, S.bm, Z0.bm_mw]]) {
      const name = f === "biogas" ? "Biogas" : "Biomethan";
      if (h && gewaehlt === null) $(f).value = e / p;
      $(`${f}-o`).textContent = h ? `${zahl(e / p)} Stunden` : "";
      $(`${f}-m-o`).textContent = h ? prozent(+$(`${f}-m`).value) : "";
      $(`${f}-m-t`).textContent = h ? `${gwh(e)} Strom im Jahr${+$(`${f}-m`).value ? "" : `, so viel wie ${EINSP} eingespeist`}.` : "";
      $(`${f}-t`).textContent = !h ? ohne(name, f === "biogas" ? Z0.bg_n : Z0.bm_n)
        : `Leistung: ${mw(p)}, ${faktor(p, p0)}. ` + `Überbauung: ${fach(T * p / e)}.` + (f === "biogas" || Z0.bm_mwh > Z0.bm_gefoerdert ? "" : ` Gefördert werden hier höchstens ${zahl(Z0.bm_gefoerdert / Z0.bm_mw)} Stunden.`);
    }
    indikator(pg, pm, T);
    rechenweg(pg, pm);
  }

  /* ---------- Anlagen heute ---------- */
  const TRAEGER = [["Sonne", "pv", "pv_n", "--sonne", "Solaranlagen", "Solaranlage"], ["Wind", "wind", "wind_n", "--wind", "Windräder an Land", "Windrad an Land"], ["Weitere Erneuerbare", "we_mw", "we_n", "--weitere", "Anlagen", "Anlage"], ["Biogas", "bg_mw", "bg_n", "--biogas", "Motoren", "Motor"], ["Biomethan", "bm_mw", "bm_n", "--biomethan", "Motoren", "Motor"]];
  const farbe = (f) => `<i class="farbe" style="background:var(${f})"></i>`;
  function anlagen() {
    const d = R(), gesamt = TRAEGER.reduce((a, [, f]) => a + Z0[f], 0);
    $("anlagen-text").textContent = `Zusammen können die Anlagen höchstens ${mw(gesamt)} liefern. In der Region leben ${zahl(Z0.ew)} Menschen.`;
    $("anlagen").innerHTML = TRAEGER.map(([n, f, c, v, viele, eins]) => `<div class="kachel"><h3>${farbe(v)}${n}</h3><p class="gross">${mw(Z0[f])}</p><p>${zahl(Z0[c])} ${Z0[c] === 1 ? eins : viele}</p></div>`).join("");
    const summe = (k) => TRAEGER.reduce((a, [, f]) => a + k[f], 0), liste = [...S.wahl].map((i) => d.kreise[i]).sort((a, b) => summe(b) - summe(a));
    const oben = liste.slice(0, 12), rest = liste.slice(12), m = Math.max(1e-9, summe(liste[0]));
    $("aufteilung").innerHTML = liste.length < 2 ? "" : `<h3>Installierte Leistung nach ${S.ebene === "k" ? "Kreisen" : "Gemeinden"}</h3><div class="legende">${TRAEGER.map(([n, , , v]) => `<span>${farbe(v)}${n}</span>`).join("")}</div>`
      + oben.map((k) => `<div class="bz"><span>${sicher(k.name)}</span><div class="stapel" style="width:${summe(k) / m * 100}%">${TRAEGER.filter(([, f]) => k[f] > 0).map(([n, f, , v]) => `<i title="${n}: ${mw(k[f])}" style="flex-grow:${k[f]};background:var(${v})"></i>`).join("")}</div><b>${mw(summe(k))}</b></div>`).join("")
      + (rest.length ? `<p class="klein">${rest.length === 1 ? `Dazu kommt noch ${E().eine} mit` : `Dazu kommen ${rest.length} weitere ${E().viele} mit zusammen`} ${mw(rest.reduce((a, k) => a + summe(k), 0))}. Alle Werte stehen in der Tabelle.</p>` : "");
    $("anlagen-tabelle").innerHTML = `<thead><tr><th>${S.ebene === "k" ? "Kreis" : "Gemeinde"}</th>${TRAEGER.map(([n]) => `<th>${n} in MW</th>`).join("")}<th>Zusammen in MW</th></tr></thead><tbody>${liste.map((k) => `<tr><td>${sicher(k.name)}</td>${TRAEGER.map(([, f]) => `<td>${zahl(k[f], 1)}</td>`).join("")}<td>${zahl(summe(k), 1)}</td></tr>`).join("")}</tbody>`;
  }

  /* Weitere Erneuerbare vor Ort (mitgerechnet) je Quelle und Wind auf See (nur Anzeige) */
  function weitere() {
    const W = window.RL_WEITERE;
    if (!W || !B) return;
    const n = W.quellen.map(() => 0), p = W.quellen.map(() => 0), e = W.quellen.map(() => 0);
    for (const i of S.wahl) for (const [q, a, m, m1] of W.orte[R().kreise[i].ags] || []) { n[q] += a; p[q] += m; e[q] += m1; }
    const vorOrt = e.reduce((a, b) => a + b, 0), see = W.see[2] * 1000 * Z0.ew / Z0.ewGesamt;
    const zeile = (t, a, l, m, d) => `<tr><td>${t}</td><td>${a}</td><td>${l}</td><td>${m}</td><td>${d}</td></tr>`;
    $("weitere").innerHTML = `<thead><tr><th>Quelle</th><th>Anlagen</th><th>Leistung</th><th>${W.jahr}<br>eingespeist</th><th>Ganz Deutschland</th></tr></thead><tbody>`
      + W.quellen.map(([t, d], q) => zeile(t, zahl(n[q]), n[q] ? mw(p[q]) : "–", n[q] ? gwh(e[q]) : "–", `${zahl(d / 1000, 1)} TWh`)).join("") + "</tbody>";
    const pz = (x) => { const v = 100 * x / B.last; return v < 0.05 ? "unter 0,1 %" : `${zahl(v, v < 10 ? 1 : 0)} %`; };
    const wasser = Z0.wa * P.stunden, viel = B.last > 0 && wasser > 0.1 * B.last;
    $("weitere-text").innerHTML = (vorOrt > 0 ? `Diese Anlagen liefern in der Rechnung ${gwh(B.weitere)} im Jahr. Das entspricht ${pz(B.weitere)} des Strombedarfs der Region.` + (Math.abs(B.weitere - vorOrt) > 0.01 * vorOrt ? ` Die Menge weicht von ${W.jahr} ab, weil ${P.jahr} ${P.wasserMittel > 1 ? "mehr" : "weniger"} Wasserkraft geliefert hat.` : "") : "Vor Ort speist keine dieser Anlagen Strom ein.")
      + (viel ? " <b>Diese Region hat viel Wasserkraft. Das Ergebnis ist hier unsicherer:</b> Die Menge großer Kraftwerke ist geschätzt, und ihr Verlauf folgt der Wasserkraft in ganz Deutschland, nicht dem Fluss vor Ort." : "")
      + `<br><br><b>Windparks auf See</b> rechnet das Programm nicht mit, denn sie gehören zu keiner Region. Sie haben ${W.jahr} zusammen ${zahl(W.see[2] / 1000, 1)} TWh geliefert. Nach Einwohnern verteilt wären das hier ${gwh(see)} oder ${pz(see)} des Bedarfs.<small>Eigenverbrauch der Anlagen ist nicht enthalten. Wasserkraftwerke, die Deutschland mit einem Nachbarland teilt, zählen nur mit dem deutschen Anteil. Abfall zählt zur Hälfte als erneuerbar.</small>`;
  }

  /* Batteriespeicher: Anzeige getrennt von den Erzeugern */
  const mwh = (x) => x > 0 && x < 0.9995 ? `${zahl(x * 1000)} kWh` : `${gerundet(x)} MWh`;
  function batterien() {
    const s = BATT, n = s[0] + s[3] + s[6], e = s[2] + s[5] + s[8];
    const kachel = (t, a, l, m) => `<div class="kachel"><h3>${t}</h3><p class="gross">${mwh(m)}</p><p>${zahl(a)} Speicher, zusammen ${mw(l)}</p></div>`;
    $("batterien").hidden = !n;
    if (!n || !B) return;
    $("batterie-kacheln").innerHTML = kachel("Heimspeicher bis 30 kWh", s[0], s[1], s[2]) + kachel("Gewerbespeicher bis 1 MWh", s[3], s[4], s[5]) + kachel("Große Speicher über 1 MWh", s[6], s[7], s[8]);
    const h = e / (B.last / P.stunden), dauer = h < 1 / 60 ? "weniger als einer Minute" : h < 2 ? `${zahl(h * 60)} ${Math.round(h * 60) === 1 ? "Minute" : "Minuten"}` : `${zahl(h, 1)} Stunden`;
    $("batterie-text").innerHTML = `Alle vollen Batterien zusammen enthalten so viel Strom, wie die Region im Mittel in ${dauer} braucht. Das hilft über Stunden, aber nicht über eine windarme, trübe Woche.<small>Heim- und Gewerbespeicher dienen vor allem dem Eigenverbrauch. Ihre Wirkung steckt zum Teil schon in den gemessenen Daten zu Verbrauch und Sonne, deshalb lassen sie sich hier nicht mitrechnen. Pumpspeicher sind nicht mitgezählt.</small>`;
  }

  /* ---------- Herleitung der elektrischen Energiemenge ---------- */
  function herleitung() {
    const felder = (n, p, e) => `<td>${zahl(n)}</td><td>${gerundet(p)}</td><td>${p ? zahl(e / p) : "–"}</td><td>${gerundet(e / 1000)}</td>`;
    const zeile = (titel, text, ...w) => `<tr><td>${titel}<small>${text}</small></td>${felder(...w)}</tr>`;
    const teil = (titel, n, p, e, n0, p0) => !n ? "" : `<tbody><tr class="kopf"><td>${titel}</td>${felder(n, p, e)}</tr>`
      + (n > n0 ? zeile("Motoren mit Einspeisung", `Ihre Anlage hat ${EINSP} nach dem EEG Strom eingespeist.`, n - n0, p - p0, e) : "")
      + (n0 ? zeile("Motoren ohne gemeldete Einspeisung", "Sie zählen bei der Leistung mit, liefern aber keine Energiemenge.", n0, p0, 0) : "") + "</tbody>";
    $("biomethan-grenze").hidden = !Z0.bm_n;
    $("motoren").innerHTML = `<thead><tr><th>Motoren</th><th>Anzahl</th><th>Leistung<br>in MW</th><th>Mittlere<br>Laufzeit<br>in Stunden</th><th>${EINSP}<br>eingespeist<br>in GWh</th></tr></thead>`
      + (teil("Biogas gesamt", Z0.bg_n, Z0.bg_mw, Z0.bg_mwh, Z0.bg_n0, Z0.bg_mw0) + teil("Biomethan gesamt", Z0.bm_n, Z0.bm_mw, Z0.bm_mwh, Z0.bm_n0, Z0.bm_mw0)
        || `<tbody><tr><td colspan="5">In dieser Region sind keine Motoren in Betrieb.</td></tr></tbody>`);
  }
  function rechenweg(pg, pm) {
    const zeile = (n, e0, p0, e, p, m) => e0 > 0 ? `<li><b>${n}</b><br>${EINSP} eingespeist: ${zahl(e0)} MWh ÷ ${zahl(p0, 1)} MW = ${zahl(e0 / p0)} Stunden mittlere Laufzeit.<br>Deine Einstellung: ${zahl(e0)} MWh × ${100 + m} % ÷ ${zahl(e / p)} Stunden = ${zahl(p, 1)} MW Leistung.</li>` : "";
    $("rechenweg").innerHTML = zeile("Biogas", Z0.bg_mwh, Z0.bg_mw, Z.bg_mwh, pg, +$("biogas-m").value) + zeile("Biomethan", Z0.bm_mwh, Z0.bm_mw, Z.bm_mwh, pm, +$("biomethan-m").value);
  }

  /* ---------- Rechnen ---------- */
  function lade() {
    beschrifte();
    if (profile[S.jahr]) { P = profile[S.jahr]; return rechneNeu(); }
    const j = S.jahr;
    ladeSkript(`profil_${j}.js`, () => { profile[j] = K.profil(window.RL_PROFILE[j]); delete window.RL_PROFILE[j]; if (S.jahr === j) { P = profile[j]; rechneNeu(); } },
      () => { $("befund").textContent = `Die Wetterdaten für ${j} konnten nicht geladen werden. Lade die Seite neu oder wähle ein anderes Jahr.`; });
  }
  function rechneNeu() { B = K.grundlage(P, Z0); B.k = K.kennzahlen(B.luecke); beschrifte(); rechne(); }
  const zeit = (i) => Date.UTC(P.jahr, 0, 1) + i * 9e5;
  function rechne() {
    if (!P || !B) return;
    const sp = +$("speicher").value;
    L = K.simuliere(P, Z, B, S.bg, sp, S.bm);
    L.k = K.kennzahlen(L.rest);
    M = S.batt && BATT[6] ? K.batterie(L.rest, BATT[7], BATT[8]) : null;
    if (M) M.k = K.kennzahlen(M.rest);
    G = B.luecke.map((x) => x - L.stetig); G.k = K.kennzahlen(G);
    befund(); balken(); deckung(); weitere(); batterien(); tabelle(); tageswerte();
    if (S.folge) springe(S.folge); else woche();
    dauer(); kurve();
  }
  function befund() {
    const a = B.k.max, b = L.k.max, e = Z.bg_mwh + Z.bm_mwh;
    const wann = datum(zeit(B.k.wann), { day: "numeric", month: "long", hour: "numeric", minute: "2-digit" });
    if (a <= 0) { $("befund").innerHTML = `In dieser Region reichen Wind, Sonne und die weiteren Erneuerbaren rechnerisch das ganze Jahr. Eine Stromlücke gibt es nicht.`; return; }
    if (!e) {
      const da = Z0.bg_n + Z0.bm_n > 0;
      $("befund").innerHTML = `Im schwierigsten Moment fehlen ${mw(a)}. ${da ? `Für die Biogas-Motoren der Region gibt es ${EINSP} keine gemeldete Einspeisung.` : "Biogas-Motoren gibt es in dieser Region nicht."}<small>Das war am ${wann} Uhr. Nimm ${S.ebene === "k" ? "einen Nachbarkreis" : "eine Nachbargemeinde"} dazu.</small>`;
      return;
    }
    $("befund").innerHTML = `Biogas kann die größte Stromlücke von ${mw(a)} auf ${mw(Math.max(0, b))} senken.${M ? ` Mit großen Batterien sind es ${mw(Math.max(0, M.k.max))}.` : ""}<small>Ohne Biogas wäre der schwierigste Moment am ${wann} Uhr. Liefen die Motoren einfach rund um die Uhr durch, blieben ${mw(Math.max(0, G.k.max))}.</small>`;
  }
  /* Zweite Leitkennzahl: Anteil des Strombedarfs aus Sonne, Wind, weiteren Erneuerbaren, Biogas und Biomethan */
  function deckung() {
    const ohne = K.deckung(B.k, B.last), mit = K.deckung(L.k, B.last), pz = (x, st = 1) => st && x < 1 && x > 0.9995 ? "über 99,9 %" : `${zahl(x * 100, st)} %`;
    $("deckung").hidden = !ohne;
    if (!ohne) return;
    $("deck-ohne").textContent = pz(ohne.zeitgleich); $("deck-mit").textContent = pz(mit.zeitgleich);
    const batt = M ? K.deckung(M.k, B.last) : null;
    $("deck-batt").parentElement.hidden = !batt; $("deck-batt").textContent = batt ? pz(batt.zeitgleich) : "";
    $("deck-ohne").closest(".deck-zahlen").classList.toggle("drei", !!batt);
    $("deck-balken").innerHTML = `<i style="width:${ohne.zeitgleich * 100}%;background:var(--gleich)"></i><i style="width:${Math.max(0, mit.zeitgleich - ohne.zeitgleich) * 100}%;background:var(--biogas)"></i>` + (batt ? `<i style="width:${Math.max(0, batt.zeitgleich - mit.zeitgleich) * 100}%;background:var(--batterie)"></i>` : "");
    $("deck-text").textContent = "So viel des Bedarfs ist genau dann gedeckt, wenn er entsteht. Gezählt werden Sonne, Wind und weitere Erneuerbare, ohne oder mit Biogas und Biomethan.";
    $("deck-jahr").textContent = `Als reine Jahressumme, mit allen Überschüssen: ${pz(ohne.bilanz, 0)} ohne und ${pz(mit.bilanz, 0)} mit Biogas.`;
  }
  const FAELLE = () => [["Ohne Biogas", B.k, "--ohne"], ["Motoren laufen gleichmäßig", G.k, "--gleich"], ["Motoren laufen nach Bedarf", L.k, "--biogas"], ...(M ? [["Dazu große Batterien", M.k, "--batterie"]] : [])];
  function balken() {
    const m = Math.max(1, ...FAELLE().map((f) => f[1].max));
    $("balken").innerHTML = `<p class="klein">Größte Stromlücke im Jahr ${P.jahr}</p>` + FAELLE().map(([n, k, f]) => `<div class="bz"><span>${n}</span><div><i style="width:${Math.max(0, k.max) / m * 100}%;background:var(${f})"></i></div><b>${mw(Math.max(0, k.max))}</b></div>`).join("");
  }
  function tabelle() {
    const z = [["Größte Stromlücke in MW", (k) => k.max], ["Fehlender Strom im Jahr in GWh", (k) => k.plus / 1000], ["Überschüssiger Strom im Jahr in GWh", (k) => k.minus / 1000], ["Stunden mit Überschuss", (k) => k.stundenUnterNull], ...(B.last > 0 ? [["Strombedarf zeitgleich gedeckt in %", (k) => K.deckung(k, B.last).zeitgleich * 100], ["Erzeugung im Verhältnis zum Jahresbedarf in %", (k) => K.deckung(k, B.last).bilanz * 100]] : [])];
    $("tabelle").innerHTML = `<thead><tr><th></th>${FAELLE().map((f) => `<th>${f[0]}</th>`).join("")}</tr></thead><tbody>${z.map(([n, f]) => `<tr><td>${n}</td>${FAELLE().map((x) => `<td>${gerundet(f(x[1]))}</td>`).join("")}</tr>`).join("")}</tbody>
      <tbody><tr><td colspan="${FAELLE().length + 1}">Strom in der Region im Jahr: Bedarf ${gwh(B.last)}, Wind ${gwh(B.wind)}, Sonne ${gwh(B.pv)}, weitere Erneuerbare ${gwh(B.weitere)}, Biogas ${gwh(Z.bg_mwh)}, Biomethan ${gwh(Z.bm_mwh)}.${M ? ` Große Batterien: ${gwh(M.geladen)} geladen, ${gwh(M.geliefert)} geliefert, ${gwh(M.geladen - M.geliefert)} verloren.` : ""}</td></tr></tbody>`;
  }

  /* ---------- Diagramme ---------- */
  const stufen = (lo, hi, n) => { const r = (hi - lo) / n || 1, e = 10 ** Math.floor(Math.log10(r)), s = [1, 2, 5, 10].find((m) => m * e >= r) * e, t = []; for (let v = Math.ceil(lo / s) * s; v <= hi + s * 1e-9; v += s) t.push(Math.abs(v) < s * 1e-6 ? 0 : v); t.st = Math.max(0, -Math.floor(Math.log10(s) + 1e-9)); return t; };
  const linie = (n, x, y) => { let d = ""; for (let i = 0; i < n; i++) d += `${i ? "L" : "M"}${x(i).toFixed(1)},${y(i).toFixed(1)}`; return d; };
  const flaeche = (n, x, oben, unten) => { let d = linie(n, x, oben); for (let i = n - 1; i >= 0; i--) d += `L${x(i).toFixed(1)},${unten(i).toFixed(1)}`; return d + "Z"; };
  function zeiger(svg, tipp, x0, x1, n, text, marke) {
    const los = () => { tipp.hidden = true; svg.querySelector(".zeiger")?.remove(); };
    svg.onpointermove = svg.onpointerdown = (e) => {
      const r = svg.getBoundingClientRect(), px = e.clientX - r.left;
      if (px < x0 - 8 || px > x1 + 8) return los();
      const i = Math.max(0, Math.min(n - 1, Math.round((px - x0) / (x1 - x0) * (n - 1)))), x = x0 + i / (n - 1) * (x1 - x0);
      let z = svg.querySelector(".zeiger"); if (!z) { z = document.createElementNS(NS, "path"); z.setAttribute("class", "zeiger"); svg.append(z); }
      z.setAttribute("d", `M${x},${marke[0]}V${marke[1]}`);
      tipp.innerHTML = text(i); tipp.hidden = false;
      tipp.style.left = `${Math.min(Math.max(0, x + 14), r.width - tipp.offsetWidth)}px`;
      if (x + 14 + tipp.offsetWidth > r.width) tipp.style.left = `${Math.max(0, x - 14 - tipp.offsetWidth)}px`;
    };
    svg.onpointerleave = los;
  }
  const probe = (f, t, s) => `<span><svg viewBox="0 0 24 12" aria-hidden="true">${s === undefined ? `<rect width="24" height="12" rx="2" fill="var(${f})"/>` : `<path d="M0 6H24" stroke="var(${f})" stroke-width="2.5" stroke-dasharray="${s}"/>`}</svg>${t}</span>`;
  const legende = () => { $("legende").innerHTML = [["--ohne", "Stromlücke ohne Biogas", "5 4"], ["--text", M ? "Stromlücke mit Biogas und Batterien" : "Stromlücke mit Biogas", ""], ["--biogas", "Biogas-Motoren laufen"], ["--biomethan", "Biomethan-Motoren laufen"], ...(M ? [["--batterie", "Batterien laden oder liefern"]] : [])].map((q) => probe(...q)).join(""); };

  function springe(art) {
    S.folge = art;
    let i = B.k.wann;
    if (art === "min") { i = 0; for (let j = 1; j < P.n; j++) if (B.luecke[j] < B.luecke[i]) i = j; }
    S.start = Math.max(0, Math.min(P.n - WOCHE, Math.floor(i / 96) * 96 - 3 * 96)); woche();
  }
  /* ---------- Jahresverlauf ---------- */
  let TAGE;
  function tageswerte() {
    const n = P.n / 96, h = new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/Berlin", hour: "2-digit", hourCycle: "h23" });
    const g = Array.from({ length: n + 1 }, (_, d) => d === n ? P.n : Math.max(0, d * 96 - 4 * (+h.format(zeit(d * 96)))));   // Ortszeit-Mitternacht
    const f = B.anteil;                                     // Anteil der Region an der Netzlast
    const werte = (von) => { const q = { mi: [], ma: [], me: [] }; for (let d = 0; d < n; d++) { let a = Infinity, b = -Infinity, s = 0; for (let i = g[d]; i < g[d + 1]; i++) { const v = von(i); if (v < a) a = v; if (v > b) b = v; s += v; } q.mi.push(a); q.ma.push(b); q.me.push(s / (g[d + 1] - g[d])); } return q; };
    TAGE = { n, g, reihen: [["Strombedarf", "--text", werte((i) => P.netzlast[i] * f), Z0.ew], ["Sonne", "--sonne", werte((i) => P.pv[i] * Z0.pv), Z0.pv], ["Wind", "--wind", werte((i) => P.wind[i] * Z0.wind), Z0.wind], ["Weitere Erneuerbare", "--weitere", werte((i) => P.wasser[i] * Z0.wa + Z0.we), B.weitere],
      ["Biogas-Motoren", "--biogas", werte((i) => L.biogas[i]), Z.bg_mwh], ["Biomethan-Motoren", "--biomethan", werte((i) => L.biomethan[i]), Z.bm_mwh],
      ...(M ? [["Große Batterien liefern", "--batterie", werte((i) => Math.max(0, M.g[i])), 1]] : []),
      ["Stromlücke ohne Biogas", "--ohne", werte((i) => B.luecke[i]), 1], [M ? "Stromlücke mit Biogas und Batterien" : "Stromlücke mit Biogas", "--text", werte((i) => (M || L).rest[i]), 1]].filter((q) => q[3] > 0) };
  }
  function jahresverlauf() {
    const svg = $("jahresbild"), w = svg.clientWidth, l = 58, r = w - 6, { n, g, reihen } = TAGE, x = (d) => l + d / n * (r - l);
    if (!w) return;
    const luecken = reihen.filter((q) => q[0].startsWith("Strom") && q[0] !== "Strombedarf"), lo2 = Math.min(0, ...luecken.flatMap((q) => q[2].mi)), hi2 = Math.max(0, ...luecken.flatMap((q) => q[2].ma));
    let s = "", oben = 0;
    const monate = Array.from({ length: 12 }, (_, m) => Math.round((Date.UTC(P.jahr, m, 1) - Date.UTC(P.jahr, 0, 1)) / 864e5)), kurz = w < 620;
    for (const q of reihen) {
      const [name, f, t] = q, gross = luecken.includes(q), h = gross ? 130 : 74, lo = gross ? lo2 : 0, hi = (gross ? hi2 : Math.max(...t.ma)) * 1.05 || 1, y0 = oben + 28, y = (v) => y0 + (hi - v) / (hi - lo) * h, X = (d) => x(d + .5);
      s += `<text x="${l}" y="${oben + 17}" class="stark">${name}</text>` + monate.slice(1).map((d) => `<path class="gitter" d="M${x(d)},${y0}v${h}"/>`).join("");
      s += stufen(lo, hi, gross ? 4 : 2).map((v, _, a) => `<path class="${Math.abs(v) < 1e-9 ? "null" : "gitter"}" d="M${l},${y(v)}H${r}"/><text x="${l - 8}" y="${y(v) + 5}" text-anchor="end">${zahl(v, a.st)}</text>`).join("");
      s += `<path d="${flaeche(n, X, (d) => y(t.ma[d]), (d) => y(t.mi[d]))}" fill="var(${f})" opacity=".3"/><path d="${linie(n, X, (d) => y(t.me[d]))}" fill="none" stroke="var(${f})" stroke-width="1.75" stroke-linejoin="round"/>`;
      oben = y0 + h + 8;
    }
    const H = oben + 24;
    s += monate.map((d, m) => `<text x="${x(d + 15)}" y="${oben + 14}" text-anchor="middle">${new Intl.DateTimeFormat("de-DE", { month: kurz ? "narrow" : "short", timeZone: "UTC" }).format(Date.UTC(P.jahr, m, 15))}</text>`).join("") + `<text x="${l - 8}" y="14" text-anchor="end" class="stark">MW</text>`;
    svg.setAttribute("viewBox", `0 0 ${w} ${H}`); svg.style.height = `${H}px`;
    svg.innerHTML = `<rect x="${x(S.start / 96)}" y="24" width="${x(7) - l}" height="${oben - 28}" fill="var(--spitze)" opacity=".16"/>` + s;
    zeiger(svg, $("jahres-tipp"), l, r, n, (d) => `<b>${datum(zeit(g[d] + 48), { weekday: "long", day: "numeric", month: "long" })}</b><br>Tagesmittel (kleinster bis größter Wert)<br>` + reihen.map(([t, , q]) => `${t}: <b>${gerundet(q.me[d])}</b> (${gerundet(q.mi[d])} bis ${gerundet(q.ma[d])}) MW`).join("<br>"), [24, oben - 4]);
    svg.onclick = (e) => { const d = Math.floor((e.clientX - svg.getBoundingClientRect().left - l) / (r - l) * n); if (d < 0 || d >= n) return; S.folge = null; S.start = Math.max(0, Math.min(P.n - WOCHE, (d - 3) * 96)); woche(); $("wochentitel").scrollIntoView({ block: "start", behavior: matchMedia("(prefers-reduced-motion:reduce)").matches ? "auto" : "smooth" }); };
  }

  const blaettere = (d) => { S.folge = null; S.start = Math.max(0, Math.min(P.n - WOCHE, S.start + d * WOCHE)); woche(); };
  $("vor").onclick = () => blaettere(-1); $("nach").onclick = () => blaettere(1);
  $("w-max").onclick = () => springe("max"); $("w-min").onclick = () => springe("min");

  function woche() {
    const svg = $("woche"), w = svg.clientWidth, a = S.start, n = WOCHE, l = 58, r = w - 6, h1 = 300, t2 = 356, h2 = 80, t3 = t2 + h2 + 40, H = (M ? t3 : t2) + h2 + 30;
    if (!w || !L) return;
    const E1 = (M || L).rest;                              // Lücke nach Biogas und, falls gewählt, Batterien
    legende();
    jahresverlauf();                                       // markiert dort die gezeigte Woche
    svg.setAttribute("viewBox", `0 0 ${w} ${H}`); svg.style.height = `${H}px`;
    $("wochentitel").textContent = `Die Woche vom ${datum(zeit(a) + 72e5, { day: "numeric", month: "long" })} bis ${datum(zeit(a + n) - 108e5, { day: "numeric", month: "long", year: "numeric" })}`;
    let lo = 0, hi = 0;
    for (let i = a; i < a + n; i++) { lo = Math.min(lo, L.rest[i], B.luecke[i], E1[i]); hi = Math.max(hi, B.luecke[i], L.rest[i], E1[i]); }
    const pad = (hi - lo) * 0.06 || 1; lo -= lo < 0 ? pad : 0; hi += pad;
    const x = (i) => l + i / (n - 1) * (r - l), y = (v) => 24 + (hi - v) / (hi - lo) * (h1 - 24), y2 = (v) => t2 + h2 - v * h2;
    const o = (i) => y(B.luecke[a + i]), m = (i) => y(L.rest[a + i] + L.biomethan[a + i]), u = (i) => y(L.rest[a + i]);
    let s = stufen(lo, hi, 5).map((v, _, q) => `<path class="${Math.abs(v) < 1e-9 ? "null" : "gitter"}" d="M${l},${y(v)}H${r}"/><text x="${l - 8}" y="${y(v) + 5}" text-anchor="end">${zahl(v, q.st)}</text>`).join("");
    s += `<path d="${flaeche(n, x, o, m)}" fill="var(--biogas)" opacity=".75"/><path d="${flaeche(n, x, m, u)}" fill="var(--biomethan)" opacity=".85"/>` + (M ? `<path d="${flaeche(n, x, u, (i) => y(E1[a + i]))}" fill="var(--batterie)" opacity=".7"/>` : "");
    s += `<path d="${linie(n, x, o)}" fill="none" stroke="var(--ohne)" stroke-width="1.75" stroke-dasharray="5 4"/><path d="${linie(n, x, (i) => y(E1[a + i]))}" fill="none" stroke="var(--text)" stroke-width="2.25" stroke-linejoin="round"/>`;
    const eng = w < 620, mz = 4 * Math.round(+new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/Berlin", hour: "2-digit", hourCycle: "h23" }).format(zeit(a + 48)) - 12); // Ortszeit gegen UTC in Viertelstunden
    for (let d = 0; d < 7; d++) { const X = x(d * 96 - mz); if (d) s += `<path class="gitter" d="M${X},${h1}v6M${X},${t2 + h2}v6${M ? `M${X},${t3 + h2}v6` : ""}"/>`; const t = datum(zeit(a + d * 96) + 432e5, eng ? { weekday: "short" } : { weekday: "short", day: "numeric", month: "numeric" }); s += `<text x="${x(d * 96 + 48 - mz)}" y="${h1 + 20}" text-anchor="middle">${t}</text>`; }
    s += `<text x="${l - 8}" y="14" text-anchor="end" class="stark">MW</text>`;
    s += `<text x="${l}" y="${t2 - 10}" class="stark">Füllstand im Biogasspeicher</text>`;
    if (L.voll > 0) s += `<path d="${flaeche(n, x, (i) => y2(Math.max(0, Math.min(1, L.speicher[a + i] / L.voll))), () => y2(0))}" fill="var(--biogas)" opacity=".35"/><path d="${linie(n, x, (i) => y2(Math.max(0, Math.min(1, L.speicher[a + i] / L.voll))))}" fill="none" stroke="var(--biogas)" stroke-width="2"/>`;
    s += [[0, "leer"], [1, "voll"]].map(([v, t]) => `<path class="gitter" d="M${l},${y2(v)}H${r}"/><text x="${l - 8}" y="${y2(v) + 5}" text-anchor="end">${t}</text>`).join("");
    if (M) {
      const y3 = (v) => t3 + h2 - Math.max(0, Math.min(1, v / BATT[8])) * h2;
      s += `<text x="${l}" y="${t3 - 10}" class="stark">Füllstand der großen Batterien</text><path d="${flaeche(n, x, (i) => y3(M.stand[a + i]), () => y3(0))}" fill="var(--batterie)" opacity=".3"/><path d="${linie(n, x, (i) => y3(M.stand[a + i]))}" fill="none" stroke="var(--batterie)" stroke-width="2"/>`
        + [[0, "leer"], [BATT[8], "voll"]].map(([v, t]) => `<path class="gitter" d="M${l},${y3(v)}H${r}"/><text x="${l - 8}" y="${y3(v) + 5}" text-anchor="end">${t}</text>`).join("");
    }
    svg.innerHTML = s;
    zeiger(svg, $("woche-tipp"), l, r, n, (i) => { const j = a + i; return `${datum(zeit(j), { weekday: "long", hour: "numeric", minute: "2-digit" })} Uhr<br>${B.luecke[j] >= 0 ? "Lücke" : "Überschuss"} ohne Biogas: <b>${mw(Math.abs(B.luecke[j]))}</b><br>${L.rest[j] >= 0 ? "Lücke" : "Überschuss"} mit Biogas: <b>${mw(Math.abs(L.rest[j]))}</b><br>Biogas-Motoren: <b>${mw(L.biogas[j])}</b><br>Biomethan-Motoren: <b>${mw(L.biomethan[j])}</b>${L.voll > 0 ? `<br>Gasspeicher: <b>${zahl(Math.max(0, L.speicher[j] / L.voll) * 100)} % voll</b>` : ""}${M ? `<br>Batterien ${M.g[j] < 0 ? "laden" : "liefern"}: <b>${mw(Math.abs(M.g[j]))}</b>, ${zahl(M.stand[j] / BATT[8] * 100)} % voll<br>${M.rest[j] >= 0 ? "Lücke" : "Überschuss"} am Ende: <b>${mw(Math.abs(M.rest[j]))}</b>` : ""}`; }, [8, (M ? t3 : t2) + h2]);
  }

  function dauer() {
    const svg = $("dauer"), w = svg.clientWidth, H = 330, l = 58, r = w - 8, N = 400;
    if (!w) return;
    svg.setAttribute("viewBox", `0 0 ${w} ${H}`); svg.style.height = `${H}px`;
    const reihen = [["Ohne Biogas", B.luecke, "--ohne", "5 4"], ["Gleichmäßig", G, "--gleich", "9 3 2 3"], ["Nach Bedarf", L.rest, "--biogas", ""], ...(M ? [["Dazu große Batterien", M.rest, "--batterie", "2 3"]] : [])].map(([t, d, f, s]) => { const q = Float64Array.from(d).sort().reverse(); return [t, Array.from({ length: N }, (_, i) => q[Math.round(i / (N - 1) * (q.length - 1))]), f, s]; });
    const alle = reihen.flatMap((q) => q[1]), hi = Math.max(0, ...alle) * 1.04, lo = Math.min(0, ...alle) * 1.04;
    const x = (i) => l + i / (N - 1) * (r - l), y = (v) => 24 + (hi - v) / (hi - lo) * (H - 64);
    let s = stufen(lo, hi, 5).map((v, _, q) => `<path class="${Math.abs(v) < 1e-9 ? "null" : "gitter"}" d="M${l},${y(v)}H${r}"/><text x="${l - 8}" y="${y(v) + 5}" text-anchor="end">${zahl(v, q.st)}</text>`).join("");
    s += (w < 420 ? [0, 4000, 8000] : [0, 2000, 4000, 6000, 8000]).map((h) => `<text x="${l + h / P.stunden * (r - l)}" y="${H - 20}" text-anchor="${h ? "middle" : "start"}">${zahl(h)}</text>`).join("") + `<text x="${(l + r) / 2}" y="${H - 2}" text-anchor="middle">Stunden im Jahr</text>`;
    s += reihen.map(([, d, f, st]) => `<path d="${linie(N, x, (i) => y(d[i]))}" fill="none" stroke="var(${f})" stroke-width="2.25" stroke-dasharray="${st}"/>`).join("");
    $("dauer-legende").innerHTML = reihen.map(([t, , f, st]) => probe(f, t, st)).join("");
    s += `<text x="${l - 8}" y="14" text-anchor="end" class="stark">MW</text>`;
    svg.innerHTML = s;
    zeiger(svg, $("dauer-tipp"), l, r, N, (i) => `Stunde ${zahl(i / (N - 1) * P.stunden)} von ${zahl(P.stunden)}<br>` + reihen.map(([t, d]) => `${t}: <b>${mw(d[i])}</b>`).join("<br>"), [10, H - 40]);
  }

  /* Größte Lücke je Überbauung; wird stückweise berechnet, damit die Seite bedienbar bleibt */
  function kurve() {
    const meine = ++lauf, sp = +$("speicher").value, X = [1.02, 1.25, 1.5, 1.75, 2, 2.25, 2.5, 3, 3.5, 4, 5, 6], pkt = [];
    if (!(Z.bg_mwh > 0)) { letzte = null; $("kurve").innerHTML = ""; $("kurve").style.height = "0"; $("kurve-text").textContent = "Ohne Biogas-Motoren in der Region gibt es hier nichts zu vergleichen."; return; }
    if (B.k.max <= 0) { letzte = null; $("kurve").innerHTML = ""; $("kurve").style.height = "0"; $("kurve-text").textContent = "Ohne Stromlücke gibt es hier nichts zu vergleichen."; return; }
    const weiter = () => {
      if (meine !== lauf) return;
      const u = X[pkt.length], q = K.simuliere(P, Z, B, P.stunden / u, sp, S.bm);
      pkt.push([u, Math.max(0, K.kennzahlen(q.rest).max)]);
      if (pkt.length < X.length) return setTimeout(weiter, 0);
      zeichneKurve(pkt, sp);
    };
    clearTimeout(kurve.t); kurve.t = setTimeout(weiter, 250);
  }
  let letzte;
  function zeichneKurve(pkt, sp) {
    letzte = [pkt, sp];
    const svg = $("kurve"), w = svg.clientWidth, H = 330, l = 58, r = w - 14, jetzt = L.ueberbauung, max = Math.max(0, L.k.max);
    if (!w) return;
    svg.setAttribute("viewBox", `0 0 ${w} ${H}`); svg.style.height = `${H}px`;
    const hi = Math.max(B.k.max, pkt[0][1]) * 1.05, x = (u) => l + (u - 1) / 5 * (r - l), y = (v) => 24 + (hi - v) / hi * (H - 64);
    const ende = pkt.at(-1)[1], spann = pkt[0][1] - ende, ab = pkt.find((p) => p[1] <= ende + Math.max(1, spann * 0.03))[0];
    $("kurve-text").textContent = (pkt[0][1] <= 0 ? "In dieser Region schließt Biogas die Stromlücke schon, wenn die Motoren rund um die Uhr laufen."
      : ende <= 0 ? `Bei ${sp} Stunden Gasspeicher schließt Biogas die Stromlücke ganz, sobald die Leistung etwa das ${zahl(ab, ab % 1 ? 1 : 0)}-Fache erreicht.`
      : spann < pkt[0][1] * 0.01 ? "In dieser Region ändert zusätzliche Motorleistung kaum etwas an der größten Stromlücke."
      : ab < 6 ? `Bei ${sp} Stunden Gasspeicher hilft zusätzliche Biogas-Leistung bis etwa zum ${zahl(ab, ab % 1 ? 1 : 0)}-Fachen. Danach ist der Speicher leer, bevor die Lücke vorbei ist: Dann hilft nur mehr Speicher.`
      : `Bei ${sp} Stunden Gasspeicher senkt mehr Motorleistung die größte Stromlücke immer weiter.`) + (M ? " Die großen Batterien sind in dieser Kurve nicht enthalten." : "");
    let s = stufen(0, hi, 5).map((v, _, q) => `<path class="${v ? "gitter" : "null"}" d="M${l},${y(v)}H${r}"/><text x="${l - 8}" y="${y(v) + 5}" text-anchor="end">${zahl(v, q.st)}</text>`).join("");
    s += [1, 2, 3, 4, 5, 6].map((u) => `<text x="${x(u)}" y="${H - 20}" text-anchor="middle">${u}</text>`).join("") + `<text x="${(l + r) / 2}" y="${H - 2}" text-anchor="middle">Überbauung Biogas (1 = rund um die Uhr)</text>`;
    s += `<path d="M${l},${y(B.k.max)}H${r}" stroke="var(--ohne)" stroke-width="1.75" stroke-dasharray="5 4"/><text x="${r}" y="${y(B.k.max) - 7 < 14 ? y(B.k.max) + 18 : y(B.k.max) - 7}" text-anchor="end">Ohne Biogas</text>`;
    s += `<path d="${linie(pkt.length, (i) => x(pkt[i][0]), (i) => y(pkt[i][1]))}" fill="none" stroke="var(--biogas)" stroke-width="2.5" stroke-linejoin="round"/>`;
    if (jetzt <= 6.01) { const re = jetzt > 4.4; s += `<circle cx="${x(jetzt)}" cy="${y(max)}" r="7" fill="var(--spitze)" stroke="var(--grund)" stroke-width="2"/><text class="stark" x="${x(jetzt) + (re ? 0 : 6)}" y="${y(max) - 14}" text-anchor="${re ? "end" : "start"}">Deine Einstellung</text>`; }
    svg.innerHTML = s + `<text x="${l - 8}" y="14" text-anchor="end" class="stark">MW</text>`;
    zeiger(svg, $("kurve-tipp"), l, r, 101, (i) => { const u = 1 + i / 20; let j = pkt.findIndex((p) => p[0] >= u); if (j < 1) j = 1; const [a, b] = [pkt[j - 1], pkt[j]], v = a[1] + (b[1] - a[1]) * Math.max(0, (u - a[0]) / (b[0] - a[0])); return `${zahl(u, 1)}-fache Überbauung<br>${zahl(P.stunden / u)} Stunden Laufzeit<br>Größte Lücke: <b>${mw(v)}</b>`; }, [10, H - 40]);
  }

  new ResizeObserver(() => { if (L) { woche(); dauer(); if (letzte) zeichneKurve(...letzte); } }).observe(document.querySelector("main"));
  $("quellen").innerHTML = `<p>Anlagen: Marktstammdatenregister © Bundesnetzagentur, dl-de/by-2-0, Stand ${datum(new Date(D.stand).getTime(), { day: "numeric", month: "long", year: "numeric" })}. Stromverbrauch, Wind, Sonne und Wasserkraft: Bundesnetzagentur | SMARD.de, CC BY 4.0. Eingespeister Strom aus Biogas, Biomethan und weiteren Erneuerbaren ${EINSP}: 50Hertz, Amprion, TenneT und TransnetBW, netztransparenz.de. Strombedarf der Kreise: Statistische Ämter des Bundes und der Länder, Arbeitskreis Erwerbstätigenrechnung, BDEW. Kreis- und Gemeindegrenzen: © GeoBasis-DE / BKG. Einwohner: © Statistisches Bundesamt, 31.12.2024. Strom aus Abfall: AGEE-Stat (Umweltbundesamt) und ITAD. Schriften: Figtree und Eczar, OFL 1.1. Diese Seite setzt keine Cookies und lädt nichts von fremden Servern.</p>`;
  S.wahl = new Set(["05554", "05558", "05566", "05570", "05515"].map((a) => D.kreise.findIndex((k) => k.ags === a)).filter((i) => i >= 0));
  if (!S.wahl.size) S.wahl.add(0);
  /* Schaubild zur Überbauung: gleiche Fläche = gleiche elektrische Energiemenge */
  $("ueber-bild").innerHTML = [[1, [[0, 24]], "Einfache Leistung", "24 Stunden Laufzeit am Tag"], [2, [[6, 12], [16, 22]], "Doppelte Leistung", "12 Stunden Laufzeit am Tag"], [4, [[7, 10], [17, 20]], "Vierfache Leistung", "6 Stunden Laufzeit am Tag"]].map(([n, z, u, t]) => {
    const x = (h) => 46 + h * 11, y = (m) => 118 - m * 24;
    let s = [1, 2, 4].map((m) => `<path class="gitter" d="M${x(0)},${y(m)}H${x(24)}"/><text x="38" y="${y(m) + 4}" text-anchor="end">${m}-fach</text>`).join("");
    for (const [a, b] of z) for (let m = 0; m < n; m++) for (let h = a; h < b; h++) s += `<rect x="${x(h) + .5}" y="${y(m + 1) + .5}" width="10" height="23" fill="var(--biogas)"/>`;
    s += `<path class="null" d="M${x(0)},118.5H${x(24)}"/>` + [0, 6, 12, 18, 24].map((h) => `<text x="${x(h)}" y="136" text-anchor="${h === 24 ? "end" : "middle"}">${h}${h === 24 ? " Uhr" : ""}</text>`).join("");
    return `<figure><figcaption><b>${u}</b><br>${t}</figcaption><svg viewBox="0 0 320 142" role="img" aria-label="${u}, ${t}: 24 gleich große Felder">${s}</svg></figure>`;
  }).join("");
  $("kreisinfo").textContent = infoText();
  regionNeu(); aufAuswahl();
}
