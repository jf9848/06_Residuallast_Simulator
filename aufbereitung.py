"""Datenpaket für den Residuallast-Simulator erzeugen.

Ausführen, wenn ein neuer MaStR-Stand oder ein neues Wetterjahr dazukommen soll (in Spyder: F5).
Der Simulator selbst (simulation.py) braucht danach nur noch den Ordner datenpaket/.

    A1  Summen je Kreis und Gemeinde: Wind an Land, PV, Biogas- und Biomethan-BHKW (heutiger Park, in Betrieb)
        mit eingespeister Menge (einspeisung.py) und förderrechtlicher Obergrenze (jahresenergie.py)
    A2  Einspeiseprofile je Wetterjahr: SMARD-Einspeisung / installierte Leistung zum selben Zeitpunkt
    A3  Last: Lastform SMARD, Jahresverbrauch aus eingaben/ oder Anteil nach Sektoren (strombedarf.py)
    A4  Kreis- und Gemeindeflächen (vereinfacht) und Nachbarschaft

Quellen: MaStR © Bundesnetzagentur; SMARD © Bundesnetzagentur | SMARD.de (CC BY 4.0);
VG250 © GeoBasis-DE / BKG; Einwohner © Statistisches Bundesamt (GV-ISys).
"""
from __future__ import annotations

import json
import logging
import os
import sqlite3
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

import einspeisung
import strombedarf

# =============================================================================
# EINSTELLUNGEN
# =============================================================================

HIER = Path(__file__).resolve().parent



def finde_mastr_geoimport() -> Path:
    """Ordner des Repositorys MaStR-Geoimport: Umgebungsvariable oder ein Ordner neben diesem Repository (bis zwei Ebenen tief)."""
    if ordner := os.environ.get("MASTR_GEOIMPORT"):
        return Path(ordner)
    treffer = [t for muster in ("*/jahresenergie.py", "*/*/jahresenergie.py") for t in sorted(HIER.parent.glob(muster))]
    return treffer[0].parent if treffer else HIER.parent / "MaStR-Geoimport"


# Code und Daten von MaStR-Geoimport (für jahresenergie.py, Datenbank und VG250).
# Anderer Ort: Umgebungsvariablen MASTR_GEOIMPORT (Code) und MASTR_DATEN (Daten).
MASTR_GEOIMPORT = finde_mastr_geoimport()
MASTR_DATEN = Path(os.environ.get("MASTR_DATEN") or MASTR_GEOIMPORT / "daten")
MASTR_DB = MASTR_DATEN / "mastr" / "data" / "sqlite" / "open-mastr.db"
VG250 = MASTR_DATEN / "vg250" / "DE_VG250.gpkg"

# Wetterjahre: nur vollständige Kalenderjahre kommen ins Paket, unvollständige werden gemeldet
WETTERJAHRE = range(2019, datetime.now().year + 1)
MAX_LUECKE = 4                       # höchstens so viele fehlende Viertelstunden am Stück interpolieren

# Biomethan: Menge = höchste geförderte Laufzeit nach dem EEG, das für die Anlage gilt. Es gelten dieselben
# Regeln wie für Biogas (jahresenergie.py: HBL, Mindestwert der HBL, Förderdeckel). Nur Anlagen mit Zuschlag
# aus einer Biomethan-Ausschreibung (Zuschlagsnummer BME…, über 100 kW) haben einen eigenen Deckel, § 39m EEG:
# 15 % der installierten Leistung bei Geboten bis 2022, 10 % ab 2023. Schlüssel = Gebotsjahr, ab dem er gilt.
BIOMETHAN_DECKEL = {2021: 0.15, 2023: 0.10}
BIOMETHAN_DECKEL_AB_KW = 100

PAKET = HIER / "datenpaket"
CACHE = HIER / "daten"               # SMARD- und Destatis-Downloads, nicht im Repository

# =============================================================================

log = logging.getLogger("aufbereitung")

SMARD = "https://www.smard.de/app/chart_data"
SMARD_REIHEN = {"wind": 4067, "pv": 4068, "netzlast": 410}     # Wind an Land, PV, Netzlast; Region DE
SMARD_WASSER = 1226
DESTATIS_GEMEINDEN = ("https://www.destatis.de/DE/Themen/Laender-Regionen/Regionales/Gemeindeverzeichnis/"
                      "Administrativ/Archiv/GVAuszugQ/AuszugGV4QAktuell.xlsx?__blob=publicationFile")
