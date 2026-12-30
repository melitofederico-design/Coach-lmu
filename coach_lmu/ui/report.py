"""Self-contained HTML session report (brief §5). No Qt, no network, no external assets.

Output is deterministic: the same analysis always gives the same bytes (no
timestamps, fixed number formatting, ordered iteration).
"""

from __future__ import annotations

import html
import math

import numpy as np

from coach_lmu.coaching.messages_it import cause_text
from coach_lmu.coaching.session_plan import Coaching
from coach_lmu.core.analysis import KeyAnalysis, LapResult, SessionAnalysis
from coach_lmu.core.laps import LapTrace
from coach_lmu.core.reference import delta_trace

GAIN = "#1a9850"
LOSS = "#d73027"
REF_COLOR = "#4575b4"
CMP_COLOR = "#f46d43"
IDEAL_COLOR = "#7b3294"
MUTED = "#888"

CSS = """
body{font-family:Segoe UI,Helvetica,Arial,sans-serif;margin:24px;color:#222;max-width:1200px}
h1{font-size:22px;margin:0 0 4px} h2{font-size:18px;margin:28px 0 8px;border-bottom:1px solid #ddd}
h3{font-size:15px;margin:18px 0 6px} .muted{color:#777} .note{background:#fff7e0;border:1px solid #f0d58c;
padding:8px 12px;border-radius:6px;margin:8px 0} table{border-collapse:collapse;font-size:12.5px;margin:6px 0}
th,td{border:1px solid #ddd;padding:3px 7px;text-align:right;white-space:nowrap} th{background:#f4f4f4}
td.l,th.l{text-align:left} .bad{color:#b2182b} .good{color:#1a7f37} .tag{display:inline-block;padding:1px 6px;
border-radius:8px;background:#eee;font-size:11.5px;margin-right:3px} .est{font-style:italic;color:#6a3d9a}
.top{border:1px solid #ddd;border-radius:8px;padding:8px 12px;margin:6px 0} svg text{font-size:11px;fill:#444}
.scroll{overflow-x:auto} .legend span{display:inline-block;margin-right:14px;font-size:12px} .sw{display:inline-block;width:18px;height:3px;
vertical-align:middle;margin-right:4px}
"""


def _f(x, digits: int = 1, unit: str = "") -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "–"
    return f"{x:.{digits}f}{unit}"


def _t(seconds: float | None) -> str:
    if seconds is None or seconds <= 0 or math.isnan(seconds):
        return "–"
    m, s = divmod(seconds, 60.0)
    return f"{int(m)}:{s:06.3f}"


def _signed(x: float | None, digits: int = 3, unit: str = " s") -> str:
    if x is None or math.isnan(x):
        return "–"
    cls = "bad" if x > 0 else ("good" if x < 0 else "")
    return f'<span class="{cls}">{x:+.{digits}f}{unit}</span>'


def _e(text: str) -> str:
    return html.escape(str(text), quote=True)


# --------------------------------------------------------------------------- svg


def _poly(xs: np.ndarray, ys: np.ndarray, color: str, width: float = 1.4, dash: str = "") -> str:
    ok = ~(np.isnan(xs) | np.isnan(ys))
    pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in zip(xs[ok], ys[ok]))
    dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
    return f'<polyline fill="none" stroke="{color}" stroke-width="{width}"{dash_attr} points="{pts}"/>'


def _loss_color(rate: float, scale: float) -> str:
    """Diverging colour for a time-loss rate (s per bin): green gain, red loss."""
    if scale <= 0 or math.isnan(rate):
        return "#999999"
    u = max(-1.0, min(1.0, rate / scale))
    base = (0xdd, 0xdd, 0xdd)
    tgt = (0xd7, 0x30, 0x27) if u > 0 else (0x1a, 0x98, 0x50)
    a = abs(u)
    r, g, b = (round(base[i] + (tgt[i] - base[i]) * a) for i in range(3))
    return f"#{r:02x}{g:02x}{b:02x}"


