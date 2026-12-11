"""KI-Kern für das Bordterminal: freie Gespräche mit einem lokalen Sprachmodell.

Voraussetzung: Ollama läuft (https://ollama.com) und das Modell ist geladen:
    ollama pull llama3.2:3b

Was passiert:
  '@m <irgendwas>' oder '@a ...' usw. geht wie bisher zuerst an die Story-Dialoge
  und die festen Themen (hallo, danke, report ...). Passt nichts davon, antwortet
  das Sprachmodell - in der Rolle der angesprochenen Figur.

  Das Modell bekommt dazu:
    1. Persona    aus dialoge/partner_<name>.txt (erste Kommentarzeile + Beispielsätze)
    2. Bibliothek die passendsten Abschnitte aus deinen Texten (Stichwortsuche, BM25)
    3. Lage       offene Aufträge, Überfälliges, Uhrzeit, Schiff
    4. Gedächtnis die letzten Wortwechsel mit dieser Figur

  Läuft Ollama nicht, merkt man nichts: dann kommen die festen Antworten wie immer.

bordterminal.py wird nicht verändert. einhaengen(bt) tauscht zur Laufzeit nur
die Funktion ansprechen() gegen eine Version aus, die die KI zuerst fragt.
"""
import json
import math
import queue
import re
import threading
import time
import urllib.error
import urllib.request
from datetime import date, datetime
from pathlib import Path

# ---------------------------------------------------------------------------
# Einstellungen
# ---------------------------------------------------------------------------
OLLAMA_URL = "http://localhost:11434"
MODELL = "llama3.2:3b"          # anderes Modell: hier eintragen und 'ollama pull <name>'
MAX_WOERTER = 180               # Obergrenze der Antwortlänge (Tokens)
TEMPERATUR = 0.8                # 0 = nüchtern, 1 = fantasievoll
GEDAECHTNIS = 6                 # so viele Wortwechsel je Figur merkt sie sich
ABSCHNITTE = 4                  # so viele Bibliotheks-Abschnitte gehen mit
WARTEN_MAX = 120                # Sekunden, bis eine Antwort aufgegeben wird

ORDNER = Path(__file__).resolve().parent
DIALOG_ORDNER = ORDNER / "dialoge"         # Figuren, Geschichten, Durchsagen (mit Unterordnern)
WISSEN_ORDNER = ORDNER / "wissen"          # hier kannst du eigene Texte ablegen

ROLLEN = {   # Grundcharakter je Kanal, ergänzt durch die Kopfzeile der Partnerdatei
    "muthur": "Du bist MU/TH/UR 6000, der Zentralrechner des Raumfrachters {schiff}.",
    "wy": "Du bist die Zentrale des Konzerns Weyland-Yutani, die per Funk mit dem Schiff {schiff} spricht.",
    "ash": "Du bist Ash, Wissenschaftsoffizier an Bord der {schiff}.",
    "ripley": "Du bist Ripley, Offizierin an Bord der {schiff}.",
    "newt": "Du bist Newt, das jüngste Besatzungsmitglied der {schiff}.",
    "dave": "Du bist Dave Bowman, Besatzungsmitglied der {schiff}.",
}

REGELN = """Regeln:
- Antworte immer auf Deutsch, in 1 bis 3 kurzen Sätzen.
- Bleib in deiner Rolle. Erwähne nie, dass du ein Sprachmodell oder eine KI aus der echten Welt bist.
- Kein Markdown, keine Aufzählungen, keine Anführungszeichen um die ganze Antwort.
- Erfinde keine Aufträge, Termine oder Zahlen. Nutze nur, was unter LAGE steht.
- Du sprichst mit {anrede}. Sprich ihn so an, wie es deine Beispielsätze tun.
- Halte dich an Ton und Stil der Beispielsätze, aber wiederhole sie nie wörtlich.
  Formuliere jede Antwort neu und geh konkret auf die Frage ein."""


# ---------------------------------------------------------------------------
# Ollama: kleine HTTP-Hilfen, ohne Zusatzpakete
# ---------------------------------------------------------------------------
_status = {"zeit": 0.0, "ok": False, "grund": "noch nicht geprüft"}


def verfuegbar() -> bool:
    """Läuft Ollama und ist das Modell da? Ergebnis wird 30 Sekunden gemerkt."""
    if time.monotonic() - _status["zeit"] < 30:
        return _status["ok"]
    _status["zeit"] = time.monotonic()
    try:
        with urllib.request.urlopen(OLLAMA_URL + "/api/tags", timeout=2) as antwort:
            namen = [m.get("name", "") for m in json.load(antwort).get("models", [])]
    except (urllib.error.URLError, OSError, ValueError):
        _status.update(ok=False, grund="Ollama läuft nicht")
        return False
    basis = MODELL.split(":")[0]
    ok = any(n == MODELL or n.split(":")[0] == basis and ":" not in MODELL for n in namen)
    _status.update(ok=ok, grund="bereit" if ok else f"Modell {MODELL} fehlt ('ollama pull {MODELL}')")
    return ok


