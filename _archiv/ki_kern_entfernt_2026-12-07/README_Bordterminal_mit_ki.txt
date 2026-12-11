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
- **Eigenes Fenster (optional):** Bordterminal als Fenster-App mit Röhrenbildschirm-Effekt (Wölbung, Scanlines, Leuchten)
- **KI-Kern (optional):** Die Besatzung antwortet frei auf Fragen, über ein lokales Sprachmodell (Ollama). Ohne Ollama gibt es die festen Antworten wie immer.

## Technik

- Python 3.9 oder neuer; das Terminal selbst nutzt nur die Standardbibliothek
- Fenster-Version: zusätzlich `pygame-ce` und `numpy`
- KI-Kern: zusätzlich Ollama mit dem Modell `llama3.2:3b` (keine Python-Pakete)
- Datenspeicherung in JSON-Dateien im Ordner `daten/`
- Läuft unter Windows, Linux und macOS (Soundeffekte nur unter Windows)

## Starten

| Was | Befehl |
|---|---|
| Klassisch im Terminal | `py bordterminal.py` (Linux/macOS: `python3 bordterminal.py`) |
| Terminal mit KI-Kern | `py bordterminal_ki.py` |
| Eigenes Fenster (mit KI-Kern, falls Ollama läuft) | `py bordterminal_fenster.py` |

Mit `h` wird die Hilfe angezeigt, mit `q` wird gespeichert und beendet.
Im Fenster: F10 Röhreneffekt an/aus, F11 Vollbild, Mausrad oder Bild↑/Bild↓ blättert zurück.

KI-Kern einrichten: Ollama von ollama.com installieren, dann `ollama pull llama3.2:3b`.
Ansprechen mit `@m …`, `@r …`, `@a …`, `@n …`, `@d …`, `@w …`. `@m ki` zeigt den Status.
Modell und Antwortlänge stehen oben in `muthur_ki.py`.

## Ordner

```
Projekt_Bordterminal/
├── bordterminal.py           Hauptprogramm (Terminal)
├── bordterminal_fenster.py   Fenster-Version mit Röhreneffekt
├── bordterminal_ki.py        Terminal-Start mit KI-Kern
├── muthur_ki.py              KI-Kern (Ollama, Bibliothek, Gedächtnis)
├── daten/                    deine Einträge (Kanban, Notizen, Kalender, Finanzen ...)
├── sitreps/                  Lageberichte und Exporte
├── ascii_art/                eigene Bilder als .txt
├── dialoge/                  Figuren (partner_*.txt), Anleitung und Muster
│   ├── geschichten/          Szenen-Ketten: Reaktor (@r reaktor)
│   │   └── siphon/           Leck in Frachtraum 2, zwei Enden (@r frachtraum)
│   ├── durchsagen/           Meldungen (Kombüse, Werkstatt, Feierabend)
│   └── _entwuerfe/           noch nicht aktiv (Unterstrich = wird ignoriert)
├── wissen/                   Hintergrundtexte für den KI-Kern (Schiff, Crew ...)
├── dokumentation/            Erklärungen, z. B. zum Hilfe-Befehl h
├── medien/                   Bilder, Audio, Farbpalette, Dot-Matrix-Schrift
├── werkzeuge/                Taschenrechner (eigenständiges Programm)
└── archiv/                   alte Fassungen, Original-Downloads, Experimente
```

Dateien und Ordner, die mit `_` beginnen, liest weder das Bordterminal noch der KI-Kern ein.

## Über das Projekt

Bordterminal ist mein erstes größeres eigenes Projekt, entstanden neben meiner Umschulung zum Fachinformatiker für Anwendungsentwicklung. Dabei habe ich vor allem Programmstruktur, Datenhaltung mit JSON, Benutzereingaben im Terminal und plattformübergreifende Entwicklung geübt.