def track_map(ka: KeyAnalysis, bin_m: float) -> str:
    ref = ka.reference
    x, z = ref.x, ref.z
    xmin, xmax, zmin, zmax = np.nanmin(x), np.nanmax(x), np.nanmin(z), np.nanmax(z)
    size, pad = 520.0, 24.0
    span = max(xmax - xmin, zmax - zmin) or 1.0
    k = (size - 2 * pad) / span
    w_px = (xmax - xmin) * k + 2 * pad
    h_px = (zmax - zmin) * k + 2 * pad

    def px(xx, zz):
        return pad + (xx - xmin) * k, h_px - pad - (zz - zmin) * k

    compare = [lap for lap in ka.valid_laps if not lap.is_reference]
    step = ref.step
    nb = max(1, int(round(bin_m / step)))
    if compare:
        deltas = np.vstack([delta_trace(lap.trace, ref) for lap in compare])
        mean_delta = np.nanmean(deltas, axis=0)
    else:
        mean_delta = np.zeros_like(ref.d)
    rates = [mean_delta[min(i + nb, len(ref.d) - 1)] - mean_delta[i] for i in range(0, len(ref.d) - 1, nb)]
    scale = float(np.nanpercentile(np.abs(rates), 95)) if compare and len(rates) else 0.0
    parts = [f'<svg width="{w_px:.0f}" height="{h_px:.0f}" viewBox="0 0 {w_px:.0f} {h_px:.0f}">']
    for bi, i in enumerate(range(0, len(ref.d) - 1, nb)):
        j = min(i + nb, len(ref.d) - 1)
        xs, ys = px(x[i:j + 1], z[i:j + 1])
        parts.append(_poly(xs, ys, _loss_color(rates[bi], scale), 5.0))
    sx, sy = px(x[0], z[0])
    parts.append(f'<circle cx="{sx:.1f}" cy="{sy:.1f}" r="5" fill="#222"/>'
                 f'<text x="{sx + 8:.1f}" y="{sy - 6:.1f}">Via</text>')
    for c in ka.corners:
        i = int(np.clip(np.searchsorted(ref.d, c.apex_d), 0, len(ref.d) - 1))
        cx, cy = px(x[i], z[i])
        parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="9" fill="white" stroke="#333"/>'
                     f'<text x="{cx:.1f}" y="{cy + 4:.1f}" text-anchor="middle">{c.number}</text>')
    parts.append("</svg>")
    legend = ('<div class="legend"><span><span class="sw" style="background:#1a9850"></span>guadagno</span>'
              '<span><span class="sw" style="background:#d73027"></span>perdita</span>'
              '<span class="muted">media dei giri validi rispetto al riferimento, ogni '
              f'{bin_m:.0f} m · orientamento della mappa da verificare su LMU</span></div>')
    if not compare:
        legend = '<p class="muted">Un solo giro valido: nessun confronto da colorare.</p>'
    return "".join(parts) + legend