def status_text() -> str:
    verfuegbar()
    return f"KI-KERN {MODELL}: {_status['grund'].upper()}"


def _chat_stream(nachrichten: list, ausgang: "queue.Queue") -> None:
    """Läuft in einem eigenen Thread. Legt Textstücke in die Warteschlange, am Ende None."""
    daten = json.dumps({
        "model": MODELL, "messages": nachrichten, "stream": True, "keep_alive": "20m",
        "options": {"temperature": TEMPERATUR, "num_predict": MAX_WOERTER},
    }).encode("utf-8")
    anfrage = urllib.request.Request(OLLAMA_URL + "/api/chat", data=daten,
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(anfrage, timeout=WARTEN_MAX) as antwort:
            for zeile in antwort:
                if not zeile.strip():
                    continue
                stueck = json.loads(zeile)
                text = stueck.get("message", {}).get("content", "")
                if text:
                    ausgang.put(text)
                if stueck.get("done"):
                    break
    except (urllib.error.URLError, OSError, ValueError) as fehler:
        ausgang.put(fehler)
    ausgang.put(None)


# ---------------------------------------------------------------------------
# Bibliothek: deine Texte, zerlegt in Abschnitte, durchsucht mit BM25
# ---------------------------------------------------------------------------
STOPPWOERTER = set("""der die das und oder aber ich du er sie es wir ihr sie ein eine einer eines
einem einen nicht ist sind war waren bin bist hat haben hatte zu im in am an auf aus bei mit
nach von vor fuer für ueber über unter um wie was wer wo wann warum noch schon auch nur so dass
den dem des sich mir mich dir dich ihm ihn uns euch ihnen sein seine ihre ihr mein dein kein keine
wird werden wurde kann koennen können soll sollen muss muessen müssen ja nein doch mal hier da
dann denn wenn als bis""".split())


def _woerter(text: str) -> list:
    t = text.lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
    return [w for w in re.findall(r"[a-z0-9]{3,}", t) if w not in STOPPWOERTER]


class Bibliothek:
    def __init__(self):
        self.abschnitte: list[tuple[str, str]] = []     # (Quelle, Text)
        self.index: list[dict] = []
        self.df: dict = {}
        self.laenge_schnitt = 1.0
        self.geladen = False
        self.sperre = threading.Lock()

    def laden(self) -> None:
        with self.sperre:            # nur einmal laden, auch wenn zwei Threads gleichzeitig fragen
            if not self.geladen:
                self._laden()

    def _laden(self) -> None:
        dateien = []
        for ordner in (DIALOG_ORDNER, WISSEN_ORDNER):
            if ordner.is_dir():
                dateien += sorted(ordner.rglob("*.txt")) + sorted(ordner.rglob("*.md"))
        gesehen = set()
        for datei in dateien:
            # Unterstrich vor Datei oder Ordner heisst Notiz/Entwurf (wie im Bordterminal)
            teile = datei.relative_to(ORDNER).parts
            if any(t.startswith("_") for t in teile):
                continue
            try:
                text = datei.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if text in gesehen:          # gleiche Datei liegt doppelt (Hauptordner und dialoge/)
                continue
            gesehen.add(text)
            # Zeilen mit Platzhaltern wie {anrede} sind Vorlagen, keine Fakten
            text = "\n".join(z for z in text.splitlines() if not re.search(r"\{\w+\}", z))
            self._zerlegen(datei.stem, text)
        for _, text in self.abschnitte:
            zaehler: dict = {}
            for w in _woerter(text):
                zaehler[w] = zaehler.get(w, 0) + 1
            self.index.append(zaehler)
            for w in zaehler:
                self.df[w] = self.df.get(w, 0) + 1
        if self.index:
            self.laenge_schnitt = sum(sum(z.values()) for z in self.index) / len(self.index)
        self.geladen = True

    def _zerlegen(self, quelle: str, text: str, groesse: int = 700) -> None:
        """Absätze zu Abschnitten von etwa 'groesse' Zeichen zusammenfassen."""
        block = ""
        for absatz in re.split(r"\n\s*\n", text):
            absatz = absatz.strip()
            if not absatz:
                continue
            if len(block) + len(absatz) > groesse and block:
                self.abschnitte.append((quelle, block))
                block = ""
            block = f"{block}\n{absatz}".strip()
        if block:
            self.abschnitte.append((quelle, block))

    def suchen(self, frage: str, anzahl: int = ABSCHNITTE, bevorzugt: str = "") -> list:
        self.laden()
        n = len(self.index)
        if not n:
            return []
        begriffe = _woerter(frage)
        ergebnisse = []
        for i, zaehler in enumerate(self.index):
            laenge = sum(zaehler.values()) or 1
            punkte = 0.0
            for w in begriffe:
                tf = zaehler.get(w, 0)
                if not tf:
                    continue
                idf = math.log(1 + (n - self.df[w] + 0.5) / (self.df[w] + 0.5))
                punkte += idf * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * laenge / self.laenge_schnitt))
            if bevorzugt and bevorzugt in self.abschnitte[i][0]:
                punkte *= 1.3
            if punkte > 0:
                ergebnisse.append((punkte, i))
        ergebnisse.sort(reverse=True)
        return [self.abschnitte[i] for _, i in ergebnisse[:anzahl]]