DESTATIS_KREISE = ("https://www.destatis.de/DE/Themen/Laender-Regionen/Regionales/Gemeindeverzeichnis/"
                   "Administrativ/04-kreise.xlsx?__blob=publicationFile")

# Alte Kreisschlüssel -> Schlüssel im Gebietsstand der VG250
ALTE_KREISE = {"03152": "03159", "16056": "16063"}             # Göttingen (2016), Eisenach (2021)
ALTE_GEMEINDEN = {"06435014": "06415000"}                      # Hanau, seit 2026 kreisfrei

def kreisschluessel(roh) -> str | None:
    """5-stelliger Kreisschlüssel; ergänzt fehlende führende Null und ersetzt aufgelöste Kreise."""
    if not isinstance(roh, str) or not roh.strip().isdigit():
        return None
    k = ALTE_GEMEINDEN.get(roh.strip(), roh.strip())
    k = k.zfill(5) if len(k) <= 5 else k[:5]
    return ALTE_KREISE.get(k, k)


# -----------------------------------------------------------------------------
# A1 · MaStR
# -----------------------------------------------------------------------------

def lies_wind_pv(con: sqlite3.Connection, block: int = 250_000) -> pd.DataFrame:
    """Leistung je Gemeindeschlüssel, Status, Inbetriebnahme- und Stilllegungsmonat (Wind an Land und PV).

    Gelesen wird in Blöcken; fertige Blöcke liegen in daten/ und werden nach einem Abbruch wiederverwendet.
    lon/lat gehören zur größten Einheit der Gruppe, die eine Koordinate hat (SQLite liefert bei max() die
    übrigen Spalten aus derselben Zeile). Damit lassen sich aufgelöste Gemeindeschlüssel zuordnen.
    """
    stand = MASTR_DB.stat()
    ordner = CACHE / f"mastr_{stand.st_size}_{int(stand.st_mtime)}"
    ordner.mkdir(parents=True, exist_ok=True)
    gruppe = ["schluessel", "status", "ibn", "aus"]
    teile = []
    for art, tabelle, filt in (("wind", "EinheitenWind", "AND WindAnLandOderAufSee='Windenergie an Land'"),
                               ("pv", "EinheitenSolar", "")):
        t = time.time()
        a, ende = con.execute(f"SELECT min(rowid), max(rowid) FROM {tabelle}").fetchone()
        bloecke = []
        for a in range(a, ende + 1, block):
            datei = ordner / f"{art}_{a}.pkl"
            if not datei.exists():
                df = pd.read_sql_query(
                    f"SELECT Gemeindeschluessel schluessel, EinheitBetriebsstatus status, "
                    f"substr(Inbetriebnahmedatum,1,7) ibn, substr(DatumEndgueltigeStilllegung,1,7) aus, "
                    f"count(*) n, sum(Nettonennleistung)/1000.0 mw, "
                    f"max(CASE WHEN Laengengrad IS NOT NULL THEN Nettonennleistung END) kw_ort, "
                    f"Laengengrad lon, Breitengrad lat "
                    f"FROM {tabelle} WHERE rowid >= {a} AND rowid < {a + block} {filt} GROUP BY 1,2,3,4", con)
                df.to_pickle(datei.with_suffix(".teil"))
                datei.with_suffix(".teil").replace(datei)
            bloecke.append(pd.read_pickle(datei))
        teile.append(pd.concat(bloecke, ignore_index=True).assign(art=art))
        log.info("%s gelesen (%.0f s)", tabelle, time.time() - t)
    df = pd.concat(teile, ignore_index=True).sort_values("kw_ort", ascending=False)
    df = df.groupby(["art"] + gruppe, dropna=False, sort=False).agg(
        n=("n", "sum"), mw=("mw", "sum"), lon=("lon", "first"), lat=("lat", "first")).reset_index()
    df["krs"] = df["schluessel"].map(kreisschluessel)
    return df