def chart(ka: KeyAnalysis, channel: str, title: str, unit: str, scale: float, step_m: float,
          ymin: float | None = None, ymax: float | None = None, with_ideal: bool = False) -> str:
    ref = ka.reference
    cmp_tr = ka.comparison.trace if ka.comparison else None
    width, height, left, right, top, bottom = 1100.0, 165.0, 46.0, 10.0, 26.0, 20.0
    k = max(1, int(round(step_m / ref.step)))
    d = ref.d[::k]
    series: list[tuple[np.ndarray, str, str]] = []
    if channel == "delta":
        if cmp_tr is None:
            return ""
        series.append((delta_trace(cmp_tr, ref)[::k], CMP_COLOR, ""))
        if ka.ideal is not None:
            series.append(((ka.ideal.t - ref.t)[::k], IDEAL_COLOR, "4 3"))
    else:
        series.append((getattr(ref, channel)[::k] * scale, REF_COLOR, ""))
        if cmp_tr is not None:
            series.append((getattr(cmp_tr, channel)[::k] * scale, CMP_COLOR, ""))
        if with_ideal and ka.ideal is not None:
            series.append((ka.ideal.speed[::k] * scale, IDEAL_COLOR, "4 3"))
    vals = np.concatenate([s[0] for s in series])
    lo = float(np.nanmin(vals)) if ymin is None else ymin
    hi = float(np.nanmax(vals)) if ymax is None else ymax
    if channel == "delta":
        m = max(abs(lo), abs(hi), 0.05)
        lo, hi = -m, m
    if hi - lo < 1e-9:
        hi = lo + 1.0
    L = float(ref.d[-1]) or 1.0

    def sx(dd):
        return left + dd / L * (width - left - right)

    def sy(v):
        return top + (hi - v) / (hi - lo) * (height - top - bottom)

    parts = [f'<svg width="{width:.0f}" height="{height:.0f}" viewBox="0 0 {width:.0f} {height:.0f}">',
             f'<text x="{left}" y="13" style="font-weight:600">{_e(title)} ({_e(unit)})</text>',
             f'<line x1="{left}" y1="{sy(lo):.1f}" x2="{width - right}" y2="{sy(lo):.1f}" stroke="#ccc"/>']
    for v in (lo, hi):
        parts.append(f'<text x="{left - 4}" y="{sy(v) + 4:.1f}" text-anchor="end">{v:.0f}</text>'
                     if abs(hi - lo) >= 5 else
                     f'<text x="{left - 4}" y="{sy(v) + 4:.1f}" text-anchor="end">{v:.2f}</text>')
    if channel == "delta":
        parts.append(f'<line x1="{left}" y1="{sy(0):.1f}" x2="{width - right}" y2="{sy(0):.1f}" stroke="#aaa"/>')
    for c in ka.corners:
        xx = sx(c.apex_d)
        parts.append(f'<line x1="{xx:.1f}" y1="{top}" x2="{xx:.1f}" y2="{height - bottom}" stroke="#eee"/>'
                     f'<text x="{xx:.1f}" y="{height - 6}" text-anchor="middle">{c.number}</text>')
    for values, color, dash in series:
        parts.append(_poly(sx(d), sy(values), color, 1.3, dash))
    parts.append("</svg>")
    return "".join(parts)


# --------------------------------------------------------------------------- tables


def laps_table(ka: KeyAnalysis) -> str:
    rows = []
    for lap in ka.laps:
        tags = "".join(f'<span class="tag">{_e(r)}</span>' for r in lap.status.reasons) or \
            '<span class="tag" style="background:#d9f0d3">valido</span>'
        if lap.is_reference:
            tags += '<span class="tag" style="background:#c6dbef">riferimento</span>'
        if ka.comparison is lap:
            tags += '<span class="tag" style="background:#fdd0a2">confronto</span>'
        rows.append(f'<tr><td class="l">{_e(lap.label)}</td><td>{_t(lap.lap_time if lap.raw.closed else None)}</td>'
                    f'<td>{_signed(lap.delta_ref) if lap.raw.closed else "–"}</td><td class="l">{tags}</td></tr>')
    return ('<table><tr><th class="l">Giro</th><th>Tempo</th><th>Δ riferimento</th><th class="l">Stato</th></tr>'
            + "".join(rows) + "</table>")


