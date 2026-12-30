# Residuallast-Simulator

**Wann springt Biogas ein?** Das Webtool zeigt für jede Region Deutschlands, wie Biogas- und Biomethan-Motoren die Stromlücke verkleinern
können, wenn sie dieselbe elektrische Energiemenge mit mehr Leistung in weniger Stunden erzeugen. Die Region besteht aus einem oder mehreren
angrenzenden Landkreisen oder Gemeinden.

![Webtool mit Karte und Ergebnis für das Münsterland](docs/webtool.png)

- Viertelstundenwerte für ein ganzes Jahr, Wetterjahre 2019 bis 2025 wählbar
- Heutiger Anlagenpark aus dem Marktstammdatenregister: Wind, Sonne, weitere Erneuerbare, Biogas, Biomethan, Batteriespeicher
- Einstellbar: Laufzeit und damit Überbauung, Gasspeicher (12 bis 128 Stunden), Gasmenge (−20 bis +20 %)
- Läuft vollständig im Browser: keine Installation, keine Cookies, keine fremden Server

## Schnellstart

**Webtool:** Repository herunterladen und `web/index.html` per Doppelklick öffnen.

**Simulation in Python**, mit Zeitreihen und Diagrammen als Dateien:

```bash
conda env create -f environment.yml
conda activate residuallast-simulator
python start_simulation.py
```

Region, Wetterjahr, Laufzeit oder Überbauung und Speicher stehen oben in `start_simulation.py`. Die Ergebnisse liegen danach in
`ergebnisse/<Region>_<Wetterjahr>/`. Für die Simulation allein genügen numpy, pandas und matplotlib.

**Tests:** `python -m pytest`. Sie vergleichen auch den Rechenkern im Browser mit dem in Python (braucht Node.js).

## Methode in Kürze

```
Residuallast = Last − Wind − PV − weitere Erneuerbare vor Ort
Leistung     = elektrische Energiemenge / Volllaststunden
```

Die Biogas-Motoren laufen so, dass die größte Stromlücke möglichst klein wird. Dabei wird das ganze Gas verbraucht, und der Gasspeicher läuft
weder über noch leer. Biomethan folgt danach und lässt sich über das Gasnetz beliebig lange aufheben. Ausführlich mit Annahmen,
Prüfungen und Quellen: [docs/methodik.md](docs/methodik.md).

**Grenzen:** Das Modell kennt das ganze Jahr im Voraus, die Ergebnisse zeigen den besten Fall. Verläufe für Last, Wind, Sonne und Wasserkraft
sind bundesweite Mittel. Netzengpässe, Stromhandel, Wärme und Kosten fehlen. Für die Netzplanung ist das Werkzeug nicht geeignet.

## Datenfluss

```mermaid
flowchart TD
    Q1["<b>Marktstammdatenregister</b><br/>Anlagen, Leistung"]
    Q2["<b>Netzbetreiber</b><br/>Einspeisung 2025"]
    Q3["<b>SMARD</b><br/>Last, Wind, Sonne,<br/>Wasserkraft"]
    Q4["<b>Ämter, BKG</b><br/>Einwohner, Verbrauch,<br/>Grenzen"]

    A["<b>Aufbereitung</b><br/>aufbereitung.py"]
    D[("<b>Datenpaket</b><br/>Summen je Kreis<br/>und Gemeinde,<br/>Verläufe je Jahr")]
    W["<b>Webtool</b><br/>web/index.html"]
    P["<b>Simulation</b><br/>start_simulation.py"]
    B["Ergebnis im Browser"]
    E["Tabellen und Diagramme"]

    Q1 & Q2 & Q3 & Q4 --> A
    A --> D
    D --> W --> B
    D --> P --> E

    classDef quelle fill:#e5e7f5,stroke:#333966,color:#1d1d1b
    classDef schritt fill:#0014a0,stroke:#8c9be0,color:#ffffff
    classDef daten fill:#b2e8f7,stroke:#0014a0,color:#1d1d1b
    class Q1,Q2,Q3,Q4 quelle
    class A,W,P schritt
    class D,B,E daten
```

Webtool und Simulation rechnen mit demselben Datenpaket und derselben Methode. Beide laufen ohne Aufbereitung, denn das fertige Datenpaket
liegt im Repository.

