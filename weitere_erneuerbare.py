"""Weitere Erneuerbare vor Ort und Batteriespeicher je Kreis und Gemeinde. Wird von aufbereitung.py aufgerufen.

Weitere Erneuerbare (Wasserkraft, Holz, Abfall, Klär- und Deponiegas, flüssige Biomasse, Geothermie) rechnet der Simulator mit.
Maßgebend ist die Einspeisung ins öffentliche Netz 2025, wie bei Last, Wind und PV aus SMARD:

    Anlagen mit EEG-Daten        eingespeiste Menge je Anlage (einspeisung.py); ohne gemeldete Einspeisung null
    Wasserkraft über 5 MW        Leistung × mittlere Laufzeit, weil das EEG dort nur einen Teil der Menge erfasst
    Abfall                       Leistung × mittlere Laufzeit, zur Hälfte erneuerbar

Gemeinschaftskraftwerke mit Nachbarländern zählen nur mit dem deutschen Anteil (eingaben/gemeinschaftskraftwerke.csv).

Wind auf See gehört zu keiner Region und wird nur ausgewiesen. Batteriespeicher: Leistung und nutzbare Kapazität laut MaStR in drei
Größenklassen; nur die großen rechnet der Simulator auf Wunsch mit.

Ergebnis: datenpaket/weitere_erneuerbare.csv, datenpaket/batteriespeicher.csv und web/daten/weitere.js.
Wasserkraft und Geothermie fehlen in der MaStR-Datenbank von MaStR-Geoimport und kommen aus dem Gesamtdatenexport.
"""
from __future__ import annotations

import io
import json
import re
import sqlite3
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

import aufbereitung as auf
import einspeisung

# =============================================================================
# EINSTELLUNGEN
# =============================================================================
BEZUGSJAHR = einspeisung.JAHR
QUELLEN = ["Wasserkraft", "Holz und andere feste Biomasse", "Abfall, erneuerbarer Anteil", "Klärgas", "Deponiegas",
           "Flüssige Biomasse", "Geothermie"]
GEMEINSCHAFT = auf.HIER / "eingaben" / "gemeinschaftskraftwerke.csv"   # deutscher Anteil je Kraftwerk mit Quelle
WASSER_GROSS_AB_MW = 5               # je EEG-Anlage; darüber vergütet das EEG meist nur den Zuwachs, die Einspeisung ist unvollständig
WASSER_SMARD_GWH = 14184             # Wasserkraft Deutschland 2025 laut SMARD, daraus folgt die Laufzeit der großen Anlagen
ABFALL_GWH = 5357 * 8.0 / 10.5       # erneuerbare Bruttoerzeugung 2025 (AGEE-Stat) × eingespeister Anteil 2024 (ITAD: 8,0 von 10,5 TWh)
HEIMSPEICHER_BIS_KWH, GEWERBESPEICHER_BIS_KWH = 30, 1000      # Klassen wie Energy-Charts (Fraunhofer ISE)
WH_AB_STUNDEN = 100                  # reicht die gemeldete Kapazität länger als so viele Stunden, wurde sie in Wh eingetragen
ABFALL_ANTEIL = 0.5                 # erneuerbarer Anteil des Siedlungsabfalls (AGEE-Stat)
WIND_AUF_SEE_GWH = 26167             # Einspeisung 2025 laut EEG-Bewegungsdaten
FLUESSIG = {"Biodiesel", "Biomethanol", "Flüssige biogene Stoffe und Abfälle", "Palmöl u.a. Pflanzenöle"}
NICHT_HIER = {"Biogas", "Biomethan (Bioerdgas)"}      # rechnet der Simulator mit
DOWNLOADSEITE = "https://www.marktstammdatenregister.de/MaStR/Datendownload"
XML_DATEIEN = ("EinheitenWasser.xml", "EinheitenGeothermieGrubengasDruckentspannung.xml", "Katalogwerte.xml")
ORDNER = auf.CACHE / "mastr_wasser"
# =============================================================================