def ordne_gemeinden_zu(schluessel: pd.Series, lon: pd.Series, lat: pd.Series, gemeinden) -> pd.Series:
    """Gültiger Gemeindeschlüssel je Zeile, sonst None.

    Gültige Schlüssel gelten unverändert. Aufgelöste Gemeinden (Eingemeindungen) stehen im MaStR noch mit altem
    Schlüssel; sie erhalten die Gemeinde, in der die Koordinaten ihrer Einheiten liegen (häufigster Treffer).
    Übernommen wird nur, was im selben Kreis bleibt, damit Gemeinde- und Kreissummen zusammenpassen.
    """
    import geopandas as gpd
    gueltig = set(gemeinden["ags"])
    s = schluessel.map(lambda x: ALTE_GEMEINDEN.get(x, x))
    ergebnis = s.where(s.isin(gueltig))
    offen = ergebnis.isna() & lon.notna() & lat.notna() & s.notna()
    if not offen.any():
        return ergebnis.where(ergebnis.notna(), None)
    punkte = gpd.GeoDataFrame({"alt": s[offen]}, geometry=gpd.points_from_xy(lon[offen], lat[offen]), crs=4326)
    treffer = gpd.sjoin(punkte.to_crs(gemeinden.crs), gemeinden[["ags", "geometry"]], predicate="within")
    treffer = treffer[treffer["alt"].map(kreisschluessel) == treffer["ags"].str[:5]]
    # Schlüssel nur mit Kreisangabe (5 Stellen): je Zeile die eigene Koordinate. Sonst Mehrheit je altem Schlüssel.
    nur_kreis = treffer["alt"].str.len() <= 5
    ergebnis.loc[treffer.index[nur_kreis]] = treffer.loc[nur_kreis, "ags"]
    mehrheit = treffer[~nur_kreis].groupby("alt")["ags"].agg(lambda x: x.value_counts().index[0])
    ergebnis = ergebnis.fillna(s.map(mehrheit))
    return ergebnis.where(ergebnis.notna(), None)


def leistung_monatsende(df: pd.DataFrame, art: str, monate: pd.PeriodIndex) -> pd.Series:
    """Bundesweit installierte Leistung (MW) am Ende jedes Monats, einschließlich inzwischen stillgelegter."""
    d = df[(df["art"] == art) & (df["status"] != "In Planung") & df["ibn"].notna()]
    zu = d.groupby("ibn")["mw"].sum()
    ab = d[d["aus"].notna()].groupby("aus")["mw"].sum()
    m = monate.astype(str)
    return pd.Series([zu[zu.index <= x].sum() - ab[ab.index <= x].sum() for x in m], index=monate)


def biomethan_ausschreibung(df: pd.DataFrame, gebotstermin, stunden: float) -> pd.DataFrame:
    """Geförderte Menge für Anlagen mit Zuschlag aus einer Biomethan-Ausschreibung (§ 39m EEG)."""
    gebot = df["zuschlagsnummer"].map(gebotstermin)
    jahr = gebot.map(lambda g: g[0].year if g[2] == "BME" else None)
    sel = jahr.notna() & (pd.to_numeric(df["installierte_leistung_anlage_kw"]) > BIOMETHAN_DECKEL_AB_KW)
    if sel.any():
        anteil = jahr[sel].map(lambda j: BIOMETHAN_DECKEL[max(a for a in BIOMETHAN_DECKEL if a <= j)])
        df.loc[sel, "jahresenergie_mwh"] = (df.loc[sel, "p_mw"] * anteil.astype(float) * stunden).round(1)
        df.loc[sel, "jahresenergie_nach_wechsel_mwh"] = np.nan
        df.loc[sel, "energie_methode"] = "biomethan_ausschreibung"
    return df


def lies_bhkw(con: sqlite3.Connection) -> pd.DataFrame:
    """Vorhandene Biogas- und Biomethan-BHKW (in Betrieb) mit Standort, Leistung und Jahresstrommenge."""
    sys.path.insert(0, str(MASTR_GEOIMPORT))
    import jahresenergie                      # aus MaStR-Geoimport, damit die Mengen dort und hier gleich sind

    df = pd.read_sql_query(
        "SELECT EinheitMastrNummer, EegMastrNummer, Gemeindeschluessel, Laengengrad, Breitengrad, "
        "Nettonennleistung, Hauptbrennstoff, EinheitBetriebsstatus FROM EinheitenBiomasse "
        "WHERE EinheitBetriebsstatus='In Betrieb' AND Hauptbrennstoff IN ('Biogas','Biomethan (Bioerdgas)')", con)
    nummern = df["EegMastrNummer"].dropna().unique().tolist()
    # in Blöcken, weil SQLite die Zahl der Platzhalter je Abfrage begrenzt
    eeg = pd.concat([jahresenergie.lade_eeg_biomasse(con, nummern[i:i + 500])
                     for i in range(0, len(nummern), 500)], ignore_index=True)
    gruppe = df["Hauptbrennstoff"].map({"Biogas": "biogas", "Biomethan (Bioerdgas)": "biomethan"})
    # Biomethan nach denselben EEG-Regeln wie Biogas, danach der eigene Deckel der Biomethan-Ausschreibungen
    df = jahresenergie.berechne_jahresenergie(df.assign(Hauptbrennstoff="Biogas"), eeg)
    df["gruppe"] = gruppe
    df["p_mw"] = pd.to_numeric(df["Nettonennleistung"], errors="coerce") / 1000
    df = biomethan_ausschreibung(df, jahresenergie.gebotstermin, jahresenergie.STUNDEN_JAHR)
    df["energie_nach_wechsel_mwh"] = df["jahresenergie_nach_wechsel_mwh"].fillna(df["jahresenergie_mwh"])
    df["eingespeist_mwh"] = df["EinheitMastrNummer"].map(einspeisung.je_einheit(con)["mwh"]).fillna(0)
    df["krs"] = df["Gemeindeschluessel"].map(kreisschluessel)
    return df.rename(columns={"EinheitMastrNummer": "einheit", "Gemeindeschluessel": "schluessel", "Laengengrad": "lon", "Breitengrad": "lat",
                              "jahresenergie_mwh": "energie_mwh", "energie_methode": "methode"})[
        ["einheit", "krs", "schluessel", "gruppe", "lon", "lat", "p_mw", "energie_mwh", "energie_nach_wechsel_mwh", "eingespeist_mwh",
         "methode"]]


