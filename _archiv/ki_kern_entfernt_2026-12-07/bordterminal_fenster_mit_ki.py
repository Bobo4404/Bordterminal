"""Bordterminal im eigenen Fenster (pygame-ce).

Starten:   python bordterminal_fenster.py
Beenden:   'q' eingeben oder das Fenster schließen (dann wird 'q' geschickt)
Mausrad:   im Verlauf zurückblättern
F11:       Vollbild an/aus

So funktioniert es:
  bordterminal.py bleibt UNVERÄNDERT. Es wird als Modul geladen und läuft in
  einem eigenen Thread. Nur drei seiner Funktionen werden ausgetauscht:
    schreibe()      -> Text geht an die Terminal-Nachbildung statt an die Konsole
    taste_bereit()  -> fragt die Tasten-Warteschlange des Fensters
    taste_lesen()   -> holt die nächste Taste aus dieser Warteschlange
  Das Fenster selbst (Hauptthread) zeichnet 30-mal pro Sekunde den Bildschirm
  und legt Tastendrücke in die Warteschlange.
"""
import os
import queue
import sys
import threading
import time

import pygame

try:
    import numpy as np       # für die Wölbung; ohne numpy gibt es nur Leuchten und Scanlines
except ImportError:
    np = None

ORDNER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ORDNER)

# ---------------------------------------------------------------------------
# Einstellungen
# ---------------------------------------------------------------------------
SPALTEN, ZEILEN = 82, 40           # Größe des Terminals in Zeichen (Bordterminal ist 78 breit)
SCHRIFT = "consolas"               # Monospace-Schrift mit Rahmenzeichen
VERLAUF_MAX = 2000                 # so viele alte Zeilen bleiben zum Zurückblättern
STANDARD_VG = (190, 190, 190)      # Vordergrund ohne Farbcode
STANDARD_HG = (12, 12, 12)         # Hintergrund ohne Farbcode
BILDRATE = 60

# Röhrenbildschirm. Ein/aus folgt 'crt an' / 'crt aus' im Bordterminal, F10 schaltet zusätzlich.
WOELBUNG = 9.0          # kleiner = stärker gewölbt (3 sehr stark, 8 kaum)
LEUCHTEN = 0.55         # Nachleuchten der Phosphorschicht, 0 = aus
SCANLINE_STAERKE = 0.30 # wie dunkel jede zweite Pixelzeile ist
VIGNETTE = 0.45         # Abdunklung zu den Rändern
FLIMMERN = 0.025        # leichtes Helligkeitszittern

# Monitorgehäuse rund um die Röhre (rein optisch, ändert nichts am Bordterminal)
GEHAEUSE = True                    # False = Fenster wie früher, nur die Röhre
RAHMEN_SEITE = 30                  # Gehäusebreite links/rechts/oben in Pixeln
RAHMEN_UNTEN = 62                  # unten mehr Platz für die Statusleiste
ECKE = 30                          # Rundung der Glaskante
GEHAEUSE_OBEN = (62, 59, 53)       # Gehäusefarbe oben (Verlauf nach unten)
GEHAEUSE_UNTEN = (34, 32, 29)
BESCHRIFTUNG = (168, 160, 142)     # eingeprägte Schrift auf dem Gehäuse
UHR_FARBE = (255, 176, 64)         # bernsteinfarbene Anzeige

# ---------------------------------------------------------------------------
# Farben: die 16 Grundfarben und die 256er-Palette, wie sie Terminals nutzen
# ---------------------------------------------------------------------------
GRUNDFARBEN = [
    (12, 12, 12), (197, 15, 31), (19, 161, 14), (193, 156, 0),
    (0, 55, 218), (136, 23, 152), (58, 150, 221), (204, 204, 204),
    (118, 118, 118), (231, 72, 86), (22, 198, 12), (249, 241, 165),
    (59, 120, 255), (180, 0, 158), (97, 214, 214), (242, 242, 242),
]


