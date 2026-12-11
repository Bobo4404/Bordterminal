"""Bordterminal in der Konsole, mit KI-Kern.

Starten:  python bordterminal_ki.py
(Das Fenster bordterminal_fenster.py lädt den KI-Kern von selbst.)
"""
import sys

import bordterminal as bt
import muthur_ki

muthur_ki.einhaengen(bt)

if __name__ == "__main__":
    try:
        bt.main()
    except (EOFError, KeyboardInterrupt):
        bt.schreibe(f"\n{bt.DUNKEL} Verbindung abgebrochen. "
                    f"Gespeichert wurde bis zur letzten Aktion.{bt.RESET}\n")
        sys.exit(0)