# -----------------------------------------------------------------------------
# A2 · SMARD
# -----------------------------------------------------------------------------

def _json(url: str, versuche: int = 5) -> dict:
    for i in range(versuche):
        try:
            with urllib.request.urlopen(url, timeout=40) as r:
                return json.load(r)
        except Exception as fehler:                   # noqa: BLE001 – nach dem letzten Versuch weiterreichen
            if i == versuche - 1:
                raise RuntimeError(f"Download fehlgeschlagen: {url}") from fehler
            time.sleep(2 * (i + 1))
    raise AssertionError


def smard_jahr(filter_id: int, jahr: int, region: str = "DE") -> pd.Series | None:
    """Viertelstundenwerte (MWh) eines Kalenderjahres in UTC; None, wenn das Jahr unvollständig ist."""
    datei = CACHE / "smard" / f"{filter_id}_{region}_{jahr}.csv"
    soll = pd.date_range(f"{jahr}-01-01", f"{jahr + 1}-01-01", freq="15min", tz="UTC", inclusive="left")
    if datei.exists():
        werte = pd.read_csv(datei, header=None)[0]
        if len(werte) == len(soll):
            return pd.Series(werte.to_numpy(float), index=soll)
    bloecke = _json(f"{SMARD}/{filter_id}/{region}/index_quarterhour.json")["timestamps"]
    a, b = int(soll[0].timestamp() * 1000), int(soll[-1].timestamp() * 1000)
    noetig = [t for t in bloecke if a - 8 * 86_400_000 <= t <= b]
    with ThreadPoolExecutor(4) as pool:               # ein fehlender Block bricht ab, statt eine Lücke zu lassen
        antworten = list(pool.map(
            lambda t: _json(f"{SMARD}/{filter_id}/{region}/{filter_id}_{region}_quarterhour_{t}.json"), noetig))
    paare = {t: w for x in antworten for t, w in x["series"] if w is not None}
    s = pd.Series(paare, dtype=float)
    s.index = pd.to_datetime(s.index, unit="ms", utc=True)
    s = s.reindex(soll)
    luecken = int(s.isna().sum())
    if luecken:
        gruppe = s.notna().cumsum()[s.isna()]
        laengste = int(gruppe.value_counts().max())
        if laengste > MAX_LUECKE:
            log.warning("SMARD %s %s: %d Viertelstunden fehlen (längste Lücke %d) – Jahr ausgelassen",
                        filter_id, jahr, luecken, laengste)
            return None
        log.warning("SMARD %s %s: %d Viertelstunden interpoliert", filter_id, jahr, luecken)
        s = s.interpolate(limit_direction="both")
    datei.parent.mkdir(parents=True, exist_ok=True)
    s.to_csv(datei, index=False, header=False)
    return s


