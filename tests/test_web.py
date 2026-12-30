"""Browser-Kern (web/kern.js) gegen den Python-Kern, mit den echten Webdaten. Braucht node, sonst übersprungen."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HIER = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HIER))
import simulation as sim  # noqa: E402

pytestmark = pytest.mark.skipif(shutil.which("node") is None or not (HIER / "web/daten/kreise.js").exists(),
                                reason="node oder web/daten fehlt")

SKRIPT = """
const fs = require("fs"), path = require("path"), w = {}, K = require(path.join(process.argv[1], "web/kern.js"));
const lade = (d) => new Function("window", fs.readFileSync(path.join(process.argv[1], "web/daten", d), "utf8"))(w);
lade("kreise.js");
lade("gemeinden.js");
lade("weitere.js");
const G = { ew: w.RL_DATEN.ew, kreise: w.RL_GEMEINDEN.zeilen.map((z) => Object.fromEntries(w.RL_GEMEINDEN.felder.map((f, i) => [f, z[i]]))) };
const faelle = JSON.parse(process.argv[2]);
console.log(JSON.stringify(faelle.map((f) => {
  lade(`profil_${f.jahr}.js`);
  const D = f.ags[0].length === 8 ? G : w.RL_DATEN, wahl = f.ags.map((a) => D.kreise.findIndex((k) => k.ags === a));
  const [fb, fm] = f.menge || [1, 1];
  const p = K.profil(w.RL_PROFILE[f.jahr]), z = K.menge(K.zone(D, wahl), fb, fm), b = K.grundlage(p, z);
  let pb = 0, eb = 0;
  for (const a of f.ags) { const q = w.RL_WEITERE.speicher[a]; if (q) { pb += q[7]; eb += q[8]; } }
  const l = K.simuliere(p, z, b, f.vls, f.h, f.vlsm), bat = K.batterie(l.rest, pb, eb), s = (x) => x.reduce((a, c) => a + c, 0) * 0.25;
  return { batterie: K.kennzahlen(bat.rest), geladen: bat.geladen, weitere: b.weitere, ohne: K.kennzahlen(b.luecke), mit: K.kennzahlen(l.rest), last: b.last, d: [b.luecke, l.rest].map((r) => K.deckung(K.kennzahlen(r), b.last)), bg: s(l.biogas), bm: s(l.biomethan), pg: l.pBiogas, pm: l.pBiomethan,
           teile: K.teile(D, wahl) };
})));
"""
MSL = ["05515", "05554", "05558", "05566", "05570"]
FAELLE = [dict(ags=MSL, jahr=2024, vls=None, h=24, vlsm=None), dict(ags=MSL, jahr=2024, vls=2500, h=12, vlsm=1000),
          dict(ags=MSL, jahr=2021, vls=8000, h=128, vlsm=None), dict(ags=["01054"], jahr=2023, vls=2000, h=48, vlsm=None),
          dict(ags=["09162", "09184"], jahr=2025, vls=1500, h=72, vlsm=500), dict(ags=["11000"], jahr=2019, vls=None, h=24, vlsm=None),
          dict(ags=MSL, jahr=2024, vls=None, h=24, vlsm=None, menge=[1.2, 1.2]),
          dict(ags=MSL, jahr=2023, vls=3000, h=48, vlsm=None, menge=[0.8, 0.8]),
          dict(ags=["09277"], jahr=2022, vls=None, h=24, vlsm=None),               # viel Wasserkraft, trockenes Jahr
          dict(ags=["08337", "08336"], jahr=2024, vls=2500, h=24, vlsm=None),
          dict(ags=["05554008"], jahr=2024, vls=None, h=24, vlsm=None),
          dict(ags=["05554044", "05554028", "05554064"], jahr=2022, vls=2500, h=72, vlsm=None, menge=[0.9, 1.1])]


def test_browser_rechnet_wie_python():
    pakete = {5: sim.lade_paket(), 8: sim.lade_paket(ebene="gemeinden")}
    paket = pakete[5]
    if not (paket.kreise["biogas_mwh"].sum() > 0):
        pytest.skip("leeres Datenpaket")
    aus = json.loads(subprocess.run(["node", "-e", SKRIPT, "--", str(HIER), json.dumps(FAELLE)], check=True,
                                    capture_output=True, text=True).stdout)
    for f, js in zip(FAELLE, aus):
        fb, fm = f.get("menge", [1, 1])
        py = sim.simuliere(pakete[len(f["ags"][0])], f["ags"], f["jahr"], f["vls"], f["vlsm"], f["h"],
                           energiefaktor=fb, energiefaktor_biomethan=fm, batterien=True)
        q = py.kennzahlen["BHKW flexibel und Batterien"]
        assert js["batterie"]["max"] == pytest.approx(q["Maximum [MW]"], rel=1e-3, abs=0.5)
        assert js["batterie"]["plus"] / 1000 == pytest.approx(q["Energie über null [GWh]"], rel=1e-3, abs=0.5)
        assert js["geladen"] == pytest.approx(-py.zeitreihe["batterien"].clip(upper=0).sum() * sim.DT, rel=5e-3, abs=20)
        for spalte, k, d in (("ohne BHKW", js["ohne"], js["d"][0]), ("BHKW flexibel", js["mit"], js["d"][1])):
            q = py.kennzahlen[spalte]
            assert 100 * d["zeitgleich"] == pytest.approx(q["Bedarfsdeckung zeitgleich [%]"], abs=0.1)
            assert 100 * d["bilanz"] == pytest.approx(q["Bedarfsdeckung übers Jahr [%]"], abs=0.2)
            assert k["max"] == pytest.approx(q["Maximum [MW]"], rel=1e-3, abs=0.5)
            assert k["plus"] / 1000 == pytest.approx(q["Energie über null [GWh]"], rel=1e-3, abs=0.5)
            assert k["minus"] / 1000 == pytest.approx(-q["Energie unter null [GWh]"], rel=1e-3, abs=0.5)
        assert js["weitere"] == pytest.approx(py.zeitreihe["weitere"].sum() * sim.DT, rel=2e-4, abs=5)
        assert js["bg"] == pytest.approx(py.park.loc["biogas", "energie_gwh"] * 1000, rel=1e-5, abs=3)
        assert js["bm"] == pytest.approx(py.park.loc["biomethan", "energie_gwh"] * 1000, rel=1e-5, abs=3)
        assert js["pg"] == pytest.approx(py.park.loc["biogas", "leistung_mw"], rel=1e-3)
        assert js["pm"] == pytest.approx(py.park.loc["biomethan", "leistung_mw"], rel=1e-3, abs=1e-3)
        assert js["teile"] == 1


def test_gemeinden_ergeben_ihren_kreis():
    """Summe der Gemeinden = Kreis; Ausnahme sind die im Manifest ausgewiesenen Einheiten ohne Gemeinde."""
    k, g = sim.lade_paket(), sim.lade_paket(ebene="gemeinden")
    summe = g.kreise.select_dtypes("number").groupby(g.kreise.index.str[:5]).sum()
    ohne = k.manifest["ohne_gemeinde"]
    assert (summe["einwohner"] == k.kreise["einwohner"]).all()
    assert (summe["last_anteil"] - k.kreise["last_anteil"]).abs().max() < 1e-8
    for art in ("wind", "pv", "biogas", "biomethan"):
        d = k.kreise[f"{art}_mw"] - summe[f"{art}_mw"]
        assert d.min() > -0.05
        assert d.sum() == pytest.approx(ohne[f"{art}_mw"], abs=1)
        assert d.sum() < 0.002 * k.kreise[f"{art}_mw"].sum()
    assert len(sim.teilgebiete(g, list(g.kreise.index))) == 1       # Inseln und Exklaven sind angebunden


def test_weitere_erneuerbare_im_browser():
    """Die Tabelle der Webseite, die Felder der Karte und das Datenpaket nennen dieselben Mengen."""
    skript = """const fs=require("fs"),w={};for(const d of ["kreise.js","weitere.js"])new Function("window",fs.readFileSync(process.argv[1]+"/web/daten/"+d,"utf8"))(w);
      console.log(JSON.stringify(w.RL_DATEN.kreise.map((k)=>{const o=w.RL_WEITERE.orte[k.ags]||[];return [k.ags,(k.wa+k.we)*8760,o.reduce((a,q)=>a+q[3],0),k.we_mw,o.reduce((a,q)=>a+q[2],0),k.we_n,o.reduce((a,q)=>a+q[1],0)]})))"""
    k = sim.lade_paket().kreise
    zeilen = json.loads(subprocess.run(["node", "-e", skript, "--", str(HIER)], check=True, capture_output=True, text=True).stdout)
    assert len(zeilen) == len(k) == 401
    for ags, a, b, mw_a, mw_b, n_a, n_b in zeilen:
        assert a == pytest.approx(k.loc[ags, "wasser_mwh"] + k.loc[ags, "weitere_mwh"], abs=2)
        assert b == pytest.approx(a, abs=2) and mw_a == pytest.approx(mw_b, abs=0.01) and n_a == n_b
