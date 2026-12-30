"""Schreibt das Datenpaket in die Form, die die Webseite (web/) lädt.

Die Dateien sind Skripte statt JSON, damit die Seite auch ohne Webserver per Doppelklick läuft.
Es kommen nur Summen je Kreis und Gemeinde auf die Webseite, keine einzelnen Anlagen. Wird von aufbereitung.py aufgerufen,
läuft aber auch allein: python webdaten.py
"""
from __future__ import annotations

import base64
import json
import math
import re
from pathlib import Path

import numpy as np
import pandas as pd

import einspeisung

HIER = Path(__file__).resolve().parent
CF_SKALA = 40000             # Kapazitätsfaktor 1,0 = 40000 (16 Bit)
LAST_SKALA = 0.5             # Netzlast in 2-MW-Schritten (16 Bit)
WASSER_SKALA = 10000         # Wasserkraft im Verhältnis zum Mittel 2025, 1,0 = 10000 (16 Bit)
BREITE = 1000                # Kartenbreite in SVG-Einheiten


def _b64(werte: np.ndarray) -> str:
    ganz = np.rint(werte)
    if ganz.min() < 0 or ganz.max() > 65535:
        raise ValueError("Wert passt nicht in 16 Bit – Skala anpassen.")
    return base64.b64encode(ganz.astype("<u2").tobytes()).decode("ascii")


def _ringe(g: dict) -> list:
    return g["coordinates"] if g["type"] == "Polygon" else [r for p in g["coordinates"] for r in p]


def _rahmen(geojson: dict) -> tuple[float, float, float, float, int]:
    """Abstandstreue Zylinderprojektion, für Deutschland ausreichend: Faktor, Ursprung, Maßstab, Höhe."""
    f = math.cos(math.radians(51.2))
    alle = np.array([c[:2] for m in geojson["features"] for r in _ringe(m["geometry"]) for c in r])
    x0, y1 = alle[:, 0].min() * f, alle[:, 1].max()
    s = BREITE / (alle[:, 0].max() * f - x0)
    return f, x0, y1, s, math.ceil((y1 - alle[:, 1].min()) * s)


def _pfade(geojson: dict, rahmen) -> dict[str, str]:
    """SVG-Pfade je Fläche mit einer Nachkommastelle; relative Koordinaten halten die Datei klein."""
    f, x0, y1, s, _ = rahmen
    z = 10
    pfade = {}
    for m in geojson["features"]:
        teile = []
        for r in _ringe(m["geometry"]):
            p = [(round((c[0] * f - x0) * s * z), round((y1 - c[1]) * s * z)) for c in r]
            p = [q for i, q in enumerate(p) if i == 0 or q != p[i - 1]]
            if len(p) > 3:
                d = f"M{p[0][0] / z:g},{p[0][1] / z:g}l"
                d += " ".join(f"{(b[0] - a[0]) / z:g},{(b[1] - a[1]) / z:g}" for a, b in zip(p[:-2], p[1:-1]))
                teile.append(re.sub(r"(?<![\d.])0\.", ".", d).replace(" -", "-").replace(",-", "-") + "z")
        pfade[m["properties"]["ags"]] = "".join(teile)
    return pfade


LEER = {"bg_n0": 0, "bg_mw0": 0, "bm_n0": 0, "bm_mw0": 0}


def _ohne_einspeisung(bhkw: pd.DataFrame, schluessel: str) -> dict[str, dict]:
    """Je Fläche: Anzahl und MW der Biogas- (bg) und Biomethan-Motoren (bm) ohne gemeldete Einspeisung."""
    g = bhkw[bhkw["eingespeist_mwh"] <= 0].groupby([schluessel, "gruppe"])["p_mw"].agg(["size", "sum"])
    aus: dict[str, dict] = {}
    for (ags, gruppe), z in g.iterrows():
        k = "bg" if gruppe == "biogas" else "bm"
        aus.setdefault(ags, dict(LEER)).update({f"{k}_n0": int(z["size"]), f"{k}_mw0": round(z["sum"], 3)})
    return aus


def _flaechen(k: pd.DataFrame, nb: pd.DataFrame, pfade: dict, leer: dict, namen: list[str], weitere: pd.DataFrame) -> list[dict]:
    nr = {a: i for i, a in enumerate(k["ags"])}
    nachbarn = [[] for _ in nr]
    for a, b in zip(nb["a"], nb["b"]):
        nachbarn[nr[a]].append(nr[b])
        nachbarn[nr[b]].append(nr[a])
    return [{"ags": z.ags, "name": namen[i], "wind": round(z.wind_mw, 3), "wind_n": z.wind_anzahl,
             "pv": round(z.pv_mw, 3), "pv_n": z.pv_anzahl, "bg_mw": round(z.biogas_mw, 3), "bg_n": z.biogas_anzahl,
             "bg_mwh": round(z.biogas_eingespeist_mwh), "bm_mw": round(z.biomethan_mw, 3), "bm_n": z.biomethan_anzahl,
             "bm_mwh": round(z.biomethan_eingespeist_mwh), "bm_max": round(z.biomethan_mwh), **leer.get(z.ags, LEER),
             **{f: round(float(v), 4) for f, v in weitere.loc[z.ags].items()}, "ew": int(z.einwohner),
             "la": round(z.last_anteil * 1e6, 5 if len(z.ags) == 8 else 2),
             "gwh": None if pd.isna(z.verbrauch_gwh) else round(z.verbrauch_gwh, 3),
             "nb": sorted(nachbarn[i]), "d": pfade[z.ags]}
            for i, z in enumerate(k.itertuples())]