def profil(jahr: int, leistung: dict[str, pd.Series]) -> pd.DataFrame | None:
    """Kapazitätsfaktoren Wind und PV sowie Netzlast (MW) je Viertelstunde."""
    reihen = {n: smard_jahr(f, jahr) for n, f in SMARD_REIHEN.items()}
    if any(r is None for r in reihen.values()):
        return None
    idx = reihen["wind"].index
    df = pd.DataFrame(index=idx)
    for n in ("wind", "pv"):
        stuetz = leistung[n]
        x = stuetz.index.to_timestamp(how="end").tz_localize("UTC")
        mw = np.interp(idx.as_unit("ns").asi8, x.as_unit("ns").asi8, stuetz.to_numpy(float))
        df[f"{n}_cf"] = reihen[n].to_numpy() * 4 / mw
    df["netzlast_mw"] = reihen["netzlast"].to_numpy() * 4
    # Wasserkraft im Verhältnis zum Mittel des Jahres, für das die Mengen je Anlage gelten: enthält Jahresgang und trockene Jahre
    wasser, bezug = smard_jahr(SMARD_WASSER, jahr), smard_jahr(SMARD_WASSER, einspeisung.JAHR)
    if wasser is None or bezug is None:
        return None
    df["wasser_rel"] = wasser.to_numpy() / bezug.mean()
    return df


# -----------------------------------------------------------------------------
# A3 · Last
# -----------------------------------------------------------------------------

def lies_einwohner() -> pd.Series:
    """Einwohner je Kreis (Destatis); Kreise mit neuem Schlüssel aus eingaben/einwohner_korrektur.csv."""
    datei = CACHE / "destatis_kreise.xlsx"
    if not datei.exists():
        datei.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(DESTATIS_KREISE, timeout=60) as r:
            datei.write_bytes(r.read())
    roh = pd.read_excel(datei, sheet_name=1, header=None, dtype={0: str})
    roh = roh[roh[0].astype(str).str.fullmatch(r"\d{5}")]
    ew = pd.Series(pd.to_numeric(roh[5]).to_numpy(float), index=roh[0])
    korrektur = pd.read_csv(HIER / "eingaben" / "einwohner_korrektur.csv", dtype={"ags": str, "bisher_in": str}, comment="#")
    for z in korrektur.itertuples():
        if z.ags not in ew.index:
            ew[z.ags] = z.einwohner
            ew[z.bisher_in] -= z.einwohner
    return ew


def lies_einwohner_gemeinden(gemeinden) -> pd.Series:
    """Einwohner je Gemeinde (Destatis, Gemeindeverzeichnis), gleicher Stand wie die Kreiswerte.

    Inzwischen eingemeindete Orte zählen über ihre Mittelpunktkoordinate zur neuen Gemeinde.
    """
    datei = CACHE / "destatis_gemeinden.xlsx"
    if not datei.exists():
        datei.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(DESTATIS_GEMEINDEN, timeout=60) as r:
            datei.write_bytes(r.read())
    roh = pd.read_excel(datei, sheet_name=1, header=None, dtype=str)
    roh = roh[roh[0] == "60"]                             # Satzart 60 = Gemeinde
    lon, lat = (pd.to_numeric(roh[s].str.replace(",", "."), errors="coerce") for s in (14, 15))
    ags = ordne_gemeinden_zu(roh[2] + roh[3] + roh[4] + roh[6], lon, lat, gemeinden)
    return pd.to_numeric(roh[9]).groupby(ags).sum()


def lies_verbrauch(einwohner: pd.Series) -> pd.DataFrame:
    """Jahresverbrauch aus eingaben/stromverbrauch.csv; eine Zeile darf für mehrere Kreise gelten.

    Gilt ein Wert für mehrere Kreise, wird er nach Einwohnern aufgeteilt – die Summe bleibt exakt.
    """
    zeilen = []
    for z in pd.read_csv(HIER / "eingaben" / "stromverbrauch.csv", dtype={"ags": str}, comment="#").itertuples():
        kreise = z.ags.split("+")
        ew = einwohner[kreise]
        for k in kreise:
            zeilen.append({"ags": k, "verbrauch_gwh": z.verbrauch_gwh * ew[k] / ew.sum(),
                           "last_methode": z.quelle_kurz + (" (nach Einwohnern aufgeteilt)" if len(kreise) > 1 else "")})
    return pd.DataFrame(zeilen, columns=["ags", "verbrauch_gwh", "last_methode"])


# -----------------------------------------------------------------------------
# A4 · Kreisflächen
# -----------------------------------------------------------------------------

def lies_kreise():
    import geopandas as gpd
    g = gpd.read_file(VG250, layer="vg250_krs", columns=["AGS", "GEN", "BEZ", "GF"])
    g = g[g["GF"] == 4].dissolve(by="AGS", aggfunc="first").reset_index()
    return g.rename(columns={"AGS": "ags", "GEN": "name", "BEZ": "bez"})[["ags", "name", "bez", "geometry"]]


