"""Strombedarf je Kreis nach Sektoren (strombedarf.py) mit dem reinen Einwohneranteil vergleichen.

Eingang: datenpaket/strombedarf.csv und kreise.csv. Ausgang: pruefung/strombedarf_je_kreis.csv
"""
from pathlib import Path

import pandas as pd

HIER = Path(__file__).resolve().parents[1]


def main() -> None:
    k = pd.read_csv(HIER / "datenpaket" / "kreise.csv", dtype={"ags": str}).set_index("ags")
    d = pd.read_csv(HIER / "datenpaket" / "strombedarf.csv", dtype={"ags": str}).set_index("ags")
    d.insert(0, "name", k["name"])
    d["anteil_einwohner"] = (k["einwohner"] / k["einwohner"].sum()).round(7)
    d["abweichung"] = (d["anteil"] / d["anteil_einwohner"] - 1).round(3)
    d.to_csv(HIER / "pruefung" / "strombedarf_je_kreis.csv", lineterminator="\n")
    print(d["industrie_stand"].value_counts().to_dict())
    print("Kreise mit über 25 % Unterschied zum Einwohneranteil:", int((d["abweichung"].abs() > .25).sum()))
    print(d.loc[["05515", "05554", "05558", "05566", "05570", "11000"]].to_string())


if __name__ == "__main__":
    main()
