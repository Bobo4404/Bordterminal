# Bordterminal

Ein spielerisches Produktivitäts-Tool für das Terminal im Retro-Stil eines Raumschiff-Bordcomputers (inspiriert von MU/TH/UR aus „Alien“).
Statt vieler einzelner Apps laufen Aufgaben, Notizen, Termine und Finanzen an einem Ort zusammen, mit Befehlen, Dialogen und kleinen Effekten, die die Arbeit am Rechner etwas lebendiger machen.

## Funktionen

- **Kanban-Board:** Aufgaben anlegen, verschieben, durchsuchen und löschen, mit Fälligkeitsdatum, Priorität, Undo und mehreren Boards
- **Notizen:** Notizen schreiben, anzeigen und durchsuchen
- **Kalender:** Termine verwalten, Tagesübersicht und Erinnerungen an anstehende Fristen
- **Wiederkehrende Aufgaben:** Regeln für Aufgaben, die sich wiederholen
- **Finanzen:** Einnahmen, Ausgaben und Fixkosten erfassen, Sparziele verfolgen
- **Einkaufsliste**
- **Berichte und Export:** Statusberichte („Sitrep“) und Export als Markdown
- **Atmosphäre:** Farbthemen, ASCII-Art, Dialoge, Soundeffekte und Kommentare bei Leerlauf
- **Eigenes Fenster (optional):** Bordterminal als Fenster-App im Monitorgehäuse mit Röhrenbildschirm-Effekt (Wölbung, Scanlines, Leuchten), Uhr und Kontrolllämpchen

## Technik

- Python 3.9 oder neuer; das Terminal selbst nutzt nur die Standardbibliothek
- Fenster-Version: zusätzlich `pygame-ce` und `numpy`
- Datenspeicherung in JSON-Dateien im Ordner `daten/`
- Läuft unter Windows, Linux und macOS (Soundeffekte nur unter Windows)

## Starten

| Was | Befehl |
|---|---|
| Klassisch im Terminal | `py bordterminal.py` (Linux/macOS: `python3 bordterminal.py`) |
| Eigenes Fenster | `py bordterminal_fenster.py` |

Mit `h` wird die Hilfe angezeigt, mit `q` wird gespeichert und beendet.
Im Fenster: F10 Röhreneffekt an/aus, F11 Vollbild, Mausrad oder Bild↑/Bild↓ blättert zurück.

## Ordner

```
Projekt_Bordterminal/
├── bordterminal.py           Hauptprogramm (Terminal)
├── bordterminal_fenster.py   Fenster-Version mit Röhreneffekt
├── daten/                    deine Einträge (Kanban, Notizen, Kalender, Finanzen ...)
├── sitreps/                  Lageberichte und Exporte
├── ascii_art/                eigene Bilder als .txt
├── dialoge/                  Figuren (partner_*.txt), Anleitung und Muster
│   ├── geschichten/          Szenen-Ketten: Reaktor (@r reaktor)
│   │   └── siphon/           Leck in Frachtraum 2, zwei Enden (@r frachtraum)
│   ├── durchsagen/           Meldungen (Kombüse, Werkstatt, Feierabend)
│   └── _entwuerfe/           noch nicht aktiv (Unterstrich = wird ignoriert)
├── dokumentation/            Erklärungen, z. B. zum Hilfe-Befehl h
├── medien/                   Bilder, Audio, Farbpalette, Dot-Matrix-Schrift
├── werkzeuge/                Taschenrechner (eigenständiges Programm)
└── archiv/                   alte Fassungen, Original-Downloads, Experimente
```

Dateien und Ordner, die mit `_` beginnen, liest das Bordterminal nicht ein.

## Über das Projekt

Bordterminal ist mein erstes größeres eigenes Projekt, entstanden neben meiner Umschulung zum Fachinformatiker für Anwendungsentwicklung. Dabei habe ich vor allem Programmstruktur, Datenhaltung mit JSON, Benutzereingaben im Terminal und plattformübergreifende Entwicklung geübt.