def lies_gemeinden():
    """Gemeinden und gemeindefreie Gebiete (Landflächen) im Gebietsstand der VG250."""
    import geopandas as gpd
    g = gpd.read_file(VG250, layer="vg250_gem", columns=["AGS", "GEN", "BEZ", "GF"])
    g = g[g["GF"] == 4].dissolve(by="AGS", aggfunc="first").reset_index()
    return g.rename(columns={"AGS": "ags", "GEN": "name", "BEZ": "bez"})[["ags", "name", "bez", "geometry"]]


def vereinfache(flaechen, toleranz_m: float = 700):
    """Vereinfacht die Flächen so, dass gemeinsame Grenzen gemeinsam bleiben (keine Spalten in der Karte)."""
    import shapely
    if hasattr(shapely, "coverage_simplify"):
        return shapely.coverage_simplify(flaechen.to_numpy(), toleranz_m)
    return flaechen.simplify(toleranz_m)               # ältere shapely-Versionen: kleine Spalten möglich


def nachbarn(flaechen) -> pd.DataFrame:
    """Paare mit gemeinsamer Grenzlinie (reiner Punktkontakt zählt nicht)."""
    import geopandas as gpd
    import shapely
    p = gpd.sjoin(flaechen[["ags", "geometry"]], flaechen[["ags", "geometry"]], predicate="intersects")
    p = p[p["ags_left"] < p["ags_right"]]
    geo = flaechen.set_index("ags").geometry
    laenge = shapely.length(shapely.intersection(geo[p["ags_left"]].to_numpy(), geo[p["ags_right"]].to_numpy()))
    df = pd.DataFrame({"a": p["ags_left"].to_numpy(), "b": p["ags_right"].to_numpy(),
                       "grenze_km": np.round(laenge / 1000, 1)})
    return df[laenge > 0].sort_values(["a", "b"]).reset_index(drop=True)


