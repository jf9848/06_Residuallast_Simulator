import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import simulation as sim  # noqa: E402


@pytest.fixture
def paket(tmp_path):
    k = pd.DataFrame({"ags": ["01001", "01002", "01003", "01004"], "name": ["A", "B", "C", "C"],
                      "bez": ["Kreis", "Kreis", "Kreis", "Kreisfreie Stadt"], "wind_mw": [100, 50, 0, 10],
                      "pv_mw": [80, 20, 5, 5], "biogas_mw": [20, 10, 0, 1], "biogas_mwh": [80000, 40000, 0, 5000],
                      "biogas_nach_wechsel_mwh": [60000, 40000, 0, 5000], "biogas_eingespeist_mwh": [64000, 30000, 0, 0], "biomethan_mw": [2, 0, 0, 0],
                      "biomethan_mwh": [8400, 0, 0, 0], "biomethan_nach_wechsel_mwh": [8400, 0, 0, 0], "biomethan_eingespeist_mwh": [7000, 0, 0, 0],
                      "einwohner": [1000, 1000, 1000, 1000], "last_anteil": [0.4, 0.3, 0.2, 0.1], "verbrauch_gwh": [500, np.nan, np.nan, np.nan]})
    k.to_csv(tmp_path / "kreise.csv", index=False)
    pd.DataFrame({"a": ["01001", "01003"], "b": ["01002", "01004"], "grenze_km": [5, 5]}).to_csv(
        tmp_path / "nachbarn.csv", index=False)
    idx = pd.date_range("2023-01-01", "2024-01-01", freq="15min", tz="UTC", inclusive="left")
    rng, t = np.random.default_rng(1), np.arange(len(idx))
    pd.DataFrame({"wind_cf": np.clip(0.2 + 0.2 * np.sin(t / 300) + rng.normal(0, .05, len(t)), 0, 1),
                  "pv_cf": np.clip(np.sin(2 * np.pi * (t / 96 - .25)), 0, 1) * .5,
                  "netzlast_mw": 300 + 60 * np.sin(2 * np.pi * (t / 96 - .3))}, index=idx).to_csv(
        tmp_path / "profil_2023.csv", index_label="zeit_utc", date_format="%Y-%m-%dT%H:%MZ")
    (tmp_path / "manifest.json").write_text(json.dumps({"wetterjahre": {"2023": {}}}))
    return sim.lade_paket(tmp_path)


@pytest.mark.parametrize("vls", [1000, 2500, 5000, 8000, 8760])
@pytest.mark.parametrize("h", [0, 6, 24, 168, None])
def test_energie_leistung_und_speicher_eingehalten(vls, h):
    t = np.arange(8760 * 4)
    r = 100 * np.sin(t / 700) + 60 * np.sin(2 * np.pi * t / 96) + np.random.default_rng(0).normal(0, 20, len(t))
    e = 50_000.0
    g, s = sim.einsatz(r, e / vls, e, h)
    assert g.sum() * sim.DT == pytest.approx(e, rel=1e-9)
    assert g.min() >= -1e-9 and g.max() <= e / vls + 1e-9
    if h is not None:
        voll = h * e / 8760
        assert s.min() >= -1e-3 and s.max() <= voll + 1e-3
        assert s[-1] == pytest.approx(voll / 2, abs=1e-3)


def test_ohne_speicher_laeuft_der_park_gleichmaessig():
    r = np.random.default_rng(2).normal(100, 30, 960)
    g, _ = sim.einsatz(r, 50, 2400, 0)
    assert np.allclose(g, 10)


