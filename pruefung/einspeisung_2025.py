"""Förderrechtliche Obergrenze der Biogas- und Biomethanmengen mit den 2025 eingespeisten Mengen derselben Anlagen vergleichen.

Eingang:  datenpaket/bhkw.csv, MaStR-Datenbank, eingespeiste Mengen aus einspeisung.py (hier ohne Kappung)
Ausgang:  pruefung/einspeisung_je_kreis.csv und Übersicht auf dem Bildschirm
"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HIER = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HIER))
import einspeisung  # noqa: E402
from aufbereitung import MASTR_DB  # noqa: E402


def main() -> None:
    con = sqlite3.connect(f"file:{MASTR_DB.as_posix()}?mode=ro&immutable=1", uri=True)
    einheiten = pd.read_sql("SELECT EinheitMastrNummer AS einheit, EegMastrNummer AS nr, Inbetriebnahmedatum AS ibn "
                            "FROM EinheitenBiomasse WHERE EinheitBetriebsstatus='In Betrieb'", con)
    ein = einspeisung.je_einheit(con).rename(columns={"gruppe": "gruppe_eeg", "mwh_gemeldet": "eingespeist_mwh"})
    einheiten = einheiten.merge(ein[["gruppe_eeg", "eingespeist_mwh"]], left_on="einheit", right_index=True)
    eeg = pd.read_sql("SELECT EegMastrNummer AS nr, InstallierteLeistung AS p_anlage, "
                      "BiogasHoechstbemessungsleistung AS hbl FROM AnlagenEegBiomasse", con).drop_duplicates("nr")

    bhkw = pd.read_csv(HIER / "datenpaket" / "bhkw.csv", dtype={"krs": str, "gem": str})
    d = bhkw.drop(columns="eingespeist_mwh", errors="ignore").merge(einheiten, on="einheit", how="left").merge(eeg, on="nr", how="left")
    je = d.groupby("gruppe_eeg")[["energie_mwh", "eingespeist_mwh"]].transform("sum")
    voll = (d["methode"] == "hbl_mindestwert") | (d["methode"].eq("hbl") & ((d["hbl"] / d["p_anlage"] - .95).abs() < .002))
    d["ursache"] = np.select(
        [d["eingespeist_mwh"] <= 0, d["ibn"] >= "2025-01-01", je["eingespeist_mwh"] > je["energie_mwh"], voll,
         d["methode"] == "hbl", d["methode"] == "annahme_vbh"],
        ["keine Einspeisung 2025 gefunden", "Motor ab 2025 in Betrieb", "mehr eingespeist als abgeleitet",
         "Obergrenze = 95 % der Leistung", "HBL aus früherem Bestwert oder anderem Wert", "angenommene Laufzeit"],
        "Förderdeckel und Zuschläge")
    t = d.groupby(["gruppe", "ursache"]).agg(motoren=("p_mw", "size"), mw=("p_mw", "sum"), abgeleitet_gwh=("energie_mwh", "sum"),
                                             eingespeist_gwh=("eingespeist_mwh", "sum"))
    t[["abgeleitet_gwh", "eingespeist_gwh"]] /= 1000
    print(t.round(1).to_string())
    print(t.groupby("gruppe").sum().round(1).to_string())
    k = d.groupby(["krs", "gruppe"])[["p_mw", "energie_mwh", "eingespeist_mwh"]].sum().round(1)
    k.columns = ["leistung_mw", "abgeleitet_mwh", "eingespeist_2025_mwh"]
    k.to_csv(HIER / "pruefung" / "einspeisung_je_kreis.csv", lineterminator="\n")


if __name__ == "__main__":
    main()