def corner_tables(ka: KeyAnalysis, co: Coaching | None = None) -> str:
    a = ['<table><tr><th class="l">Curva</th><th>Staccata (m)</th><th>Pressione max</th><th>Dist. frenata (m)</th>'
         '<th>Durata (s)</th><th>Trail braking (m)</th><th>Inserimento (m)</th><th>Vmin (km/h)</th>'
         '<th>Apice (m)</th><th>Marcia min</th><th>Gas &gt;10% (m)</th><th>Gas pieno (m)</th>'
         '<th>V uscita (km/h)</th></tr>']
    b = ['<table><tr><th class="l">Curva</th><th>Tempo tratto rif. (s)</th><th>Tratto ideale (s)</th>'
         '<th>Perdita media vs rif.</th><th>vs ideale</th><th>σ staccata (m)</th><th>σ Vmin (km/h)</th>'
         '<th>Vmin migliore</th><th>Al centro curva vs rif. (m)</th><th>Confidenza</th>'
         '<th class="l">Margine staccata <span class="est">(stima)</span></th><th class="l">Consiglio</th></tr>']
    for s in ka.corner_summaries:
        r = s.ref
        name = f"{s.corner.number} · {_e(s.corner.name)}" if s.corner.name != f"Curva {s.corner.number}" \
            else _e(s.corner.name)
        a.append(f'<tr><td class="l">{name}</td><td>{_f(r.brake_point, 0)}</td>'
                 f'<td>{_f(None if r.brake_peak is None else r.brake_peak * 100, 0, "%")}</td>'
                 f'<td>{_f(r.brake_distance, 0)}</td><td>{_f(r.brake_duration, 2)}</td><td>{_f(r.trail_brake, 0)}</td>'
                 f'<td>{_f(r.turn_in, 0)}</td><td>{_f(r.vmin_kmh, 1)}</td><td>{_f(r.apex, 0)}</td>'
                 f'<td>{r.min_gear if r.min_gear is not None else "–"}</td><td>{_f(r.throttle_on, 0)}</td>'
                 f'<td>{_f(r.full_throttle, 0)}</td><td>{_f(r.exit_speed_kmh, 1)}</td></tr>')
        if s.estimate is not None:
            est = f'<span class="est">stima: fino a {s.estimate.shift_m:.0f} m più tardi</span>'
        elif not ka.enough_laps:
            est = '<span class="muted">servono più giri</span>'
        else:
            est = '<span class="muted">nessun margine dimostrato</span>'
        inside = "–" if s.inside_at_apex is None else (
            f"{abs(s.inside_at_apex):.1f} " + ("più all'interno" if s.inside_at_apex > 0 else "più all'esterno"))
        b.append(f'<tr><td class="l">{name}</td><td>{_f(r.segment_time, 3)}</td><td>{_f(s.ideal_segment_time, 3)}</td>'
                 f'<td>{_signed(s.loss_vs_ref)}</td><td>{_signed(s.loss_vs_ideal)}</td>'
                 f'<td>{_f(s.brake_point_std, 1)}</td><td>{_f(s.vmin_std, 1)}</td><td>{_f(s.vmin_best, 1)}</td>'
                 f'<td>{inside}</td><td>{s.confidence:.2f}</td><td class="l">{est}</td>'
                 f'<td class="l">{_advice_cell(co, s.corner.number)}</td></tr>')
    a.append("</table>")
    b.append("</table>")
    return ('<h3>Frenata, ingresso e uscita (giro di riferimento)</h3><div class="scroll">' + "".join(a)
            + '</div><h3>Tempi e costanza (giri validi della sessione)</h3><div class="scroll">' + "".join(b)
            + "</div>")


def lap_detail(ka: KeyAnalysis) -> str:
    out = ['<details><summary>Metriche di ogni giro, curva per curva</summary>']
    for ci, c in enumerate(ka.corners):
        out.append(f'<h3>{_e(c.name)}</h3><div class="scroll"><table><tr><th class="l">Giro</th><th>Staccata</th><th>Pressione</th>'
                   '<th>Vmin</th><th>Apice</th><th>Marcia</th><th>Gas</th><th>Gas pieno</th><th>V uscita</th>'
                   '<th>Tempo tratto</th><th>Δ rif.</th><th>Δ ideale</th></tr>')
        for lap in ka.laps:
            if not lap.metrics:
                continue
            m = lap.metrics[ci]
            mark = "" if lap.valid else ' class="muted"'
            out.append(f'<tr{mark}><td class="l">{_e(lap.label)}</td><td>{_f(m.brake_point, 0)}</td>'
                       f'<td>{_f(None if m.brake_peak is None else m.brake_peak * 100, 0, "%")}</td>'
                       f'<td>{_f(m.vmin_kmh, 1)}</td><td>{_f(m.apex, 0)}</td>'
                       f'<td>{m.min_gear if m.min_gear is not None else "–"}</td><td>{_f(m.throttle_on, 0)}</td>'
                       f'<td>{_f(m.full_throttle, 0)}</td><td>{_f(m.exit_speed_kmh, 1)}</td>'
                       f'<td>{_f(m.segment_time, 3)}</td><td>{_signed(m.delta_ref)}</td>'
                       f'<td>{_signed(m.delta_ideal)}</td></tr>')
        out.append("</table></div>")
    out.append("</details>")
    return "".join(out)


