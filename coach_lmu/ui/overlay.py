"""In-game HUD (PySide6): small independent elements over the game. Italian UI text.

Each element is a frameless, translucent, always-on-top tool window that
ignores the mouse (click-through) unless the HUD is unlocked to drag it.
Small windows instead of one screen-sized one keep repaints cheap. They are
visible only in borderless-window mode: exclusive fullscreen hides every
other window (the app says so).
"""

from __future__ import annotations

import json
import time
from collections import deque
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np
from PySide6.QtCore import QObject, QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QWidget

from coach_lmu.core.live import Flash, HudState, LiveReference
from coach_lmu.coaching.pitwall_it import detail, pace_line, stop_line
from coach_lmu.core.pitwall import Call
from coach_lmu.core.race import Neighbour, RaceInfo, Stock
from coach_lmu.ui.charts import fit_wide
from coach_lmu.ui.theme import ACCENT, GAIN, KERB, LOSS, MUTED, ON_ACCENT, REF, ROAD, TEXT, WARN
from coach_lmu.ui.theme import px_font as _font

DELTA_RANGE_S = 1.0
FLASH_COLORS = {"green": GAIN, "yellow": WARN, "red": LOSS}
FULLSCREEN_NOTE = ("L'HUD si vede solo con LMU in «finestra senza bordi»: "
                   "lo schermo intero esclusivo lo nasconde (il segnale acustico funziona comunque).")
PLATE = QColor(8, 24, 32, 245)       # nearly solid: it must be readable against a bright sky too
WELL = QColor("#2a4a5a")
DEFAULT_ELEMENTS = ["delta", "next", "count"]


@dataclass
class OverlaySettings:
    opacity: float = 0.85
    scale: float = 1.0
    voice: bool = True
    voice_cues: bool = True          # two or three words just before a corner, besides the full sentences
    audio_only: bool = False
    reaction_time_s: float = 0.2
    voice_name: str = ""             # "engine/name"; empty: the most natural Italian voice
    beep_volume: float = 0.8         # 0..1
    voice_volume: float = 1.0        # 0..1
    auto_start: bool = True          # the coach starts on leaving the pits and stops on coming back
    check_updates: bool = True       # ask GitHub for a new version when the app starts
    reference: str = "fastest"       # "fastest": the fastest driver with your car; "self": only your laps
    traffic: str = "classes"         # spoken traffic: "off", "classes" (faster ones behind), "all" (+ cars alongside)
    pit_wall: bool = True            # in a race: when to stop and whether to save, spoken and on the HUD
    focus: str = "auto"              # what to work on (coaching.kinds.FOCUS_KINDS)
    elements: list = field(default_factory=lambda: list(DEFAULT_ELEMENTS))
    positions: dict = field(default_factory=dict)       # element id -> [x, y]; missing: default place

    @staticmethod
    def load(path: Path, defaults: "OverlaySettings") -> "OverlaySettings":
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            s = OverlaySettings(**{**asdict(defaults), **{k: type(getattr(defaults, k))(v) for k, v in data.items()
                                                          if hasattr(defaults, k)}})
            s.beep_volume, s.voice_volume = (min(1.0, max(0.0, v)) for v in (s.beep_volume, s.voice_volume))
            s.elements = [e for e in s.elements if e in ELEMENTS]
            s.positions = {k: [int(p[0]), int(p[1])] for k, p in s.positions.items() if k in ELEMENTS}
            return s
        except (OSError, ValueError, TypeError, AttributeError, IndexError, KeyError):
            return defaults

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=1), encoding="utf-8")


def fmt_delta(delta: float | None) -> str:
    if delta is None:
        return "–"
    return f"{'+' if delta >= 0 else '−'}{abs(delta):.2f}".replace(".", ",")


# --------------------------------------------------------------------------- elements


