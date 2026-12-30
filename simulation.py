"""Rechenkern des Residuallast-Simulators (nur numpy und pandas).

    paket = lade_paket()
    lauf  = simuliere(paket, kreise=["05554", "05558"], wetterjahr=2024,
                      vls_biogas=2500, speicher_h=24)
    lauf.kennzahlen, lauf.zeitreihe

Gemeinden statt Kreise: lade_paket(ebene="gemeinden") und achtstellige Gemeindeschlüssel oder Namen.

Gasmenge: "eingespeist" (2025 je Anlage, Standard), "obergrenze" (förderrechtlich) oder "nach_wechsel".
Residuallast = Last - Wind - PV - weitere Erneuerbare vor Ort (abschaltbar). Biogas- und Biomethan-BHKW werden danach eingesetzt; ihre gesamte
Jahresstrommenge wird in jedem Lauf verbraucht (wird geprüft). Methodik: docs/methodik.md
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

PAKET = Path(__file__).resolve().parent / "datenpaket"
DT = 0.25                    # Stunden je Zeitschritt
TOLERANZ = 1e-6              # zulässige relative Abweichung der eingesetzten Energie


# -----------------------------------------------------------------------------
# Datenpaket und Zone
# -----------------------------------------------------------------------------

@dataclass
class Paket:
    kreise: pd.DataFrame
    nachbarn: dict[str, set[str]]
    manifest: dict
    ordner: Path
    ebene: str = "kreise"                 # "kreise" oder "gemeinden"; kreise enthält dann die Gemeinden

    @property
    def wetterjahre(self) -> list[int]:
        """Wetterjahre, für die vollständige Zeitreihen vorliegen."""
        return sorted(int(j) for j in self.manifest["wetterjahre"])

    def profil(self, jahr: int) -> pd.DataFrame:
        if jahr not in self.wetterjahre:
            raise ValueError(f"Wetterjahr {jahr} liegt nicht vor. Verfügbar: {self.wetterjahre}")
        df = pd.read_csv(self.ordner / f"profil_{jahr}.csv", index_col=0)
        df.index = pd.to_datetime(df.index, utc=True)
        return df


EBENEN = {"kreise": ("kreise.csv", "nachbarn.csv"), "gemeinden": ("gemeinden.csv", "nachbarn_gemeinden.csv")}


def lade_paket(ordner: Path | str = PAKET, ebene: str = "kreise") -> Paket:
    if ebene not in EBENEN:
        raise ValueError(f"Ebene '{ebene}' unbekannt. Möglich: {list(EBENEN)}")
    ordner = Path(ordner)
    kreise = pd.read_csv(ordner / EBENEN[ebene][0], dtype={"ags": str}).set_index("ags")
    paare = pd.read_csv(ordner / EBENEN[ebene][1], dtype={"a": str, "b": str})
    kreise["batterie_mw"] = kreise["batterie_mwh"] = 0.0      # nur Speicher über 1 MWh, siehe weitere_erneuerbare.py
    if (ordner / "batteriespeicher.csv").exists():
        b = pd.read_csv(ordner / "batteriespeicher.csv", dtype={"ags": str}).set_index("ags").reindex(kreise.index).fillna(0)
        kreise["batterie_mw"], kreise["batterie_mwh"] = b["mw_gross"], b["mwh_gross"]
    kreise["wasser_mwh"] = kreise["weitere_mwh"] = 0.0        # Einspeisung 2025: Wasserkraft, übrige weitere Erneuerbare
    if (ordner / "weitere_erneuerbare.csv").exists():
        w = pd.read_csv(ordner / "weitere_erneuerbare.csv", dtype={"ags": str})
        for spalte, auswahl in (("wasser_mwh", w["quelle"] == "Wasserkraft"), ("weitere_mwh", w["quelle"] != "Wasserkraft")):
            kreise[spalte] = w[auswahl].groupby("ags")["mwh"].sum().reindex(kreise.index).fillna(0)
    nb: dict[str, set[str]] = {k: set() for k in kreise.index}
    for a, b in zip(paare["a"], paare["b"]):
        nb[a].add(b)
        nb[b].add(a)
    manifest = json.loads((ordner / "manifest.json").read_text(encoding="utf-8"))
    return Paket(kreise, nb, manifest, ordner, ebene)


def finde_kreise(paket: Paket, auswahl: list[str]) -> list[str]:
    """Kreisschlüssel oder Namen -> Kreisschlüssel. Mehrdeutige Namen werden mit Kandidaten gemeldet."""
    ags = []
    for a in auswahl:
        a = str(a).strip()
        if a in paket.kreise.index:
            ags.append(a)
            continue
        t = paket.kreise[paket.kreise["name"].str.lower() == a.lower()]
        if len(t) != 1:
            kand = ", ".join(f"{i} ({z['bez']})" for i, z in t.iterrows()) or "keine Treffer"
            raise ValueError(f"'{a}' nicht eindeutig: {kand}. Bitte den amtlichen Schlüssel angeben.")
        ags.append(t.index[0])
    return list(dict.fromkeys(ags))


def teilgebiete(paket: Paket, ags: list[str]) -> list[set[str]]:
    """Zusammenhängende Teilgebiete der Auswahl; genau eines = gültige Zone."""
    offen, teile = set(ags), []
    while offen:
        teil, rand = set(), {offen.pop()}
        while rand:
            k = rand.pop()
            teil.add(k)
            neu = paket.nachbarn[k] & offen
            offen -= neu
            rand |= neu
        teile.append(teil)
    return teile


def bilde_zone(paket: Paket, ags: list[str]) -> pd.Series:
    """Summen der gewählten Kreise. Bricht ab, wenn die Kreise nicht aneinandergrenzen."""
    if not ags:
        raise ValueError("Mindestens einen Kreis wählen.")
    teile = teilgebiete(paket, ags)
    if len(teile) > 1:
        namen = [" + ".join(sorted(paket.kreise.loc[list(t), "name"])) for t in teile]
        raise ValueError("Die Auswahl hängt nicht zusammen: " + " | ".join(namen))
    return paket.kreise.loc[ags].select_dtypes("number").sum()


def zonenlast(paket: Paket, ags: list[str], netzlast: np.ndarray) -> np.ndarray:
    """Last der Zone (MW): Form der Netzlast, Menge je Kreis aus Verbrauchswert oder Anteil an der Netzlast (strombedarf.py)."""
    k = paket.kreise.loc[ags]
    mit = k["verbrauch_gwh"].notna()
    anteil = k.loc[~mit, "last_anteil"].sum()
    faktor = k.loc[mit, "verbrauch_gwh"].sum() * 1000 / (netzlast.sum() * DT)
    return netzlast * (anteil + faktor)


# -----------------------------------------------------------------------------
# Einsatz der BHKW
# -----------------------------------------------------------------------------

def _einebnen(r: np.ndarray, p: float, summe: float) -> np.ndarray:
    """g = min(max(r - lam, 0), p) mit lam so, dass sum(g) = summe."""
    if summe <= 0:
        return np.zeros_like(r)
    if summe >= p * len(r):
        return np.full_like(r, p)
    lo, hi = r.min() - p, r.max()
    for _ in range(100):
        lam = 0.5 * (lo + hi)
        if np.clip(r - lam, 0, p).sum() > summe:
            lo = lam
        else:
            hi = lam
        if hi - lo < 1e-10 * max(1.0, p):
            break
    g = np.clip(r - 0.5 * (lo + hi), 0, p)
    frei = (g > 0) & (g < p)                      # Rundungsrest auf die Stunden verteilen, die Spielraum haben
    if frei.any():
        g[frei] += (summe - g.sum()) / frei.sum()
        g = np.clip(g, 0, p)
    return g


def einsatz(residuallast: np.ndarray, p_max: float, energie: float, speicher_h: float | None,
            dt: float = DT) -> tuple[np.ndarray, np.ndarray]:
    """Einsatz eines BHKW-Parks, der die Residuallast so weit wie möglich einebnet.

    residuallast  MW je Zeitschritt
    p_max         installierte elektrische Leistung, MW
    energie       Jahresstrommenge, MWh – wird vollständig eingesetzt
    speicher_h    Speicherreichweite in Stunden der mittleren Gasproduktion;
                  None = unbegrenzt (Biomethan, bilanziell über das Gasnetz)

    Das Gas fällt gleichmäßig an. Der Speicher startet und endet halb voll. Rückgabe: Leistung (MW) und
    Speicherstand in MWh Strom (NaN bei unbegrenztem Speicher).

    Verfahren: Ohne Speichergrenze einebnen. Wird der Speicher dabei über- oder unterschritten, den
    Zeitpunkt der größten Verletzung auf die Grenze setzen und beide Teile getrennt lösen.
    """
    r = np.asarray(residuallast, float)
    n = len(r)
    zufluss = energie / n                                 # MWh je Zeitschritt
    if energie <= 0:
        return np.zeros(n), np.zeros(n)
    if p_max * dt < zufluss * (1 - 1e-12):
        raise ValueError(f"Leistung {p_max:.2f} MW reicht nicht, um {energie:.0f} MWh einzusetzen "
                         f"(mindestens {zufluss / dt:.2f} MW).")
    if speicher_h is None:
        return _einebnen(r, p_max, energie / dt), np.full(n, np.nan)
    if speicher_h < 0:
        raise ValueError("Speicherreichweite darf nicht negativ sein.")

    voll = speicher_h * zufluss / dt
    tol = 1e-9 * max(energie, 1.0)
    g = np.empty(n)
    stapel = [(0, n, voll / 2, voll / 2)]
    while stapel:
        a, b, s_a, s_b = stapel.pop()
        summe = (s_a - s_b + zufluss * (b - a)) / dt
        teil = _einebnen(r[a:b], p_max, summe)
        stand = s_a + np.cumsum(zufluss - teil * dt)
        verletzung = np.maximum(stand - voll, -stand)[:-1]
        if len(verletzung) and verletzung.max() > tol:
            i = int(verletzung.argmax())
            grenze = voll if stand[i] > voll else 0.0
            stapel += [(a, a + i + 1, s_a, grenze), (a + i + 1, b, grenze, s_b)]
        else:
            g[a:b] = teil
    return g, voll / 2 + np.cumsum(zufluss - g * dt)


# -----------------------------------------------------------------------------
# Große Batteriespeicher
# -----------------------------------------------------------------------------

# Anteil des geladenen Stroms, der wieder herauskommt, für das ganze System am Netzanschluss: RWTH Aachen, Großspeicher M5BAT,
# rund 85 % im Stromhandel; NREL, Annual Technology Baseline 2025, 85 %. Quellen und Spanne in docs/methodik.md
BATTERIE_WIRKUNGSGRAD = 0.85


def batterie(residuallast: np.ndarray, p_max: float, kapazitaet: float, wirkungsgrad: float = BATTERIE_WIRKUNGSGRAD,
             dt: float = DT) -> tuple[np.ndarray, np.ndarray]:
    """Einsatz eines Batterieparks (MW, MWh) mit Kenntnis des ganzen Jahres.

    Erstes Ziel ist die kleinstmögliche größte Lücke, zweites Ziel möglichst wenig fehlender Strom. Geladen wird deshalb
    aus Überschüssen und nur dann aus dem Netz, wenn sonst die größte Lücke wachsen würde. Der Verlust verteilt sich je zur
    Hälfte auf Laden und Entladen. Start und Ende halb voll.

    Rückgabe: Leistung in MW (positiv = liefert, negativ = lädt) und Speicherstand in MWh.
    """
    r, n, halb, f = np.asarray(residuallast, float).tolist(), len(residuallast), kapazitaet / 2, wirkungsgrad ** 0.5
    if p_max <= 0 or kapazitaet <= 0 or max(r) <= 0:
        return np.zeros(n), np.full(n, halb)
    lade, liefere = f * dt, dt / f                        # MWh im Speicher je MW am Netzanschluss

    def bedarf(grenze: float, aus_netz: bool) -> list[float] | None:
        """Mindestfüllstand, damit die Lücke später nie über grenze steigt; None = nicht möglich."""
        s = [0.0] * n + [halb]
        for i in range(n - 1, -1, -1):
            x = r[i]
            if x > grenze:
                w = s[i + 1] + (x - grenze) * liefere
                if w > kapazitaet:
                    if aus_netz:
                        return None
                    w = kapazitaet
            elif aus_netz:
                w = max(0.0, s[i + 1] - min(p_max, grenze - x) * lade)
            else:                                         # nur Überschüsse laden
                w = max(0.0, s[i + 1] - min(p_max, -x) * lade) if x < 0 else s[i + 1]
            s[i] = w
        return s if not aus_netz or s[0] <= halb else None

    oben = max(r)
    unten = max(0.0, oben - p_max)
    while oben - unten > 1e-5 * max(1.0, max(r)):
        mitte = 0.5 * (unten + oben)
        if bedarf(mitte, True) is None:
            unten = mitte
        else:
            oben = mitte
    muss, soll = bedarf(oben, True), bedarf(oben, False)
    platz = [0.0] * n + [halb]                            # höchster Füllstand, von dem aus das Ende noch halb voll erreicht wird
    for i in range(n - 1, -1, -1):
        platz[i] = min(kapazitaet, platz[i + 1] + min(p_max, max(r[i], 0.0)) * liefere)
    g, stand, s = np.empty(n), np.empty(n), halb
    for i, x in enumerate(r):
        if s < muss[i + 1] and x <= oben:                 # ohne Laden jetzt würde die größte Lücke später wachsen
            x_lade = min(p_max, oben - x, max((muss[i + 1] - s) / lade, min(-x, (platz[i + 1] - s) / lade)))
            y = -x_lade
        elif x < 0:
            y = -max(0.0, min(p_max, -x, (platz[i + 1] - s) / lade))
        else:
            y = min(p_max, x, max(x - oben, (s - max(muss[i + 1], min(soll[i + 1], platz[i + 1]))) / liefere, 0.0))
        s -= y * liefere if y > 0 else y * lade
        g[i], stand[i] = y, s
    return g, stand


# -----------------------------------------------------------------------------
# Lauf
# -----------------------------------------------------------------------------

def kennzahlen(r: np.ndarray, dt: float = DT) -> dict[str, float]:
    """Kennzahlen einer Residuallastreihe (MW)."""
    s = np.sort(r)[::-1]
    k = int(round(100 / dt))
    return {"Maximum [MW]": s[0], "Mittel der 100 höchsten Stunden [MW]": s[:k].mean(),
            "P95 [MW]": float(np.quantile(r, 0.95)), "Median [MW]": float(np.median(r)), "Minimum [MW]": s[-1],
            "Summe [GWh]": r.sum() * dt / 1000, "Energie über null [GWh]": r.clip(min=0).sum() * dt / 1000,
            "Energie unter null [GWh]": r.clip(max=0).sum() * dt / 1000, "Stunden unter null [h]": (r < 0).sum() * dt}


# Gasmenge -> Endung der Spalte im Datenpaket
GASMENGEN = {"eingespeist": "_eingespeist_mwh", "obergrenze": "_mwh", "nach_wechsel": "_nach_wechsel_mwh"}


@dataclass
class Lauf:
    zone: pd.Series
    zeitreihe: pd.DataFrame          # MW je Viertelstunde, Index UTC
    kennzahlen: pd.DataFrame         # Spalten: ohne BHKW | gleichmäßig | flexibel
    park: pd.DataFrame               # je Gruppe: Energie, Leistung, Volllaststunden, Überbauung


def simuliere(paket: Paket, kreise: list[str], wetterjahr: int, vls_biogas: float | None = None,
              vls_biomethan: float | None = None, speicher_h: float = 24,
              gasmenge: str = "eingespeist", energiefaktor: float = 1.0,
              energiefaktor_biomethan: float = 1.0, batterien: bool = False, weitere: bool = True) -> Lauf:
    """Ein Simulationslauf.

    vls_*          Volllaststunden; None = heutiger Bestand (Energie / vorhandene Leistung).
                   Die Überbauung folgt daraus: Jahresstunden / Volllaststunden.
    speicher_h     Speicherreichweite des Biogases in Stunden der mittleren Gasproduktion
    gasmenge       "eingespeist": 2025 eingespeiste Menge je Anlage; "obergrenze": höchste geförderte Menge;
                   "nach_wechsel": Obergrenze nach dem Wechsel aller Zuschlagsanlagen in die Anschlussförderung
    energiefaktor  Änderung der Biogasmenge, z. B. 0.8 = 20 % weniger.
                   Ohne vls_biogas bleiben die vorhandenen Motoren und laufen länger oder kürzer.
    energiefaktor_biomethan  ebenso für Biomethan. Ohne vls_biomethan bleibt die Laufzeit höchstens bei der
                   geförderten Laufzeit; für mehr Gas kommt Leistung dazu.
    batterien      True: vorhandene Batteriespeicher über 1 MWh nach dem Biogas und Biomethan einsetzen
    weitere        True: Wasserkraft, Holz, Abfall, Klär- und Deponiegas, flüssige Biomasse und Geothermie vor Ort mitrechnen;
                   False: Residuallast im engeren Sinn, nur Last - Wind - PV
    """
    if gasmenge not in GASMENGEN:
        raise ValueError(f"Gasmenge '{gasmenge}' unbekannt. Möglich: {list(GASMENGEN)}")
    ags = finde_kreise(paket, kreise)
    zone = bilde_zone(paket, ags)
    p = paket.profil(wetterjahr)
    stunden = len(p) * DT
    df = pd.DataFrame(index=p.index)
    df["last"] = zonenlast(paket, ags, p["netzlast_mw"].to_numpy(float))
    df["wind"] = p["wind_cf"].to_numpy() * zone["wind_mw"]
    df["pv"] = p["pv_cf"].to_numpy() * zone["pv_mw"]
    df["weitere"] = 0.0
    if weitere:                                                # Wasserkraft mit Jahresgang, alles andere gleichmäßig
        df["weitere"] = zone["weitere_mwh"] / 8760
        if zone["wasser_mwh"] > 0:
            df["weitere"] += p["wasser_rel"].to_numpy() * zone["wasser_mwh"] / 8760
    df["residuallast"] = df["last"] - df["wind"] - df["pv"] - df["weitere"]

    rest, park, gleich = df["residuallast"].to_numpy(), [], 0.0
    # Biogas zuerst (Speicher begrenzt), dann Biomethan (frei verschiebbar) auf die verbleibende Residuallast
    for gruppe, vls, h, faktor in (("biogas", vls_biogas, speicher_h, energiefaktor),
                                   ("biomethan", vls_biomethan, None, energiefaktor_biomethan)):
        basis = zone[gruppe + GASMENGEN[gasmenge]]
        e, bestand = basis * faktor, zone[f"{gruppe}_mw"]
        if vls is not None and not 0 < vls <= stunden:
            raise ValueError(f"Volllaststunden {vls} liegen nicht zwischen 0 und {stunden:.0f}.")
        mindestens = bestand
        if gruppe == "biomethan" and e > 0:                    # nie länger als gefördert, für mehr Gas kommt Leistung dazu
            grenze = max(basis, zone["biomethan_mwh"]) if gasmenge == "eingespeist" else basis
            mindestens = bestand * max(1.0, e / grenze)
        p_inst = 0.0 if e <= 0 else (max(mindestens, e / stunden) if vls is None else e / vls)
        g, stand = einsatz(rest, p_inst, e, h) if e > 0 else (np.zeros(len(p)), np.zeros(len(p)))
        if e > 0 and abs(g.sum() * DT / e - 1) > TOLERANZ:
            raise RuntimeError(f"{gruppe}: Energiebilanz verletzt ({g.sum() * DT:.1f} statt {e:.1f} MWh).")
        df[gruppe] = g
        if gruppe == "biogas":
            df["speicherstand_mwh"] = stand
        gleich += e / stunden
        ueber = (df["residuallast"].to_numpy() < 0)
        park.append({"gruppe": gruppe, "energie_gwh": e / 1000, "leistung_mw": p_inst, "bestand_mw": bestand,
                     "zubau_mw": max(0.0, p_inst - bestand), "volllaststunden": e / p_inst if p_inst else np.nan,
                     "ueberbauung": p_inst * stunden / e if e > 0 else np.nan,
                     "anteil_in_ueberschussstunden": g[ueber].sum() * DT / e if e > 0 else np.nan})
        rest = rest - g
    df["residuallast_gleichmaessig"] = df["residuallast"] - gleich
    df["residuallast_flexibel"] = rest
    kz = pd.DataFrame({"ohne BHKW": kennzahlen(df["residuallast"].to_numpy()),
                       "BHKW gleichmäßig": kennzahlen(df["residuallast_gleichmaessig"].to_numpy()),
                       "BHKW flexibel": kennzahlen(df["residuallast_flexibel"].to_numpy())})
    if batterien:
        b, stand = batterie(rest, zone["batterie_mw"], zone["batterie_mwh"])
        if zone["batterie_mwh"] > 0:
            geladen, geliefert = -b.clip(max=0).sum() * DT, b.clip(min=0).sum() * DT
            if abs(geladen * BATTERIE_WIRKUNGSGRAD - geliefert) > 1e-6 * max(1.0, geladen):
                raise RuntimeError(f"Batterien: Energiebilanz verletzt ({geladen:.1f} MWh geladen, {geliefert:.1f} geliefert).")
        df["batterien"], df["batteriestand_mwh"], df["residuallast_mit_batterien"] = b, stand, rest - b
        kz["BHKW flexibel und Batterien"] = kennzahlen(rest - b)
    bedarf = df["last"].sum() * DT / 1000                      # GWh
    if bedarf > 0:
        kz.loc["Bedarfsdeckung zeitgleich [%]"] = 100 * (1 - kz.loc["Energie über null [GWh]"] / bedarf)
        kz.loc["Bedarfsdeckung übers Jahr [%]"] = 100 * (1 - kz.loc["Summe [GWh]"] / bedarf)
    return Lauf(zone, df, kz, pd.DataFrame(park).set_index("gruppe"))
