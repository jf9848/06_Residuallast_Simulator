# Methodik

## Fragestellung

Wie verändert sich die Residuallast einer Zone aus Landkreisen oder Gemeinden, wenn die vorhandenen Biogas- und
Biomethan-BHKW ihre feste elektrische Jahresenergiemenge mit anderer Leistung und anderen Volllaststunden erzeugen?

Der Anlagenpark ist der heutige (MaStR-Stand laut `manifest.json`), das Wetter das eines gewählten
Jahres. Ein Lauf ist also **keine Nachrechnung** des historischen Jahres.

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

1. **Aufbereitung:** `aufbereitung.py` ordnet jede Anlage ihrem Kreis und ihrer Gemeinde zu, verknüpft sie mit der eingespeisten Menge
   (`einspeisung.py`, `weitere_erneuerbare.py`), verteilt den Strombedarf (`strombedarf.py`) und bildet die Verläufe je Wetterjahr. Von Hand
   gepflegte Werte kommen aus `eingaben/`.
2. **Datenpaket:** Summen und Verläufe als CSV-Dateien in `datenpaket/`. `webdaten.py` schreibt daraus die Daten des Webtools (`web/daten/`).
3. **Rechnung:** Webtool (`web/kern.js`) und Simulation (`simulation.py`) nutzen dieselbe Methode. `tests/test_web.py` prüft, dass beide zum
   gleichen Ergebnis kommen.

## Residuallast

```
Residuallast(t) = Last(t) − cf_wind(t) · P_wind − cf_pv(t) · P_pv − Weitere(t)
cf(t) = SMARD-Einspeisung Deutschland(t) / installierte Leistung Deutschland(t)
```

- Regionale und bundesweite Leistung stammen beide aus dem MaStR (Nettonennleistung). Die
  bundesweite Leistung wird monatlich bestimmt, einschließlich inzwischen stillgelegter Anlagen.
- Die Kreissummen enthalten alle Einheiten, auch solche ohne veröffentlichte Koordinate.
  Der Kreis folgt aus dem Gemeindeschlüssel im MaStR; einzelne Einheiten sind dort falsch zugeordnet.
- **Gemeinden:** 10.939 Gemeinden und gemeindefreie Gebiete (VG250, 01.01.2026). Aufgelöste Gemeinden stehen im MaStR noch
  mit altem Schlüssel; sie werden über die Koordinaten ihrer Einheiten der heutigen Gemeinde zugeordnet, sofern diese im
  selben Kreis liegt. Nicht zuordenbar sind 41 MW Wind, 35 MW PV und 7 MW Biogas (je höchstens 0,12 %). Sie fehlen auf
  Gemeindeebene, nicht auf Kreisebene. Inseln und Exklaven gelten als Nachbarn der nächstgelegenen Gemeinde.
- Last: Netzlast Deutschland (SMARD) × Anteil des Kreises am Strombedarf nach Sektoren (`last_anteil`, siehe „Strombedarf nach
  Sektoren“). Gemeinden erhalten den Kreiswert nach Einwohnern. Liegt in `eingaben/stromverbrauch.csv` ein Verbrauchswert vor, wird die Form der Netzlast stattdessen auf diese Jahresmenge skaliert. Die Spalte `last_methode` in `kreise.csv` zeigt, was gilt.

## BHKW-Park

Ausgangspunkt sind die vorhandenen Standorte (`datenpaket/bhkw.csv`) mit ihrer elektrischen Jahresenergiemenge. Zur Wahl stehen
(`GASMENGE` in `start_simulation.py`; die Webseite rechnet nur mit der eingespeisten Menge):

| Gasmenge | Bedeutung | Biogas | Biomethan |
| --- | --- | --- | --- |
| `eingespeist` (Standard) | 2025 je EEG-Anlage eingespeist, Übertragungsnetzbetreiber (`einspeisung.py`) | 26,8 TWh | 2,1 TWh |
| `obergrenze` | höchste geförderte Menge nach EEG (`jahresenergie.py` aus MaStR-Geoimport) | 33,9 TWh | 4,0 TWh |
| `nach_wechsel` | Obergrenze, wenn alle Zuschlagsanlagen in die Anschlussförderung gewechselt sind (nur Python) | 31,7 TWh | 4,0 TWh |

