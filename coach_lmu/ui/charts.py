"""Painted widgets of the analysis page: track map, stacked charts, lap bars, corner rows."""

from __future__ import annotations

import warnings

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QPushButton, QSizePolicy, QWidget

from coach_lmu.core.analysis import KeyAnalysis
from coach_lmu.core.laps import LapTrace
from coach_lmu.core.lines import line_diffs, normals, offset_of
from coach_lmu.core.metrics import CornerMetrics
from coach_lmu.ui.overlay import fit_track
from coach_lmu.ui.theme import ACCENT, DIM, GAIN, LINE, LOSS, MUTED, PANEL2, REF, SIDE, TEXT

CHANNELS = ("speed", "throttle", "brake", "steering", "gear")
IDEAL, MEAN = "ideal", "mean"


def fmt_lap(seconds: float | None) -> str:
    if not seconds or seconds <= 0:
        return "–"
    m, s = divmod(round(seconds, 3), 60.0)
    return f"{int(m)}:{s:06.3f}"


def signed(v: float | None, digits: int = 2) -> str:
    if v is None or np.isnan(v):
        return "–"
    if round(v, digits) == 0:
        return f"{0:.{digits}f}".replace(".", ",")
    return f"{'+' if v >= 0 else '−'}{abs(v):.{digits}f}".replace(".", ",")


def px_font(size: float, bold: bool = False) -> QFont:
    f = QFont("Segoe UI")
    f.setPixelSize(round(size))
    f.setWeight(QFont.Weight.Bold if bold else QFont.Weight.Normal)
    return f


class Compared:
    """What is laid over the reference: one lap, the mean of the valid laps or the ideal lap."""

    def __init__(self, label: str, channels: dict[str, np.ndarray], t: np.ndarray, time_s: float | None,
                 line: tuple[np.ndarray, np.ndarray] | None = None, metrics: list[CornerMetrics] | None = None) -> None:
        self.label, self.channels, self.t, self.time_s = label, channels, t, time_s
        self.line, self.metrics = line, metrics          # world x/z; per corner (None for the ideal lap)

    @staticmethod
    def of_lap(trace: LapTrace, metrics: list[CornerMetrics] | None = None) -> "Compared":
        return Compared(trace.label, {c: getattr(trace, c) for c in CHANNELS}, trace.t, trace.lap_time,
                        (trace.x, trace.z), metrics)

    @staticmethod
    def choices(ka: KeyAnalysis) -> list[tuple[str, object]]:
        """(text, lap index | MEAN | IDEAL) for the comparison box, the default first."""
        laps = [(i, lap) for i, lap in enumerate(ka.laps) if lap.valid and lap.trace is not None and not lap.is_reference]
        laps.sort(key=lambda il: il[1].lap_time)
        out: list[tuple[str, object]] = [(f"{lap.label} · {fmt_lap(lap.lap_time)}", i) for i, lap in laps]
        if len(laps) > 1:
            out.append(("Media dei giri validi", MEAN))
        if ka.ideal is not None:
            out.append((f"Giro ideale · {fmt_lap(ka.ideal.time)}", IDEAL))
        return out

    @staticmethod
    def build(ka: KeyAnalysis, choice: object) -> "Compared | None":
        if choice is None:
            return None
        if choice == IDEAL:
            return Compared("giro ideale", {"speed": ka.ideal.speed}, ka.ideal.t, ka.ideal.time)
        if choice == MEAN:
            laps = [lap for lap in ka.valid_laps if not lap.is_reference]
            traces = [lap.trace for lap in laps]
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)       # a point no lap covers stays empty
                ch = {c: np.nanmean([getattr(t, c) for t in traces], axis=0) for c in CHANNELS if c != "gear"}
                return Compared("media dei giri", ch, np.nanmean([t.t for t in traces], axis=0),
                                float(np.mean([t.lap_time for t in traces])),
                                (np.nanmean([t.x for t in traces], axis=0), np.nanmean([t.z for t in traces], axis=0)),
                                [_mean_points([lap.metrics[i] for lap in laps if lap.metrics], c.number)
                                 for i, c in enumerate(ka.corners)])
        return Compared.of_lap(ka.laps[int(choice)].trace, ka.laps[int(choice)].metrics)


