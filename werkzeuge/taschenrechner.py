#!/usr/bin/env python3
"""Taschenrechner fuer die Kommandozeile.

Rechnet ganze Ausdruecke mit Punkt-vor-Strich, Klammern, Funktionen und
eigenen Variablen. Nur Standardbibliothek, laeuft unter Windows, Linux
und macOS.

Bewusst ohne eval(): eval wuerde jede eingetippte Zeile als Python
ausfuehren, auch 'import os; os.remove(...)'. Stattdessen zerlegt das
Programm die Eingabe selbst in Bausteine und wertet sie aus. Das ist
etwas mehr Arbeit, dafuer kann nichts passieren, was nicht Rechnen ist.

Aufruf:
    python taschenrechner.py              startet die Eingabeschleife
    python taschenrechner.py "3 + 4 * 2"  rechnet einmal und endet
"""

import math
import sys

# ---------------------------------------------------------------------------
# Was der Rechner kennt


def _log(x, basis=10.0):
    return math.log(x, basis)


def _runden(x, stellen=0.0):
    return round(x, int(stellen))


def _fakultaet(x):
    if x < 0 or x != int(x):
        raise ValueError("Fakultaet gibt es nur fuer ganze Zahlen ab 0")
    return float(math.factorial(int(x)))


FUNKTIONEN = {
    # Name: (Funktion, kleinste Anzahl Werte, groesste Anzahl Werte)
    "wurzel": (math.sqrt, 1, 1),
    "sqrt": (math.sqrt, 1, 1),
    "betrag": (abs, 1, 1),
    "abs": (abs, 1, 1),
    "runden": (_runden, 1, 2),
    "ganz": (lambda x: float(int(x)), 1, 1),
    "ln": (math.log, 1, 1),
    "log": (_log, 1, 2),
    "exp": (math.exp, 1, 1),
    "fak": (_fakultaet, 1, 1),
    "min": (lambda *w: min(w), 1, 99),
    "max": (lambda *w: max(w), 1, 99),
    "summe": (lambda *w: float(sum(w)), 1, 99),
    # Winkel in Grad, so wie es ein Taschenrechner gewohnt ist
    "sin": (lambda x: math.sin(math.radians(x)), 1, 1),
    "cos": (lambda x: math.cos(math.radians(x)), 1, 1),
    "tan": (lambda x: math.tan(math.radians(x)), 1, 1),
    "asin": (lambda x: math.degrees(math.asin(x)), 1, 1),
    "acos": (lambda x: math.degrees(math.acos(x)), 1, 1),
    "atan": (lambda x: math.degrees(math.atan(x)), 1, 1),
    # Kaufmaennisches, fuer Kalkulationsaufgaben
    "proz": (lambda w, p: w * p / 100.0, 2, 2),
    "aufschlag": (lambda w, p: w * (1.0 + p / 100.0), 2, 2),
    "abschlag": (lambda w, p: w * (1.0 - p / 100.0), 2, 2),
    "imhundert": (lambda w, p: w / (1.0 - p / 100.0), 2, 2),
}

KONSTANTEN = {"pi": math.pi, "e": math.e}


class RechenFehler(Exception):
    """Fehler mit Position in der Eingabe, damit man sieht, wo es klemmt."""

    def __init__(self, text, stelle=None):
        super().__init__(text)
        self.text = text
        self.stelle = stelle


# ---------------------------------------------------------------------------
# Schritt 1: die Eingabe in Bausteine zerlegen

ZEICHEN = {"+", "-", "*", "/", "%", "(", ")", ";", "^"}