- Je Motor höchstens 8.760 h × Nettoleistung; darüber wird gekappt (bundesweit 59 GWh, 0,2 %). Hat eine EEG-Anlage mehrere Motoren, wird
  ihre Menge nach Leistung verteilt.
- 896 Biogas-Motoren (251 MW) und 200 Biomethan-Motoren (82 MW) haben 2025 keine Einspeisung. Ihre Leistung zählt mit, ihre Menge ist null.
- Motoren, die erst 2025 oder später in Betrieb gingen, stehen nur mit einem Teil ihrer Jahresmenge darin.

Mit `T` = Stunden des Jahres gilt:

```
Leistung = Energie / Volllaststunden        Überbauung = T / Volllaststunden
```

Überbauung des Anlagenparks = T × (Leistung Biogas + Leistung Biomethan) / (Energie Biogas + Energie Biomethan). Die
Webseite zeigt sie als Leitkennzahl der Einstellungen, dazu die Werte je Brennstoff.

Volllaststunden und Überbauung sind bei fester Energie derselbe Regler. Die Leistung ändert sich
an allen Standorten im gleichen Verhältnis.

**Gasmenge:** Biogas und Biomethan lassen sich getrennt um −20 bis +20 % ändern (Webseite; in Python frei wählbar über
`energiefaktor` und `energiefaktor_biomethan`). Auch die geänderte Menge wird vollständig verbraucht.

- Laufzeit nicht verstellt: Die vorhandenen Motoren bleiben, Laufzeit und Überbauung ändern sich mit der Gasmenge.
  Biomethan läuft höchstens so lange wie gefördert (Obergrenze / Leistung der Zone); reicht das nicht, steigt die Leistung.
- Laufzeit gewählt: Leistung = geänderte Energie / gewählte Laufzeit.

**Obergrenze Biomethan:** höchste geförderte Laufzeit nach dem EEG, das für die Anlage gilt:

| Anlage | Geförderte Laufzeit | MW | GWh |
| --- | --- | --- | --- |
| plausible Höchstbemessungsleistung (HBL) im MaStR | HBL × 8.760 h | 94 | 651 |
| EEG-Inbetriebnahme vor 08/2014, keine HBL | 95 % (gesetzlicher Mindestwert), 8.322 h | 328 | 2.733 |
| Inbetriebnahme ab 08/2014, über 100 kW, und Biomasse-Zuschläge | 50 % bis 2020, 45 % ab 2021; neuere Zuschläge nach Betriebsviertelstunden | 66 | 274 |
| Zuschlag aus einer Biomethan-Ausschreibung (BME…), über 100 kW | 15 % (Gebote bis 2022), 10 % (ab 2023), § 39m EEG | 111 | 136 |
| übrige | wie Biogas in `jahresenergie.py` | 47 | 225 |

Die Regeln für Biogas und Biomethan sind bis auf die Biomethan-Ausschreibungen dieselben. Ob die HBL-Regel im
Einzelfall für ein Biomethan-BHKW gilt, ist nicht geprüft.

## Einsatz und Speicherreichweite

Das Gas fällt gleichmäßig an. Die Speicherreichweite gibt an, wie viele Stunden dieser mittleren
Produktion gespeichert werden können. 24 h heißt: Der Speicher fasst ein 365stel der Jahresmenge (Schaltjahr: 366stel).

Gesucht ist die Leistung `g(t)` zwischen null und der installierten Leistung, die die Residuallast
`R(t)` am stärksten einebnet (kleinste Quadratsumme von `R − g`), sodass

- der Speicher nie über- oder leerläuft,
- der Speicher am Jahresende so voll ist wie am Anfang (halb voll),
- die gesamte Energie eingesetzt wird.

Lösung: Ohne Speichergrenze ist `g(t) = min(max(R(t) − λ, 0), P)`. Verletzt der Speicherstand eine
Grenze, wird der Zeitpunkt der größten Verletzung auf die Grenze gesetzt und beide Teile werden getrennt
gelöst. Das Ergebnis hat zugleich die kleinstmögliche Jahresspitze (geprüft gegen lineare Optimierung).