def _mean_points(ms: list[CornerMetrics], number: int) -> CornerMetrics:
    """Mean braking point, apex and throttle point of several laps."""
    def mean(name: str) -> float | None:
        vals = [v for m in ms if (v := getattr(m, name)) is not None]
        return float(np.mean(vals)) if vals else None
    return CornerMetrics(number, brake_point=mean("brake_point"), apex=mean("apex"), throttle_on=mean("throttle_on"))


class TrackMap(QWidget):
    corner_clicked = Signal(int)
    BIN_M = 20.0
    RATE_S = 0.004

    def __init__(self) -> None:
        super().__init__()
        self.setMinimumSize(270, 230)
        self.ka: KeyAnalysis | None = None
        self.delta: np.ndarray | None = None
        self.selected = -1
        self.cursor_d: float | None = None
        self.setMouseTracking(True)

    def set_data(self, ka: KeyAnalysis, cmp: Compared | None) -> None:
        self.ka = ka
        self.delta = None if cmp is None else cmp.t - ka.reference.t
        self.update()

    def set_selected(self, number: int) -> None:
        self.selected = number
        self.update()

    def set_cursor(self, d: float | None) -> None:
        self.cursor_d = d
        self.update()

    def _points(self) -> tuple[np.ndarray, np.ndarray]:
        ref = self.ka.reference
        n = max(2, int(ref.d[-1] / self.BIN_M) + 1)
        idx = np.linspace(0, len(ref.d) - 1, n).astype(int)
        return idx, fit_track(ref.x[idx], ref.z[idx], 18, 18, self.width() - 36, self.height() - 36)

    def _corner_points(self) -> list[tuple[int, QPointF]]:
        idx, pts = self._points()
        d = self.ka.reference.d[idx]
        return [(c.number, QPointF(float(np.interp(c.apex_d, d, pts[:, 0])), float(np.interp(c.apex_d, d, pts[:, 1]))))
                for c in self.ka.corners]

    def mousePressEvent(self, e) -> None:
        if self.ka is None:
            return
        best = min(self._corner_points(), key=lambda np_: (np_[1] - e.position()).manhattanLength(), default=None)
        if best is not None and (best[1] - e.position()).manhattanLength() < 26:
            self.corner_clicked.emit(best[0])

    def paintEvent(self, _e) -> None:
        if self.ka is None or self.ka.reference is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        idx, pts = self._points()
        for i in range(len(idx) - 1):
            color = QColor(68, 77, 95)
            if self.delta is not None:
                g = self.delta[idx[i + 1]] - self.delta[idx[i]]
                color = LOSS if g > self.RATE_S else (GAIN if g < -self.RATE_S else color)
            if np.isfinite(pts[i:i + 2]).all():
                p.setPen(QPen(color, 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawLine(QPointF(*pts[i]), QPointF(*pts[i + 1]))
        if np.isfinite(pts[0]).all():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(TEXT)
            p.drawRect(QRectF(pts[0][0] - 7, pts[0][1] - 2, 14, 4))
        corners = self._corner_points()
        for n, c in sorted(corners, key=lambda nc: nc[0] == self.selected):      # the selected one on top
            on = n == self.selected
            p.setPen(QPen(ACCENT if on else DIM, 1.5))
            p.setBrush(ACCENT if on else QColor(11, 13, 17))
            r = 12 if on else 9
            p.drawEllipse(c, r, r)
            p.setPen(QColor(26, 13, 0) if on else TEXT)
            p.setFont(px_font(11, True))
            p.drawText(QRectF(c.x() - 14, c.y() - 10, 28, 20), Qt.AlignmentFlag.AlignCenter, str(n))
        if self.cursor_d is not None:
            d = self.ka.reference.d[idx]
            p.setPen(QPen(ACCENT, 3))
            p.setBrush(QColor(255, 255, 255))
            p.drawEllipse(QPointF(float(np.interp(self.cursor_d, d, pts[:, 0])),
                                  float(np.interp(self.cursor_d, d, pts[:, 1]))), 6, 6)
        p.end()


class Charts(QWidget):
    """Speed, pedals, steering and delta on the same distance axis, over the reference."""

    hovered = Signal(object)         # distance (m) or None
    LANES = (("speed", "Velocità (km/h)", 0.40), ("pedals", "Gas e freno", 0.24),
             ("steering", "Sterzo", 0.16), ("delta", "Delta (s)", 0.20))
    LEFT, RIGHT, GAP, AXIS, HEAD = 42, 8, 6, 18, 17

    def __init__(self) -> None:
        super().__init__()
        self.setMinimumHeight(260)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)
        self.ka: KeyAnalysis | None = None
        self.cmp: Compared | None = None
        self.range = (0.0, 1.0)
        self.marks: list[tuple[str, float]] = []
        self.cursor_d: float | None = None

    def set_data(self, ka: KeyAnalysis, cmp: Compared | None) -> None:
        self.ka, self.cmp = ka, cmp
        self.update()

    def set_view(self, a: float, b: float, marks: list[tuple[str, float]]) -> None:
        self.range, self.marks = (a, max(b, a + 1.0)), marks
        self.cursor_d = None
        self.update()

    def _x(self, d):
        a, b = self.range
        return self.LEFT + (d - a) / (b - a) * (self.width() - self.LEFT - self.RIGHT)

    def mouseMoveEvent(self, e) -> None:
        if self.ka is None:
            return
        a, b = self.range
        x = e.position().x()
        self.cursor_d = None
        if self.LEFT <= x <= self.width() - self.RIGHT:
            self.cursor_d = a + (x - self.LEFT) / (self.width() - self.LEFT - self.RIGHT) * (b - a)
        self.hovered.emit(self.cursor_d)
        self.update()

    def leaveEvent(self, _e) -> None:
        self.cursor_d = None
        self.hovered.emit(None)
        self.update()

    def _line(self, p, idx, values, lo, hi, box: QRectF, color, dash=False, width=1.8) -> None:
        if values is None:
            return
        v = values[idx]
        ok = np.isfinite(v)
        if ok.sum() < 2:
            return
        xs = self._x(self.ka.reference.d[idx][ok])
        ys = box.bottom() - 4 - (v[ok] - lo) / (hi - lo) * (box.height() - 4 - self.HEAD)
        p.setPen(QPen(color, width, Qt.PenStyle.DashLine if dash else Qt.PenStyle.SolidLine))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPolyline(QPolygonF([QPointF(float(x), float(y)) for x, y in zip(xs, ys)]))

    def paintEvent(self, _e) -> None:
        if self.ka is None or self.ka.reference is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        ref, cmp = self.ka.reference, self.cmp
        a, b = self.range
        i0, i1 = np.searchsorted(ref.d, [a, b])
        i1 = min(int(i1), len(ref.d) - 1)
        idx = np.unique(np.linspace(int(i0), i1, min(i1 - int(i0) + 1, 1400)).astype(int))
        total = self.height() - self.AXIS - self.GAP * (len(self.LANES) - 1)
        y = 0.0
        w = self.width() - self.LEFT - self.RIGHT
        for key, title, share in self.LANES:
            box = QRectF(self.LEFT, y, w, total * share)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(SIDE)
            p.drawRoundedRect(box, 6, 6)
            ch = cmp.channels if cmp is not None else {}
            corner_text = ""
            if key == "speed":
                series = [ref.speed * 3.6] + ([ch["speed"] * 3.6] if "speed" in ch else [])
                vals = np.concatenate([s[idx] for s in series])
                lo, hi = float(np.nanmin(vals)) - 4, float(np.nanmax(vals)) + 4
                self._line(p, idx, series[0], lo, hi, box, REF)
                if len(series) > 1:
                    self._line(p, idx, series[1], lo, hi, box, ACCENT)
                p.setPen(DIM)
                p.setFont(px_font(10))
                for v, yy in ((hi, box.top() + self.HEAD - 6), (lo, box.bottom() - 14)):
                    p.drawText(QRectF(0, yy, self.LEFT - 6, 12), Qt.AlignmentFlag.AlignRight, f"{v:.0f}")
            elif key == "pedals":
                self._line(p, idx, ref.throttle, 0, 1, box, REF, dash=True, width=1.4)
                self._line(p, idx, ref.brake, 0, 1, box, REF)
                self._line(p, idx, ch.get("throttle"), 0, 1, box, GAIN)
                self._line(p, idx, ch.get("brake"), 0, 1, box, LOSS)
            elif key == "steering":
                vals = np.concatenate([s[idx] for s in (ref.steering, ch.get("steering")) if s is not None])
                m = max(0.05, float(np.nanmax(np.abs(vals))))
                self._line(p, idx, ref.steering, -m, m, box, REF)
                self._line(p, idx, ch.get("steering"), -m, m, box, ACCENT)
            elif cmp is not None:
                rel = cmp.t - ref.t
                first = next((rel[i] for i in idx if np.isfinite(rel[i])), 0.0)
                rel = rel - first
                m = max(0.03, float(np.nanmax(np.abs(rel[idx])))) if np.isfinite(rel[idx]).any() else 0.03
                mid = box.bottom() - 4 - 0.5 * (box.height() - 4 - self.HEAD)
                p.setPen(QPen(LINE, 1))
                p.drawLine(QPointF(box.left(), mid), QPointF(box.right(), mid))
                self._line(p, idx, rel, -m, m, box, ACCENT)
                last = next((rel[i] for i in idx[::-1] if np.isfinite(rel[i])), 0.0)
                corner_text = f"nel tratto {signed(float(last))} s"
            p.setPen(MUTED)
            p.setFont(px_font(11))
            p.drawText(QRectF(box.left() + 8, box.top() + 2, w - 16, 15), Qt.AlignmentFlag.AlignLeft, title)
            p.drawText(QRectF(box.left() + 8, box.top() + 2, w - 16, 15), Qt.AlignmentFlag.AlignRight, corner_text)
            y += total * share + self.GAP
        bottom = y - self.GAP
        for text, d in self.marks:
            if a <= d <= b:
                x = float(self._x(d))
                p.setPen(QPen(QColor(255, 255, 255, 80), 1, Qt.PenStyle.DashLine))
                p.drawLine(QPointF(x, 0), QPointF(x, bottom))
                p.setPen(MUTED)
                p.setFont(px_font(10))
                p.drawText(QRectF(x - 60, bottom + 3, 120, 14), Qt.AlignmentFlag.AlignCenter, text)
        if self.cursor_d is not None:
            x = float(self._x(self.cursor_d))
            p.setPen(QPen(ACCENT, 1))
            p.drawLine(QPointF(x, 0), QPointF(x, bottom))
        p.end()

    def cursor_text(self) -> str:
        if self.cursor_d is None or self.ka is None:
            return ""
        ref = self.ka.reference
        text = f"{self.cursor_d:.0f} m · riferimento {ref.at('speed', self.cursor_d) * 3.6:.0f} km/h"
        if self.cmp is not None and "speed" in self.cmp.channels:
            text += f" · {self.cmp.label} {np.interp(self.cursor_d, ref.d, self.cmp.channels['speed']) * 3.6:.0f} km/h"
        return text


class LineView(QWidget):
    """One corner from above: the driver's line over the reference, with where each brakes and accelerates.

    The gap between the lines is drawn ``ZOOM`` times larger (and says so): at true scale 1 m is a hair.
    """

    ZOOM = 3.0
    WHERE = {"brake": "in staccata", "apex": "all'apice", "exit": "in uscita"}
    SAME_M = 0.3                    # below this the two lines are "the same"

    def __init__(self) -> None:
        super().__init__()
        self.setMinimumHeight(260)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.ka: KeyAnalysis | None = None
        self.cmp: Compared | None = None
        self.corner = -1            # index in ka.corners

    def set_data(self, ka: KeyAnalysis, cmp: Compared | None) -> None:
        self.ka, self.cmp = ka, cmp
        self.update()

    def set_corner(self, index: int) -> None:
        self.corner = index
        self.update()

    def text(self, exit_m: float = 60.0) -> str:
        """The difference in words, at the braking point, apex and exit."""
        if self.ka is None or self.corner < 0:
            return ""
        if self.cmp is None or self.cmp.line is None:
            return "Il giro ideale unisce pezzi di giri diversi: non ha una sola linea. Scegli un giro in «Confronta con»."
        c = self.ka.corners[self.corner]
        off = offset_of(*self.cmp.line, self.ka.reference)
        parts = []
        for x in line_diffs(off, self.ka.reference, c, self.ka.corner_summaries[self.corner].ref, exit_m):
            if abs(x.inside_m) < self.SAME_M:
                parts.append(f"{self.WHERE[x.where]} sei sulla stessa linea")
            else:
                side = "all'interno" if x.inside_m > 0 else "all'esterno"
                parts.append(f"{self.WHERE[x.where]} sei {abs(x.inside_m):.1f} m più {side}".replace(".", ","))
        text = "; ".join(parts)
        return f"{text[:1].upper()}{text[1:]}." if text else ""

    def _window(self) -> tuple[int, int]:
        c, ref = self.ka.corners[self.corner], self.ka.reference
        ms = [self.ka.corner_summaries[self.corner].ref] + ([self.cmp.metrics[self.corner]]
                                                            if self.cmp and self.cmp.metrics else [])
        starts = [m.brake_point for m in ms if m.brake_point is not None] or [c.start_d]
        ends = [m.throttle_on for m in ms if m.throttle_on is not None] + [c.end_d]
        a, b = max(ref.d[0], min(starts) - 40.0), min(ref.d[-1], max(ends) + 60.0)
        return int(np.searchsorted(ref.d, a)), max(int(np.searchsorted(ref.d, b)), int(np.searchsorted(ref.d, a)) + 2)

    def paintEvent(self, _e) -> None:
        if self.ka is None or self.corner < 0:
            return
        ref = self.ka.reference
        i0, i1 = self._window()
        i1 = min(i1, len(ref.d) - 1)
        s = slice(i0, i1 + 1)
        nx, nz = normals(ref)

        def world(off):
            return np.column_stack([ref.x[s] + nx[s] * off[s] * self.ZOOM, ref.z[s] + nz[s] * off[s] * self.ZOOM])

        zero = np.zeros_like(ref.d)
        ref_w = world(zero)
        ok = np.isfinite(ref_w).all(axis=1)
        if ok.sum() < 3:
            return
        lo, hi = world(np.nan_to_num(self.ka.trajectory.width_min)), world(np.nan_to_num(self.ka.trajectory.width_max))
        mid = ref_w[ok].mean(axis=0)
        # turn the corner so that it fills the panel, driven from left to right
        _, _, axes = np.linalg.svd(ref_w[ok] - mid, full_matrices=False)
        u = axes[0] if (ref_w[ok][-1] - ref_w[ok][0]) @ axes[0] >= 0 else -axes[0]
        v = np.array([u[1], -u[0]])                               # screen y points down: keeps left on the left
        pts = lambda w: np.column_stack([(w - mid) @ u, (w - mid) @ v])
        every = np.vstack([pts(ref_w)[ok], pts(lo)[ok], pts(hi)[ok]])
        x0, y0, x1, y1 = *every.min(axis=0), *every.max(axis=0)
        k = min((self.width() - 60) / max(x1 - x0, 1.0), (self.height() - 74) / max(y1 - y0, 1.0))
        ox, oy = (self.width() - (x1 - x0) * k) / 2 - x0 * k, 26 + (self.height() - 74 - (y1 - y0) * k) / 2 - y0 * k
        screen = lambda w: pts(w) * k + (ox, oy)
        poly = lambda a: QPolygonF([QPointF(float(x), float(y)) for x, y in a if np.isfinite(x) and np.isfinite(y)])

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(38, 44, 56))
        p.drawPolygon(poly(np.vstack([screen(lo), screen(hi)[::-1]])))
        p.setBrush(Qt.BrushStyle.NoBrush)
        lines = [(screen(ref_w), REF, self.ka.corner_summaries[self.corner].ref)]
        if self.cmp is not None and self.cmp.line is not None:
            lines.append((screen(world(offset_of(*self.cmp.line, ref))), ACCENT,
                          self.cmp.metrics[self.corner] if self.cmp.metrics else None))
        for a, color, _m in lines:
            p.setPen(QPen(color, 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.drawPolyline(poly(a))
        p.setFont(px_font(11, True))
        for a, color, m in lines:
            if m is None:
                continue
            for d, sign in ((m.brake_point, "F"), (m.apex, "A"), (m.throttle_on, "G")):
                if d is None or not ref.d[i0] <= d <= ref.d[i1]:
                    continue
                q = QPointF(*(float(np.interp(d, ref.d[s], a[:, j])) for j in (0, 1)))
                if np.isfinite(q.x()) and np.isfinite(q.y()):
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(color)
                    p.drawEllipse(q, 9, 9)
                    p.setPen(QColor(11, 13, 17))
                    p.drawText(QRectF(q.x() - 9, q.y() - 9, 18, 18), Qt.AlignmentFlag.AlignCenter, sign)
        p.setPen(MUTED)
        p.setFont(px_font(11))
        p.drawText(QRectF(8, 4, self.width() - 16, 16), Qt.AlignmentFlag.AlignLeft,
                   f"Marcia da sinistra a destra · scostamento ingrandito {self.ZOOM:.0f} volte")
        p.drawText(QRectF(8, self.height() - 20, self.width() - 16, 16), Qt.AlignmentFlag.AlignLeft,
                   "F frena · A apice · G gas · in grigio la pista usata nei tuoi giri")
        p.end()


class TrendChart(QWidget):
    """Best and typical lap of every session, oldest on the left; lower on screen = slower."""

    def __init__(self) -> None:
        super().__init__()
        self.setMinimumHeight(250)
        self.points: list = []

    def set_points(self, points: list) -> None:
        self.points = points
        self.update()

    def paintEvent(self, _e) -> None:
        if not self.points:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        vals = [v for x in self.points for v in (x.best, x.typical)]
        lo, hi = min(vals), max(vals)
        pad = max(0.15 * (hi - lo), 0.15)
        lo, hi = lo - pad, hi + pad
        left, right, top, bottom = 66.0, self.width() - 24.0, 26.0, self.height() - 26.0
        n = len(self.points)
        xs = [left + (right - left) * ((i + 0.5) / n) for i in range(n)]
        y = lambda t: top + (t - lo) / (hi - lo) * (bottom - top)
        p.setFont(px_font(10))
        for i in range(4):
            t = lo + (hi - lo) * i / 3
            p.setPen(QPen(LINE, 1))
            p.drawLine(QPointF(left, y(t)), QPointF(right, y(t)))
            p.setPen(DIM)
            p.drawText(QRectF(0, y(t) - 7, left - 8, 14), Qt.AlignmentFlag.AlignRight, fmt_lap(t))
        for name, color, width in (("typical", MUTED, 1.8), ("best", ACCENT, 2.6)):
            pts = [QPointF(x, y(getattr(pt, name))) for x, pt in zip(xs, self.points)]
            p.setPen(QPen(color, width))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPolyline(QPolygonF(pts))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(color)
            for q in pts:
                p.drawEllipse(q, 4, 4)
        step = max(1, int(np.ceil(n / max(1.0, (right - left) / 74))))
        for i, (x, pt) in enumerate(zip(xs, self.points)):
            if i % step == 0 or i == n - 1:
                p.setPen(MUTED)
                p.setFont(px_font(10))
                p.drawText(QRectF(x - 40, bottom + 6, 80, 14), Qt.AlignmentFlag.AlignCenter, f"#{pt.session_id}")
        p.end()


class LapBars(QWidget):
    """One bar per lap (taller = faster), the reference highlighted; excluded laps as a thin mark."""

    def __init__(self) -> None:
        super().__init__()
        self.setMinimumHeight(118)
        self.laps: list[tuple[str, float, bool, bool]] = []     # (label, time, valid, is_reference)

    def set_laps(self, laps: list[tuple[str, float, bool, bool]]) -> None:
        self.laps = laps
        self.update()

    def paintEvent(self, _e) -> None:
        times = [t for _, t, valid, _ in self.laps if valid]
        if not times:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        lo, hi = min(times), max(times)
        span = max(hi - lo, 0.2)
        slot = self.width() / len(self.laps)
        bw = min(46.0, slot * 0.66)
        base = self.height() - 18.0
        for i, (label, t, valid, is_ref) in enumerate(self.laps):
            x = slot * (i + 0.5)
            h = 14 + (hi - t) / span * (base - 34) if valid else 4.0
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(ACCENT if is_ref else (QColor(62, 71, 88) if valid else PANEL2))
            p.drawRoundedRect(QRectF(x - bw / 2, base - h, bw, h), 3, 3)
            p.setPen(MUTED if valid else DIM)
            p.setFont(px_font(10))
            p.drawText(QRectF(x - 30, base + 3, 60, 14), Qt.AlignmentFlag.AlignCenter, label)
            if is_ref or (valid and t == lo):
                p.setPen(ACCENT)
                p.setFont(px_font(11, True))
                p.drawText(QRectF(x - 45, base - h - 17, 90, 15), Qt.AlignmentFlag.AlignCenter, fmt_lap(t))
        p.end()


class CornerRow(QPushButton):
    """Name, loss bar and mean time lost of one corner."""

    def __init__(self, number: int, name: str, loss: float | None, scale: float) -> None:
        super().__init__()
        self.setObjectName("corner")
        self.setCheckable(True)
        self.setAutoExclusive(True)
        self.setFixedHeight(34)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(f"{name}, {signed(loss)} secondi")
        self.number, self.name, self.loss, self.scale = number, name, loss, max(scale, 1e-6)

    def paintEvent(self, e) -> None:
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        p.setPen(TEXT)
        p.setFont(px_font(13, True))
        p.drawText(QRectF(12, 0, 84, h), Qt.AlignmentFlag.AlignVCenter,
                   p.fontMetrics().elidedText(self.name, Qt.TextElideMode.ElideRight, 84))
        bar = QRectF(100, h / 2 - 3, w - 100 - 54, 6)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(LINE)
        p.drawRoundedRect(bar, 3, 3)
        color = MUTED if self.loss is None else (LOSS if self.loss > 0 else GAIN)
        if self.loss is not None:
            p.setBrush(color)
            p.drawRoundedRect(QRectF(bar.left(), bar.top(), bar.width() * min(1.0, abs(self.loss) / self.scale), 6), 3, 3)
        p.setPen(color)
        p.setFont(px_font(13))
        p.drawText(QRectF(w - 56, 0, 48, h), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                   signed(self.loss))
        p.end()
