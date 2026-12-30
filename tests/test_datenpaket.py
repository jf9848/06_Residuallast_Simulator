"""Prüfungen am echten Datenpaket: Bedarf nach Sektoren und eingespeiste Mengen."""
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

HIER = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HIER))
PAKET = HIER / "datenpaket"
pytestmark = pytest.mark.skipif(not (PAKET / "strombedarf.csv").exists(), reason="Datenpaket fehlt")


def test_strombedarf_vollstaendig():
    b = pd.read_csv(PAKET / "strombedarf.csv", dtype={"ags": str}).set_index("ags")
    k = pd.read_csv(PAKET / "kreise.csv", dtype={"ags": str}).set_index("ags")
    assert b.index.equals(k.index) and b.notna().all().all()
    assert b["anteil"].sum() == pytest.approx(1, abs=1e-6)
    assert (b["anteil"] - k["last_anteil"]).abs().max() < 1e-8
    assert b[["haushalte_gwh", "ghd_gwh", "industrie_gwh"]].sum().tolist() == pytest.approx([133e3, 111e3, 204e3], rel=1e-4)
    geheim = json.loads((PAKET / "manifest.json").read_text(encoding="utf-8"))["industriestrom_geheim"]
    assert len(geheim) == (b["industrie_stand"] == "geheim, geschätzt").sum() < 15
    # Berlin: Entnahme laut Bundesnetzagentur 2024 12,3 TWh von 428,8 TWh in Deutschland
    assert b.loc["11000", "anteil"] == pytest.approx(12.3 / 428.8, rel=0.1)


@pytest.mark.skipif(not (PAKET / "bhkw.csv").exists(), reason="Liste der einzelnen Motoren liegt nicht im Repository")
def test_eingespeiste_mengen():
    d = pd.read_csv(PAKET / "bhkw.csv", dtype={"krs": str, "gem": str})
    assert (d["eingespeist_mwh"] <= d["p_mw"] * 8760 * 1.001 + 0.6).all() and (d["eingespeist_mwh"] >= 0).all()
    s = d.groupby("gruppe")["eingespeist_mwh"].sum() / 1e6
    # AGEE-Stat 2025: Bruttoerzeugung 27,8 TWh Biogas und 2,7 TWh Biomethan; Einspeisung muss darunter liegen
    assert 24 < s["biogas"] < 27.8 and 1.5 < s["biomethan"] < 2.7
    k = pd.read_csv(PAKET / "kreise.csv")
    assert k["biogas_eingespeist_mwh"].sum() / 1e6 == pytest.approx(s["biogas"], rel=1e-4)


def test_weitere_erneuerbare():
    w = pd.read_csv(PAKET / "weitere_erneuerbare.csv", dtype={"ags": str})
    assert not w.duplicated(["ags", "quelle"]).any() and (w["mwh"] >= 0).all()
    assert (w["mwh"] <= w["mw"] * 8760 * 1.001 + 0.1).all()
    k = w[w["ags"].str.len() == 5].groupby("quelle")["mwh"].sum() / 1e6
    assert k["Wasserkraft"] == pytest.approx(14.184, rel=1e-3)                          # SMARD 2025
    # Bruttoerzeugung 2025 laut AGEE-Stat ist die Obergrenze der Einspeisung
    oben = {"Wasserkraft": 16.9, "Holz und andere feste Biomasse": 10.13, "Abfall, erneuerbarer Anteil": 5.36, "Klärgas": 1.53,
            "Deponiegas": 0.16, "Flüssige Biomasse": 0.09, "Geothermie": 0.23}
    assert set(oben) == set(k.index) and all(k[q] <= v for q, v in oben.items())
    g = w[w["ags"].str.len() == 8].assign(krs=lambda d: d["ags"].str[:5])["mwh"].sum() / 1e6
    assert 0 <= k.sum() - g < 0.09 * k.sum()                                            # einige Müllkraftwerke ohne Gemeinde


def test_wasserkraftprofil():
    m = json.loads((PAKET / "manifest.json").read_text(encoding="utf-8"))
    for j in m["wetterjahre"]:
        p = pd.read_csv(PAKET / f"profil_{j}.csv")["wasser_rel"]
        assert p.notna().all() and p.min() >= 0 and p.max() < 2.6 and 0.8 < p.mean() < 1.3
        if j == "2025":
            assert p.mean() == pytest.approx(1, abs=1e-4)


def test_gemeinschaftskraftwerke():
    g = pd.read_csv(HIER / "eingaben/gemeinschaftskraftwerke.csv", comment="#", dtype={"gemeinde": str})
    assert g["eeg_nummer"].is_unique and g["anteil_deutschland"].between(0.4, 0.8).all() and g["quelle"].notna().all()
    w = pd.read_csv(PAKET / "weitere_erneuerbare.csv", dtype={"ags": str}).query("quelle == 'Wasserkraft'").set_index("ags")
    # Rottal-Inn: Braunau-Simbach 102,4 und Ering-Frauenstein 72,9 MW zur Hälfte, dazu Kleinanlagen
    assert 87.6 < w.loc["09277", "mw"] < 95
    # Kraftwerke mit Schweizer Standort zählen in der deutschen Nachbargemeinde
    assert w.loc["08337066", "mw"] > 52 and w.loc["08336069", "mw"] > 46