def _advice_cell(co: Coaching | None, number: int) -> str:
    if co is None or not co.enough_laps:
        return '<span class="muted">–</span>'
    a = co.advice.get(number)
    if a is None:
        return '<span class="muted">nessuna correzione</span>'
    return f'<span class="est">{_e(a.short)}</span>' if a.estimate else _e(a.short)


def coaching_section(ka: KeyAnalysis, co: Coaching | None) -> str:
    if co is None:
        return ""
    if not co.enough_laps:
        return f'<div class="note">{_e(co.note)}</div>'
    out = []
    if co.reinforcements:
        out.append("<h3>Cosa è migliorato</h3>")
        out += [f'<div class="top good">★ {_e(r.text)}</div>' for r in co.reinforcements]
    out.append(f"<h3>I {len(co.priorities)} consigli prioritari</h3>" if co.priorities else "")
    for i, a in enumerate(co.priorities, start=1):
        cls = ' class="est"' if a.estimate else ""
        out.append(f'<div class="top"><b>{i}.</b> <span{cls}>{_e(a.text)}</span><br><span class="muted">perdi in media '
                   f'{a.loss_s:+.3f} s a giro in questa curva · priorità {a.priority:.3f} '
                   f'(tempo perso × costanza {a.consistency:.2f}) · confidenza {a.confidence:.2f}</span></div>')
    if co.note:
        out.append(f'<p class="muted">{_e(co.note)}</p>')
    if co.plan:
        out.append(f"<h3>Piano per la prossima sessione: le {len(co.plan)} curve dove perdi più tempo</h3><ol>")
        by_no = {s.corner.number: s for s in ka.corner_summaries}
        for item in co.plan:
            s = by_no[item.corner]
            why = f"<b>Perché:</b> {_e(cause_text(s.cause))}<br>" if s.cause is not None and item.advice is not None else ""
            out.append(f"<li><b>{_e(item.name)}</b> — perdi in media {_signed(s.loss_vs_ref)} a giro rispetto al "
                       f"riferimento ({_signed(s.loss_vs_ideal)} rispetto al giro ideale).<br>"
                       f"{why}<b>Esercizio:</b> {_e(item.exercise)}</li>")
        out.append("</ol>")
    return "".join(out)


def top_section(ka: KeyAnalysis) -> str:
    if not ka.enough_laps:
        return (f'<div class="note">Servono almeno 3 giri validi con questa auto, pista e condizioni per '
                f'indicare le curve prioritarie: ne hai {ka.n_valid_total}.</div>')
    if not ka.top_corners:
        return '<p class="muted">Nessun confronto disponibile (un solo giro valido in questa sessione).</p>'
    by_no = {s.corner.number: s for s in ka.corner_summaries}
    out = []
    for rank, no in enumerate(ka.top_corners, start=1):
        s = by_no[no]
        out.append(f'<div class="top"><b>{rank}. {_e(s.corner.name)}</b> — perdi in media '
                   f'{_signed(s.loss_vs_ref)} rispetto al riferimento e {_signed(s.loss_vs_ideal)} rispetto al '
                   f'giro ideale · σ staccata {_f(s.brake_point_std, 1)} m · confidenza {s.confidence:.2f}</div>')
    return "".join(out)


# --------------------------------------------------------------------------- page