def _weitere(paket: Path, ags: pd.Series) -> pd.DataFrame:
    """Weitere Erneuerbare je Fläche: Anzahl, MW und mittlere Leistung 2025 von Wasserkraft (wa) und den übrigen Quellen (we)."""
    w = pd.read_csv(paket / "weitere_erneuerbare.csv", dtype={"ags": str})
    wasser = w["quelle"] == "Wasserkraft"
    t = w.assign(wa=(w["mwh"] / 8760).where(wasser, 0), we=(w["mwh"] / 8760).where(~wasser, 0)).groupby("ags")[["anzahl", "mw", "wa", "we"]].sum()
    return t.rename(columns={"anzahl": "we_n", "mw": "we_mw"}).reindex(ags).fillna(0)


def _namen_kreise(k: pd.DataFrame) -> list[str]:
    doppelt = k["name"].duplicated(keep=False)
    return [f"{z.name} ({'Stadt' if z.bez in ('Kreisfreie Stadt', 'Stadtkreis') else 'Landkreis'})" if d else z.name
            for d, z in zip(doppelt, k.itertuples())]


def _namen_gemeinden(g: pd.DataFrame, kreisname: dict[str, str]) -> list[str]:
    """Kommt ein Name mehrfach vor, steht der Kreis dabei, bei kreisfreien Städten „kreisfreie Stadt“."""
    name = g["name"].copy()
    doppelt = name.duplicated(keep=False)
    zusatz = g["ags"].str[:5].map(kreisname).str.replace(r"^(.*) \((Landkreis|Stadt)\)$", r"\2 \1", regex=True)
    zusatz = zusatz.where(g["ags"].str[5:] != "000", "kreisfreie Stadt")
    name[doppelt] = name[doppelt] + " (" + zusatz[doppelt] + ")"
    doppelt = name.duplicated(keep=False)
    name[doppelt] = name[doppelt] + " " + g.loc[doppelt, "ags"]
    return name.tolist()


def erzeuge(paket: Path, ziel: Path) -> Path:
    ziel.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((paket / "manifest.json").read_text(encoding="utf-8"))
    k = pd.read_csv(paket / "kreise.csv", dtype={"ags": str})
    g = pd.read_csv(paket / "gemeinden.csv", dtype={"ags": str})
    if not (paket / "bhkw.csv").exists():
        raise FileNotFoundError("bhkw.csv und die Flächen liegen nicht im Repository. Zuerst aufbereitung.py ausführen.")
    bhkw = pd.read_csv(paket / "bhkw.csv", dtype={"krs": str, "gem": str})
    paar = {"a": str, "b": str}
    geo = json.loads((paket / "kreise.geojson").read_text(encoding="utf-8"))
    rahmen = _rahmen(geo)
    namen = _namen_kreise(k)
    kreise = _flaechen(k, pd.read_csv(paket / "nachbarn.csv", dtype=paar), _pfade(geo, rahmen),
                       _ohne_einspeisung(bhkw, "krs"), namen, _weitere(paket, k["ags"]))
    # Gemeinden werden erst geladen, wenn jemand auf der Seite umschaltet. Als Listen statt Objekten, das spart Platz.
    geo = json.loads((paket / "gemeinden.geojson").read_text(encoding="utf-8"))
    gemeinden = _flaechen(g, pd.read_csv(paket / "nachbarn_gemeinden.csv", dtype=paar), _pfade(geo, rahmen),
                          _ohne_einspeisung(bhkw, "gem"), _namen_gemeinden(g, dict(zip(k["ags"], namen))), _weitere(paket, g["ags"]))
    felder = list(gemeinden[0])
    zeilen = ",\n".join(json.dumps([x[f] for f in felder], ensure_ascii=False, separators=(",", ":")) for x in gemeinden)
    (ziel / "gemeinden.js").write_text(
        f"window.RL_GEMEINDEN = {{\"felder\":{json.dumps(felder)},\"zeilen\":[\n{zeilen}\n]}};\n", encoding="utf-8")
    jahre = sorted(int(j) for j in manifest["wetterjahre"])
    daten = {"stand": manifest["mastr_stand"], "jahre": jahre, "breite": BREITE, "hoehe": rahmen[-1],
             "ew": int(k["einwohner"].sum()), "einspeisung": einspeisung.JAHR,
             "geheim": manifest["industriestrom_geheim"], "kreise": kreise}
    text = json.dumps(daten, ensure_ascii=False, separators=(",", ":")).replace('{"ags"', '\n{"ags"')
    (ziel / "kreise.js").write_text(f"window.RL_DATEN = {text};\n", encoding="utf-8")
    for j in jahre:
        p = pd.read_csv(paket / f"profil_{j}.csv")
        felder = {"jahr": j, "n": len(p), "cf": CF_SKALA, "last": LAST_SKALA,
                  "wind": _b64(p["wind_cf"].to_numpy() * CF_SKALA), "pv": _b64(p["pv_cf"].to_numpy() * CF_SKALA),
                  "wasser": _b64(p["wasser_rel"].to_numpy() * WASSER_SKALA), "ws": WASSER_SKALA,
                  "netzlast": _b64(p["netzlast_mw"].to_numpy() * LAST_SKALA)}
        (ziel / f"profil_{j}.js").write_text(
            f"(window.RL_PROFILE = window.RL_PROFILE || {{}})[{j}] = {json.dumps(felder)};\n", encoding="utf-8")
    return ziel


if __name__ == "__main__":
    print("Webdaten:", erzeuge(HIER / "datenpaket", HIER / "web" / "daten"))
