"""Residuallast einer Zone aus Landkreisen oder Gemeinden simulieren (in Spyder: Einstellungen anpassen, F5).

Braucht nur den Ordner datenpaket/ (erzeugt mit aufbereitung.py), numpy, pandas und matplotlib.
Ergebnis: ergebnisse/<Zone>_<Wetterjahr>/ mit Zeitreihe, Kennzahlen, Variantentabelle und Abbildung.
"""
from __future__ import annotations

import re
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import simulation as sim

# =============================================================================
# EINSTELLUNGEN
# =============================================================================

# Ebene: "kreise" oder "gemeinden"
EBENE = "kreise"

# Kreise bzw. Gemeinden: Name oder amtlicher Schlüssel (5 bzw. 8 Stellen); mehrere müssen aneinandergrenzen
KREISE = ["Borken", "Coesfeld", "Steinfurt", "Warendorf", "05515"]      # 05515 = Stadt Münster

# Wetterjahr: eines der Jahre im Datenpaket (wird beim Start ausgegeben)
WETTERJAHR = 2024

# Biogas: ENTWEDER Volllaststunden ODER Überbauung angeben, der andere Wert folgt daraus.
# Beide None = heutiger Bestand.
VOLLLASTSTUNDEN_BIOGAS = 2500
UEBERBAUUNG_BIOGAS = None
VOLLLASTSTUNDEN_BIOMETHAN = None      # None = heutiger Bestand, höchstens so lange wie gefördert

# Speicherreichweite Biogas: Stunden der mittleren Gasproduktion, die gespeichert werden können (sinnvoll: 12 bis 128)
SPEICHER_H = 24

# Ausgangsmenge Biogas und Biomethan: "eingespeist" = 2025 je Anlage eingespeist, "obergrenze" = höchste geförderte Menge,
# "nach_wechsel" = Obergrenze nach dem Wechsel aller Zuschlagsanlagen in die Anschlussförderung
GASMENGE = "eingespeist"
# Änderung gegenüber der Ausgangsmenge, z. B. 0.8 = 20 % weniger
ENERGIEFAKTOR = 1.0
ENERGIEFAKTOR_BIOMETHAN = 1.0

# Wasserkraft, Holz, Abfall, Klär- und Deponiegas, flüssige Biomasse und Geothermie vor Ort mitrechnen
WEITERE_ERNEUERBARE = True

# Batteriespeicher über 1 MWh mitrechnen (nach dem Biogas, 15 % Verlust)
BATTERIEN = False

# Variantentabelle: alle Kombinationen; None = heutiger Bestand
VARIANTEN_VLS = [None, 4000, 3000, 2500, 2000]
VARIANTEN_SPEICHER_H = [12, 24, 72, 128]

AUSGABE = Path(__file__).resolve().parent / "ergebnisse"

# =============================================================================


def varianten(paket: sim.Paket) -> pd.DataFrame:
    zeilen = []
    for v in VARIANTEN_VLS:
        for h in VARIANTEN_SPEICHER_H:
            lauf = sim.simuliere(paket, KREISE, WETTERJAHR, v, VOLLLASTSTUNDEN_BIOMETHAN, h, GASMENGE,
                                 ENERGIEFAKTOR, ENERGIEFAKTOR_BIOMETHAN, weitere=WEITERE_ERNEUERBARE)
            b, k = lauf.park.loc["biogas"], lauf.kennzahlen["BHKW flexibel"]
            zeilen.append({"volllaststunden": b["volllaststunden"], "ueberbauung": b["ueberbauung"],
                           "leistung_mw": b["leistung_mw"], "speicher_h": h, "energie_gwh": b["energie_gwh"],
                           **k.to_dict()})
    return pd.DataFrame(zeilen)