## Aufbau

| Pfad | Zweck |
| --- | --- |
| `web/` | Webtool (HTML, CSS, JavaScript, ohne Build-Schritt) |
| `start_simulation.py` | Einstellungen und Start eines Laufs in Python |
| `simulation.py` | Rechenkern, nur numpy und pandas |
| `datenpaket/` | Summen je Kreis und Gemeinde, Nachbarschaft, Profile je Wetterjahr, `manifest.json` |
| `eingaben/` | von Hand gepflegt: Stromverbrauch je Kreis, Einwohnerkorrektur, deutscher Anteil an Gemeinschaftskraftwerken |
| `aufbereitung.py` | erzeugt `datenpaket/` und `web/daten/` neu |
| `einspeisung.py`, `strombedarf.py`, `weitere_erneuerbare.py`, `webdaten.py` | Teile der Aufbereitung |
| `pruefung/` | Vergleich der Biogasmengen mit der Förderobergrenze und des Strombedarfs mit dem Einwohneranteil |
| `docs/methodik.md` | Methodik, Annahmen, Prüfungen, Grenzen |
| `tests/` | automatisierte Tests |

## Daten aktualisieren

Nur nötig für einen neuen Stand des Marktstammdatenregisters oder ein neues Wetterjahr.

1. Das Repository MaStR-Geoimport neben diesen Ordner legen und dort die MaStR-Datenbank und die Gemeindegrenzen (VG250) laden. Liegt es
   woanders, die Umgebungsvariablen `MASTR_GEOIMPORT` (Code) und `MASTR_DATEN` (Daten) setzen.
2. `python aufbereitung.py` ausführen. Das dauert rund 5 Minuten, braucht Internet und legt mehrere hundert MB in `daten/` ab.

Nicht im Repository liegen die Downloads (`daten/`), die Liste der einzelnen Motoren (`datenpaket/bhkw.csv`) und die Flächen
(`datenpaket/*.geojson`). Sie entstehen bei diesem Schritt.

## Webtool veröffentlichen

Technisch genügt es, den Ordner `web/` auf einen Webserver zu kopieren. Die Gestaltung lehnt sich an den Webauftritt der FH Münster an und ist
noch nicht freigegeben. Vorher:

- Gestaltung mit dem Corporate-Design-Handbuch abgleichen und von der Hochschulkommunikation freigeben lassen.
- Offizielles Logo als `web/logo/fh-muenster.svg` ablegen und die vorbereitete Zeile in `web/index.html` einkommentieren.
- Die Hausschrift Brown Pro nur mit Weblizenz der Hochschule einbinden (Anleitung oben in `web/style.css`).
- Links zu Impressum, Datenschutz und Barrierefreiheit am Seitenende einkommentieren.

## Datenquellen

| Daten | Quelle | Lizenz |
| --- | --- | --- |
| Anlagen | Marktstammdatenregister © Bundesnetzagentur | [dl-de/by-2-0](https://www.govdata.de/dl-de/by-2-0) |
| Netzlast, Wind, PV, Wasserkraft | Bundesnetzagentur \| [SMARD.de](https://www.smard.de) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/deed.de) |
| Kreis- und Gemeindegrenzen | VG250 © GeoBasis-DE / BKG | [dl-de/by-2-0](https://www.govdata.de/dl-de/by-2-0) |
| Eingespeiste Mengen je Anlage | 50Hertz, Amprion, TenneT, TransnetBW ([netztransparenz.de](https://www.netztransparenz.de)) | laut Anbieter |
| Einwohner | © Statistisches Bundesamt | laut Anbieter |
| Industriestrom, Erwerbstätige | Statistische Ämter des Bundes und der Länder | laut Anbieter |
| Strombedarf nach Sektoren, Abfall | BDEW, AGEE-Stat (Umweltbundesamt), ITAD | laut Anbieter |
| Schriften Figtree und Eczar | `web/schrift/LIZENZ.txt` | OFL 1.1 |

## Lizenz

Noch nicht festgelegt. Ohne `LICENSE`-Datei sind Nutzung und Weitergabe des Codes nicht erlaubt. Für die Daten gelten die Lizenzen der Quellen.