class _Netzdatei(io.RawIOBase):
    """Datei auf einem Webserver, die nur abschnittsweise geladen wird."""
    BLOCK = 1 << 22

    def __init__(self, url: str):
        self.url, self.pos, self.bloecke = url, 0, {}
        self.laenge = int(self._hole(0, 0)[1].split("/")[1])

    def _hole(self, a: int, b: int) -> tuple[bytes, str]:
        anfrage = urllib.request.Request(self.url, headers={"Range": f"bytes={a}-{b}"})
        with urllib.request.urlopen(anfrage, timeout=90) as r:
            if r.status != 206:
                raise RuntimeError("Der Server liefert keine Teilabschnitte.")
            return r.read(), r.headers["Content-Range"]

    def seekable(self) -> bool:
        return True

    def readable(self) -> bool:
        return True

    def tell(self) -> int:
        return self.pos

    def seek(self, versatz: int, bezug: int = 0) -> int:
        self.pos = (0, self.pos, self.laenge)[bezug] + versatz
        return self.pos

    def read(self, n: int = -1) -> bytes:
        n = min(self.laenge - self.pos if n < 0 else n, self.laenge - self.pos)
        aus = b""
        while len(aus) < n:
            i, rest = divmod(self.pos + len(aus), self.BLOCK)
            if i not in self.bloecke:
                self.bloecke = {i: self._hole(i * self.BLOCK, min(self.laenge, (i + 1) * self.BLOCK) - 1)[0]}
            aus += self.bloecke[i][rest:rest + n - len(aus)]
        self.pos += n
        return aus


def lade_xml() -> None:
    if all((ORDNER / d).exists() for d in XML_DATEIEN):
        return
    seite = urllib.request.urlopen(DOWNLOADSEITE, timeout=60).read().decode("utf-8", "replace")
    url = re.search(r'https://download\.marktstammdatenregister\.de/Gesamtdatenexport_[^"]+\.zip', seite).group(0)
    ORDNER.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(_Netzdatei(url)) as archiv:
        for d in XML_DATEIEN:
            (ORDNER / d).write_bytes(archiv.read(d))


def _xml(datei: str) -> pd.DataFrame:
    return pd.DataFrame([{f.tag: f.text for f in e} for e in ET.parse(ORDNER / datei).getroot()])


def lies_einheiten(con: sqlite3.Connection) -> pd.DataFrame:
    """Alle Einheiten in Betrieb: quelle, schluessel, lon, lat, mw, mwh (Einspeisung 2025; Abfall und große Wasserkraft geschätzt)."""
    lade_xml()
    katalog = _xml("Katalogwerte.xml").set_index("Id")["Wert"]
    x = pd.concat([_xml(XML_DATEIEN[0]).assign(quelle="Wasserkraft"), _xml(XML_DATEIEN[1])], ignore_index=True)
    x = x[x["EinheitBetriebsstatus"].map(katalog) == "In Betrieb"]
    art = x["Energietraeger"].map(katalog)
    x["quelle"] = x["quelle"].fillna(art.map({"Geothermie": "Geothermie", "Klärschlamm": "Holz und andere feste Biomasse"}))
    x = pd.DataFrame({"quelle": x["quelle"], "schluessel": x["Gemeindeschluessel"], "lon": x["Laengengrad"],
                      "lat": x["Breitengrad"], "mw": pd.to_numeric(x["Nettonennleistung"]) / 1000, "nr": x["EegMaStRNummer"]}).dropna(subset=["quelle", "mw"])
    anlage = x["nr"].fillna(pd.Series(x.index.astype(str), index=x.index))
    mw_anlage = x["mw"].groupby(anlage).transform("sum")
    # Gemeinschaftskraftwerke mit Nachbarländern zählen nur mit dem deutschen Anteil
    g = pd.read_csv(GEMEINSCHAFT, comment="#", dtype={"gemeinde": str}).set_index("eeg_nummer")
    if fehlt := set(g.index) - set(x["nr"]):
        raise ValueError(f"Gemeinschaftskraftwerke nicht im MaStR gefunden: {sorted(fehlt)}")
    faktor = x["nr"].map(g["anteil_deutschland"]) * x["nr"].map(g["leistung_gesamt_mw"]).fillna(mw_anlage) / mw_anlage
    print(f"Gemeinschaftskraftwerke: {x.loc[faktor.notna(), 'mw'].sum():.0f} MW im MaStR, deutscher Anteil {(x['mw'] * faktor).sum():.0f} MW")
    x["mw"] *= faktor.fillna(1)
    x["schluessel"] = x["schluessel"].fillna(x["nr"].map(g["gemeinde"]))
    inland = x["schluessel"].notna()                      # ohne Schlüssel: Kraftwerke in Österreich, die ins deutsche Netz einspeisen
    x, mw_anlage = x[inland].copy(), mw_anlage[inland]
    menge = pd.concat([einspeisung.je_nummer("Wa"), einspeisung.je_nummer("Ge|Bi")]).groupby(level=0).sum()
    x["mwh"] = (x["nr"].map(menge).fillna(0) * x["mw"] / mw_anlage).clip(upper=x["mw"] * einspeisung.STUNDEN_MAX)
    gross = (x["quelle"] == "Wasserkraft") & (mw_anlage > WASSER_GROSS_AB_MW)
    klein_mwh = x.loc[(x["quelle"] == "Wasserkraft") & ~gross, "mwh"].sum()
    stunden = (WASSER_SMARD_GWH * 1000 - klein_mwh) / x.loc[gross, "mw"].sum()
    print(f"Wasserkraft: kleine Anlagen {klein_mwh / 1000:.0f} GWh eingespeist, große {x.loc[gross, 'mw'].sum():.0f} MW mit {stunden:.0f} h")
    x.loc[gross, "mwh"] = x["mw"] * stunden
    spalten = "EinheitMastrNummer AS einheit, Hauptbrennstoff AS b, Gemeindeschluessel AS schluessel, Laengengrad AS lon, Breitengrad AS lat, Nettonennleistung/1000.0 AS mw"
    bio = pd.read_sql(f"SELECT {spalten} FROM EinheitenBiomasse WHERE EinheitBetriebsstatus='In Betrieb'", con)
    bio = bio[~bio["b"].isin(NICHT_HIER) & bio["b"].notna()]
    bio["quelle"] = bio["b"].where(bio["b"].isin(["Klärgas", "Deponiegas"]), "Holz und andere feste Biomasse")
    bio.loc[bio["b"].isin(FLUESSIG), "quelle"] = "Flüssige Biomasse"
    bio["mwh"] = bio["einheit"].map(einspeisung.je_einheit(con)["mwh"]).fillna(0)
    muell = pd.read_sql(f"SELECT {spalten} FROM EinheitenVerbrennung WHERE EinheitBetriebsstatus='In Betrieb' "
                        "AND Hauptbrennstoff LIKE 'Abfall (Hausm%'", con).assign(quelle="Abfall, erneuerbarer Anteil")
    muell["mw"] *= ABFALL_ANTEIL
    muell["mwh"] = muell["mw"] * ABFALL_GWH * 1000 / muell["mw"].sum()
    d = pd.concat([x, bio, muell], ignore_index=True).dropna(subset=["quelle", "mw"])
    return d.assign(lon=pd.to_numeric(d["lon"], errors="coerce"), lat=pd.to_numeric(d["lat"], errors="coerce"))[
        ["quelle", "schluessel", "lon", "lat", "mw", "mwh"]]