BIBLIOTHEK = Bibliothek()
VERLAUF: dict = {}          # Kanal -> Liste von {"role", "content"}


# ---------------------------------------------------------------------------
# Anfrage zusammenbauen
# ---------------------------------------------------------------------------
def _persona(bt, partner: dict) -> tuple[str, list]:
    """Kopfzeile und Beispielsätze aus der Partnerdatei."""
    kanal = partner["partner"]
    datei = ORDNER / "dialoge" / f"partner_{kanal}.txt"
    beschreibung, beispiele = "", []
    try:
        for zeile in datei.read_text(encoding="utf-8", errors="replace").splitlines():
            z = zeile.strip()
            if z.startswith("#") and not beschreibung:
                beschreibung = z.lstrip("# ").strip()
            elif ":" in z and z.split(":", 1)[0].isupper() and z.split(":", 1)[0] not in ("PARTNER", "KUERZEL"):
                satz = z.split(":", 1)[1].strip()
                if "{" not in satz and len(satz) > 15:
                    beispiele.append(satz)
    except OSError:
        pass
    return beschreibung, beispiele[:12]


def _lage(bt, board, board_name: str) -> str:
    heute = date.today().isoformat()
    zeilen = [f"Datum {datetime.now():%d.%m.%Y}, Uhrzeit {datetime.now():%H:%M}, Logbuch '{board_name}'."]
    try:
        offen = board.offen()
        spaet = [k for k in offen if k.faelligkeit and k.faelligkeit < heute]
        zeilen.append(f"{len(offen)} offene Aufträge, davon {len(spaet)} überfällig, "
                      f"{bt.heute_erledigt(board)} heute erledigt.")
        for k in sorted(offen, key=lambda k: (k.faelligkeit or "9999", -k.prioritaet))[:8]:
            teile = [f"#{k.id} {k.titel}"]
            if k.faelligkeit:
                teile.append(f"fällig {k.faelligkeit}" + (" (ÜBERFÄLLIG)" if k.faelligkeit < heute else ""))
            if k.crew:
                teile.append(f"zuständig {k.crew}")
            zeilen.append(" - " + ", ".join(teile))
    except (AttributeError, TypeError):
        pass
    try:
        if bt.lage_aktiv():
            zeilen.append("ACHTUNG: Es läuft gerade ein Kontaminationsalarm an Bord.")
    except (AttributeError, TypeError):
        pass
    return "\n".join(zeilen)


def nachrichten_bauen(bt, partner: dict, frage: str, board, board_name: str) -> list:
    kanal = partner["partner"]
    schiff = getattr(bt, "SCHIFF_NAME", "Discovery")
    try:
        anrede = bt.anrede(board)
    except Exception:
        anrede = getattr(bt, "NAME", "Dave")
    beschreibung, beispiele = _persona(bt, partner)
    rolle = ROLLEN.get(kanal, f"Du bist {kanal} an Bord der {{schiff}}.").format(schiff=schiff)
    teile = [rolle]
    if beschreibung:
        teile.append(f"Charakter: {beschreibung}")
    if beispiele:
        teile.append("So klingst du (Beispielsätze):\n" + "\n".join(f"- {b}" for b in beispiele))
    teile.append(REGELN.format(anrede=anrede))
    teile.append("LAGE AN BORD:\n" + _lage(bt, board, board_name))
    funde = BIBLIOTHEK.suchen(frage, bevorzugt=kanal)
    if funde:
        teile.append("AUS DEM BORDARCHIV (nur nutzen, wenn es zur Frage passt):\n"
                     + "\n---\n".join(f"[{q}] {t[:700]}" for q, t in funde))
    nachrichten = [{"role": "system", "content": "\n\n".join(teile)}]
    nachrichten += VERLAUF.get(kanal, [])[-2 * GEDAECHTNIS:]
    nachrichten.append({"role": "user", "content": frage})
    return nachrichten