**Entleeren und Befüllen:** Ein leerer Speicher braucht bei stehenden Motoren genau die Speicherreichweite, bis er
wieder voll ist. Solange er leer ist, können die BHKW nur verbrauchen, was gerade nachkommt. Zwei volle Entleerungen
direkt nacheinander sind damit ausgeschlossen.

Biomethan wird danach auf die verbleibende Residuallast eingesetzt und darf über das ganze Jahr
verschoben werden, weil das Gasnetz bilanziell als Speicher dient.

Vergleichsfall ist der gleichmäßige Betrieb mit derselben Energie, nicht ein Park ohne BHKW.

## Bedarfsdeckung

```
zeitgleich  = Σ min(Last, Erzeugung) / Σ Last        übers Jahr = Σ Erzeugung / Σ Last
```

Erzeugung = Wind + PV + weitere Erneuerbare, einmal ohne und einmal mit Biogas und Biomethan. Die Webseite zeigt groß den zeitgleichen Anteil:
Überschüsse zählen dort nicht, und nur er hängt vom Einsatz der BHKW ab. Der Jahreswert ist eine reine Bilanz und kann
über 100 % liegen. Wind auf See ist nicht enthalten.

## Prüfungen (29.12.2026)

| Prüfung | Ergebnis |
| --- | --- |
| Energiebilanz | in jedem Lauf geprüft, Abbruch über 1 Millionstel Abweichung |
| Einsatzmodell gegen unabhängige Löser (scipy) | 25 Zufallsfälle: gleiche Spitze, Quadratsumme nicht schlechter |
| Zone gegen Summe der Einzelkreise | identisch |
| Einheiten ohne Kreiszuordnung | Wind 0 MW, PV 34 MW, BHKW 0 MW |
| Biogas bundesweit gegen AGEE-Stat (Stand 03/2026) | 33,9 gegen 29,3 TWh (2024) und 27,8 TWh (2025) |
| Biomethan bundesweit gegen AGEE-Stat (Stand 03/2026) | 4,0 gegen 2,8 TWh (2024) und 2,7 TWh (2025) |
| Biogas und Biomethan gegen eingespeiste Mengen 2025 derselben Anlagen | 33,9 gegen 26,9 TWh und 4,0 gegen 2,1 TWh, siehe nächster Abschnitt |
| Wind an Land, Turbinen mit vollem Betriebsjahr 2025 | Münsterland 1.760 h, Modell 1.628 h |
| Solar, Einspeisung 2025 | Münsterland 735 h, Modell 763 h |
| Speicher: von leer bis voll vergehen mindestens so viele Stunden wie die Speicherreichweite | eingehalten bei 12, 24 und 128 h |
| Browser-Kern `web/kern.js` gegen Python-Kern | elf Fälle (Kreise, Gemeinden, beide Ausgangsmengen, Gasmenge 80 bis 120 %), Abweichung unter 0,1 % bzw. 0,5 MW |
| Summe der Gemeinden gegen Kreis | Einwohner exakt; Leistung bis auf die nicht zugeordneten Einheiten (je höchstens 0,12 %) |

## Abgleich mit den eingespeisten Mengen 2025

`einspeisung.py` verknüpft die EEG-Bewegungsdaten 2025 der Übertragungsnetzbetreiber (Stand 04.09.2026,
netztransparenz.de) über EEG-Nummer und Anlagenschlüssel mit den Einheiten im MaStR. Zeilen zur Flexibilitätsprämie wiederholen
Mengen und zählen nicht mit. `pruefung/einspeisung_2025.py` vergleicht sie, ohne Kappung, mit der Obergrenze; Ergebnis je Kreis:
`pruefung/einspeisung_je_kreis.csv`.