def zerlegen(eingabe):
    """Macht aus '3 + 4*2' die Liste [3, '+', 4, '*', 2]."""
    teile = []
    i = 0
    while i < len(eingabe):
        z = eingabe[i]
        if z.isspace():
            i += 1
            continue

        # Zahl, mit Komma oder Punkt als Trennzeichen
        if z.isdigit() or (z in ",." and i + 1 < len(eingabe)
                           and eingabe[i + 1].isdigit()):
            start = i
            komma = False
            while i < len(eingabe):
                if eingabe[i].isdigit():
                    i += 1
                elif eingabe[i] in ",." and not komma:
                    komma = True
                    i += 1
                else:
                    break
            roh = eingabe[start:i].replace(",", ".")
            try:
                teile.append(("zahl", float(roh), start))
            except ValueError:
                raise RechenFehler(f"'{eingabe[start:i]}' ist keine Zahl", start)
            continue

        # Name: Funktion, Konstante oder Variable
        if z.isalpha() or z == "_":
            start = i
            while i < len(eingabe) and (eingabe[i].isalnum() or eingabe[i] == "_"):
                i += 1
            teile.append(("name", eingabe[start:i].lower(), start))
            continue

        # Rechenzeichen, die laengeren zuerst
        if eingabe[i:i + 2] in ("**", "//"):
            teile.append(("zeichen", eingabe[i:i + 2], i))
            i += 2
            continue
        if z in ZEICHEN:
            teile.append(("zeichen", "**" if z == "^" else z, i))
            i += 1
            continue

        raise RechenFehler(f"Mit '{z}' kann ich nichts anfangen", i)
    return teile


# ---------------------------------------------------------------------------
# Schritt 2: die Bausteine auswerten
#
# Ein Ausdruck ist eine Kette von Summanden, ein Summand eine Kette von
# Faktoren, und ganz unten stehen Zahlen und Klammern. Weil die Auswertung
# dieser Schachtelung folgt, ergibt sich Punkt-vor-Strich von selbst.