def lies_batterien(con: sqlite3.Connection) -> pd.DataFrame:
    """Batteriespeicher in Betrieb je Gemeindeschlüssel und Größe: anzahl, mw, mwh, lon, lat (größter Speicher mit Koordinate)."""
    datei = auf.CACHE / f"batterien_3klassen_{auf.MASTR_DB.stat().st_size}.pkl"
    if datei.exists():
        return pd.read_pickle(datei)
    kwh = pd.read_sql("SELECT MastrNummer AS spe, NutzbareSpeicherkapazitaet AS kwh FROM AnlagenStromSpeicher", con)
    kwh = kwh.drop_duplicates("spe").set_index("spe")["kwh"]
    s = pd.read_sql("SELECT SpeMastrNummer AS spe, Gemeindeschluessel AS schluessel, Laengengrad AS lon, Breitengrad AS lat, "
                    "Nettonennleistung AS kw, Technologie AS technik FROM EinheitenStromSpeicher "
                    "WHERE EinheitBetriebsstatus='In Betrieb'", con)
    s = s[s["technik"].fillna("Batterie") == "Batterie"]
    s["kwh"] = pd.to_numeric(s["spe"].map(kwh), errors="coerce").fillna(0)
    verwechselt = s["kwh"] > s["kw"] * WH_AB_STUNDEN                       # z. B. 0,8 kW und "5.376 kWh": gemeint sind Wh
    print("Kapazität in Wh statt kWh gemeldet:", int(verwechselt.sum()))
    s.loc[verwechselt, "kwh"] /= 1000
    s["klasse"] = np.select([s["kwh"] <= HEIMSPEICHER_BIS_KWH, s["kwh"] <= GEWERBESPEICHER_BIS_KWH], ["heim", "gewerbe"], "gross")
    s = s.sort_values("kw", ascending=False)
    d = s.groupby(["schluessel", "klasse"]).agg(anzahl=("kw", "size"), mw=("kw", "sum"), mwh=("kwh", "sum"),
                                               lon=("lon", "first"), lat=("lat", "first")).reset_index()
    d[["mw", "mwh"]] /= 1000
    d.to_pickle(datei)
    return d