| Ursache (Biogas, überschneidungsfrei) | Abgeleitet | Eingespeist | Differenz |
| --- | --- | --- | --- |
| Obergrenze = 95 % der Leistung (HBL oder Mindestwert) | 10,8 TWh | 7,6 TWh | 3,2 TWh |
| HBL aus früherem Bestwert oder anderem Wert | 10,9 TWh | 8,7 TWh | 2,2 TWh |
| keine Einspeisung 2025 gefunden (251 MW) | 1,5 TWh | 0 | 1,5 TWh |
| Förderdeckel und Zuschläge | 2,1 TWh | 1,4 TWh | 0,6 TWh |
| angenommene Laufzeit | 1,0 TWh | 0,8 TWh | 0,2 TWh |
| Motor erst ab 2025 in Betrieb | 0,8 TWh | 0,5 TWh | 0,2 TWh |
| Anlagen, die mehr einspeisten als abgeleitet | 6,8 TWh | 7,8 TWh | −1,0 TWh |
| **Summe** | **33,9 TWh** | **26,9 TWh** | **7,0 TWh** |

Im Münsterland sind es 1.065 gegen 737 GWh (−31 %), nach der Kappung 732 GWh. Diesen Abstand deckt der Regler für die Gasmenge (−20 %)
nicht ab.
Eingespeist ist nicht erzeugt: Eigenverbrauch der Anlage fehlt in den Bewegungsdaten.

## Warum die eingespeiste Menge

Test: Wie gut trifft jede Methode die Einspeisung 2024 derselben Motoren (Start vor 2024, je Kreis)? Abweichung = Summe der absoluten
Abweichungen / Summe der Einspeisung 2024.

| Methode | Biogas: Summe | Biogas: Abweichung | Biomethan: Summe | Biomethan: Abweichung |
| --- | --- | --- | --- | --- |
| eingespeist 2025 | −1 % | 5 % | +7 % | 19 % |
| Obergrenze | +24 % | 24 % | +105 % | 105 % |
| Obergrenze × Bundesfaktor | 0 % | 11 % | −2 % | 34 % |

Beide Jahre stammen aus derselben Quelle; der Test zeigt Beständigkeit, keine unabhängige Genauigkeit. Die Obergrenze ist zudem keine:
2024 speisten 16 % der Biogasanlagen über 5 % mehr ein als abgeleitet. Sie bleibt in Python für die Frage, wie viel gefördert werden
könnte, und begrenzt die Laufzeit von Biomethan.

## Weitere erneuerbare Energien

Wasserkraft, feste und flüssige Biomasse, Abfall, Klärgas, Deponiegas und Geothermie vor Ort zählen seit v0.7.0 mit. In der Fachliteratur
bezeichnet Residuallast oft nur Last − Wind − PV; `weitere=False` in `simuliere` rechnet so.

**Menge:** Einspeisung ins öffentliche Netz 2025, auf derselben Grenze wie SMARD-Last, Wind und PV. Bruttoerzeugung (AGEE-Stat) würde Strom
mitzählen, den Klärwerke, Papierfabriken oder die Bahn selbst verbrauchen und der auch in der Netzlast fehlt.

| Quelle | Regel | Deutschland | zum Vergleich: brutto |
| --- | --- | --- | --- |
| Wasserkraft bis 5 MW je Anlage | EEG-Einspeisung der Anlage | 3,7 TWh | |
| Wasserkraft über 5 MW | Leistung × 3.889 h | 10,5 TWh | Wasserkraft zusammen 16,9 TWh |
| Holz und andere feste Biomasse | EEG-Einspeisung der Anlage | 6,5 TWh | 10,1 TWh |
| Abfall, erneuerbarer Anteil | halbe Leistung × 4.806 h | 4,1 TWh | 5,4 TWh |
| Klärgas | EEG-Einspeisung der Anlage | 0,07 TWh | 1,5 TWh |
| Deponiegas, flüssige Biomasse, Geothermie | EEG-Einspeisung der Anlage | 0,43 TWh | 0,47 TWh |

- **Wasserkraft über 5 MW** (2.707 MW deutscher Anteil): Das EEG vergütet dort meist nur den Leistungszuwachs, die Daten erfassen also nur
  einen Teil. Die Laufzeit folgt aus der SMARD-Wasserkraft 2025 (14,18 TWh) abzüglich der kleinen Anlagen und ist für alle gleich. So beruhen
  Menge, Verlauf und Netzlast auf derselben Quelle. 652 MW Speicherkraftwerke in Österreich, die ins deutsche Netz einspeisen, haben
  keinen Kreis und sind von der SMARD-Menge nicht abgezogen.