@pytest.mark.parametrize("seed", range(25))
def test_minimale_spitze_und_quadratsumme_gegen_unabhaengigen_loeser(seed):
    """Der Einsatz muss die kleinstmögliche Spitze (LP) und Quadratsumme (allgemeiner Löser) treffen."""
    opt = pytest.importorskip("scipy.optimize")
    rng = np.random.default_rng(seed)
    n, e = 24, 48.0
    p, h = rng.uniform(2.2, 9), rng.uniform(1, 12)
    r = rng.normal(20, 8, n)
    g, _ = sim.einsatz(r, p, e, h, dt=1.0)
    z, voll = e / n, h * e / n
    tri = np.tril(np.ones((n, n)))
    ober, unter = voll / 2 + z * np.arange(1, n + 1), voll / 2 + z * np.arange(1, n + 1) - voll   # 0 <= stand <= voll
    a_ub = np.vstack([np.hstack([tri, np.zeros((n, 1))]), np.hstack([-tri, np.zeros((n, 1))]),
                      np.hstack([-np.eye(n), -np.ones((n, 1))])])
    lp = opt.linprog(np.r_[np.zeros(n), 1], A_ub=a_ub, b_ub=np.r_[ober, -unter, -r],
                     A_eq=[np.r_[np.ones(n), 0]], b_eq=[e], bounds=[(0, p)] * n + [(None, None)])
    assert (r - g).max() == pytest.approx(lp.x[-1], abs=1e-6)
    qp = opt.minimize(lambda x: ((r - x) ** 2).sum(), np.full(n, z), jac=lambda x: -2 * (r - x), method="SLSQP",
                      bounds=[(0, p)] * n, options={"maxiter": 500, "ftol": 1e-12},
                      constraints=[{"type": "eq", "fun": lambda x: x.sum() - e},
                                   {"type": "ineq", "fun": lambda x: np.r_[ober - tri @ x, tri @ x - unter]}])
    assert ((r - g) ** 2).sum() <= qp.fun * (1 + 1e-6)


def test_zu_kleine_leistung_wird_gemeldet():
    with pytest.raises(ValueError, match="reicht nicht"):
        sim.einsatz(np.zeros(100), 1, 1000, 24)


def test_zone_nur_aus_angrenzenden_kreisen(paket):
    assert sim.bilde_zone(paket, ["01001", "01002"])["wind_mw"] == 150
    with pytest.raises(ValueError, match="hängt nicht zusammen"):
        sim.bilde_zone(paket, ["01001", "01003"])


def test_mehrdeutiger_name(paket):
    assert sim.finde_kreise(paket, ["a", "01002"]) == ["01001", "01002"]
    with pytest.raises(ValueError, match="nicht eindeutig"):
        sim.finde_kreise(paket, ["C"])


def test_zone_ist_summe_der_kreise(paket):
    r = {k: sim.simuliere(paket, k, 2023, vls_biogas=4000).zeitreihe["residuallast"]
         for k in (("A",), ("B",), ("A", "B"))}
    assert np.allclose(r[("A",)] + r[("B",)], r[("A", "B")])


def test_last_nach_verbrauch_und_anteil(paket):
    a = sim.simuliere(paket, ["A"], 2023).zeitreihe["last"].sum() * sim.DT / 1000
    b = sim.simuliere(paket, ["B"], 2023).zeitreihe["last"].sum() * sim.DT / 1000
    assert a == pytest.approx(500)
    assert b == pytest.approx(paket.profil(2023)["netzlast_mw"].sum() * sim.DT / 1000 * 0.3)


def test_ueberbauung_und_volllaststunden_gekoppelt(paket):
    lauf = sim.simuliere(paket, ["A", "B"], 2023, vls_biogas=2500, vls_biomethan=1000, speicher_h=12,
                         gasmenge="obergrenze")
    z = lauf.park.loc["biogas"]
    assert z["ueberbauung"] == pytest.approx(8760 / 2500)
    assert z["leistung_mw"] == pytest.approx(120000 / 2500)
    assert lauf.zeitreihe["biogas"].sum() * sim.DT == pytest.approx(120000)
    assert lauf.zeitreihe["biomethan"].sum() * sim.DT == pytest.approx(8400)


def test_gasmenge_laesst_vorhandene_motoren_stehen(paket):
    heute = sim.simuliere(paket, ["A"], 2023, gasmenge="obergrenze").park
    for f in (0.8, 1.2):
        p = sim.simuliere(paket, ["A"], 2023, gasmenge="obergrenze", energiefaktor=f, energiefaktor_biomethan=f).park
        assert p.loc["biogas", "energie_gwh"] == pytest.approx(80 * f)
        assert p.loc["biogas", "leistung_mw"] == pytest.approx(heute.loc["biogas", "leistung_mw"])
        assert p.loc["biomethan", "energie_gwh"] == pytest.approx(8.4 * f)
        # Biomethan: nie länger als die geförderte Laufzeit, für mehr Gas kommt Leistung dazu
        assert p.loc["biomethan", "leistung_mw"] == pytest.approx(2 * max(1, f))
    p = sim.simuliere(paket, ["A"], 2023, vls_biogas=2000, energiefaktor=1.2).park
    assert p.loc["biogas", "leistung_mw"] == pytest.approx(64000 * 1.2 / 2000)