def verbinde_inseln(flaechen, paare: pd.DataFrame) -> pd.DataFrame:
    """Verbindet Inseln und Exklaven mit der nächstgelegenen Gemeinde, möglichst im selben Kreis (grenze_km = 0)."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    nr = pd.Series(range(len(flaechen)), index=flaechen["ags"])
    geo, krs = flaechen.geometry.reset_index(drop=True), flaechen["ags"].str[:5].reset_index(drop=True)
    while True:
        a, b = nr[paare["a"]].to_numpy(), nr[paare["b"]].to_numpy()
        anzahl, teil = connected_components(coo_matrix((np.ones(len(a)), (a, b)), shape=(len(nr),) * 2), directed=False)
        if anzahl == 1:
            return paare.sort_values(["a", "b"]).reset_index(drop=True)
        neu = set()
        for t in set(range(anzahl)) - {int(np.bincount(teil).argmax())}:
            innen = np.flatnonzero(teil == t)
            aussen = np.flatnonzero((teil != t) & krs.isin(set(krs[innen])).to_numpy())
            aussen = aussen if len(aussen) else np.flatnonzero(teil != t)
            d = geo[aussen].distance(geo[innen].union_all())
            j = d.idxmin()
            i = geo[innen].distance(geo[j]).idxmin()
            neu.add(tuple(sorted((nr.index[i], nr.index[j]))))
        paare = pd.concat([paare, pd.DataFrame(sorted(neu), columns=["a", "b"]).assign(grenze_km=0.0)], ignore_index=True)


def summen(ebene, betrieb: pd.DataFrame, bhkw: pd.DataFrame, schluessel: str) -> pd.DataFrame:
    """Leistung, Anzahl und Jahresstrommenge je Kreis oder Gemeinde."""
    k = pd.DataFrame(ebene[["ags", "name", "bez"]]).set_index("ags")
    for art in ("wind", "pv"):
        g = betrieb[betrieb["art"] == art].groupby(schluessel)
        k[f"{art}_anzahl"] = g["n"].sum()
        k[f"{art}_mw"] = g["mw"].sum()
    for gr in ("biogas", "biomethan"):
        b = bhkw[bhkw["gruppe"] == gr].groupby(schluessel)
        k[f"{gr}_anzahl"] = b.size()
        k[f"{gr}_mw"] = b["p_mw"].sum()
        k[f"{gr}_mwh"] = b["energie_mwh"].sum()
        k[f"{gr}_nach_wechsel_mwh"] = b["energie_nach_wechsel_mwh"].sum()
        k[f"{gr}_eingespeist_mwh"] = b["eingespeist_mwh"].sum()
    k = k.fillna(0)
    ganz = [c for c in k if c.endswith("_anzahl")]
    k[ganz] = k[ganz].astype(int)
    return k


def schreibe_flaechen(ebene, datei: Path, toleranz_m: float) -> None:
    import shapely
    einfach = ebene.copy()
    einfach["geometry"] = vereinfache(ebene.geometry, toleranz_m)
    einfach = einfach.to_crs(4326)
    einfach["geometry"] = shapely.set_precision(einfach.geometry.to_numpy(), 1e-4, mode="pointwise")
    datei.write_text(einfach.to_json(drop_id=True, ensure_ascii=False), encoding="utf-8")


# -----------------------------------------------------------------------------

def erzeuge_paket(jahre=WETTERJAHRE) -> Path:
    for pfad in (MASTR_DB, VG250):
        if not pfad.exists():
            raise FileNotFoundError(f"{pfad} fehlt – MaStR-Geoimport ausführen oder MASTR_DATEN setzen.")
    PAKET.mkdir(exist_ok=True)
    kreise, gemeinden = lies_kreise(), lies_gemeinden()
    gueltig = set(kreise["ags"])
    ew = lies_einwohner()
    fehlt = gueltig - set(ew.index)
    if fehlt:
        raise ValueError(f"Einwohnerzahl fehlt für {sorted(fehlt)} – eingaben/einwohner_korrektur.csv ergänzen.")

    with sqlite3.connect(f"file:{MASTR_DB.as_posix()}?mode=ro", uri=True) as con:
        wp = lies_wind_pv(con)
        bhkw = lies_bhkw(con)
    betrieb = wp[wp["status"] == "In Betrieb"].copy()
    betrieb["gem"] = ordne_gemeinden_zu(betrieb["schluessel"], betrieb["lon"], betrieb["lat"], gemeinden)
    bhkw.insert(2, "gem", ordne_gemeinden_zu(bhkw["schluessel"], bhkw["lon"], bhkw["lat"], gemeinden))
    ew_gem = lies_einwohner_gemeinden(gemeinden)
    ohne_kreis = {
        "wind_mw": round(float(betrieb[(betrieb["art"] == "wind") & ~betrieb["krs"].isin(gueltig)]["mw"].sum()), 1),
        "pv_mw": round(float(betrieb[(betrieb["art"] == "pv") & ~betrieb["krs"].isin(gueltig)]["mw"].sum()), 1),
        "bhkw_mw": round(float(bhkw[~bhkw["krs"].isin(gueltig)]["p_mw"].sum()), 1)}
    log.info("Ohne Zuordnung zu einem Kreis: %s", ohne_kreis)

    k = summen(kreise, betrieb, bhkw, "krs")
    k["einwohner"] = ew.reindex(k.index).astype(int)
    v = lies_verbrauch(ew).set_index("ags")
    k["verbrauch_gwh"] = v["verbrauch_gwh"]
    k["last_methode"] = v["last_methode"]
    bedarf = strombedarf.anteile(k["einwohner"].astype(float))
    bedarf.round({"haushalte_gwh": 1, "ghd_gwh": 1, "industrie_gwh": 1, "anteil": 9}).to_csv(PAKET / "strombedarf.csv", lineterminator="\n")
    k["last_anteil"] = bedarf["anteil"]
    k["last_methode"] = k["last_methode"].fillna("Sektoren, Industrie " + bedarf["industrie_stand"])
    k.round({c: 3 for c in k.select_dtypes("number") if c != "last_anteil"} | {"last_anteil": 9}).to_csv(PAKET / "kreise.csv")

    # Gemeinden: gleiche Einheiten, feiner aufgeteilt
    g = summen(gemeinden, betrieb, bhkw, "gem")
    g["einwohner"] = ew_gem.reindex(g.index).fillna(0).astype(int)
    ohne_verbrauch = k["verbrauch_gwh"].isna().reindex(g.index.str[:5]).to_numpy()
    g["verbrauch_gwh"] = np.where(ohne_verbrauch, np.nan, k["verbrauch_gwh"].reindex(g.index.str[:5]).to_numpy()
                                  * g["einwohner"].to_numpy() / k["einwohner"].reindex(g.index.str[:5]).to_numpy())
    # Unterhalb der Kreise gibt es keine einheitlichen Daten: Der Kreiswert wird nach Einwohnern aufgeteilt
    ew_kreis = g["einwohner"].groupby(g.index.str[:5]).transform("sum")
    g["last_anteil"] = k["last_anteil"].reindex(g.index.str[:5]).to_numpy() * g["einwohner"] / ew_kreis
    g["last_methode"] = k["last_methode"].reindex(g.index.str[:5]).to_numpy() + ", nach Einwohnern auf die Gemeinden verteilt"
    g.round({c: 4 for c in g.select_dtypes("number") if c != "last_anteil"} | {"last_anteil": 12}).to_csv(PAKET / "gemeinden.csv")
    ohne_gemeinde = {f"{a}_mw": round(float(k[f"{a}_mw"].sum() - g[f"{a}_mw"].sum()), 1)
                     for a in ("wind", "pv", "biogas", "biomethan")}
    ohne_gemeinde["einwohner"] = int(k["einwohner"].sum() - g["einwohner"].sum())
    log.info("Im Kreis, aber keiner Gemeinde zugeordnet: %s", ohne_gemeinde)

    bhkw[bhkw["krs"].isin(gueltig)].drop(columns="schluessel").round({"p_mw": 4, "energie_mwh": 1, "energie_nach_wechsel_mwh": 1, "eingespeist_mwh": 1}).to_csv(
        PAKET / "bhkw.csv", index=False)

    nachbarn(kreise).to_csv(PAKET / "nachbarn.csv", index=False)
    verbinde_inseln(gemeinden, nachbarn(gemeinden)).to_csv(PAKET / "nachbarn_gemeinden.csv", index=False)
    schreibe_flaechen(kreise, PAKET / "kreise.geojson", 700)
    schreibe_flaechen(gemeinden, PAKET / "gemeinden.geojson", 250)
    log.info("Flächen und Nachbarschaft geschrieben")

    jahre = list(jahre)
    monate = pd.period_range(f"{jahre[0] - 1}-12", f"{jahre[-1]}-12", freq="M")
    leistung = {n: leistung_monatsende(wp, n, monate) for n in ("wind", "pv")}
    infos = {}
    for j in jahre:
        p = profil(j, leistung)
        if p is None:
            continue
        p.round({"wind_cf": 5, "pv_cf": 5, "netzlast_mw": 0, "wasser_rel": 4}).to_csv(
            PAKET / f"profil_{j}.csv", index_label="zeit_utc", date_format="%Y-%m-%dT%H:%MZ")
        infos[str(j)] = {"viertelstunden": len(p), "wind_volllaststunden": round(p["wind_cf"].sum() / 4),
                         "pv_volllaststunden": round(p["pv_cf"].sum() / 4),
                         "netzlast_twh": round(p["netzlast_mw"].sum() / 4e6, 1)}
        log.info("Wetterjahr %s: %s", j, infos[str(j)])

    stand = MASTR_DATEN / "mastr" / "export_stand.json"
    manifest = {
        "erstellt": datetime.now().isoformat(timespec="seconds"),
        "mastr_stand": json.loads(stand.read_text(encoding="utf-8")).get("datum") if stand.exists() else None,
        "wetterjahre": infos, "kreise": len(k), "gemeinden": len(g), "ohne_kreis": ohne_kreis,
        "ohne_gemeinde": ohne_gemeinde, "industriestrom_geheim": bedarf.index[bedarf["industrie_stand"] == strombedarf.GESCHAETZT].tolist(),
        "annahmen": {"gasmenge": f"eingespeiste Menge {einspeisung.JAHR} je Anlage, wahlweise höchste geförderte Menge nach EEG",
                     "weitere": "Wasserkraft, feste und flüssige Biomasse, Abfall, Klär- und Deponiegas, Geothermie: Einspeisung 2025",
                     "profile": "bundesmittlere Kapazitätsfaktoren, Nettonennleistung laut MaStR",
                     "last": "Verbrauch laut eingaben/stromverbrauch.csv, sonst Anteil an der Netzlast nach Sektoren (strombedarf.py)"},
        "quellen": ["MaStR © Bundesnetzagentur, dl-de/by-2-0", "Bundesnetzagentur | SMARD.de, CC BY 4.0",
                    "EEG-Bewegungsdaten © 50Hertz, Amprion, TenneT, TransnetBW (netztransparenz.de)",
                    "Industriestrom und Erwerbstätige je Kreis: Statistische Ämter des Bundes und der Länder; Sektorsummen: BDEW",
                    "VG250 © GeoBasis-DE / BKG", "Einwohner: Statistisches Bundesamt, GV-ISys, 31.12.2024"],
    }
    (PAKET / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    import weitere_erneuerbare
    weitere_erneuerbare.main()
    import webdaten
    webdaten.erzeuge(PAKET, HIER / "web" / "daten")
    return PAKET


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", force=True)
    print("Datenpaket:", erzeuge_paket())
