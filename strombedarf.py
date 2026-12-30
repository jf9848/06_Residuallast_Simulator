"""Anteil jedes Kreises an der Netzlast Deutschland, bundesweit einheitlich aus drei Sektoren.

    Haushalte                           nach Einwohnern (Destatis)
    Gewerbe, Handel, Dienstleistungen   nach Erwerbstätigen ohne Industrie (AK Erwerbstätigenrechnung, Reihe 2 Band 1)
    Industrie                           nach dem gemeldeten Stromverbrauch der Betriebe je Kreis (Statistische Ämter, EVAS 43531)

Ist der Industriewert eines Kreises geheim, gilt der letzte veröffentlichte Wert. Gibt es keinen, wird der Rest der Industrie nach
Erwerbstätigen im Verarbeitenden Gewerbe geschätzt (Spalte industrie_stand). Verkehr und Netzverluste verteilen sich wie die Summe.
Ergebnis: datenpaket/strombedarf.csv
"""
from __future__ import annotations

import re
import urllib.request
from pathlib import Path

import pandas as pd

HIER = Path(__file__).resolve().parent
ORDNER = HIER / "daten" / "strombedarf"
# =============================================================================
# EINSTELLUNGEN (TWh, Deutschland 2024)
# =============================================================================
HAUSHALTE, GHD, INDUSTRIE = 133, 111, 204          # BDEW, Stromfluss 2024
INDUSTRIE_GEMELDET = 0.211 * 3343 / 3.6            # Destatis: 21,1 % Strom von 3.343 PJ; bestimmt den Rest für geheime Kreise
JAHRE = (2024, 2023, 2022)                         # das erste Jahr mit veröffentlichtem Wert gilt
KARTE = "https://service.destatis.de/DE/karten/"
ERWERBSTAETIGE = "https://www.statistikportal.de/sites/default/files/2025-12/ETR_R2B1_OB2024_BSAug2025.pdf"
BLATT = "Tab 5.25"                                 # Erwerbstätige nach Wirtschaftsbereichen, 2024
GESCHAETZT = "geheim, geschätzt"
# =============================================================================


def _hole(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=120) as r:
        return r.read()


def lade() -> None:
    ORDNER.mkdir(parents=True, exist_ok=True)
    for jahr in JAHRE:
        ziel = ORDNER / f"industrie_{jahr}.tsv"
        if not ziel.exists():
            seite = _hole(f"{KARTE}EnergieverbrauchIndustrie{jahr}.html").decode("utf-8", "replace")
            ziel.write_bytes(_hole(KARTE + re.search(r'"([^"]+\.csv)"', seite).group(1)))
    ziel = ORDNER / "etr_r2b1_anhang.xlsx"
    if not ziel.exists():                          # die Tabelle hängt als Excel-Datei in der PDF
        import io

        import pypdf
        ziel.write_bytes(next(iter(pypdf.PdfReader(io.BytesIO(_hole(ERWERBSTAETIGE))).attachment_list)).content)


def anteile(einwohner: pd.Series) -> pd.DataFrame:
    """Je Kreis: haushalte_gwh, ghd_gwh, industrie_gwh (2024), anteil (Summe = 1), industrie_stand. einwohner: Index Kreisschlüssel."""
    lade()
    ew = einwohner

    def auf_kreise(s: pd.Series) -> pd.Series:
        """Hanau (06415) ist seit 2026 kreisfrei, die Statistik führt es noch im Main-Kinzig-Kreis: Teilung nach Einwohnern."""
        s = s.astype(float).copy()
        if "06415" in ew.index and "06415" not in s.index:
            teil = ew["06415"] / (ew["06415"] + ew["06435"])
            s["06415"], s["06435"] = s["06435"] * teil, s["06435"] * (1 - teil)
        return s.reindex(ew.index)

    t = pd.read_excel(ORDNER / "etr_r2b1_anhang.xlsx", sheet_name=BLATT, header=None, dtype=str)
    t[1] = t[1].replace({"11": "11000", "02": "02000"})                    # Stadtstaaten stehen nur als Land
    t = t[t[1].str.fullmatch(r"\d{5}", na=False)].set_index(1)
    alle, produzierend_ohne_bau, verarbeitend = (pd.to_numeric(t[s]) for s in (8, 11, 12))
    dienst, verarbeitend = auf_kreise(alle - produzierend_ohne_bau), auf_kreise(verarbeitend)

    werte, stand = {}, {}
    for jahr in JAHRE:
        i = pd.read_csv(ORDNER / f"industrie_{jahr}.tsv", sep="\t", dtype=str)
        for ags, strom in zip(i["AGS"].str.strip("' ").str.zfill(5), i["Strom"].replace("-", "0")):
            if ags not in werte and str(strom).isdigit():                  # Punkt = geheim
                werte[ags], stand[ags] = int(strom) / 3.6e6, str(jahr)     # GJ -> TWh
    industrie = auf_kreise(pd.Series(werte))
    stand = pd.Series(stand).reindex(ew.index)
    if "06415" in ew.index:
        stand["06415"] = stand["06435"]
    fehlt = industrie.isna()
    industrie[fehlt] = (INDUSTRIE_GEMELDET - industrie.sum()) * verarbeitend[fehlt] / verarbeitend[fehlt].sum()

    d = pd.DataFrame({"haushalte_gwh": HAUSHALTE * ew / ew.sum() * 1000, "ghd_gwh": GHD * dienst / dienst.sum() * 1000,
                      "industrie_gwh": INDUSTRIE * industrie / industrie.sum() * 1000})
    if d.isna().any().any():
        raise ValueError(f"Strombedarf fehlt für {sorted(d.index[d.isna().any(axis=1)])}")
    d["anteil"] = d.sum(axis=1) / d.to_numpy().sum()
    d["industrie_stand"] = stand.fillna(GESCHAETZT)
    return d