def abbildung(lauf: sim.Lauf, titel: str, ziel: Path) -> None:
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(9, 8), layout="constrained")
    d = lauf.zeitreihe
    reihen = [("residuallast", "ohne BHKW", "0.45", "--"),
              ("residuallast_gleichmaessig", "BHKW gleichmäßig", "tab:blue", "-."),
              ("residuallast_flexibel", "BHKW flexibel", "tab:orange", "-")]
    if "batterien" in d:
        reihen.append(("residuallast_mit_batterien", "BHKW flexibel und Batterien", "tab:purple", ":"))
    h = np.arange(len(d)) * sim.DT
    for s, name, farbe, strich in reihen:
        a1.plot(h, np.sort(d[s])[::-1], color=farbe, ls=strich, label=name)
    a1.set(xlabel="Stunden im Jahr", ylabel="Residuallast in MW", title=f"{titel}: Dauerlinie")
    tag = d["residuallast"].idxmax().normalize()
    w = d.loc[tag - pd.Timedelta(days=3): tag + pd.Timedelta(days=4)]
    zeit = w.index.tz_convert("Europe/Berlin").tz_localize(None)
    for s, name, farbe, strich in reihen:
        a2.plot(zeit, w[s], color=farbe, ls=strich, label=name)
    a2.set(ylabel="Residuallast in MW", title="Woche mit der höchsten Residuallast")
    for a in (a1, a2):
        a.axhline(0, color="black", lw=0.8)
        a.spines[["top", "right"]].set_visible(False)
        a.legend(frameon=False)
    fig.savefig(ziel, dpi=200)
    plt.close(fig)


def main() -> None:
    paket = sim.lade_paket(ebene=EBENE)
    print("Wetterjahre im Datenpaket:", ", ".join(map(str, paket.wetterjahre)))
    stunden = len(paket.profil(WETTERJAHR)) * sim.DT
    if VOLLLASTSTUNDEN_BIOGAS and UEBERBAUUNG_BIOGAS:
        raise ValueError("Volllaststunden ODER Überbauung angeben – bei fester Energiemenge folgt eines aus dem anderen.")
    vls = stunden / UEBERBAUUNG_BIOGAS if UEBERBAUUNG_BIOGAS else VOLLLASTSTUNDEN_BIOGAS

    lauf = sim.simuliere(paket, KREISE, WETTERJAHR, vls, VOLLLASTSTUNDEN_BIOMETHAN, SPEICHER_H, GASMENGE,
                         ENERGIEFAKTOR, ENERGIEFAKTOR_BIOMETHAN, BATTERIEN, WEITERE_ERNEUERBARE)
    ags = sim.finde_kreise(paket, KREISE)
    namen = paket.kreise.loc[ags, "name"].tolist()
    zone = " + ".join(namen) if len(namen) <= 3 else f"{namen[0]} + {len(namen) - 1} weitere"
    for a, n in zip(ags, namen):
        print(f"Last {n}: {paket.kreise.loc[a, 'last_methode']}")
    if EBENE == "gemeinden":
        print("HINWEIS: Für einzelne Gemeinden ist die Last sehr grob, sie folgt dem Kreiswert nach Einwohnern.")

    ordner = AUSGABE / f"{re.sub(r'[^0-9A-Za-zÄÖÜäöüß]+', '_', zone).strip('_')}_{WETTERJAHR}"
    ordner.mkdir(parents=True, exist_ok=True)
    lauf.zeitreihe.round(3).to_csv(ordner / "zeitreihe.csv")
    lauf.kennzahlen.round(1).to_csv(ordner / "kennzahlen.csv")
    lauf.park.round(3).to_csv(ordner / "park.csv")
    v = varianten(paket)
    v.round(2).to_csv(ordner / "varianten.csv", index=False)
    abbildung(lauf, f"{zone}, Wetterjahr {WETTERJAHR}", ordner / "residuallast.png")

    pd.set_option("display.width", 160)
    print(f"\n{zone}, Wetterjahr {WETTERJAHR}, Speicher {SPEICHER_H} h\n")
    print(lauf.park.round(2).T.to_string(), "\n")
    print(lauf.kennzahlen.round(1).to_string(), "\n")
    print("Maximale Residuallast in MW je Volllaststunden (Zeilen) und Speicherreichweite in h (Spalten):")
    print(v.assign(volllaststunden=v["volllaststunden"].round().astype(int)).pivot(
        index="volllaststunden", columns="speicher_h", values="Maximum [MW]").sort_index(ascending=False).round(0).to_string())
    print(f"\nGespeichert: {ordner}")


if __name__ == "__main__":
    main()