def test_gasmenge_eingespeist_ist_standard(paket):
    p = sim.simuliere(paket, ["A"], 2023).park
    assert p["energie_gwh"].tolist() == pytest.approx([64, 7])
    assert p["leistung_mw"].tolist() == pytest.approx([20, 2])
    # 7.000 MWh mit 2 MW: Bis zur geförderten Menge von 8.400 MWh laufen die Motoren länger, darüber kommt Leistung dazu
    for f, mw in ((1.1, 2), (1.2, 2), (1.5, 2 * 7 * 1.5 / 8.4)):
        assert sim.simuliere(paket, ["A"], 2023, energiefaktor_biomethan=f).park.loc["biomethan", "leistung_mw"] == pytest.approx(mw)
    assert sim.simuliere(paket, ["A"], 2023, gasmenge="nach_wechsel").park.loc["biogas", "energie_gwh"] == pytest.approx(60)
    with pytest.raises(ValueError, match="unbekannt"):
        sim.simuliere(paket, ["A"], 2023, gasmenge="viel")


def test_motoren_ohne_einspeisung(paket):
    """Kreis mit Motoren, aber ohne eingespeiste Menge: Lauf bleibt möglich, Biogas trägt nichts bei."""
    lauf = sim.simuliere(paket, ["01004"], 2023)
    assert lauf.park.loc["biogas", "leistung_mw"] == 0
    assert lauf.kennzahlen["BHKW flexibel"].equals(lauf.kennzahlen["ohne BHKW"].rename("BHKW flexibel"))


def test_bedarfsdeckung(paket):
    """Zeitgleich gedeckt = kleinerer Wert aus Bedarf und Erzeugung je Viertelstunde."""
    lauf = sim.simuliere(paket, ["A", "B"], 2023)
    z, k = lauf.zeitreihe, lauf.kennzahlen
    ee = z["wind"] + z["pv"]
    alles = ee + z["biogas"] + z["biomethan"]
    for spalte, e in (("ohne BHKW", ee), ("BHKW flexibel", alles)):
        assert k.loc["Bedarfsdeckung zeitgleich [%]", spalte] == pytest.approx(100 * np.minimum(z["last"], e).sum() / z["last"].sum())
        assert k.loc["Bedarfsdeckung übers Jahr [%]", spalte] == pytest.approx(100 * e.sum() / z["last"].sum())
    d = k.loc["Bedarfsdeckung zeitgleich [%]"]
    assert 0 < d["ohne BHKW"] < d["BHKW flexibel"] <= 100


def test_wetterjahr_muss_vorliegen(paket):
    with pytest.raises(ValueError, match="Verfügbar"):
        sim.simuliere(paket, ["A"], 2019)


@pytest.mark.parametrize("h", [12, 24, 128])
def test_nach_entleerung_muss_der_speicher_erst_wieder_voll_werden(h):
    """Von leer bis voll vergehen mindestens h Stunden; zwei volle Entleerungen direkt nacheinander gibt es nicht."""
    t = np.arange(8760 * 4)
    r = 100 * np.sin(t / 700) + 60 * np.sin(2 * np.pi * t / 96) + np.random.default_rng(3).normal(0, 20, len(t))
    e = 50_000.0
    g, s = sim.einsatz(r, e / 1000, e, h)
    voll = h * e / 8760
    leer_seit, wechsel = None, []
    for i, x in enumerate(s):
        if x < 1e-3 * voll:
            leer_seit = i
        elif x > (1 - 1e-3) * voll and leer_seit is not None:
            wechsel.append((i - leer_seit) * sim.DT)
            leer_seit = None
    assert len(wechsel) > 3                                  # der Fall kommt vor
    assert min(wechsel) >= h * 0.997
    # bei leerem Speicher kann der Park nur verbrauchen, was gerade nachkommt
    leer = np.flatnonzero((s[:-1] < 1e-6 * voll) & (s[1:] < 1e-6 * voll)) + 1
    assert np.allclose(g[leer], e / 8760, rtol=1e-3)