- **Gemeinschaftskraftwerke** an Rhein, Inn und Donau stehen im MaStR meist mit voller Leistung, auch im Feld für den deutschen Anteil. Sie zählen nur mit
  dem deutschen Anteil am Strom: 50 %, Albbruck-Dogern 46 %, Nußdorf 76,5 %. Anteile und Quellen je Kraftwerk:
  `eingaben/gemeinschaftskraftwerke.csv`. Laufenburg und Rheinfelden sind mit Schweizer Standort gemeldet und zählen anteilig in der
  deutschen Nachbargemeinde. Kraftwerke, die nicht im MaStR stehen (z. B. Schärding-Neuhaus, Gambsheim), fehlen.
- **Einzelne Kraftwerke weichen stark ab.** Das Speicherkraftwerk Walchensee liefert im Mittel rund 300 GWh (124 MW), das Modell setzt 482 GWh
  an. Laufwasserkraftwerke liefern nach Betreiberangaben im Mittel etwa 5.800 h und werden im Modell unterschätzt.
- **SMARD-Menge eher niedrig:** Fraunhofer ISE nennt für 2025 16,7 bis 17,8 TWh. Die einheitliche SMARD-Basis ist bewusst gewählt (30.12.2026):
  eine Quelle, nachvollziehbar, keine Einzelwerte von Betreibern.
- **Abfall:** AGEE-Stat 5,36 TWh × Netzanteil 2024 laut ITAD (8,0 von 10,5 TWh). 413 MW, fast nur Müllkraftwerke in Landkreisen, nennen keine
  Gemeinde und fehlen auf Gemeindeebene.
- **Anlagen ohne gemeldete Einspeisung** zählen mit ihrer Leistung, aber ohne Menge.

**Verlauf:** Wasserkraft folgt der SMARD-Wasserkraft Deutschlands, bezogen auf das Mittel 2025 (`wasser_rel`). Trockene und nasse Jahre sind
damit enthalten: 2022 0,90, 2024 1,23. Alle anderen Quellen laufen gleichmäßig.

**Wirkung:** Im Mittel der Kreise 7 % des Bedarfs, in der Hälfte der Kreise unter 2 %, in 86 Kreisen über 10 %, in 9 über 50 %.

| 24 h Gasspeicher, 2024 | größte Lücke ohne / mit Biogas vorher | jetzt | Deckung mit Biogas vorher → jetzt |
| --- | --- | --- | --- |
| Münsterland | 1.155 / 940 MW | 1.144 / 929 MW | 80,1 → 80,8 % |
| Stendal (Holz) | 129 / 86 MW | 78 / 36 MW | 98,0 → 99,8 % |
| Waldshut (Wasserkraft) | 128 / 105 MW | 57 / 34 MW | 33,6 → 98,2 % |

**Wind auf See** (11,8 GW, 26,2 TWh) gehört zu keiner Region und wird nicht mitgerechnet. Gezeigt wird der Anteil nach Einwohnern.

