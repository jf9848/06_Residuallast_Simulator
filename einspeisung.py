"""Eingespeiste elektrische Energiemenge 2025 je Biogas- und Biomethan-Motor.

Quelle: EEG-Bewegungsdaten der vier Übertragungsnetzbetreiber (netztransparenz.de), Menge je EEG-Anlage. Verknüpft werden sie mit dem
MaStR über die EEG-Nummer und den Anlagenschlüssel. Hat eine Anlage mehrere Motoren, wird nach Nettonennleistung verteilt.

Einspeisung ist nicht Erzeugung: Der Eigenverbrauch der Anlage fehlt. Motoren ohne Treffer erhalten null, Motoren, die erst seit
2025 laufen, nur die Menge ihrer ersten Monate.
"""
from __future__ import annotations

import sqlite3
import urllib.request
import zipfile
from pathlib import Path

import pandas as pd

# =============================================================================
# EINSTELLUNGEN
# =============================================================================
JAHR = 2025
ORDNER = Path(__file__).resolve().parent / "daten" / "netztransparenz"
ADRESSE = "https://www.netztransparenz.de/cdn/files/"
DATEIEN = {                                  # Stand 04.09.2026, für ein anderes Jahr JAHR und Adressen ändern
    "50hertz": "0687a707-cf7c-45c1-29cf-08defc51206b/50hertz%20transmission%20gmbh%20eeg-zahlungen%20bewegungsdaten%202025.zip",
    "amprion": "56b98c32-4c16-44ed-29d0-08defc51206b/amprion%20gmbh%20eeg-zahlungen%20bewegungsdaten%202025.zip",
    "tennet": "ff4ee575-7857-431e-f919-08def218fc48/tennet%20tso%20gmbh%20eeg-zahlungen%20bewegungsdaten%202025.zip",
    "transnetbw": "a43d4021-c55e-420b-29d2-08defc51206b/transnetbw%20gmbh%20eeg-zahlungen%20bewegungsdaten%202025.zip",
}
# Zeilen, die Mengen wiederholen oder keine Mengen enthalten: Flexibilitätsprämie, vermiedene Netzentgelte
OHNE = "FLP|vNN"
STUNDEN_MAX = 8760                           # mehr als Dauerbetrieb ist nicht möglich, darüber wird gekappt
# =============================================================================


def lade() -> None:
    ORDNER.mkdir(parents=True, exist_ok=True)
    for name, pfad in DATEIEN.items():
        ziel = ORDNER / f"{name}_{JAHR}.zip"
        if not ziel.exists():
            with urllib.request.urlopen(ADRESSE + pfad, timeout=170) as r:
                ziel.write_bytes(r.read())


def _zahl(s: pd.Series) -> pd.Series:
    s = s.str.strip()
    return pd.to_numeric(s.where(~s.str.contains(","), s.str.replace(".", "", regex=False).str.replace(",", ".")),
                         errors="coerce")


BIOMASSE_UND_GASE = "Bi|Ga|Kl|De|Gr|Ge"      # Anfang der Vergütungskategorie; "Wa" = Wasserkraft


def lies_einspeisung(kategorie: str = BIOMASSE_UND_GASE) -> pd.DataFrame:
    """Eingespeiste kWh je EEG-Nummer und Anlagenschlüssel."""
    teile = []
    for z in sorted(ORDNER.glob(f"*_{JAHR}.zip")):
        with zipfile.ZipFile(z) as archiv:
            for name in (n for n in archiv.namelist() if n.lower().endswith(".csv")):
                kopf = [k.strip() for k in archiv.open(name).readline().decode("latin1").strip("\r\n").split(";")]
                kat = next(i for i, k in enumerate(kopf) if k.startswith("Verg"))
                menge = kopf.index("Strommenge")
                for b in pd.read_csv(archiv.open(name), sep=";", dtype=str, encoding="latin1", keep_default_na=False,
                                     header=None, skiprows=1, usecols=[0, 1, kat, menge], chunksize=400_000):
                    b = b[[0, 1, kat, menge]].set_axis(["nr", "schluessel", "kategorie", "menge"], axis=1)
                    b = b[b["kategorie"].str.match(kategorie) & ~b["kategorie"].str.contains(OHNE)]
                    teile.append(b.assign(kwh=_zahl(b["menge"])))
    d = pd.concat(teile)
    if d["kwh"].isna().any():
        raise ValueError(f"{d['kwh'].isna().sum()} unlesbare Mengen")
    d["schluessel"] = d["schluessel"].str.strip().str.upper()
    d["nr"] = d["nr"].str.strip()
    return d.groupby(["nr", "schluessel"], as_index=False)["kwh"].sum()


def je_nummer(kategorie: str) -> pd.Series:
    """Eingespeiste MWh je EEG-Nummer (MaStR), ohne Abgleich über den Anlagenschlüssel."""
    lade()
    d = lies_einspeisung(kategorie)
    return d[d["nr"] != ""].groupby("nr")["kwh"].sum() / 1000


def je_einheit(con: sqlite3.Connection) -> pd.DataFrame:
    """Index Einheit (MaStR-Nummer, in Betrieb), Spalten: gruppe (verbundene EEG-Anlagen), mwh (gekappt), mwh_gemeldet."""
    lade()
    einheiten = pd.read_sql("SELECT EinheitMastrNummer AS einheit, EegMastrNummer AS nr, Nettonennleistung AS kw "
                            "FROM EinheitenBiomasse WHERE EinheitBetriebsstatus='In Betrieb'", con)
    eeg = pd.read_sql("SELECT EegMastrNummer AS nr, AnlagenschluesselEeg AS schluessel FROM AnlagenEegBiomasse",
                      con).drop_duplicates("nr")
    ein = lies_einspeisung()

    # EEG-Nummern und Anlagenschlüssel, die zusammengehören, zu einer Gruppe verbinden
    eltern: dict[str, str] = {}

    def wurzel(x: str) -> str:
        while eltern.setdefault(x, x) != x:
            eltern[x] = eltern[eltern[x]]
            x = eltern[x]
        return x

    paare = pd.concat([eeg.fillna("").assign(register=True), ein[["nr", "schluessel"]].assign(register=False)])
    paare["schluessel"] = paare["schluessel"].str.strip().str.upper()
    for nr, s, aus_register in paare.drop_duplicates().itertuples(index=False):
        # In den Bewegungsdaten sind Schlüssel mit der Endung 0000 oft Sammelschlüssel, sie verbinden dort nichts
        if nr and len(s) == 33 and (aus_register or not s.endswith("0000")):
            eltern[wurzel(nr)] = wurzel(s)
    ein["gruppe"] = [wurzel(n or s) for n, s in ein[["nr", "schluessel"]].itertuples(index=False)]
    einheiten["gruppe"] = [wurzel(n) if n else e for n, e in zip(einheiten["nr"].fillna(""), einheiten["einheit"])]
    summe = ein.groupby("gruppe")["kwh"].sum() / 1000
    anteil = einheiten["kw"] / einheiten.groupby("gruppe")["kw"].transform("sum")
    einheiten["mwh_gemeldet"] = einheiten["gruppe"].map(summe).fillna(0) * anteil
    einheiten["mwh"] = einheiten["mwh_gemeldet"].clip(upper=einheiten["kw"] / 1000 * STUNDEN_MAX)
    return einheiten.set_index("einheit")[["gruppe", "mwh", "mwh_gemeldet"]].fillna({"mwh": 0, "mwh_gemeldet": 0})
