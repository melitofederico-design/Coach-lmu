"""Painted widgets of the analysis page: track map, stacked charts, lap bars, corner rows."""

from __future__ import annotations

import warnings

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QPushButton, QSizePolicy, QWidget

from coach_lmu.core.analysis import KeyAnalysis
from coach_lmu.core.laps import LapTrace
from coach_lmu.core.lines import line_diffs, normals, offset_of
from coach_lmu.core.metrics import CornerMetrics
from coach_lmu.ui.theme import (ACCENT, BG, DIM, GAIN, KERB, LINE, LOSS, MUTED, ON_ACCENT, PANEL2, REF, ROAD, SIDE, TEXT,
                                px_font)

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


def fit_wide(x: np.ndarray, z: np.ndarray, box: QRectF) -> np.ndarray:
    """World x/z -> widget points, z upwards; turned by a quarter (never mirrored) when the track fills the box better."""
    def fit(u: np.ndarray, v: np.ndarray) -> tuple[float, np.ndarray]:
        u0, u1, v0, v1 = np.nanmin(u), np.nanmax(u), np.nanmin(v), np.nanmax(v)
        k = min(box.width() / max(u1 - u0, 1.0), box.height() / max(v1 - v0, 1.0))
        ox, oy = box.left() + (box.width() - (u1 - u0) * k) / 2, box.top() + (box.height() - (v1 - v0) * k) / 2
        return k, np.column_stack([ox + (u - u0) * k, oy + (v1 - v) * k])
    return max((fit(x, z), fit(z, -x)), key=lambda f: f[0])[1]


def _smooth(pts: np.ndarray, closed: bool = False) -> QPainterPath:
    """A soft line through the points (each one is the handle of a curve between the midpoints)."""
    pts = pts[np.isfinite(pts).all(axis=1)]
    path = QPainterPath()
    if len(pts) < 2:
        return path
    if closed:
        pts = np.vstack([pts, pts[:1]])
        a = (pts[0] + pts[1]) / 2
    else:
        a = pts[0]
    path.moveTo(*map(float, a))
    for q, r in zip(pts[1:-1], pts[2:]):
        path.quadTo(QPointF(*map(float, q)), QPointF(*map(float, (q + r) / 2)))
    if closed:
        path.quadTo(QPointF(*map(float, pts[0])), QPointF(*map(float, a)))
    else:
        path.lineTo(*map(float, pts[-1]))
    return path