def batterien_je_flaeche(con: sqlite3.Connection, gemeinden) -> pd.DataFrame:
    d = lies_batterien(con)
    d["krs"] = d["schluessel"].map(auf.kreisschluessel)
    d["gem"] = auf.ordne_gemeinden_zu(d["schluessel"], d["lon"], d["lat"], gemeinden)
    print("Batterien ohne Gemeinde [MW]:", round(d[d["gem"].isna()]["mw"].sum(), 1), "von", round(d["mw"].sum()))
    teile = []
    for e in ("krs", "gem"):
        t = d.dropna(subset=[e]).pivot_table(index=e, columns="klasse", values=["anzahl", "mw", "mwh"], aggfunc="sum", fill_value=0)
        t.columns = [f"{w}_{g}" for w, g in t.columns]
        teile.append(t.rename_axis("ags"))
    return pd.concat(teile)


def main() -> None:
    with sqlite3.connect(f"file:{auf.MASTR_DB.as_posix()}?mode=ro&immutable=1", uri=True) as con:
        d = lies_einheiten(con)
        batterien = batterien_je_flaeche(con, auf.lies_gemeinden())
        n_see, mw_see = con.execute("SELECT count(*), sum(Nettonennleistung)/1000.0 FROM EinheitenWind WHERE "
                                    "EinheitBetriebsstatus='In Betrieb' AND WindAnLandOderAufSee LIKE '%See%'").fetchone()
    d["krs"] = d["schluessel"].map(auf.kreisschluessel)
    d["krs"] = d["krs"].where(d["krs"].isin(set(auf.lies_kreise()["ags"])))
    gemeinden = auf.lies_gemeinden()
    d["gem"] = auf.ordne_gemeinden_zu(d["schluessel"], d["lon"], d["lat"], gemeinden)
    # Viele Müllkraftwerke nennen nur den Kreis. In kreisfreien Städten ist die Gemeinde trotzdem eindeutig.
    je_kreis = gemeinden.groupby(gemeinden["ags"].str[:5])["ags"].agg(["size", "first"])
    d["gem"] = d["gem"].where(d["gem"].notna(), d["krs"].map(je_kreis.loc[je_kreis["size"] == 1, "first"]))
    print("Ohne Kreis [MW]:",
          d[d["krs"].isna()].groupby("quelle")["mw"].sum().round(1).to_dict())
    print("Im Kreis, aber ohne Gemeinde [MW]:", round(d[d["krs"].notna() & d["gem"].isna()]["mw"].sum(), 1))
    d = d[d["krs"].notna()]
    zeilen = [d.dropna(subset=[e]).groupby([e, "quelle"]).agg(anzahl=("mw", "size"), mw=("mw", "sum"), mwh=("mwh", "sum"))
              .rename_axis(["ags", "quelle"]) for e in ("krs", "gem")]
    t = pd.concat(zeilen).reset_index()
    t.round(3).to_csv(auf.PAKET / "weitere_erneuerbare.csv", index=False, lineterminator="\n")
    summe = t[t["ags"].str.len() == 5].groupby("quelle")[["anzahl", "mw", "mwh"]].sum()
    print(summe.round(1).to_string(), "\nWind auf See:", n_see, round(mw_see))

    orte: dict[str, list] = {}
    for z in t.itertuples():
        orte.setdefault(z.ags, []).append([QUELLEN.index(z.quelle), int(z.anzahl), round(z.mw, 3), round(z.mwh, 1)])
    batterien.round(3).to_csv(auf.PAKET / "batteriespeicher.csv", lineterminator="\n")
    print(batterien[batterien.index.str.len() == 5].sum().round(1).to_string())
    spalten = [f"{w}_{g}" for g in ("heim", "gewerbe", "gross") for w in ("anzahl", "mw", "mwh")]
    speicher = {a: [int(x) if x == int(x) else round(x, 3) for x in z] for a, z in zip(batterien.index, batterien[spalten].to_numpy())}
    daten = {"jahr": BEZUGSJAHR, "speicher": speicher, "quellen": [[q, round(summe.loc[q, "mwh"] / 1000)] for q in QUELLEN],
             "see": [int(n_see), round(mw_see), WIND_AUF_SEE_GWH], "orte": orte}
    (Path(__file__).resolve().parent / "web/daten/weitere.js").write_text(
        f"window.RL_WEITERE = {json.dumps(daten, ensure_ascii=False, separators=(',', ':'))};\n", encoding="utf-8")


if __name__ == "__main__":
    main()