Quellen: SMARD (Wasserkraft), EEG-Bewegungsdaten 2025 (netztransparenz.de), AGEE-Stat 2025; ITAD-Jahresbericht 2024
(https://www.itad.de/fileadmin/Redaktion_ITAD/Publikationen/Pressemitteilungen/20251118_PM_12_ITAD-Jahresbericht.pdf); Uniper
(https://www.uniper.energy/news/de/walchenseekraftwerk-seit-100-jahren-sicherer-und-sauberer-strom-fuer--bayern-und-die-deutsche-bahn); Alpiq
(https://www.alpiq.com/energy/assets/hydropower/ryburg-schwoerstadt-run-of-river-power-plant)

## Batteriespeicher

`weitere_erneuerbare.py` summiert die Batteriespeicher in Betrieb je Kreis und Gemeinde in drei Klassen (wie Energy-Charts, Fraunhofer ISE):

| Klasse | Deutschland | Münsterland | Verwendung |
| --- | --- | --- | --- |
| Heimspeicher bis 30 kWh | 16,3 GW, 25,7 GWh | 487 MW, 758 MWh | nur Anzeige |
| Gewerbespeicher bis 1 MWh | 0,9 GW, 1,9 GWh | 35 MW, 78 MWh | nur Anzeige |
| Großspeicher über 1 MWh | 5,0 GW, 9,1 GWh | 157 MW, 385 MWh | auf Wunsch mitgerechnet |

Pumpspeicher und andere Techniken zählen nicht mit. Bei 901 Einträgen reicht die gemeldete Kapazität über 100 Stunden; dort wurden offenbar Wh
statt kWh eingetragen, der Wert wird durch 1.000 geteilt. 166 MW haben keine Gemeinde.

**Warum nur Großspeicher:** Heim- und Gewerbespeicher dienen vor allem dem Eigenverbrauch (KfW Research, Fokus 555, 2026). SMARD erfasst bei
privaten Solaranlagen nur die Netzeinspeisung. Ihre Wirkung steckt daher zum Teil schon in Last und PV-Profil und würde doppelt zählen.

**Einsatz** (`batterie` in `simulation.py`, `BATTERIEN = True` oder Schalter auf der Webseite): nach Biogas und Biomethan, mit Kenntnis des ganzen
Jahres. Erstes Ziel ist die kleinstmögliche größte Lücke, zweites Ziel möglichst wenig fehlender Strom. Geladen wird aus Überschüssen, aus dem
Netz nur, wenn sonst die größte Lücke wachsen würde (Münsterland 2024: 0,35 von 87 GWh). Start und Ende halb voll. Beide Ziele stimmen in 40
Zufallsfällen mit einer linearen Optimierung überein.

**Speicherverlust 15 %** (Gesamtwirkungsgrad 85 % am Netzanschluss, je zur Hälfte auf Laden und Entladen verteilt):

| Quelle | Gesamtwirkungsgrad | Art |
| --- | --- | --- |
| RWTH Aachen, Großspeicher M5BAT, Stromhandel | rund 85 % | Messung am deutschen Netz |
| RWTH Aachen, M5BAT, bester erreichter Wert | knapp 88 % | Messung |
| RWTH Aachen, M5BAT, Regelleistung | rund 75 bis 80 % | Messung |
| EIA, Großbatterien in den USA 2019 | 82 % | Betriebsstatistik |
| NREL, Annual Technology Baseline 2025 | 85 % | Studienannahme |
| EWI, Großbatteriespeicher in Deutschland 2026 | 90 % | Annahme ohne Quelle |
| Jacqué et al., nur Lithium-Ionen-Zellen in M5BAT | 97,4 % | Messung ohne Umrichter, Transformator und Hilfsverbrauch |

M5BAT enthält auch Blei-Batterien; reine Lithium-Speicher dürften etwas besser sein. Das Ergebnis hängt kaum davon ab: Zwischen 75 und 95 % ändert sich im
Münsterland 2024 die größte Lücke um 3 MW und die Deckung um 0,1 Prozentpunkte.

| Münsterland, 24 h Gasspeicher | 2022 | 2024 | 2025 |
| --- | --- | --- | --- |
| größte Lücke mit Biogas | 982 MW | 929 MW | 930 MW |
| dazu Großspeicher | 859 MW | 873 MW | 821 MW |
| Deckung mit Biogas / dazu Großspeicher | 80,0 / 81,0 % | 80,8 / 81,7 % | 78,1 / 79,0 % |

Bester Fall: Großspeicher folgen heute den Preisen am Strommarkt und nicht der Lücke einer Region. In kleinen Regionen prägt ein einzelner Speicher das
Ergebnis; im Münsterland stammen 59 % der Leistung aus einer Anlage im Kreis Steinfurt (92,5 MW).

Quellen: RWTH Aachen, Lessons learned from operating a large-scale battery storage system
(https://www.isea.rwth-aachen.de/cms/isea/forschung/neueste-veroeffentlichungen/~blxjiu/lessons-learned-from-operating-a-large-s/); Dissertation zu
Zuverlässigkeit und Effizienz von M5BAT (https://www.isea.rwth-aachen.de/go/id/ojpu/file/1015017); Jacqué et al.
(https://juser.fz-juelich.de/record/998575/files/Jacqu%C3%A9%20et%20al.%20-%20M5Bat%20Efficiency.pdf); EIA (https://www.eia.gov/todayinenergy/detail.php?id=46756);
NREL (https://atb.nlr.gov/electricity/2025/utility-scale_battery_storage); EWI
(https://www.ewi.uni-koeln.de/cms/wp-content/uploads/2026/05/20260430_Endbericht_Einsatz_von_Grossbatteriespeichern.pdf); KfW Research
(https://www.kfw.de/PDF/Download-Center/Konzernthemen/Research/PDF-Dokumente-Fokus-Volkswirtschaft/Fokus-2026/Fokus-Nr.-555-August-2026-Batteriespeicher.pdf)

## Strombedarf nach Sektoren

`strombedarf.py` leitet den Anteil jedes Kreises an der Netzlast aus drei Sektoren her: Haushalte nach Einwohnern, Gewerbe,
Handel und Dienstleistungen nach Erwerbstätigen, Industrie nach dem amtlich gemeldeten Stromverbrauch je Kreis (2024, für 5 Kreise 2023
oder 2022, für 8 niedersächsische Kreise geheim und geschätzt).

| Vergleich 2024 | Einwohneranteil | Sektoren |
| --- | --- | --- |
| 53 Kreise in NRW gegen Energieatlas NRW, mittlere Abweichung (Median) | 19 % | 1,5 % |
| 16 Länder gegen gemessene Entnahme (Bundesnetzagentur), mittlere Abweichung | 15 % | 9 % |

Der erste Vergleich ist nicht unabhängig: Der Energieatlas NRW arbeitet nach demselben Prinzip. Der zweite ist unabhängig, die
Sektorenwerte liegen dort nur in Hessen weit daneben (−35 %). 182 von 401 Kreisen ändern sich um mehr als 25 %.

## Grenzen

- **Einzelne Gemeinden:** Der nach Einwohnern verteilte Kreisbedarf und die bundesmittleren Profile sind hier besonders grob. Industrie,
  Flauten und Windspitzen vor Ort fehlen. Ergebnisse taugen zum Vergleich der Varianten, nicht für die Netzplanung.
- **Bundesmittlere Profile:** Jeder Kreis hat dieselben Volllaststunden für Wind und PV. Regionale
  Unterschiede fehlen, die Schwankungen kleiner Zonen sind zu glatt.
- **Last nach Sektoren** bleibt eine Schätzung. Selbst erzeugter Industriestrom ist in den gemeldeten Werten enthalten und hebt den Bedarf
  von Chemiestandorten; Rechenzentren folgen nicht der Zahl der Erwerbstätigen; alle Kreise haben denselben zeitlichen Verlauf. Genauere Verbrauchswerte lassen sich in `eingaben/stromverbrauch.csv` eintragen.
- **Metrik:** SMARD weist Netzlast einschließlich Netzverlusten aus. Eingetragene Verbrauchswerte müssen dazu passen;
  Nettostromverbrauch läge zu niedrig.
- **Perfekte Vorausschau:** Der Einsatz kennt das ganze Jahr. Ergebnisse sind obere Schranken.
- **Biogasmengen** sind Einspeisung, nicht Erzeugung: Der Eigenverbrauch der Anlagen fehlt. 2025 ist ein einzelnes Jahr.
- **Eigenverbrauch:** SMARD erfasst die Einspeisung ins öffentliche Netz. Selbst genutzter
  Solarstrom dürfte bei Erzeugung und Last fehlen.
- **Batteriespeicher:** Heim- und Gewerbespeicher werden nur angezeigt. Großspeicher folgen im Modell der Region und nicht dem Strommarkt, ihr
  Beitrag ist ein bester Fall.
- **Weitere Erneuerbare:** In Regionen mit viel Wasserkraft ist das Ergebnis deutlich unsicherer, weil große Kraftwerke mit einer
  gemeinsamen Laufzeit und dem bundesweiten Verlauf gerechnet werden (siehe oben). Steuerbare Anlagen laufen im Modell gleichmäßig.
- **Nicht enthalten:** Stromhandel mit Nachbarregionen, Wärmebedarf, Mindestlaufzeiten, Start- und Teillastverluste, Netzanschluss,
  Netzengpässe, flexible Fütterung.