class RoadMap(QWidget):
    """The track drawn as a road, with the time lost and gained painted on it."""

    corner_clicked = Signal(int)
    BIN_M = 20.0

    def __init__(self) -> None:
        super().__init__()
        self.ka: KeyAnalysis | None = None
        self._cache: tuple | None = None

    def _box(self) -> QRectF:
        return QRectF(self.rect()).adjusted(34, 34, -34, -34)

    def _road(self) -> float:
        return float(np.clip(min(self.width(), self.height() * 1.5) * 0.034, 10.0, 34.0))

    def _points(self) -> tuple[np.ndarray, np.ndarray]:
        """(distance, widget points) every ``BIN_M``."""
        ref = self.ka.reference
        key = (id(ref), self.width(), self.height())
        if self._cache is None or self._cache[0] != key:
            idx = np.linspace(0, len(ref.d) - 1, max(2, int(ref.d[-1] / self.BIN_M) + 1)).astype(int)
            self._cache = (key, ref.d[idx], fit_wide(ref.x[idx], ref.z[idx], self._box()))
        return self._cache[1:]

    def _at(self, d: float, side: float = 0.0) -> QPointF:
        """The point of the track at ``d``, ``side`` pixels to its left or right."""
        ds, pts = self._points()
        at = lambda m: np.array([np.interp(m, ds, pts[:, 0]), np.interp(m, ds, pts[:, 1])])
        q = at(d)
        if side:
            v = at(min(d + 25, ds[-1])) - at(max(d - 25, 0.0))
            n = float(np.hypot(*v)) or 1.0
            q = q + np.array([-v[1], v[0]]) / n * side
        return QPointF(float(q[0]), float(q[1]))

    def _stretch(self, p: QPainter, a: float, b: float, color: QColor, width: float) -> None:
        ds, pts = self._points()
        inside = (ds > a) & (ds < b)
        ends = [self._at(max(a, 0.0)), self._at(min(b, float(ds[-1])))]
        line = np.vstack([[ends[0].x(), ends[0].y()], pts[inside], [ends[1].x(), ends[1].y()]])
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPath(_smooth(line))

    def _draw_road(self, p: QPainter) -> None:
        ds, pts = self._points()
        road, path = self._road(), _smooth(pts, closed=True)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for color, width in ((KERB, road + 7), (ROAD, road)):
            p.setPen(QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.drawPath(path)

    def _draw_start(self, p: QPainter) -> None:
        road = self._road()
        p.setPen(QPen(TEXT, 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
        p.drawLine(self._at(0.0, -road / 2), self._at(0.0, road / 2))

    def _numbers(self, without: set[int]) -> list[tuple[int, QPointF]]:
        """Where the corner numbers go: beside the road, on the side with more room from the road and from each other."""
        _ds, pts = self._points()
        gap, out = self._road() / 2 + 14, []
        for c in self.ka.corners:
            if c.number in without:
                continue
            spots = [self._at(c.apex_d, gap), self._at(c.apex_d, -gap)]
            room = [min([float(np.nanmin(np.hypot(pts[:, 0] - q.x(), pts[:, 1] - q.y()))) + 1.5 * (i == 0),
                        *(float(np.hypot(q.x() - o.x(), q.y() - o.y())) - 6.0 for _n, o in out)]) for i, q in enumerate(spots)]
            out.append((c.number, spots[int(np.argmax(room))]))
        return out

    def _draw_numbers(self, p: QPainter, without: set[int]) -> None:
        p.setPen(MUTED)
        p.setFont(px_font(17, 500))
        for n, q in self._numbers(without):
            p.drawText(QRectF(q.x() - 18, q.y() - 12, 36, 24), Qt.AlignmentFlag.AlignCenter, str(n))

    def mousePressEvent(self, e) -> None:
        if self.ka is None or self.ka.reference is None or not self.ka.corners:
            return
        far = lambda c: (self._at(c.apex_d) - e.position()).manhattanLength()
        best = min(self.ka.corners, key=far)
        if far(best) < 34:
            self.corner_clicked.emit(best.number)


class TrackMap(RoadMap):
    """Where the compared lap gains and loses on the reference, metre by metre; the wider, the more."""

    RATE_S = 0.004                     # per bin: less than this is "the same"
    FULL_S = 0.03                      # per bin: the whole road is painted

    def __init__(self) -> None:
        super().__init__()
        self.setMinimumSize(300, 260)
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

    def paintEvent(self, _e) -> None:
        if self.ka is None or self.ka.reference is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._draw_road(p)
        road, (ds, _pts) = self._road(), self._points()
        if self.delta is not None:
            step = np.diff(np.interp(ds, self.ka.reference.d, self.delta))
            for i, g in enumerate(step):
                if np.isfinite(g) and abs(g) > self.RATE_S:
                    self._stretch(p, ds[i], ds[i + 1], LOSS if g > 0 else GAIN, road * float(np.clip(abs(g) / self.FULL_S, 0.25, 0.85)))
        self._draw_start(p)
        self._draw_numbers(p, {self.selected})
        for c in self.ka.corners:
            if c.number == self.selected:
                q, r = self._at(c.apex_d), road / 2 + 7
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(ACCENT)
                p.drawEllipse(q, r, r)
                p.setPen(ON_ACCENT)
                p.setFont(px_font(min(22.0, r * 1.1), 700))
                p.drawText(QRectF(q.x() - 20, q.y() - 14, 40, 28), Qt.AlignmentFlag.AlignCenter, str(c.number))
        if self.cursor_d is not None:
            p.setPen(QPen(KERB, 2))
            p.setBrush(TEXT)
            p.drawEllipse(self._at(self.cursor_d), 7, 7)
        p.end()


class HeroMap(RoadMap):
    """The whole home page behind the numbers: the track with the corners to work on called out on it."""

    BOX_W = 268.0

    def __init__(self) -> None:
        super().__init__()
        self.setMinimumHeight(400)
        self.calls: list[tuple[int, str, str, str]] = []        # corner, name, loss, what to do
        self.losses: dict[int, float] = {}
        self.keep_clear: list[QWidget] = []                     # labels laid over the map
        self._spots: tuple | None = None

    def set_data(self, ka: KeyAnalysis | None, losses: dict[int, float], calls: list[tuple[int, str, str, str]]) -> None:
        self.ka = ka if ka is not None and ka.reference is not None else None
        self.losses, self.calls, self._spots = losses, calls, None
        self.update()

    def _box(self) -> QRectF:
        return QRectF(self.rect()).adjusted(64, 46, -64, -64)

    def _labels(self) -> list[QRectF]:
        return [QRectF(w.geometry()).adjusted(-10, -10, 10, 10) for w in self.keep_clear if w.isVisibleTo(self)]

    def _points(self) -> tuple[np.ndarray, np.ndarray]:
        """The largest drawing that does not run under the labels."""
        ref, labels, full = self.ka.reference, self._labels(), self._box()
        key = (id(ref), self.width(), self.height(), tuple((r.x(), r.y(), r.width(), r.height()) for r in labels))
        if self._cache is None or self._cache[0] != key:
            idx = np.linspace(0, len(ref.d) - 1, max(2, int(ref.d[-1] / self.BIN_M) + 1)).astype(int)
            m, pts = self._road() / 2 + 6, None
            for share in np.arange(1.0, 0.44, -0.05):
                w, h = full.width() * share, full.height() * share
                for left in (0.5, 0.25, 0.0):
                    box = QRectF(full.left() + (full.width() - w) * left, full.bottom() - h, w, h)
                    pts = fit_wide(ref.x[idx], ref.z[idx], box)
                    if not any(((pts[:, 0] > r.left() - m) & (pts[:, 0] < r.right() + m) & (pts[:, 1] > r.top() - m)
                                & (pts[:, 1] < r.bottom() + m)).any() for r in labels):
                        break
                else:
                    continue
                break
            self._cache = (key, ref.d[idx], pts)
        return self._cache[1:]

    def mousePressEvent(self, e) -> None:
        hit = next((n for n, r in self._places() if r.contains(e.position())), None) if self.ka is not None else None
        if hit is not None:
            self.corner_clicked.emit(hit)
        else:
            super().mousePressEvent(e)

    def _text_height(self, text: str) -> float:
        from PySide6.QtGui import QFontMetricsF
        r = QFontMetricsF(px_font(16)).boundingRect(QRectF(0, 0, self.BOX_W - 28, 400), int(Qt.TextFlag.TextWordWrap), text)
        return r.height()

    def _places(self) -> list[tuple[int, QRectF]]:
        """A free spot for every callout: off the road, off the labels, as near its corner as possible."""
        taken = self._labels()
        key = (id(self.ka), self.width(), self.height(), tuple((r.x(), r.y(), r.width(), r.height()) for r in taken), len(self.calls))
        if self._spots is not None and self._spots[0] == key:
            return self._spots[1]
        _ds, pts = self._points()
        pts = pts[np.isfinite(pts).all(axis=1)]
        half, out = self._road() / 2 + 8, []
        numbers = np.array([(q.x(), q.y()) for _n, q in self._numbers({c[0] for c in self.calls})]).reshape(-1, 2)
        corner = {c.number: c for c in self.ka.corners}
        for n, _name, _loss, text in self.calls:
            if n not in corner:
                continue
            w, h, q = self.BOX_W, 46.0 + self._text_height(text), self._at(corner[n].apex_d)
            gx, gy = np.meshgrid(np.arange(32.0, max(33.0, self.width() - w - 32), 14), np.arange(20.0, max(21.0, self.height() - h - 20), 14))
            gx, gy = gx.ravel(), gy.ravel()
            hidden = ((pts[:, 0] > gx[:, None] - half) & (pts[:, 0] < gx[:, None] + w + half)
                      & (pts[:, 1] > gy[:, None] - half) & (pts[:, 1] < gy[:, None] + h + half)).sum(axis=1)
            dx = np.maximum(np.maximum(gx - q.x(), q.x() - gx - w), 0.0)
            dy = np.maximum(np.maximum(gy - q.y(), q.y() - gy - h), 0.0)
            covered = ((numbers[:, 0] > gx[:, None] - 12) & (numbers[:, 0] < gx[:, None] + w + 12)
                       & (numbers[:, 1] > gy[:, None] - 12) & (numbers[:, 1] < gy[:, None] + h + 12)).sum(axis=1)
            cost = np.hypot(dx, dy) + 400.0 * hidden + 150.0 * covered
            for r in taken + [r.adjusted(-12, -12, 12, 12) for _n, r in out]:
                cost += 1e6 * ((gx < r.right()) & (gx + w > r.left()) & (gy < r.bottom()) & (gy + h > r.top()))
            for k in np.argsort(cost)[:400]:                          # among the good ones, a line that crosses no road
                end = np.array([np.clip(q.x(), gx[k] + 16, gx[k] + w - 16), np.clip(q.y(), gy[k] + 6, gy[k] + h - 6)])
                along = np.linspace([q.x(), q.y()], end, 14)
                along = along[np.hypot(*(along - [q.x(), q.y()]).T) > 2.2 * half]
                if len(along):
                    near = np.hypot(pts[:, 0] - along[:, :1], pts[:, 1] - along[:, 1:]).min(axis=1) < half
                    cost[k] += 200.0 * near.any()
            k = int(np.argmin(cost))
            out.append((n, QRectF(float(gx[k]), float(gy[k]), w, h)))
        self._spots = (key, out)
        return out

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.ka is None:
            draw_ghost(p, self._box())
            p.end()
            return
        self._draw_road(p)
        road, most = self._road(), max([abs(v) for v in self.losses.values()], default=0.0) or 1.0
        places = self._places()
        called = {n for n, _r in places}
        for c in self.ka.corners:
            v = self.losses.get(c.number)
            if v is not None and abs(v) >= 0.02:
                self._stretch(p, max(c.seg_start, c.apex_d - 130), min(c.seg_end, c.apex_d + 130), LOSS if v > 0 else GAIN,
                              road * (0.22 + 0.58 * abs(v) / most))
        self._draw_start(p)
        corner = {c.number: c for c in self.ka.corners}
        self._draw_numbers(p, called)
        for n, r in places:
            q = self._at(corner[n].apex_d)
            near = QPointF(min(max(q.x(), r.left() + 16), r.right() - 16), min(max(q.y(), r.top() + 6), r.bottom() - 6))
            p.setPen(QPen(TEXT, 2))
            p.drawLine(q, near)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(TEXT)
            p.drawEllipse(q, 7, 7)
        for (n, r), (_n, name, loss, text) in zip(places, [c for c in self.calls if c[0] in called]):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(PANEL2)
            p.drawRoundedRect(r, 6, 6)
            head = QRectF(r.left() + 14, r.top() + 9, r.width() - 28, 26)
            p.setFont(px_font(20, 600))
            p.setPen(LOSS)
            p.drawText(head, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, loss)
            free = head.width() - p.fontMetrics().horizontalAdvance(loss) - 12
            p.setPen(TEXT)
            p.drawText(head, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       p.fontMetrics().elidedText(name, Qt.TextElideMode.ElideRight, int(free)))
            p.setFont(px_font(16))
            p.setPen(MUTED)
            p.drawText(QRectF(r.left() + 14, r.top() + 36, r.width() - 28, r.height() - 40),
                       int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop), text)
        p.end()


GHOST = np.array([(0.02, .55), (.03, .3), (.12, .16), (.3, .14), (.47, .12), (.52, .22), (.47, .38), (.5, .5), (.62, .47), (.67, .34),
                  (.69, .16), (.78, .08), (.93, .13), (.98, .28), (.95, .5), (.86, .62), (.76, .74), (.6, .82), (.4, .84), (.22, .86), (.08, .78)])


def draw_ghost(p: QPainter, box: QRectF) -> None:
    """An invented track in outline: the place where the driver's own one will be."""
    pts = GHOST * [box.width(), box.height()] + [box.left(), box.top()]
    p.setBrush(Qt.BrushStyle.NoBrush)
    path = _smooth(pts, closed=True)
    for color, width in ((QColor(20, 52, 67), 30.0), (BG, 26.0)):
        p.setPen(QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPath(path)


class EmptyState(QWidget):
    """A page with nothing to show yet: what will be here and what to do to get it."""

    def __init__(self, title: str, steps: list[str]) -> None:
        super().__init__()
        self.title, self.steps = title, steps
        self.setMinimumHeight(430)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAccessibleName(" ".join([title, *steps]))

    def say(self, title: str, steps: list[str]) -> None:
        self.title, self.steps = title, steps
        self.setAccessibleName(" ".join([title, *steps]))
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        draw_ghost(p, QRectF(self.rect()).adjusted(60, 50, -60, -50))
        draw_steps(p, QRectF(self.rect()), self.title, self.steps)
        p.end()


def draw_steps(p: QPainter, area: QRectF, title: str, steps: list[str]) -> None:
    w, h = min(620.0, area.width() - 60), 74.0 + 58 * len(steps)
    r = QRectF(area.center().x() - w / 2, area.center().y() - h / 2, w, h)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(PANEL2)
    p.drawRoundedRect(r, 8, 8)
    p.setPen(TEXT)
    p.setFont(px_font(24, 600))
    p.drawText(QRectF(r.left() + 28, r.top() + 20, w - 56, 34), Qt.AlignmentFlag.AlignVCenter, title)
    for i, text in enumerate(steps):
        y = r.top() + 66 + 58 * i
        p.setPen(QPen(ACCENT, 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QPointF(r.left() + 44, y + 22), 15, 15)
        p.setFont(px_font(17, 600))
        p.drawText(QRectF(r.left() + 29, y + 7, 30, 30), Qt.AlignmentFlag.AlignCenter, str(i + 1))
        p.setPen(TEXT)
        p.setFont(px_font(17))
        p.drawText(QRectF(r.left() + 74, y - 2, w - 102, 48), int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignVCenter), text)


class EmptyCard(QWidget):
    """The steps alone, over a map that is already drawn."""

    def __init__(self, title: str, steps: list[str]) -> None:
        super().__init__()
        self.title, self.steps = title, steps
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAccessibleName(" ".join([title, *steps]))

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        draw_steps(p, QRectF(self.rect()), self.title, self.steps)
        p.end()


class BrakeRuler(QWidget):
    """The driver's usual braking point and the reference one on the same stretch of road."""

    def __init__(self) -> None:
        super().__init__()
        self.setFixedHeight(104)
        self.you: float | None = None
        self.ref: float | None = None

    def set_points(self, you: float | None, ref: float | None) -> None:
        self.you, self.ref = you, ref
        self.setVisible(you is not None and ref is not None)
        if you is not None and ref is not None:
            self.setAccessibleName(f"Freni {abs(ref - you):.0f} metri {'prima' if ref > you else 'dopo'} del riferimento")
        self.update()

    def paintEvent(self, _e) -> None:
        if self.you is None or self.ref is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, gap = float(self.width()), self.ref - self.you
        span = max(20.0, abs(gap) * 2.6)                       # metres shown
        x = lambda d: w / 2 + (d - (self.you + self.ref) / 2) / span * w
        road = QRectF(0, 34, w, 34)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(SIDE)
        p.drawRoundedRect(road, 4, 4)
        a, b = sorted((x(self.you), x(self.ref)))
        p.setBrush(QColor(LOSS.red(), LOSS.green(), LOSS.blue(), 90))
        p.drawRect(QRectF(a, 34, b - a, 34))
        p.setPen(QPen(DIM, 1.5))
        step = 5 if span <= 60 else 10
        first = int(np.ceil((self.you + self.ref - span) / 2 / step)) * step
        for d in np.arange(first, first + span, step):
            p.drawLine(QPointF(x(d), 68), QPointF(x(d), 75))
        for d, color, text in ((self.you, TEXT, "tu, in media"), (self.ref, REF, "riferimento")):
            p.setPen(QPen(color, 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
            p.drawLine(QPointF(x(d), 24), QPointF(x(d), 68))
            left = (d < self.you + gap / 2) if gap else color is TEXT
            box = QRectF(x(d) - 206, 2, 200, 20) if left else QRectF(x(d) + 6, 2, 200, 20)
            p.setFont(px_font(16, 500))
            p.drawText(box, Qt.AlignmentFlag.AlignRight if left else Qt.AlignmentFlag.AlignLeft, text)
        if b - a > 34:
            p.setPen(TEXT)
            p.setFont(px_font(19, 700))
            p.drawText(QRectF(a, 34, b - a, 34), Qt.AlignmentFlag.AlignCenter, f"{abs(gap):.0f} m")
        p.setPen(MUTED)
        p.setFont(px_font(14))
        p.drawText(QRectF(0, 82, w, 18), Qt.AlignmentFlag.AlignLeft, f"Una tacca ogni {step} m, la curva è a destra")
        p.end()


class Charts(QWidget):
    """Speed, pedals, steering and delta on the same distance axis, over the reference."""

    hovered = Signal(object)         # distance (m) or None
    LANES = (("speed", "Velocità (km/h)", 0.40), ("pedals", "Gas e freno", 0.24),
             ("steering", "Sterzo", 0.16), ("delta", "Delta (s)", 0.20))
    LEFT, RIGHT, GAP, AXIS, HEAD = 46, 8, 8, 22, 22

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

    def _line(self, p, idx, values, lo, hi, box: QRectF, color, dash=False, width=2.2, fill=False) -> None:
        if values is None:
            return
        v = values[idx]
        ok = np.isfinite(v)
        if ok.sum() < 2:
            return
        xs = self._x(self.ka.reference.d[idx][ok])
        ys = box.bottom() - 4 - (v[ok] - lo) / (hi - lo) * (box.height() - 4 - self.HEAD)
        if fill:
            area = [QPointF(float(xs[0]), box.bottom() - 4), *(QPointF(float(x), float(y)) for x, y in zip(xs, ys)),
                    QPointF(float(xs[-1]), box.bottom() - 4)]
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(color.red(), color.green(), color.blue(), 130))
            p.drawPolygon(QPolygonF(area))
            return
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
            p.drawRoundedRect(box, 4, 4)
            ch = cmp.channels if cmp is not None else {}
            corner_text = ""
            if key == "speed":
                series = [ref.speed * 3.6] + ([ch["speed"] * 3.6] if "speed" in ch else [])
                vals = np.concatenate([s[idx] for s in series])
                lo, hi = float(np.nanmin(vals)) - 4, float(np.nanmax(vals)) + 4
                p.setFont(px_font(13))
                for v in range(int(np.ceil(lo / 50)) * 50, int(hi) + 1, 50):
                    yy = box.bottom() - 4 - (v - lo) / (hi - lo) * (box.height() - 4 - self.HEAD)
                    p.setPen(QPen(PANEL2, 1))
                    p.drawLine(QPointF(box.left(), yy), QPointF(box.right(), yy))
                    p.setPen(MUTED)
                    p.drawText(QRectF(0, yy - 9, self.LEFT - 7, 18), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, str(v))
                self._line(p, idx, series[0], lo, hi, box, REF)
                if len(series) > 1:
                    self._line(p, idx, series[1], lo, hi, box, TEXT)
            elif key == "pedals":
                self._line(p, idx, ch.get("brake"), 0, 1, box, LOSS, fill=True)
                self._line(p, idx, ref.throttle, 0, 1, box, REF, dash=True, width=1.4)
                self._line(p, idx, ref.brake, 0, 1, box, REF, width=1.8)
                self._line(p, idx, ch.get("throttle"), 0, 1, box, GAIN)
                corner_text = "verde il gas, rosso il freno"
            elif key == "steering":
                vals = np.concatenate([s[idx] for s in (ref.steering, ch.get("steering")) if s is not None])
                m = max(0.05, float(np.nanmax(np.abs(vals))))
                self._line(p, idx, ref.steering, -m, m, box, REF)
                self._line(p, idx, ch.get("steering"), -m, m, box, TEXT)
            elif cmp is not None:
                rel = cmp.t - ref.t
                first = next((rel[i] for i in idx if np.isfinite(rel[i])), 0.0)
                rel = rel - first
                m = max(0.03, float(np.nanmax(np.abs(rel[idx])))) if np.isfinite(rel[idx]).any() else 0.03
                mid = box.bottom() - 4 - 0.5 * (box.height() - 4 - self.HEAD)
                p.setPen(QPen(LINE, 1))
                p.drawLine(QPointF(box.left(), mid), QPointF(box.right(), mid))
                self._line(p, idx, rel, -m, m, box, TEXT)
                last = next((rel[i] for i in idx[::-1] if np.isfinite(rel[i])), 0.0)
                corner_text = f"nel tratto {signed(float(last))} s"
            p.setPen(MUTED)
            p.setFont(px_font(14))
            p.drawText(QRectF(box.left() + 8, box.top() + 3, w - 16, 18), Qt.AlignmentFlag.AlignLeft, title)
            p.drawText(QRectF(box.left() + 8, box.top() + 3, w - 16, 18), Qt.AlignmentFlag.AlignRight, corner_text)
            y += total * share + self.GAP
        bottom = y - self.GAP
        for text, d in self.marks:
            if a <= d <= b:
                x = float(self._x(d))
                p.setPen(QPen(MUTED, 1, Qt.PenStyle.DashLine))
                p.drawLine(QPointF(x, 0), QPointF(x, bottom))
                p.setPen(MUTED)
                p.setFont(px_font(14))
                p.drawText(QRectF(x - 60, bottom + 3, 120, 18), Qt.AlignmentFlag.AlignCenter, text)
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
        p.setBrush(ROAD)
        p.drawPolygon(poly(np.vstack([screen(lo), screen(hi)[::-1]])))
        p.setBrush(Qt.BrushStyle.NoBrush)
        lines = [(screen(ref_w), REF, self.ka.corner_summaries[self.corner].ref)]
        if self.cmp is not None and self.cmp.line is not None:
            lines.append((screen(world(offset_of(*self.cmp.line, ref))), TEXT,
                          self.cmp.metrics[self.corner] if self.cmp.metrics else None))
        for a, color, _m in lines:
            p.setPen(QPen(color, 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.drawPolyline(poly(a))
        p.setFont(px_font(13, True))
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
                    p.setPen(KERB)
                    p.drawText(QRectF(q.x() - 9, q.y() - 9, 18, 18), Qt.AlignmentFlag.AlignCenter, sign)
        p.setPen(MUTED)
        p.setFont(px_font(14))
        p.drawText(QRectF(8, 4, self.width() - 16, 20), Qt.AlignmentFlag.AlignLeft,
                   f"Marcia da sinistra a destra · scostamento ingrandito {self.ZOOM:.0f} volte")
        p.drawText(QRectF(8, self.height() - 22, self.width() - 16, 20), Qt.AlignmentFlag.AlignLeft,
                   "F frena · A apice · G gas · in grigio-azzurro la pista usata nei tuoi giri")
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
        p.setFont(px_font(13))
        for i in range(4):
            t = lo + (hi - lo) * i / 3
            p.setPen(QPen(LINE, 1))
            p.drawLine(QPointF(left, y(t)), QPointF(right, y(t)))
            p.setPen(DIM)
            p.drawText(QRectF(0, y(t) - 9, left - 8, 18), Qt.AlignmentFlag.AlignRight, fmt_lap(t))
        for name, color, width in (("typical", MUTED, 1.8), ("best", TEXT, 2.6)):
            pts = [QPointF(x, y(getattr(pt, name))) for x, pt in zip(xs, self.points)]
            p.setPen(QPen(color, width))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPolyline(QPolygonF(pts))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(color)
            for q in pts:
                p.drawEllipse(q, 4, 4)
            if name == "best":
                p.setPen(TEXT)
                p.setFont(px_font(15, True))
                for i in {0, n - 1}:
                    p.drawText(QRectF(pts[i].x() - 50, pts[i].y() - 27, 100, 19), Qt.AlignmentFlag.AlignCenter, fmt_lap(self.points[i].best))
        step = max(1, int(np.ceil(n / max(1.0, (right - left) / 74))))
        for i, (x, pt) in enumerate(zip(xs, self.points)):
            if i % step == 0 or i == n - 1:
                p.setPen(MUTED)
                p.setFont(px_font(13))
                p.drawText(QRectF(x - 40, bottom + 6, 80, 18), Qt.AlignmentFlag.AlignCenter, f"#{pt.session_id}")
        p.end()


class LapBars(QWidget):
    """One bar per lap (taller = faster), the reference highlighted; excluded laps as a thin mark."""

    def __init__(self) -> None:
        super().__init__()
        self.setMinimumHeight(130)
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
        lo = min(times)
        hi = min(max(times), lo * 1.03)                      # an out lap must not flatten the others
        span = max(hi - lo, 0.2)
        slot = self.width() / len(self.laps)
        bw = min(46.0, slot * 0.66)
        base = self.height() - 21.0
        for i, (label, t, valid, is_ref) in enumerate(self.laps):
            x = slot * (i + 0.5)
            h = 14 + max(0.0, hi - t) / span * (base - 38) if valid else 4.0
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(TEXT if is_ref else (ROAD if valid else PANEL2))
            p.drawRoundedRect(QRectF(x - bw / 2, base - h, bw, h), 3, 3)
            p.setPen(MUTED if valid else DIM)
            p.setFont(px_font(13))
            p.drawText(QRectF(x - 30, base + 3, 60, 18), Qt.AlignmentFlag.AlignCenter, label)
            if is_ref or (valid and t == lo):
                p.setPen(TEXT)
                p.setFont(px_font(15, True))
                p.drawText(QRectF(x - 45, base - h - 21, 90, 19), Qt.AlignmentFlag.AlignCenter, fmt_lap(t))
        p.end()


class CornerRow(QPushButton):
    """Name, loss bar and mean time lost of one corner."""

    def __init__(self, number: int, name: str, loss: float | None, scale: float) -> None:
        super().__init__()
        self.setObjectName("corner")
        self.setCheckable(True)
        self.setAutoExclusive(True)
        self.setFixedHeight(30)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(f"{name}, {signed(loss)} secondi")
        self.number, self.name, self.loss, self.scale = number, name, loss, max(scale, 1e-6)

    def paintEvent(self, e) -> None:
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        p.setPen(TEXT)
        p.setFont(px_font(16, True))
        p.drawText(QRectF(10, 0, 76, h), Qt.AlignmentFlag.AlignVCenter,
                   p.fontMetrics().elidedText(self.name, Qt.TextElideMode.ElideRight, 76))
        bar = QRectF(90, h / 2 - 4, w - 90 - 58, 8)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(SIDE)
        p.drawRoundedRect(bar, 2, 2)
        if self.isChecked():
            p.setBrush(ACCENT)
            p.drawRect(QRectF(0, 3, 4, h - 6))
        color = MUTED if self.loss is None or round(self.loss, 2) == 0 else (LOSS if self.loss > 0 else GAIN)
        if self.loss is not None:
            p.setBrush(color)
            p.drawRoundedRect(QRectF(bar.left(), bar.top(), bar.width() * min(1.0, abs(self.loss) / self.scale), 8), 2, 2)
        p.setPen(color)
        p.setFont(px_font(16, True))
        p.drawText(QRectF(w - 56, 0, 48, h), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                   signed(self.loss))
        p.end()