class HudElement(QWidget):
    """Base: window behaviour, dragging, repaint only when what it shows has changed."""

    id = ""
    label = ""
    base = (200, 100)                # logical size at scale 1
    anchor = (0.5, 0.0)              # default place: fraction of the free screen area
    min_interval_s = 0.0             # slower elements repaint at most this often
    moved = Signal(str, int, int)

    def __init__(self, settings: OverlaySettings) -> None:
        super().__init__(None)
        self.setWindowTitle(f"Coach LMU HUD · {self.label}")
        self.settings = settings
        self.state: HudState | None = None
        self.locked = True
        self._drag: QPoint | None = None
        self._shown_key: object = None
        self._last_paint = 0.0
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self._apply_flags()

    def _apply_flags(self) -> None:
        flags = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                 | Qt.WindowType.Tool | Qt.WindowType.WindowDoesNotAcceptFocus)
        if self.locked:
            flags |= Qt.WindowType.WindowTransparentForInput
        visible = self.isVisible()
        # the attribute first: on a window Qt mirrors it into WindowTransparentForInput
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, self.locked)
        self.setWindowFlags(flags)
        if visible:
            self.show()

    def set_locked(self, locked: bool) -> None:
        self.locked = locked
        self._apply_flags()
        self.update()

    def apply_settings(self) -> None:
        s = self.settings
        self.setWindowOpacity(max(0.2, min(1.0, s.opacity)))
        w, h = int(self.base[0] * s.scale), int(self.base[1] * s.scale)
        self.resize(w, h)
        self.move(self._place(w, h))
        self.update()

    def _place(self, w: int, h: int) -> QPoint:
        saved = self.settings.positions.get(self.id)
        if saved is not None:
            centre = QPoint(saved[0] + w // 2, saved[1] + h // 2)
            if QGuiApplication.screenAt(centre) is not None:       # that monitor is still there
                return QPoint(saved[0], saved[1])
        g = QGuiApplication.primaryScreen().geometry()
        m = 22
        return QPoint(g.x() + m + int((g.width() - w - 2 * m) * self.anchor[0]),
                      g.y() + m + int((g.height() - h - 2 * m) * self.anchor[1]))

    def mousePressEvent(self, e) -> None:
        if not self.locked and e.button() == Qt.MouseButton.LeftButton:
            self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e) -> None:
        if self._drag is not None:
            self.move(e.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, e) -> None:
        if self._drag is not None:
            self._drag = None
            self.moved.emit(self.id, self.x(), self.y())

    # -- content ---------------------------------------------------------------
    def feed(self, st: HudState) -> None:
        self.state = st
        now = time.perf_counter()
        if self.min_interval_s and now - self._last_paint < self.min_interval_s:
            return
        key = self.key(st)
        if key != self._shown_key:
            self._shown_key = key
            self._last_paint = now
            self.update()

    def key(self, st: HudState) -> object:
        """What the element shows; it is repainted only when this changes."""
        raise NotImplementedError

    def draw(self, p: QPainter, w: float, h: float) -> None:
        raise NotImplementedError

    def set_reference(self, ref: LiveReference | None) -> None:
        pass

    def set_status(self, text: str) -> None:
        pass

    def set_race(self, info: RaceInfo) -> None:
        pass

    def set_wall(self, call: Call | None) -> None:
        pass

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(self.settings.scale, self.settings.scale)
        w, h = self.base
        if not self.locked:
            p.setPen(QPen(ACCENT, 2, Qt.PenStyle.DashLine))
            p.setBrush(QColor(8, 24, 32, 120))
            p.drawRoundedRect(QRectF(1, 1, w - 2, h - 2), 12, 12)
        self.draw(p, w, h)
        p.end()

    @staticmethod
    def plate(p: QPainter, w: float, h: float) -> None:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(PLATE)
        p.drawRoundedRect(QRectF(0, 0, w, h), 8, 8)

    @staticmethod
    def text(p: QPainter, box: QRectF, text: str, size: float, color: QColor = TEXT, weight: int = 600,
             side: Qt.AlignmentFlag = Qt.AlignmentFlag.AlignLeft) -> None:
        p.setPen(color)
        p.setFont(_font(size, weight))
        p.drawText(box, side | Qt.AlignmentFlag.AlignVCenter,
                   p.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, int(box.width())))


