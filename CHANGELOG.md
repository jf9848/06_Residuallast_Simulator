# Änderungsprotokoll

## Unveröffentlicht

- Flowchart des Datenflusses in README und Methodik.

## [0.7.2] – 2026-12-30

### Neu
- Eigenständiges Git-Repository: README, `.gitignore`, `.gitattributes`, `CITATION.cff`.

### Geändert
- `aufbereitung.py` findet MaStR-Geoimport in einem Ordner neben dem Repository, ohne festen Pfad.
- Die Liste der einzelnen Motoren (`bhkw.csv`) und die Flächen (`*.geojson`) gehören nicht zum Repository.

## [0.7.1] – 2026-12-30

### Behoben
- Wasserkraftwerke, die Deutschland mit der Schweiz, Frankreich oder Österreich teilt, zählten mit voller Leistung. Jetzt zählt der deutsche
  Anteil je Kraftwerk (`eingaben/gemeinschaftskraftwerke.csv`, mit Quellen).
- Laufenburg und Rheinfelden fehlten, weil der MaStR einen Schweizer Standort nennt. Ihr deutscher Anteil zählt in der deutschen Nachbargemeinde.

### Geändert
- Laufzeit der Wasserkraft über 5 MW 3.889 statt 3.429 h. Die Menge für Deutschland bleibt die von SMARD (14,18 TWh).

## [0.7.0] – 2026-12-30

### Geändert
- **Weitere Erneuerbare vor Ort zählen mit:** Wasserkraft, feste und flüssige Biomasse, Abfall, Klär- und Deponiegas, Geothermie mindern die
  Stromlücke und zählen bei der Deckung. Abschaltbar in Python (`WEITERE_ERNEUERBARE`). Wind auf See bleibt reine Anzeige.
- Mengen aus der Einspeisung 2025 je Anlage statt Leistung × mittlere Laufzeit. Geschätzt bleiben Wasserkraft über 5 MW und Abfall.
- Wasserkraft folgt dem SMARD-Verlauf des gewählten Wetterjahrs, die übrigen Quellen laufen gleichmäßig.
- `weitere_erneuerbare.py` läuft mit `aufbereitung.py`; neue Spalte `wasser_rel` in den Profilen.

### Behoben
- Webseite: Kurve zur Überbauung in Regionen ohne Stromlücke, Deckung knapp unter 100 %.

## [0.6.0] – 2026-12-30

### Neu
- Große Batteriespeicher (über 1 MWh) auf Wunsch mitrechnen: Schalter auf der Webseite, `BATTERIEN` in `start_simulation.py`. Einsatz nach
  Biogas und Biomethan, 15 % Speicherverlust nach Messungen der RWTH Aachen und NREL.
- Batteriespeicher in drei Klassen: Heim-, Gewerbe- und Großspeicher.
- Tests: Batterieeinsatz gegen lineare Optimierung, Browser gegen Python.

## [0.5.0] – 2026-12-30

### Entfernt
- Webseite: Schalter „Höchstens gefördert“ samt Herleitung nach Förderregeln. Die Seite rechnet nur noch mit der 2025 eingespeisten Menge.
  Begründung: `docs/methodik.md`, „Warum die eingespeiste Menge“. In Python bleibt `GASMENGE = "obergrenze"` für Vergleiche.

### Geändert
- `web/daten/` enthält die Obergrenze nur noch für Biomethan, weil sie dort die Laufzeit begrenzt.

## [0.4.1] – 2026-12-30

### Geändert
- „Woher kommt die elektrische Energiemenge aus Biogas?“ zeigt nur noch die Herleitung der gewählten Ausgangsmenge. Text und Tabelle wechseln
  mit dem Schalter; die Förderregeln erscheinen nur bei „Höchstens gefördert“.

## [0.4.0] – 2026-12-30

### Geändert
- **Ausgangsmenge Biogas und Biomethan** ist jetzt die 2025 eingespeiste Menge je Anlage (`einspeisung.py`). Die höchste geförderte Menge bleibt
  als Vergleich: Schalter auf der Webseite, `GASMENGE` in `start_simulation.py`, `gasmenge` in `simuliere` (ersetzt `nach_wechsel`).
- **Strombedarf je Kreis** nach Haushalten, Dienstleistungen und Industrie statt nach Einwohnern (`strombedarf.py`). Gemeinden teilen sich den
  Kreiswert nach Einwohnern. Hinweis auf der Webseite, wenn der Industriewert eines Kreises geheim und geschätzt ist (8 Kreise).
- Biomethan-Laufzeit: Grenze ist die geförderte Laufzeit der Region, auch wenn die Motoren 2025 kürzer liefen.
- Herleitung auf der Webseite zeigt je Förderregel die höchste geförderte und die eingespeiste Menge.

### Neu
- Abschnitt „Batteriespeicher“ je Region, getrennt von den Erzeugern, nicht mitgerechnet.
- `tests/test_datenpaket.py`: Prüfungen am echten Datenpaket.

### Behoben
- Unter „Mehr Leistung oder mehr Speicher?“ blieb in Regionen ohne Biogas der Text der vorherigen Region stehen.

## [0.3.3] – 2026-12-30

### Neu
- Abschnitt „Weitere erneuerbare Energien“: Wasserkraft, feste und flüssige Biomasse, Abfall, Klärgas, Deponiegas, Geothermie und Wind auf
  See je Region, nur zur Anzeige. Erzeugt mit `weitere_erneuerbare.py`.