# ---------------------------------------------------------------------------
# Antwort ausgeben: wie funkspruch(), aber Wort für Wort, während sie entsteht
# ---------------------------------------------------------------------------
def antworten(bt, partner: dict, frage: str, board, board_name: str) -> bool:
    """True, wenn die KI geantwortet hat. False: dann übernimmt die feste Antwort."""
    if not verfuegbar():
        return False
    kanal = partner["partner"]
    nachrichten = nachrichten_bauen(bt, partner, frage, board, board_name)
    ausgang: "queue.Queue" = queue.Queue()
    threading.Thread(target=_chat_stream, args=(nachrichten, ausgang), daemon=True).start()

    kennung, farbe = bt.kanal_teile(kanal)
    breite = bt.KANAL_BREITE
    kopf = f"\033[1m{farbe} {kennung.ljust(breite)} {bt.DUNKEL}{bt.SENK}{bt.RESET}"
    folge = f"{' ' * (breite + 2)}{bt.DUNKEL}{bt.SENK}{bt.RESET}"
    platz = bt.BREITE - breite - 4

    # Warten auf das erste Wort: kleine Empfangsanzeige
    bt.klang("muthur" if kanal == "muthur" else "ansicht")
    punkte, start, erstes = 0, time.monotonic(), None
    while erstes is None:
        try:
            erstes = ausgang.get(timeout=0.25)
        except queue.Empty:
            punkte = (punkte + 1) % 4
            bt.schreibe(f"\r{kopf} {bt.DUNKEL}EMPFANG{'.' * punkte}{' ' * 3}{bt.RESET}")
            if time.monotonic() - start > WARTEN_MAX:
                erstes = TimeoutError("keine Antwort")
    bt.schreibe("\r\033[K")
    if erstes is None or isinstance(erstes, Exception):
        _status.update(zeit=time.monotonic(), ok=False, grund=f"Fehler: {erstes}")
        return False

    # Wörter ausgeben, mit Zeilenumbruch und hängendem Einzug wie funkspruch()
    gesamt, puffer, zeilenlaenge = "", "", 0
    bt.schreibe(f"{kopf} {farbe}")

    def wort_ausgeben(wort: str):
        nonlocal zeilenlaenge
        if zeilenlaenge and zeilenlaenge + 1 + len(wort) > platz:
            bt.schreibe(f"{bt.RESET}\n{folge} {farbe}")
            zeilenlaenge = 0
        if zeilenlaenge:
            bt.schreibe(" ")
            zeilenlaenge += 1
        for z in wort:                       # Zeichen einzeln: Schreibmaschinen-Gefühl
            bt.schreibe(z)
            time.sleep(0.012)
        zeilenlaenge += len(wort)

    stueck = erstes
    while stueck is not None:
        if isinstance(stueck, Exception):
            break
        gesamt += stueck
        puffer += stueck
        *fertig, puffer = re.split(r"\s+", puffer)   # letztes Wort ist evtl. noch unvollständig
        for wort in fertig:
            if wort:
                wort_ausgeben(wort)
        stueck = ausgang.get()
    if puffer.strip():
        wort_ausgeben(puffer.strip())
    bt.schreibe(f"{bt.RESET}\n\n")

    verlauf = VERLAUF.setdefault(kanal, [])
    verlauf += [{"role": "user", "content": frage}, {"role": "assistant", "content": gesamt.strip()}]
    del verlauf[:-2 * GEDAECHTNIS]
    return True


# ---------------------------------------------------------------------------
# Einhängen ins Bordterminal
# ---------------------------------------------------------------------------
def einhaengen(bt) -> None:
    """Ersetzt bt.ansprechen durch eine Version, die bei freien Fragen die KI fragt."""
    original = bt.ansprechen

    def ansprechen_mit_ki(roh: str, board, board_name: str) -> bool:
        if roh.startswith("@") and len(roh) > 1:
            teile = roh[1:].split(maxsplit=1)
            rest = teile[1].strip() if len(teile) > 1 else ""
            partner = bt.partner_finden(teile[0])
            if (partner is not None and rest.lower() in ("ki", "ki status", "status ki")):
                bt.funkspruch(status_text(), "muthur", leise=True)
                bt.schreibe("\n")
                return True
            if (partner is not None and rest
                    and bt.stichwort_dialog(partner["partner"], rest, board) is None
                    and not bt.thema_erkennen(rest)):
                try:
                    if antworten(bt, partner, rest, board, board_name):
                        return True
                except Exception as fehler:      # die KI darf das Terminal nie lahmlegen
                    _status.update(zeit=time.monotonic(), ok=False, grund=f"Fehler: {fehler}")
        return original(roh, board, board_name)

    bt.ansprechen = ansprechen_mit_ki
    # Bibliothek im Hintergrund vorbereiten, damit die erste Frage nicht wartet
    threading.Thread(target=BIBLIOTHEK.laden, daemon=True).start()