class DeltaElement(HudElement):
    id, label, base, anchor = "delta", "Delta", (420, 118), (0.5, 0.0)

    def __init__(self, settings: OverlaySettings) -> None:
        super().__init__(settings)
        self.status_text = "In attesa di LMU…"

    def set_status(self, text: str) -> None:
        self.status_text = text
        self.update()

    def key(self, st):
        return None if st.delta is None else round(st.delta, 2)

    def draw(self, p, w, h):
        self.plate(p, w, h)
        delta = self.state.delta if self.state else None
        color = TEXT if delta is None or abs(delta) < 0.005 else (LOSS if delta > 0 else GAIN)
        self.text(p, QRectF(0, 4, w, 56), fmt_delta(delta), 54, color, side=Qt.AlignmentFlag.AlignHCenter)
        bar = QRectF(18, 66, w - 36, 13)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(WELL)
        p.drawRoundedRect(bar, 3, 3)
        mid = bar.center().x()
        if delta is not None:
            width = min(1.0, abs(delta) / DELTA_RANGE_S) * bar.width() / 2
            p.fillRect(QRectF(mid if delta > 0 else mid - width, bar.top(), width, bar.height()), color)
        p.fillRect(QRectF(mid - 2, bar.top() - 4, 4, bar.height() + 8), TEXT)
        self.text(p, QRectF(18, 91, w - 36, 20), self.status_text, 15, MUTED, 400, Qt.AlignmentFlag.AlignHCenter)


class NextCornerElement(HudElement):
    id, label, base, anchor = "next", "Prossima curva", (290, 134), (1.0, 0.0)

    def key(self, st):
        return (st.next_corner, None if st.to_brake_m is None else round(st.to_brake_m), st.target_vmin_kmh,
                st.target_gear)

    def draw(self, p, w, h):
        self.plate(p, w, h)
        st, right = self.state, Qt.AlignmentFlag.AlignRight
        gear = f"marcia {st.target_gear}" if st and st.target_gear else ""
        self.text(p, QRectF(18, 12, w - 36 - (88 if gear else 0), 30), st.next_corner if st and st.next_corner else "–", 25)
        self.text(p, QRectF(w - 106, 12, 88, 30), gear, 19, MUTED, 500, right)
        self.text(p, QRectF(18, 48, 130, 48), "–" if st is None or st.to_brake_m is None else f"{st.to_brake_m:.0f} m", 42)
        self.text(p, QRectF(150, 54, w - 168, 42), f"{st.target_vmin_kmh:.0f} km/h" if st and st.target_vmin_kmh else "–", 28, side=right)
        self.text(p, QRectF(18, 101, 120, 20), "alla staccata", 15, MUTED, 400)
        self.text(p, QRectF(150, 101, w - 168, 20), "velocità minima", 15, MUTED, 400, right)


class CountElement(HudElement):
    """3·2·1·FRENA in time with the beep; after the corner, its outcome. Empty otherwise."""

    id, label, base, anchor = "count", "Conto alla rovescia ed esito", (480, 132), (0.5, 0.36)

    def key(self, st):
        return st.count, st.flash

    def draw(self, p, w, h):
        st = self.state
        count = st.count if st else None
        flash = st.flash if st else None
        if not self.locked and count is None and flash is None:
            count, flash = 1, Flash(1, "Staccata 4 m dopo · Vmin +3 km/h", "green", 0.0)
        if count is not None:
            box = QRectF((w - 330) / 2, 0, 330, 70)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(ACCENT if count == 0 else PLATE)
            p.drawRoundedRect(box, 8, 8)
            if count == 0:
                self.text(p, box, "FRENA", 46, ON_ACCENT, 700, Qt.AlignmentFlag.AlignHCenter)
            else:                                            # the lights come on one after the other
                for i, n in enumerate((3, 2, 1)):
                    r = QRectF(box.x() + 5 + i * 107, 5, 106, 60)
                    if n >= count:
                        p.setPen(Qt.PenStyle.NoPen)
                        p.setBrush(ACCENT)
                        p.drawRoundedRect(r, 5, 5)
                    self.text(p, r, str(n), 42, ON_ACCENT if n >= count else MUTED, 700, Qt.AlignmentFlag.AlignHCenter)
        if flash is not None:
            r = QRectF(20, 82, w - 40, 46)
            c = FLASH_COLORS.get(flash.color, WARN)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(PLATE)
            p.drawRoundedRect(r, 8, 8)
            p.fillRect(QRectF(r.x(), r.bottom() - 4, r.width(), 4), c)
            self.text(p, r.adjusted(12, 0, -12, -4), flash.text, 21, c, side=Qt.AlignmentFlag.AlignHCenter)