def farbe_256(n: int) -> tuple:
    if n < 16:
        return GRUNDFARBEN[n]
    if n < 232:
        n -= 16
        stufen = [0, 95, 135, 175, 215, 255]
        return stufen[n // 36], stufen[(n // 6) % 6], stufen[n % 6]
    grau = 8 + (n - 232) * 10
    return grau, grau, grau


# ---------------------------------------------------------------------------
# Terminal-Nachbildung: versteht die Steuerzeichen, die bordterminal.py nutzt
# ---------------------------------------------------------------------------
class Zelle:
    __slots__ = ("z", "vg", "hg", "fett", "dunkel", "invers", "blinken", "durch")

    def __init__(self, z=" ", vg=None, hg=None, fett=False, dunkel=False,
                 invers=False, blinken=False, durch=False):
        self.z, self.vg, self.hg = z, vg, hg
        self.fett, self.dunkel, self.invers = fett, dunkel, invers
        self.blinken, self.durch = blinken, durch


class Terminal:
    def __init__(self, spalten: int, zeilen: int):
        self.sp, self.ze = spalten, zeilen
        self.sperre = threading.RLock()
        self.attribute_zuruecksetzen()
        self.bild = [self.leere_zeile() for _ in range(zeilen)]
        self.verlauf: list[list[Zelle]] = []
        self.cx = self.cy = 0
        self.cursor_sichtbar = True
        self.esc = ""              # angefangene Escape-Sequenz
        self.geaendert = True

    # --- Hilfen ----------------------------------------------------------
    def attribute_zuruecksetzen(self):
        self.vg = self.hg = None
        self.fett = self.dunkel = self.invers = self.blinken = self.durch = False

    def leere_zelle(self):
        return Zelle(" ", None, self.hg)

    def leere_zeile(self):
        return [self.leere_zelle() for _ in range(self.sp)]

    def zeilenvorschub(self):
        if self.cy < self.ze - 1:
            self.cy += 1
        else:
            self.verlauf.append(self.bild.pop(0))
            if len(self.verlauf) > VERLAUF_MAX:
                del self.verlauf[0]
            self.bild.append(self.leere_zeile())

    # --- Eingang: alles, was bordterminal.py "schreibt" -------------------
    def schreiben(self, text: str):
        with self.sperre:
            for z in text:
                if self.esc:
                    self.esc += z
                    if len(self.esc) == 2 and z != "[":
                        self.esc = ""              # unbekannte Sequenz verwerfen
                    elif len(self.esc) > 2 and ("@" <= z <= "~"):
                        self.sequenz(self.esc[2:-1], z)
                        self.esc = ""
                    continue
                if z == "\x1b":
                    self.esc = z
                elif z == "\n":
                    self.cx = 0
                    self.zeilenvorschub()
                elif z == "\r":
                    self.cx = 0
                elif z == "\b":
                    self.cx = max(0, self.cx - 1)
                elif z == "\t":
                    self.cx = min(self.sp - 1, (self.cx // 8 + 1) * 8)
                elif z == "\a":
                    pass
                elif z >= " ":
                    if self.cx >= self.sp:         # automatischer Umbruch
                        self.cx = 0
                        self.zeilenvorschub()
                    self.bild[self.cy][self.cx] = Zelle(
                        z, self.vg, self.hg, self.fett, self.dunkel,
                        self.invers, self.blinken, self.durch)
                    self.cx += 1
            self.geaendert = True

    def sequenz(self, param: str, befehl: str):
        privat = param.startswith("?")
        werte = [int(p) if p.isdigit() else 0 for p in param.lstrip("?").split(";")] if param.lstrip("?") else []
        n = werte[0] if werte and werte[0] > 0 else 1
        if befehl == "m":
            self.sgr(werte or [0])
        elif befehl == "K":                        # Zeile ab Cursor löschen
            modus = werte[0] if werte else 0
            bereich = range(self.cx, self.sp) if modus == 0 else (
                range(0, self.cx + 1) if modus == 1 else range(self.sp))
            for x in bereich:
                if x < self.sp:
                    self.bild[self.cy][x] = self.leere_zelle()
        elif befehl == "J":                        # Bildschirm löschen
            modus = werte[0] if werte else 0
            if modus == 0:
                for x in range(self.cx, self.sp):
                    self.bild[self.cy][x] = self.leere_zelle()
                for y in range(self.cy + 1, self.ze):
                    self.bild[y] = self.leere_zeile()
            elif modus == 1:
                for y in range(self.cy):
                    self.bild[y] = self.leere_zeile()
            else:
                self.bild = [self.leere_zeile() for _ in range(self.ze)]
        elif befehl in ("H", "f"):                 # Cursor an Position
            zeile = werte[0] if len(werte) > 0 and werte[0] else 1
            spalte = werte[1] if len(werte) > 1 and werte[1] else 1
            self.cy = min(self.ze, max(1, zeile)) - 1
            self.cx = min(self.sp, max(1, spalte)) - 1
        elif befehl == "A":
            self.cy = max(0, self.cy - n)
        elif befehl == "B":
            self.cy = min(self.ze - 1, self.cy + n)
        elif befehl == "C":
            self.cx = min(self.sp - 1, self.cx + n)
        elif befehl == "D":
            self.cx = max(0, self.cx - n)
        elif befehl == "G":
            self.cx = min(self.sp, n) - 1
        elif privat and befehl in ("h", "l") and 25 in werte:
            self.cursor_sichtbar = befehl == "h"

    def sgr(self, werte: list):
        i = 0
        while i < len(werte):
            w = werte[i]
            if w == 0:
                self.attribute_zuruecksetzen()
            elif w == 1:
                self.fett = True
            elif w == 2:
                self.dunkel = True
            elif w == 5:
                self.blinken = True
            elif w == 7:
                self.invers = True
            elif w == 9:
                self.durch = True
            elif w == 22:
                self.fett = self.dunkel = False
            elif w == 25:
                self.blinken = False
            elif w == 27:
                self.invers = False
            elif w == 29:
                self.durch = False
            elif 30 <= w <= 37:
                self.vg = GRUNDFARBEN[w - 30]
            elif 90 <= w <= 97:
                self.vg = GRUNDFARBEN[w - 90 + 8]
            elif 40 <= w <= 47:
                self.hg = GRUNDFARBEN[w - 40]
            elif 100 <= w <= 107:
                self.hg = GRUNDFARBEN[w - 100 + 8]
            elif w == 39:
                self.vg = None
            elif w == 49:
                self.hg = None
            elif w in (38, 48) and i + 1 < len(werte):
                if werte[i + 1] == 5 and i + 2 < len(werte):
                    farbe = farbe_256(werte[i + 2])
                    i += 2
                elif werte[i + 1] == 2 and i + 4 < len(werte):
                    farbe = tuple(werte[i + 2:i + 5])
                    i += 4
                else:
                    farbe = None
                if w == 38:
                    self.vg = farbe
                else:
                    self.hg = farbe
            i += 1


# ---------------------------------------------------------------------------
# Tasten: das Fenster legt sie ab, bordterminal.py holt sie ab
# ---------------------------------------------------------------------------
tasten: "queue.Queue[str]" = queue.Queue()


def taste_bereit() -> bool:
    return not tasten.empty()


def taste_lesen() -> str:
    return tasten.get()           # wartet, bis eine Taste da ist


# ---------------------------------------------------------------------------
# Fenster
# ---------------------------------------------------------------------------
def schrift_laden(groesse: int):
    normal = pygame.font.SysFont(SCHRIFT, groesse)
    fett = pygame.font.SysFont(SCHRIFT, groesse, bold=True)
    return normal, fett


def passende_groesse() -> int:
    """Größte Schriftgröße, bei der das Fenster noch auf den Bildschirm passt."""
    info = pygame.display.Info()
    for g in range(24, 9, -1):
        f = pygame.font.SysFont(SCHRIFT, g)
        b, h = f.size("M")
        extra_b = 2 * RAHMEN_SEITE if GEHAEUSE else 0
        extra_h = RAHMEN_SEITE + RAHMEN_UNTEN if GEHAEUSE else 0
        if (SPALTEN * b + 40 + extra_b <= info.current_w * 0.95
                and ZEILEN * h + 40 + extra_h <= info.current_h * 0.88):
            return g
    return 10


class Roehre:
    """Lässt das fertige Bild wie auf einem Röhrenmonitor aussehen.

    Reihenfolge pro Bild, alles auf dem noch flachen Bild:
      Leuchten (verschwommene Kopie dazuaddieren), Scanlines, Vignette, Flimmern.
    Diese Schritte sind schnelle pygame-Operationen in C. Zum Schluss verbiegt
    numpy das Bild zur Wölbung: jeder Fensterpunkt holt sich laut einer
    vorberechneten Tabelle "seinen" Punkt aus dem flachen Bild.
    """

    def __init__(self, groesse):
        self.groesse = w, h = groesse
        self.scan = pygame.Surface(groesse, pygame.SRCALPHA)
        for y in range(0, h, 2):
            pygame.draw.line(self.scan, (0, 0, 0, int(255 * SCANLINE_STAERKE)), (0, y), (w, y))
        self.klein = (max(1, w // 4), max(1, h // 4))

        # Vignette im flachen Bild: Mitte hell, Ränder dunkler, ganz außen schwarz
        self.vignette = pygame.Surface(groesse).convert()
        self.tabelle = None
        if np is None:
            self.vignette.fill((255, 255, 255))
            return
        u = np.linspace(-1, 1, w, dtype=np.float32)[:, None]   # Spalten, -1 links .. 1 rechts
        v = np.linspace(-1, 1, h, dtype=np.float32)[None, :]   # Zeilen,  -1 oben  .. 1 unten
        r2 = u ** 2 + v ** 2
        kante = np.clip((1 - np.maximum(np.abs(u), np.abs(v))) * 30, 0, 1)
        hell = np.clip((1 - VIGNETTE * r2 / 2) * kante * 255, 0, 255).astype(np.uint8)
        pygame.surfarray.blit_array(self.vignette, np.repeat(hell[:, :, None], 3, axis=2))

        # Wölbung: für jeden Fensterpunkt, von welchem Punkt des flachen Bildes er kommt
        k = 4 / WOELBUNG ** 2
        su = u + u * v ** 2 * k
        sv = v + v * u ** 2 * k
        ausserhalb = (np.abs(su) > 1) | (np.abs(sv) > 1)
        sx = np.clip(((su + 1) / 2 * (w - 1)).round().astype(np.int64), 0, w - 1)
        sy = np.clip(((sv + 1) / 2 * (h - 1)).round().astype(np.int64), 0, h - 1)
        tabelle = sx * h + sy
        tabelle[ausserhalb] = 0          # Punkt (0,0) ist dank Vignette immer schwarz
        self.tabelle = tabelle.ravel()

    def anwenden(self, leinwand: pygame.Surface, fenster: pygame.Surface, flackern: float = 1.0):
        if LEUCHTEN > 0:
            glimm = pygame.transform.smoothscale(leinwand, self.klein)
            glimm = pygame.transform.smoothscale(glimm, self.groesse)
            stufe = int(255 * LEUCHTEN)
            glimm.fill((stufe, stufe, stufe), special_flags=pygame.BLEND_RGB_MULT)
            leinwand.blit(glimm, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
        leinwand.blit(self.scan, (0, 0))
        leinwand.blit(self.vignette, (0, 0), special_flags=pygame.BLEND_RGB_MULT)
        if flackern < 1:
            f = int(255 * flackern)
            leinwand.fill((f, f, f), special_flags=pygame.BLEND_RGB_MULT)
        if self.tabelle is None:
            fenster.blit(leinwand, (0, 0))
            return
        w, h = self.groesse
        pixel = pygame.surfarray.pixels2d(leinwand)        # ein Ganzzahlwert je Pixel, keine Kopie
        gebogen = np.take(pixel.reshape(w * h), self.tabelle).reshape(w, h)
        del pixel                                          # Sperre auf der Leinwand lösen
        pygame.surfarray.blit_array(fenster, gebogen)


class Gehaeuse:
    """Zeichnet ein Monitorgehäuse um die Röhre: Kunststoffrahmen mit Glaskante,
    Spiegelung auf dem Glas und eine Statusleiste mit Uhr und Kontrolllämpchen.

    Alles Feste wird einmal beim Start vorberechnet. Pro Bild kommen nur die
    Röhre, die Glasüberlagerung und die Statusleiste (Uhr, Lämpchen) dazu.
    """

    LAEMPCHEN = [                      # Name, Farbe wenn an (von rechts nach links)
        ("VERLAUF", (255, 176, 64)),
        ("CRT", (110, 255, 140)),
        ("E/A", (255, 176, 64)),
        ("NETZ", (110, 255, 140)),
    ]

    def __init__(self, schirm_groesse, schiff: str):
        sw, sh = schirm_groesse
        r = RAHMEN_SEITE
        self.pos = (r, r)
        self.groesse = w, h = (sw + 2 * r, sh + r + RAHMEN_UNTEN)
        schirm = pygame.Rect(r, r, sw, sh)

        # --- Gehäuse: Farbverlauf, Kanten, Vertiefung ums Glas, Schrauben ---
        hinten = pygame.Surface(self.groesse).convert()
        for y in range(h):
            t = y / max(1, h - 1)
            farbe = tuple(int(a + (b - a) * t) for a, b in zip(GEHAEUSE_OBEN, GEHAEUSE_UNTEN))
            pygame.draw.line(hinten, farbe, (0, y), (w, y))
        pygame.draw.line(hinten, (98, 94, 86), (0, 0), (w - 1, 0), 2)
        pygame.draw.line(hinten, (86, 82, 74), (0, 0), (0, h - 1), 2)
        pygame.draw.line(hinten, (16, 15, 13), (0, h - 2), (w - 1, h - 2), 2)
        pygame.draw.line(hinten, (20, 19, 17), (w - 2, 0), (w - 2, h - 1), 2)
        pygame.draw.rect(hinten, (82, 78, 70), schirm.inflate(24, 24).move(1, 1), border_radius=ECKE + 12)
        pygame.draw.rect(hinten, (22, 21, 19), schirm.inflate(20, 20), border_radius=ECKE + 10)
        pygame.draw.rect(hinten, (8, 8, 7), schirm.inflate(8, 8), border_radius=ECKE + 4)
        for x, y in ((11, 11), (w - 12, 11), (11, h - 12), (w - 12, h - 12)):
            pygame.draw.circle(hinten, (20, 19, 17), (x + 1, y + 1), 5)
            pygame.draw.circle(hinten, (96, 92, 84), (x, y), 4)
            pygame.draw.line(hinten, (36, 34, 31), (x - 3, y + 1), (x + 3, y - 1), 2)

        # --- Statusleiste: Beschriftung links, Uhr Mitte, Lämpchen rechts ---
        oben = r + sh + 12
        mitte = oben + (h - oben) // 2
        gross = pygame.font.SysFont(SCHRIFT, 14, bold=True)
        klein = pygame.font.SysFont(SCHRIFT, 11, bold=True)
        self.uhr_schrift = pygame.font.SysFont(SCHRIFT, 19, bold=True)

        def praegen(text, schrift, x, y, farbe=BESCHRIFTUNG):
            hinten.blit(schrift.render(text, True, (12, 11, 10)), (x + 1, y + 1))
            hinten.blit(schrift.render(text, True, farbe), (x, y))

        praegen("W E Y L A N D - Y U T A N I", gross, r + 4, mitte - 16)
        unterzeile = "MU/TH/UR 6000" + (f"  ·  {schiff}" if schiff else "")
        praegen(unterzeile, klein, r + 4, mitte + 3, tuple(c * 3 // 4 for c in BESCHRIFTUNG))

        uw, uh = self.uhr_schrift.size("0000-00-00  00:00:00")
        self.uhr_rect = pygame.Rect(0, 0, uw + 22, uh + 8)
        self.uhr_rect.center = (w // 2, mitte)
        pygame.draw.rect(hinten, (88, 84, 76), self.uhr_rect.inflate(4, 4).move(1, 1), border_radius=5)
        pygame.draw.rect(hinten, (14, 13, 12), self.uhr_rect.inflate(4, 4), border_radius=5)
        pygame.draw.rect(hinten, (24, 14, 6), self.uhr_rect, border_radius=4)

        self.lampen = []
        x = w - r - 22
        for name, farbe in self.LAEMPCHEN:
            lx, ly = x, mitte - 8
            pygame.draw.circle(hinten, (90, 86, 78), (lx + 1, ly + 1), 8)
            pygame.draw.circle(hinten, (14, 13, 12), (lx, ly), 8)
            schrift_b = klein.size(name)[0]
            praegen(name, klein, lx - schrift_b // 2, mitte + 4)
            self.lampen.append((name, (lx, ly), farbe, self._schein(farbe)))
            x -= max(56, schrift_b + 22)
        self.hinten = hinten

        # --- Glas: abgerundete Ecken, Innenschatten, schwache Spiegelung ----
        self.glas = pygame.Surface((sw, sh), pygame.SRCALPHA)
        if np is None:
            self.glas.fill((8, 8, 7, 255))
            pygame.draw.rect(self.glas, (0, 0, 0, 0), self.glas.get_rect(), border_radius=ECKE)
            return
        px = np.arange(sw, dtype=np.float32)[:, None] + 0.5 - sw / 2
        py = np.arange(sh, dtype=np.float32)[None, :] + 0.5 - sh / 2
        qx = np.abs(px) - (sw / 2 - ECKE)
        qy = np.abs(py) - (sh / 2 - ECKE)
        abstand = (np.sqrt(np.maximum(qx, 0) ** 2 + np.maximum(qy, 0) ** 2)
                   + np.minimum(np.maximum(qx, qy), 0) - ECKE)       # < 0 = auf dem Glas
        ecke = np.clip(abstand + 1, 0, 1)
        schatten = np.clip(1 + abstand / 16, 0, 1) ** 2 * 0.6
        dunkel = np.maximum(ecke, schatten)
        s = (px / sw + 0.5) + (py / sh + 0.5) * 1.4                      # 0 oben links .. 2.4 unten rechts
        glanz = (np.clip(1 - s / 0.85, 0, 1) ** 1.6 * 0.09) * (1 - ecke)
        deckung = dunkel + glanz * (1 - dunkel)
        hell = np.where(deckung > 0, 255 * glanz * (1 - dunkel) / np.maximum(deckung, 1e-6), 0)
        rgb = np.repeat(np.clip(hell, 0, 255).astype(np.uint8)[:, :, None], 3, axis=2)
        pygame.surfarray.pixels3d(self.glas)[:] = rgb
        pygame.surfarray.pixels_alpha(self.glas)[:] = np.clip(deckung * 255, 0, 255).astype(np.uint8)

    @staticmethod
    def _schein(farbe):
        """Weicher Lichthof um ein leuchtendes Lämpchen."""
        schein = pygame.Surface((32, 32), pygame.SRCALPHA)
        for rad in range(15, 5, -1):
            a = int(70 * (1 - (rad - 5) / 10) ** 2)
            pygame.draw.circle(schein, (*farbe, a), (16, 16), rad)
        return schein

    def zeichnen(self, fenster, schirm, zustand: dict):
        fenster.blit(self.hinten, (0, 0))
        fenster.blit(schirm, self.pos)
        fenster.blit(self.glas, self.pos)
        uhr = self.uhr_schrift.render(time.strftime("%Y-%m-%d  %H:%M:%S"), True, UHR_FARBE)
        fenster.blit(uhr, uhr.get_rect(center=self.uhr_rect.center))
        for name, (lx, ly), farbe, schein in self.lampen:
            if zustand.get(name):
                fenster.blit(schein, (lx - 16, ly - 16))
                pygame.draw.circle(fenster, farbe, (lx, ly), 6)
                pygame.draw.circle(fenster, (255, 255, 230), (lx - 2, ly - 2), 2)
            else:
                pygame.draw.circle(fenster, tuple(c // 6 for c in farbe), (lx, ly), 6)
                pygame.draw.circle(fenster, (70, 66, 60), (lx - 2, ly - 2), 1)


def main() -> None:
    pygame.init()
    pygame.key.set_repeat(400, 35)
    pygame.display.set_caption("Bordterminal – MU/TH/UR 6000")
    schriften = schrift_laden(passende_groesse())
    zb, zh = schriften[0].size("M")
    rand = 34                              # Platz, damit die Wölbung keinen Text abschneidet
    groesse = (SPALTEN * zb + 2 * rand, ZEILEN * zh + 2 * rand)   # Größe der Röhre
    if GEHAEUSE:
        fenster = pygame.display.set_mode((groesse[0] + 2 * RAHMEN_SEITE,
                                           groesse[1] + RAHMEN_SEITE + RAHMEN_UNTEN))
        schirm = pygame.Surface(groesse).convert()   # die Röhre, kommt dann ins Gehäuse
    else:
        fenster = pygame.display.set_mode(groesse)
        schirm = fenster
    leinwand = pygame.Surface(groesse).convert()   # hier wird zuerst flach gezeichnet
    roehre = Roehre(groesse)
    roehre_erzwungen_aus = False           # F10
    vollbild = False
    uhr = pygame.time.Clock()

    term = Terminal(SPALTEN, ZEILEN)

    # --- bordterminal.py laden und seine Ein-/Ausgabe umlenken -----------
    import bordterminal as bt
    bt.schreibe = term.schreiben
    bt.taste_bereit = taste_bereit
    bt.taste_lesen = taste_lesen
    try:                                    # KI-Kern (lokales Sprachmodell), falls vorhanden
        import muthur_ki
        muthur_ki.einhaengen(bt)
    except ImportError:
        pass
    gehaeuse = Gehaeuse(groesse, getattr(bt, "SCHIFF_NAME", "")) if GEHAEUSE else None
    letzte_ausgabe = 0.0                    # für das Lämpchen E/A

    fertig = threading.Event()

    def bordterminal_laufen():
        try:
            bt.main()
        except (EOFError, KeyboardInterrupt, SystemExit):
            pass
        except Exception as fehler:            # Absturz sichtbar machen statt still sterben
            import traceback
            term.schreiben("\x1b[0m\x1b[91m\n\n--- FEHLER IM BORDTERMINAL ---\n")
            term.schreiben(traceback.format_exc().replace("\n", "\r\n"))
            term.schreiben("\nFenster schließen zum Beenden.\x1b[0m\n")
            fehler_aufgetreten.set()
        finally:
            fertig.set()

    fehler_aufgetreten = threading.Event()
    faden = threading.Thread(target=bordterminal_laufen, daemon=True)
    faden.start()

    glyphen: dict = {}

    def glyph(z, vg, hg, fett):
        schluessel = (z, vg, hg, fett)
        g = glyphen.get(schluessel)
        if g is None:
            g = schriften[1 if fett else 0].render(z, True, vg, hg).convert()
            if g.get_size() != (zb, zh):            # breite Zeichen auf Zellbreite bringen
                g = pygame.transform.smoothscale(g, (zb, zh))
            if len(glyphen) > 20000:
                glyphen.clear()
            glyphen[schluessel] = g
        return g

    def zellfarben(c: Zelle):
        vg = c.vg or STANDARD_VG
        hg = c.hg or STANDARD_HG
        if c.dunkel:
            vg = tuple(v * 6 // 10 for v in vg)
        if c.invers:
            vg, hg = hg, vg
        return vg, hg

    blaettern = 0          # wie viele Zeilen zurückgeblättert
    beenden_seit = None
    selbsttest = os.environ.get("BT_SELBSTTEST")
    start = time.monotonic()
    laeuft = True

    while laeuft:
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                if fertig.is_set() or beenden_seit:
                    laeuft = False
                else:
                    # sauber beenden: Eingabezeile leeren, dann 'q' schicken
                    for _ in range(120):
                        tasten.put("\x08")
                    for z in "q\r":
                        tasten.put(z)
                    beenden_seit = time.monotonic()
            elif ev.type == pygame.TEXTINPUT:
                for z in ev.text:
                    tasten.put(z)
                blaettern = 0
            elif ev.type == pygame.KEYDOWN:
                if ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                    tasten.put("\r")
                    blaettern = 0
                elif ev.key == pygame.K_BACKSPACE:
                    tasten.put("\x08")
                elif ev.key == pygame.K_c and ev.mod & pygame.KMOD_CTRL:
                    tasten.put("\x03")
                elif ev.key == pygame.K_F10:
                    roehre_erzwungen_aus = not roehre_erzwungen_aus
                elif ev.key == pygame.K_F11:
                    vollbild = not vollbild
                    pygame.display.toggle_fullscreen()
                elif ev.key == pygame.K_PAGEUP:
                    blaettern += ZEILEN // 2
                elif ev.key == pygame.K_PAGEDOWN:
                    blaettern = max(0, blaettern - ZEILEN // 2)
            elif ev.type == pygame.MOUSEWHEEL:
                blaettern = max(0, blaettern + ev.y * 3)

        if fertig.is_set() and not fehler_aufgetreten.is_set():
            laeuft = False                      # 'q' wurde ausgeführt
        if beenden_seit and time.monotonic() - beenden_seit > 4:
            laeuft = False                      # kam nicht durch: trotzdem schließen
        if selbsttest:                          # nur für automatische Tests
            vergangen = time.monotonic() - start
            eingabe = os.environ.get("BT_EINGABE")
            if eingabe and vergangen > float(selbsttest) / 2 and not getattr(main, "getippt", False):
                for z in eingabe.replace("\\r", "\r"):
                    tasten.put(z)
                main.getippt = True
            if vergangen > float(selbsttest):
                if os.environ.get("BT_BILD"):
                    pygame.image.save(fenster, os.environ["BT_BILD"])
                laeuft = False

        # --- zeichnen ----------------------------------------------------
        blink_an = (pygame.time.get_ticks() // 500) % 2 == 0
        # Nur kurz sperren und eine Kopie ziehen. So muss das Bordterminal nicht
        # warten, bis gezeichnet ist, und seine schnellen Effekte bleiben im Takt.
        with term.sperre:
            blaettern = min(blaettern, len(term.verlauf))
            if blaettern:
                zeilen = [list(z) for z in (term.verlauf[len(term.verlauf) - blaettern:] + term.bild)[:ZEILEN]]
            else:
                zeilen = [list(z) for z in term.bild]
            cx, cy, cursor_an = term.cx, term.cy, term.cursor_sichtbar
            # Grundfarbe = Hintergrund oben links (das Farbthema des Bordterminals)
            grund = zeilen[0][0].hg or STANDARD_HG
            if term.geaendert:                  # nur fürs Lämpchen E/A
                letzte_ausgabe = time.monotonic()
                term.geaendert = False
        leinwand.fill(grund)
        for y, zeile in enumerate(zeilen):
            py = rand + y * zh
            for x, c in enumerate(zeile):
                vg, hg = zellfarben(c)
                zeichen = c.z if not (c.blinken and not blink_an) else " "
                if zeichen == " " and hg == grund:
                    continue
                px = rand + x * zb
                leinwand.blit(glyph(zeichen, vg, hg, c.fett), (px, py))
                if c.durch:
                    pygame.draw.line(leinwand, vg, (px, py + zh // 2), (px + zb, py + zh // 2))
        if not blaettern and cursor_an and blink_an and cx < SPALTEN:
            pygame.draw.rect(leinwand, STANDARD_VG, (rand + cx * zb, rand + cy * zh + zh - 3, zb, 3))
        if blaettern:
            hinweis = schriften[0].render(f" VERLAUF -{blaettern} ", True, STANDARD_HG, STANDARD_VG)
            leinwand.blit(hinweis, (groesse[0] - hinweis.get_width() - rand, rand // 2))

        crt_an = bool(getattr(bt, "SYSTEM", {}).get("crt", True)) and not roehre_erzwungen_aus
        if crt_an:
            import random
            roehre.anwenden(leinwand, schirm, 1.0 - random.random() * FLIMMERN)
        else:
            schirm.blit(leinwand, (0, 0))
        if gehaeuse:
            gehaeuse.zeichnen(fenster, schirm, {
                "NETZ": True,
                "E/A": time.monotonic() - letzte_ausgabe < 0.15,
                "CRT": crt_an,
                "VERLAUF": bool(blaettern),
            })
        pygame.display.flip()
        if selbsttest and os.environ.get("BT_FRAMES"):   # nur für automatische Tests
            bild_nr = getattr(main, "bild_nr", 0)
            main.bild_nr = bild_nr + 1
            if bild_nr < 200:
                pygame.image.save(fenster, os.path.join(os.environ["BT_FRAMES"], f"f{bild_nr:03d}.png"))
        uhr.tick(BILDRATE)
        if os.environ.get("BT_FPS") and selbsttest:      # nur für automatische Tests
            main.fps = getattr(main, "fps", []) + [uhr.get_fps()]
    if os.environ.get("BT_FPS") and getattr(main, "fps", None):
        werte = main.fps[len(main.fps) // 2:]
        print(f"FPS: {sum(werte) / len(werte):.1f}", flush=True)

    pygame.quit()
    os._exit(0)     # beendet auch den Bordterminal-Thread, falls er noch wartet


if __name__ == "__main__":
    main()