class Rechner:

    def __init__(self, teile, variablen, laenge):
        self.teile = teile
        self.variablen = variablen
        self.pos = 0
        self.laenge = laenge

    # -- kleine Helfer ------------------------------------------------------
    def schauen(self):
        return self.teile[self.pos] if self.pos < len(self.teile) else None

    def stelle(self):
        teil = self.schauen()
        return teil[2] if teil else self.laenge

    def nehmen(self, wert=None):
        teil = self.schauen()
        if teil is None or (wert is not None and teil[1] != wert):
            raise RechenFehler(f"Hier fehlt '{wert}'" if wert
                               else "Der Ausdruck hoert zu frueh auf",
                               self.stelle())
        self.pos += 1
        return teil

    # -- die Ebenen ---------------------------------------------------------
    def ausdruck(self):
        """Plus und Minus - bindet am schwaechsten."""
        wert = self.summand()
        while True:
            teil = self.schauen()
            if teil and teil[0] == "zeichen" and teil[1] in ("+", "-"):
                self.pos += 1
                rechts = self.summand()
                wert = wert + rechts if teil[1] == "+" else wert - rechts
            else:
                return wert

    def summand(self):
        """Mal, Geteilt, Rest - bindet staerker als Plus und Minus."""
        wert = self.faktor()
        while True:
            teil = self.schauen()
            if not (teil and teil[0] == "zeichen"
                    and teil[1] in ("*", "/", "//", "%")):
                return wert
            self.pos += 1
            rechts = self.faktor()
            if teil[1] in ("/", "//", "%") and rechts == 0:
                raise RechenFehler("Durch null darf man nicht teilen", teil[2])
            if teil[1] == "*":
                wert *= rechts
            elif teil[1] == "/":
                wert /= rechts
            elif teil[1] == "//":
                wert = float(wert // rechts)
            else:
                wert = math.fmod(wert, rechts)

    def faktor(self):
        """Vorzeichen, danach die Potenz."""
        teil = self.schauen()
        if teil and teil[0] == "zeichen" and teil[1] in ("+", "-"):
            self.pos += 1
            wert = self.faktor()
            return -wert if teil[1] == "-" else wert
        return self.potenz()

    def potenz(self):
        """Hochrechnen, von rechts nach links: 2**3**2 ist 2**9."""
        basis = self.wert()
        teil = self.schauen()
        if teil and teil[0] == "zeichen" and teil[1] == "**":
            self.pos += 1
            hoch = self.faktor()        # Vorzeichen rechts erlauben: 2**-1
            try:
                ergebnis = basis ** hoch
            except (OverflowError, ZeroDivisionError):
                raise RechenFehler("Das Ergebnis ist zu gross", teil[2])
            if isinstance(ergebnis, complex):
                raise RechenFehler("Das ergibt keine reelle Zahl", teil[2])
            return float(ergebnis)
        return basis

    def wert(self):
        """Zahl, Klammer, Konstante, Variable oder Funktionsaufruf."""
        teil = self.schauen()
        if teil is None:
            raise RechenFehler("Hier fehlt noch eine Zahl", self.laenge)

        if teil[0] == "zahl":
            self.pos += 1
            return teil[1]

        if teil[0] == "zeichen" and teil[1] == "(":
            self.pos += 1
            wert = self.ausdruck()
            self.nehmen(")")
            return wert

        if teil[0] == "name":
            self.pos += 1
            name, stelle = teil[1], teil[2]
            folgt = self.schauen()
            if folgt and folgt[0] == "zeichen" and folgt[1] == "(":
                return self.aufruf(name, stelle)
            if name in KONSTANTEN:
                return KONSTANTEN[name]
            if name in self.variablen:
                return self.variablen[name]
            if name in FUNKTIONEN:
                raise RechenFehler(f"Nach '{name}' fehlt die Klammer", stelle)
            raise RechenFehler(f"'{name}' kenne ich nicht", stelle)

        raise RechenFehler(f"'{teil[1]}' steht hier an der falschen Stelle",
                           teil[2])

    def aufruf(self, name, stelle):
        """funktion(wert) oder funktion(wert; noch einer)."""
        if name not in FUNKTIONEN:
            raise RechenFehler(f"Die Funktion '{name}' kenne ich nicht", stelle)
        funktion, wenigstens, hoechstens = FUNKTIONEN[name]
        self.nehmen("(")
        werte = [self.ausdruck()]
        while True:
            folgt = self.schauen()
            if folgt and folgt[0] == "zeichen" and folgt[1] == ";":
                self.pos += 1
                werte.append(self.ausdruck())
            else:
                break
        self.nehmen(")")
        if not wenigstens <= len(werte) <= hoechstens:
            erwartet = (f"{wenigstens}" if wenigstens == hoechstens
                        else f"{wenigstens} bis {hoechstens}")
            raise RechenFehler(
                f"'{name}' braucht {erwartet} Werte, bekommen hat es "
                f"{len(werte)}. Mehrere Werte trennt ein Semikolon.", stelle)
        try:
            return float(funktion(*werte))
        except RechenFehler:
            raise
        except ValueError as fehler:
            # Pythons eigene Meldungen sind englisch, die haeufigste uebersetzen
            text = str(fehler)
            if "math domain error" in text:
                text = "dieser Wert ist dafuer nicht erlaubt"
            raise RechenFehler(f"'{name}': {text}", stelle)
        except ZeroDivisionError:
            raise RechenFehler(f"'{name}': durch null geteilt", stelle)
        except OverflowError:
            raise RechenFehler(f"'{name}': das Ergebnis ist zu gross", stelle)


def rechnen(eingabe, variablen=None):
    """Wertet einen Ausdruck aus und gibt eine Zahl zurueck."""
    variablen = {} if variablen is None else variablen
    teile = zerlegen(eingabe)
    if not teile:
        raise RechenFehler("Da steht nichts zum Rechnen", 0)
    rechner = Rechner(teile, variablen, len(eingabe))
    ergebnis = rechner.ausdruck()
    rest = rechner.schauen()
    if rest is not None:
        raise RechenFehler(f"'{rest[1]}' ist hier zu viel", rest[2])
    if math.isnan(ergebnis) or math.isinf(ergebnis):
        raise RechenFehler("Das Ergebnis ist keine brauchbare Zahl")
    return ergebnis


# ---------------------------------------------------------------------------
# Ausgabe und Eingabeschleife


def formatieren(zahl, stellen=10):
    """Macht aus 0.30000000000000004 eine 0,3."""
    gerundet = round(zahl, stellen)
    if gerundet == int(gerundet) and abs(gerundet) < 1e15:
        return str(int(gerundet))
    text = f"{gerundet:.{stellen}f}".rstrip("0").rstrip(".")
    return text.replace(".", ",")


HILFE = """
TASCHENRECHNER

  Rechenzeichen   + - * /   // ganzzahlig   % Rest   ** oder ^ hoch
  Klammern        ( ) beliebig tief
  Dezimaltrennung Komma oder Punkt: 3,5 ist dasselbe wie 3.5
  Mehrere Werte   mit Semikolon trennen: runden(3,14159; 2)

  Funktionen      wurzel betrag runden ganz ln log exp fak
                  min max summe
                  sin cos tan asin acos atan      (in Grad)
                  proz aufschlag abschlag imhundert

  Kaufmaennisch   proz(290; 20)        20 Prozent von 290
                  aufschlag(290; 20)   290 plus 20 Prozent
                  abschlag(290; 15)    290 minus 15 Prozent
                  imhundert(417,60; 3) Grundwert, wenn 3 Prozent abgehen

  Konstanten      pi  e
  Letztes Ergebnis    ans
  Eigene Variablen    preis = 290      danach ueberall nutzbar

  Befehle         hilfe   vars   loeschen   ende
"""


def zeige_fehler(eingabe, fehler):
    """Schreibt den Fehler hin und zeigt mit ^ auf die Stelle."""
    if fehler.stelle is not None and 0 <= fehler.stelle <= len(eingabe):
        print("  " + eingabe)
        print("  " + " " * fehler.stelle + "^")
    print("  " + fehler.text)


def schleife():
    variablen = {}
    print("Taschenrechner. 'hilfe' zeigt alles, 'ende' beendet.")
    while True:
        try:
            eingabe = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not eingabe:
            continue

        befehl = eingabe.lower()
        if befehl in ("ende", "exit", "quit", "q"):
            return 0
        if befehl in ("hilfe", "h", "?"):
            print(HILFE)
            continue
        if befehl in ("vars", "variablen"):
            if not variablen:
                print("  Noch keine Variablen gesetzt.")
            for name, wert in sorted(variablen.items()):
                print(f"  {name} = {formatieren(wert)}")
            continue
        if befehl in ("loeschen", "clear", "reset"):
            variablen.clear()
            print("  Alle Variablen geloescht.")
            continue

        # Zuweisung? 'name = ausdruck', aber nicht '==' oder '<='
        name = None
        rest = eingabe
        if "=" in eingabe:
            links, _, rechts = eingabe.partition("=")
            kopf = links.strip().lower()
            if kopf.isidentifier() and not rechts.startswith("="):
                if kopf in FUNKTIONEN or kopf in KONSTANTEN or kopf == "ans":
                    print(f"  '{kopf}' ist belegt und kann keine Variable sein.")
                    continue
                name, rest = kopf, rechts

        try:
            ergebnis = rechnen(rest, variablen)
        except RechenFehler as fehler:
            zeige_fehler(rest, fehler)
            continue
        except RecursionError:
            print("  Der Ausdruck ist zu tief verschachtelt.")
            continue

        variablen["ans"] = ergebnis
        if name:
            variablen[name] = ergebnis
            print(f"  {name} = {formatieren(ergebnis)}")
        else:
            print(f"  = {formatieren(ergebnis)}")


def main(argumente):
    if argumente:
        ausdruck = " ".join(argumente)
        try:
            print(formatieren(rechnen(ausdruck)))
        except RechenFehler as fehler:
            zeige_fehler(ausdruck, fehler)
            return 1
        return 0
    return schleife()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