class MapElement(HudElement):
    """The reference line, coloured where this lap gains or loses; the dot is the car."""

    id, label, base, anchor = "map", "Minimappa", (300, 180), (0.0, 0.0)
    min_interval_s = 1 / 30
    BINS = 120
    RATE_S = 0.008                   # below this change per bin the line stays neutral

    def __init__(self, settings: OverlaySettings) -> None:
        super().__init__(settings)
        self.ref: LiveReference | None = None
        self._pts = np.zeros((0, 2))
        self._drawn: tuple[tuple, QPixmap] | None = None
        self._bins: list[int] = [0] * self.BINS            # -1 gain, 0 equal, +1 loss
        self._bin: tuple[int, int, float] | None = None    # (lap, bin, delta when it was entered)

    def set_reference(self, ref: LiveReference | None) -> None:
        same = ref is not None and self.ref is not None and ref.key_id == self.ref.key_id
        self.ref = ref
        if not same:
            self._bins = [0] * self.BINS
        self._bin = None
        if ref is not None:
            idx = np.linspace(0, len(ref.d) - 1, self.BINS + 1).astype(int)
            self._pts = fit_wide(ref.x[idx], ref.z[idx], QRectF(20, 20, self.base[0] - 40, self.base[1] - 40))    # as in the app
        self.update()

    def feed(self, st: HudState) -> None:
        if self.ref is not None and st.delta is not None:
            b = min(self.BINS - 1, max(0, int(st.d / self.ref.length * self.BINS)))
            if self._bin is None or self._bin[:2] != (st.lap, b):
                if self._bin is not None and self._bin[0] == st.lap and b == self._bin[1] + 1:
                    g = st.delta - self._bin[2]
                    self._bins[self._bin[1]] = 1 if g > self.RATE_S else (-1 if g < -self.RATE_S else 0)
                self._bin = (st.lap, b, st.delta)
        super().feed(st)

    def key(self, st):
        return round(st.d / 5.0), st.lap

    def _track(self, w: float, h: float) -> tuple[QPixmap, QRectF]:
        """The road with its colours, drawn again only when a colour changes: only the dot moves at every step."""
        k = self.settings.scale * self.devicePixelRatioF()
        key = (k, id(self._pts), tuple(self._bins))
        if self._drawn is None or self._drawn[0] != key:
            pm = QPixmap(round(w * k), round(h * k))
            pm.fill(Qt.GlobalColor.transparent)
            p = QPainter(pm)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.scale(k, k)
            road = QPolygonF([QPointF(*q) for q in self._pts])
            for color, width in ((KERB, 13), (ROAD, 9)):
                p.setPen(QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
                p.drawPolyline(road)
            colors = {1: LOSS, -1: GAIN}
            for i, change in enumerate(self._bins):
                if change:
                    p.setPen(QPen(colors[change], 7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                    p.drawLine(QPointF(*self._pts[i]), QPointF(*self._pts[i + 1]))
            p.end()
            self._drawn = (key, pm)
        return self._drawn[1], QRectF(self._drawn[1].rect())

    def draw(self, p, w, h):
        self.plate(p, w, h)
        if self.ref is None or not np.isfinite(self._pts).all() or not len(self._pts):
            p.setPen(MUTED)
            p.setFont(_font(16))
            p.drawText(QRectF(18, 18, w - 36, h - 36), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                       "La mappa compare con il primo riferimento")
            return
        p.drawPixmap(QRectF(0, 0, w, h), *self._track(w, h))
        if self.state is not None:
            f = min(1.0, max(0.0, self.state.d / self.ref.length)) * self.BINS
            i = min(self.BINS - 1, int(f))
            c = self._pts[i] + (self._pts[i + 1] - self._pts[i]) * (f - i)
            p.setPen(QPen(TEXT, 3))
            p.setBrush(ACCENT)
            p.drawEllipse(QPointF(*c), 8, 8)


class PedalsElement(HudElement):
    id, label, base, anchor = "pedals", "Pedali", (120, 170), (1.0, 1.0)
    min_interval_s = 1 / 60

    def key(self, st):
        return tuple(None if v is None else round(v, 2) for v in (st.throttle, st.brake, st.ref_throttle, st.ref_brake))

    def draw(self, p, w, h):
        self.plate(p, w, h)
        st = self.state
        top, tall = 14.0, 122.0
        rows = ((22, GAIN, st.throttle if st else 0.0, st.ref_throttle if st else None, "gas"),
                (68, LOSS, st.brake if st else 0.0, st.ref_brake if st else None, "freno"))
        for x, color, value, ref, caption in rows:
            p.fillRect(QRectF(x, top, 30, tall), WELL)
            v = min(1.0, max(0.0, value)) * tall
            p.fillRect(QRectF(x, top + tall - v, 30, v), color)
            if ref is not None:
                p.fillRect(QRectF(x - 6, top + tall - min(1.0, max(0.0, ref)) * tall - 2, 42, 4), REF)
            self.text(p, QRectF(x - 10, top + tall + 6, 50, 20), caption, 15, MUTED, 400, Qt.AlignmentFlag.AlignHCenter)


class InputsElement(HudElement):
    """Throttle and brake of the last metres over the reference ones."""

    id, label, base, anchor = "inputs", "Tracce gas e freno", (370, 130), (0.0, 1.0)
    min_interval_s = 1 / 30
    SPAN_M = 300.0

    def __init__(self, settings: OverlaySettings) -> None:
        super().__init__(settings)
        self._hist: deque = deque(maxlen=400)

    def feed(self, st: HudState) -> None:
        last = self._hist[-1] if self._hist else None
        if last is not None and (st.d < last[0] - 1.0 or st.lap != last[5]):
            self._hist.clear()
            last = None
        if last is None or st.d - last[0] >= 1.0:
            self._hist.append((st.d, st.throttle, st.brake, st.ref_throttle, st.ref_brake, st.lap))
        super().feed(st)

    def key(self, st):
        return round(st.d), st.lap

    def draw(self, p, w, h):
        self.plate(p, w, h)
        self.text(p, QRectF(16, 6, w - 32, 20), "Gas e freno, in azzurro il riferimento", 15, MUTED, 400)
        if not self._hist:
            return
        d1 = self._hist[-1][0]
        x0, y0, pw, ph = 14.0, 32.0, w - 28, h - 44
        pts = [r for r in self._hist if r[0] >= d1 - self.SPAN_M]
        for col, color, style in ((3, REF, Qt.PenStyle.DashLine), (4, REF, Qt.PenStyle.SolidLine),
                                  (1, GAIN, Qt.PenStyle.SolidLine), (2, LOSS, Qt.PenStyle.SolidLine)):
            poly = QPolygonF([QPointF(x0 + (r[0] - d1 + self.SPAN_M) / self.SPAN_M * pw,
                                      y0 + (1.0 - min(1.0, max(0.0, r[col]))) * ph)
                              for r in pts if r[col] is not None])
            p.setPen(QPen(color, 2, style))
            p.drawPolyline(poly)


def _num(v: float, digits: int = 1) -> str:
    return f"{v:.{digits}f}".replace(".", ",")


class RaceElement(HudElement):
    """Fuel and energy to the finish, place, gaps and pace in class."""

    id, label, base, anchor = "race", "Gara: carburante e distacchi", (340, 206), (0.0, 0.5)

    def __init__(self, settings: OverlaySettings) -> None:
        super().__init__(settings)
        self.rows: list[tuple[str, str, QColor]] = []
        self.title = "Gara"

    def key(self, st):
        return None                                          # changes only with set_race

    def set_race(self, info: RaceInfo) -> None:
        title = f"Gara · {info.place}° di {info.of} in classe" if info.race and info.place else "Consumi"
        if info.laps_to_go is not None:
            title += f" · {_num(info.laps_to_go)} giri"
        rows = [self._stock("Carburante", info.fuel, " L")]
        if info.energy is not None:
            rows.append(self._stock("Energia", info.energy, "%"))
        if info.race:
            rows += [self._car("Davanti", info.ahead), self._car("Dietro", info.behind)]
        if (title, rows) != (self.title, self.rows):
            self.title, self.rows = title, rows
            self.update()

    @staticmethod
    def _stock(name: str, s: Stock, unit: str) -> tuple[str, str, QColor]:
        if s.laps is None:
            return name, f"{_num(s.left)}{unit}", TEXT
        text = f"{_num(s.laps)} giri"
        if s.spare is None:
            return name, f"{text} · {_num(s.per_lap)}{unit}/giro", TEXT
        if s.spare < 0:
            return name, f"{text} · mancano {_num(-s.spare)}{unit}", LOSS
        return name, f"{text} · avanzano {_num(s.spare)}{unit}", WARN if s.tight else GAIN

    @staticmethod
    def _car(name: str, n: Neighbour | None) -> tuple[str, str, QColor]:
        if n is None:
            return name, "–", MUTED
        text = f"{n.laps} gir{'o' if n.laps == 1 else 'i'}" if n.gap_s is None else f"{_num(n.gap_s)} s"
        if n.pace_diff is not None and abs(n.pace_diff) >= 0.05:
            text += f" · {_num(abs(n.pace_diff))} s/giro più {'lento' if n.pace_diff > 0 else 'veloce'}"
        return name, text, TEXT

    def draw(self, p, w, h):
        self.plate(p, w, h)
        self.text(p, QRectF(16, 8, w - 32, 22), self.title, 17)
        for i, (name, text, color) in enumerate(self.rows or [("Carburante", "in attesa di LMU", MUTED)]):
            y = 34 + i * 42
            self.text(p, QRectF(16, y, w - 32, 18), name, 15, MUTED, 400)
            self.text(p, QRectF(16, y + 17, w - 32, 24), text, 19, color)


class WallElement(HudElement):
    """The pit wall: when to stop, what to do there, push or save. Only in a race, and there is nothing to see before."""

    id, label, base, anchor = "wall", "Muretto", (360, 124), (0.0, 0.78)

    def __init__(self, settings: OverlaySettings) -> None:
        super().__init__(settings)
        self.call: Call | None = None

    def key(self, st):
        return None                                          # changes only with set_wall

    def set_wall(self, call: Call | None) -> None:
        self.call = call
        self.update()

    def draw(self, p, w, h):
        c = self.call
        if c is None:
            if not self.locked:
                self.text(p, QRectF(16, 0, w - 32, h), "Muretto, solo in gara", 17, MUTED)
            return
        self.plate(p, w, h)
        now = c.box is not None and c.box <= c.lap
        self.text(p, QRectF(16, 8, w - 32, 36), stop_line(c), 21, WARN if now else TEXT)
        self.text(p, QRectF(16, 46, w - 32, 28), detail(c), 18, TEXT, 400)
        self.text(p, QRectF(16, 82, w - 32, 30), pace_line(c), 20, WARN if c.lico is not None else GAIN)


ELEMENTS: dict[str, type[HudElement]] = {
    c.id: c for c in (DeltaElement, NextCornerElement, CountElement, MapElement, PedalsElement, InputsElement,
                    RaceElement, WallElement)}


# --------------------------------------------------------------------------- the whole HUD


class Overlay(QObject):
    """All the elements together; shows only the ones enabled in the settings."""

    moved = Signal()

    def __init__(self, settings: OverlaySettings) -> None:
        super().__init__()
        self.settings = settings
        self.locked = True
        self._visible = False
        self.elements = {k: cls(settings) for k, cls in ELEMENTS.items()}
        for e in self.elements.values():
            e.moved.connect(self._moved)
        self.apply_settings()

    def _moved(self, key: str, x: int, y: int) -> None:
        self.settings.positions[key] = [x, y]
        self.moved.emit()

    def reset_positions(self) -> None:
        self.settings.positions.clear()
        self.apply_settings()
        self.moved.emit()

    def apply_settings(self) -> None:
        for e in self.elements.values():
            e.apply_settings()
        self.setVisible(self._visible)

    def set_locked(self, locked: bool) -> None:
        self.locked = locked
        for e in self.elements.values():
            e.set_locked(locked)
        self._show_wall()

    def _show_wall(self) -> None:
        w = self.elements["wall"]                            # outside a race there is no empty box on the screen
        w.setVisible(self._visible and self.settings.pit_wall and (w.call is not None or not self.locked))

    def setVisible(self, on: bool) -> None:
        self._visible = on
        for k, e in self.elements.items():
            if k != "wall":
                e.setVisible(on and k in self.settings.elements)
        self._show_wall()

    def show(self) -> None:
        self.setVisible(True)

    def hide(self) -> None:
        self.setVisible(False)

    def isVisible(self) -> bool:
        return self._visible

    def show_state(self, state: HudState) -> None:
        for k in self.settings.elements:
            self.elements[k].feed(state)

    def set_reference(self, ref: LiveReference | None) -> None:
        for e in self.elements.values():
            e.set_reference(ref)

    def set_status(self, text: str) -> None:
        for e in self.elements.values():
            e.set_status(text)

    def set_race(self, info: RaceInfo) -> None:
        for e in self.elements.values():
            e.set_race(info)

    def set_wall(self, call: Call | None) -> None:
        self.elements["wall"].set_wall(call)
        self._show_wall()

    def close(self) -> None:
        self._visible = False
        for e in self.elements.values():
            e.close()
            e.deleteLater()