- `pruefung/strombedarf_je_kreis.py`: Vorschlag für den Strombedarf nach Sektoren, noch nicht im Modell.

## [0.3.2] – 2026-12-30

### Neu
- `pruefung/einspeisung_2025.py`: Abgleich der abgeleiteten Biogas- und Biomethanmengen mit den eingespeisten Mengen 2025
  derselben Anlagen, Ergebnis je Kreis.

### Geändert
- Webseite nennt statt des veralteten Statistikwerts den Abgleich mit den eingespeisten Mengen und den Hauptgrund der Abweichung.
- „Biogas kann die größte Stromlücke … senken“ statt „senkt“: Die Rechnung kennt das Wetter im Voraus und zeigt den besten Fall.
- Hinweise ergänzt: selbst verbrauchter Strom, Batteriespeicher, Stromhandel, Wartung, weitere Erneuerbare.

## [0.3.1] – 2026-12-30

### Neu
- Zweite Leitkennzahl: Deckung des Strombedarfs aus Sonne und Wind, ohne und mit Biogas und Biomethan; zeitgleich je
  Viertelstunde, dazu die Jahressumme. In Python als zwei Zeilen in `kennzahlen`.

### Geändert
- Webseite und Dokumentation sprechen von „elektrischer Energiemenge“ statt „Strommenge“.
- Einstellungen stehen direkt unter der Karte, vor den Ergebnissen. Auf breiten Bildschirmen bleiben die Ergebnisse daneben
  sichtbar, während man die Regler verstellt.
- Überbauung des Anlagenparks (Biogas und Biomethan zusammen) als hervorgehobene Kennzahl direkt über den Reglern.
- Anlagenübersicht ohne Vergleich je 1.000 Menschen.
- Erklärung der Überbauung spricht von einfacher, doppelter und vierfacher Leistung statt von der Zahl der Motoren.
- Webseite nach dem Webauftritt der FH Münster gestaltet: Hausfarben, Eczar für Fließtext, Strichmuster, eckige Knöpfe.
  Überschriften in Brown Pro, wenn die Schrift vorhanden ist, sonst in Figtree (OFL).
- Nur noch helle Darstellung; der Webauftritt der Hochschule hat keine dunkle Farbwelt.
- Plätze für Logo und Links zu Impressum, Datenschutz und Barrierefreiheit sind in `web/index.html` vorbereitet.

## [0.3.0] – 2026-12-29

### Neu
- Schalter Landkreise/Gemeinden auf der Webseite, `EBENE` in `start_simulation.py`, `lade_paket(ebene="gemeinden")`.
- Gasmenge von Biogas und Biomethan getrennt um −20 bis +20 % regelbar.
- Übersicht der heute installierten Leistung je Energieträger, mit Anzahl, Vergleich zu Deutschland und Aufteilung.
- Jahresverlauf von Bedarf, Sonne, Wind, Motoren und Stromlücke (Tagesmittel und Tagesspanne).
- Erklärung der Überbauung und Herleitung der Strommenge, aufgeschlüsselt nach Förderregeln der gewählten Region.
- Karte: Ziehen mit der Maus, Ziehen und Zoomen mit zwei Fingern.

### Geändert
- `aufbereitung.py` liest die MaStR-Tabellen in Blöcken und setzt nach einem Abbruch fort.

### Behoben
- `.gitignore` schloss auch `web/daten/` aus.

## [0.2.0] – 2026-12-29

### Neu
- Statische Webseite `web/`: Kreisauswahl auf der Karte, Wetterjahr, Laufzeit Biogas und Biomethan, Gasspeicher
  12 bis 128 h, Wochenverlauf mit Speicherfüllstand, Kurve über der Überbauung, Dauerlinie, Erklärungen für Laien.
  Rechnet im Browser (`web/kern.js`), läuft ohne Webserver, setzt keine Cookies, lädt nichts von fremden Servern.
- `webdaten.py`: schreibt Kreissummen und Profile für die Webseite.
- Tests: Browser-Kern gegen Python-Kern, Befüllzeit des Speichers nach einer Entleerung.

### Geändert
- Biomethan: Menge aus der höchsten geförderten Laufzeit nach EEG statt pauschal 4.200 h.
- Kreisgrenzen werden gemeinsam vereinfacht, die Karte hat keine Spalten mehr.

## [0.1.1] – 2026-12-29

### Geändert
- `eingaben/stromverbrauch.csv` ist leer: Die Last aller Kreise folgt jetzt einheitlich dem Einwohneranteil an der
  Netzlast. Der bisherige Einzelwert für das Münsterland ist entfernt.

## [0.1.0] – 2026-12-29

### Neu
- `aufbereitung.py`: Datenpaket mit 401 Kreisen und den Wetterjahren 2019–2025.
- `simulation.py`: Zone aus angrenzenden Kreisen, Residuallast, Einsatz von Biogas (mit
  Speicherreichweite) und Biomethan (frei verschiebbar), Kennzahlen, Prüfung der Energiebilanz.
- `start_simulation.py`: Einstellungen, Variantentabelle, Abbildung.
- 58 Tests, darunter Abgleich des Einsatzmodells mit unabhängigen Lösern.