@pytest.mark.parametrize("seed", range(40))
def test_batterie_gegen_unabhaengigen_loeser(seed):
    """Kleinste größte Lücke und danach kleinste fehlende Energie müssen mit der linearen Optimierung übereinstimmen."""
    opt = pytest.importorskip("scipy.optimize")
    rng = np.random.default_rng(seed)
    n, p, e, f, dt = 36, rng.uniform(5, 40), rng.uniform(10, 150), sim.BATTERIE_WIRKUNGSGRAD ** .5, 1.0
    r = 40 * np.sin(np.arange(n) / 3 + rng.uniform(0, 6)) + rng.normal(rng.uniform(-20, 40), 15, n)
    g, s = sim.batterie(r, p, e, dt=dt)
    assert np.abs(g).max() <= p + 1e-6 and s.min() >= -1e-6 and s.max() <= e + 1e-6 and s[-1] == pytest.approx(e / 2, abs=1e-6)
    assert -g.clip(max=0).sum() * sim.BATTERIE_WIRKUNGSGRAD == pytest.approx(g.clip(min=0).sum(), abs=1e-6)
    if r.max() <= 0:
        return
    # Variablen: laden, liefern, fehlender Strom u, Spitze L
    tri, eins, null = np.tril(np.ones((n, n))) * dt, np.eye(n), np.zeros((n, n))
    spalte = np.ones((n, 1))
    stand = np.hstack([tri * f, -tri / f, null, 0 * spalte])
    a = np.vstack([stand, -stand, np.hstack([eins, -eins, -eins, 0 * spalte]), np.hstack([eins, -eins, null, -spalte])])
    b = np.concatenate([np.full(n, e / 2), np.full(n, e / 2), -r, -r])
    grenzen = [(0, p)] * (2 * n) + [(0, None)] * n
    lp = opt.linprog(np.r_[np.zeros(3 * n), 1], a, b, stand[-1:], [0], grenzen + [(0, None)])
    assert max(0, (r - g).max()) == pytest.approx(lp.x[-1], abs=2e-3)
    lp = opt.linprog(np.r_[np.zeros(2 * n), np.ones(n), 0], a, b, stand[-1:], [0], grenzen + [(0, lp.x[-1] + 2e-3)])
    assert (r - g).clip(min=0).sum() == pytest.approx(lp.fun, abs=0.05)


def test_batterien_nur_auf_wunsch(paket):
    paket.kreise.loc["01001", ["batterie_mw", "batterie_mwh"]] = [10, 20]
    ohne = sim.simuliere(paket, ["A"], 2023)
    mit = sim.simuliere(paket, ["A"], 2023, batterien=True)
    assert "batterien" not in ohne.zeitreihe
    assert mit.kennzahlen["BHKW flexibel"].equals(ohne.kennzahlen["BHKW flexibel"])
    q = mit.kennzahlen
    assert q.loc["Maximum [MW]", "BHKW flexibel und Batterien"] < q.loc["Maximum [MW]", "BHKW flexibel"]


def test_weitere_erneuerbare_mindern_die_residuallast(paket, tmp_path):
    ohne = sim.simuliere(paket, ["01001"], 2023, None, None, 24)
    assert (ohne.zeitreihe["weitere"] == 0).all()                     # altes Paket ohne die Datei
    pd.DataFrame({"ags": ["01001"] * 3, "quelle": ["Wasserkraft", "Holz", "Abfall"], "anzahl": 1, "mw": [2, 1, 1],
                  "mwh": [8760, 4380, 4380]}).to_csv(tmp_path / "weitere_erneuerbare.csv", index=False)
    p = pd.read_csv(tmp_path / "profil_2023.csv")
    p["wasser_rel"] = np.where(np.arange(len(p)) < len(p) / 2, 1.5, 0.7)
    p.to_csv(tmp_path / "profil_2023.csv", index=False)
    neu = sim.lade_paket(tmp_path)
    mit = sim.simuliere(neu, ["01001"], 2023, None, None, 24)
    w = mit.zeitreihe["weitere"]
    assert w.iloc[0] == pytest.approx(1.5 + 1) and w.iloc[-1] == pytest.approx(0.7 + 1)
    assert w.sum() * sim.DT == pytest.approx(8760 * 1.1 + 8760)
    assert np.allclose(ohne.zeitreihe["residuallast"] - mit.zeitreihe["residuallast"], w)
    aus = sim.simuliere(neu, ["01001"], 2023, None, None, 24, weitere=False)
    assert np.allclose(aus.zeitreihe["residuallast"], ohne.zeitreihe["residuallast"])