def key_section(ka: KeyAnalysis, cfg: dict, co: Coaching | None = None) -> str:
    rcfg = cfg["report"]
    head = f"<h2>{_e(ka.key.as_text())}</h2>"
    if ka.reference is None:
        return head + laps_table(ka) + ('<div class="note">Nessun giro valido completo: niente riferimento '
                                         'né analisi per questa combinazione.</div>')
    info = [f"Riferimento: <b>{_t(ka.reference.lap_time)}</b> ({_e(ka.reference_source)})"]
    if ka.ideal is not None:
        info.append(f"Giro ideale: <b>{_t(ka.ideal.time)}</b> "
                    f"({_signed(ka.ideal.time - ka.reference.lap_time)}, {len(ka.ideal.pieces)} tratti"
                    + (f", {ka.ideal.merged_junctions} "
                       + ("raccordo unito" if ka.ideal.merged_junctions == 1 else "raccordi uniti")
                       + " per differenza di velocità" if ka.ideal.merged_junctions else "") + ")")
    if ka.comparison is not None:
        info.append(f"Confronto nei grafici: {_e(ka.comparison.label)} ({_t(ka.comparison.lap_time)})")
    info.append(f"Giri validi: {ka.n_valid_session} in questa sessione"
                + (f", {ka.prior_used} da sessioni precedenti" if ka.prior_used else ""))
    parts = [head, "<p>" + " · ".join(info) + "</p>"]
    if not ka.enough_laps:
        parts.append(f'<div class="note">Con meno di {cfg["reference"]["min_valid_laps"]} giri validi '
                     'le stime e le priorità non vengono mostrate: le metriche sono solo informative.</div>')
    parts += [coaching_section(ka, co) if co is not None and co.enough_laps
              else "<h3>Le curve dove perdi più tempo</h3>" + top_section(ka),
              "<h3>Giri</h3>", laps_table(ka),
              "<h3>Mappa: dove guadagni e dove perdi</h3>", track_map(ka, rcfg["map_bin_m"]),
              "<h3>Telemetria sovrapposta al riferimento</h3>",
              '<div class="legend"><span><span class="sw" style="background:#4575b4"></span>riferimento</span>'
              '<span><span class="sw" style="background:#f46d43"></span>confronto</span>'
              '<span><span class="sw" style="background:#7b3294"></span>ideale</span></div>',
              chart(ka, "speed", "Velocità", "km/h", 3.6, rcfg["chart_step_m"], with_ideal=True),
              chart(ka, "delta", "Delta tempo (+ = più lento del riferimento)", "s", 1.0, rcfg["chart_step_m"]),
              chart(ka, "brake", "Freno", "%", 100.0, rcfg["chart_step_m"], 0.0, 100.0),
              chart(ka, "throttle", "Gas", "%", 100.0, rcfg["chart_step_m"], 0.0, 100.0),
              chart(ka, "steering", "Sterzo", "%", 100.0, rcfg["chart_step_m"], -100.0, 100.0),
              "<h2>Curve</h2>", corner_tables(ka, co), lap_detail(ka),
              f'<p class="muted">Larghezza utile stimata dall\'inviluppo dei tuoi giri validi: '
              f'{_f(float(np.nanmedian(ka.trajectory.usable_width)), 1)} m (mediana), '
              f'{_f(float(np.nanmax(ka.trajectory.usable_width)), 1)} m (massimo). È un limite inferiore: '
              f'misura solo la parte di pista che hai usato.</p>']
    return "".join(parts)


def render(analysis: SessionAnalysis, cfg: dict, title: str, coachings: dict[str, Coaching] | None = None) -> str:
    body = [f"<h1>Coach LMU · {_e(title)}</h1>",
            f'<p class="muted">Telemetria a {analysis.rate_hz:.0f} Hz · {analysis.total_laps} giri registrati. '
            'Il riferimento è il tuo miglior giro valido o, se l&#39;hai scelto, il giro più '
            'veloce visto con la tua stessa auto; il giro ideale unisce i tuoi tratti migliori. '
            'Le stime sono indicate come tali.</p>']
    if not analysis.keys:
        body.append('<div class="note">La registrazione non contiene giri.</div>')
    for ka in analysis.keys:
        body.append(key_section(ka, cfg, (coachings or {}).get(ka.key.as_id())))
    return ('<!DOCTYPE html><html lang="it"><head><meta charset="utf-8">'
            f'<title>Coach LMU · {_e(title)}</title><style>{CSS}</style></head><body>'
            + "".join(body) + "</body></html>\n")
