"""Coaching for one reference key: advice per corner, priorities, reinforcement, next-session plan. Pure."""

from __future__ import annotations

from dataclasses import dataclass, field

from coach_lmu.coaching import messages_it as M
from coach_lmu.coaching.rules import Advice, Reinforcement, corner_advice, reinforcement
from coach_lmu.core.analysis import KeyAnalysis
from coach_lmu.core.causes import Cause


@dataclass
class PlanItem:
    corner: int
    name: str
    loss_s: float
    advice: Advice | None          # None: time lost without a clear cause in the metrics
    exercise: str


@dataclass
class Coaching:
    enough_laps: bool
    note: str                                        # shown when there is no advice at all
    advice: dict[int, Advice] = field(default_factory=dict)     # corner number -> advice
    priorities: list[Advice] = field(default_factory=list)      # top N by priority
    plan: list[PlanItem] = field(default_factory=list)          # top N corners by time lost, with exercise
    reinforcements: list[Reinforcement] = field(default_factory=list)

    def history(self) -> list[dict]:
        """What to remember for the next session's reinforcement."""
        return [{"corner": a.corner, "kind": a.kind.value, "metric": a.metric, "baseline": a.baseline,
                 "direction": a.direction, "text": a.text, "short": a.short, "target": a.target,
                 "priority": a.priority} for a in self.advice.values()]


def _without_advice(cause: Cause | None, rival: bool) -> str:
    if cause is None:
        return M.NO_CLEAR_CAUSE_RIVAL if rival else M.NO_CLEAR_CAUSE
    return " ".join(t for t in (M.cause_text(cause), M.CAUSE_EXERCISES.get(cause.kind)) if t)


def coach(ka: KeyAnalysis, cfg: dict, previous: list[dict] | None = None) -> Coaching:
    """``cfg`` is the whole config; ``previous`` the advice history of the last earlier session."""
    ccfg = cfg["coaching"]
    if not ka.enough_laps:
        return Coaching(False, M.NOT_ENOUGH_LAPS.format(n=cfg["reference"]["min_valid_laps"],
                                                        have=ka.n_valid_total))
    out = Coaching(True, "")
    last_n = cfg["metrics"]["consistency_last_n_laps"]
    session_valid = [lap for lap in ka.valid_laps if lap.metrics][-last_n:]
    recent_by_corner = {s.corner.number: [lap.metrics[i] for lap in session_valid]
                        for i, s in enumerate(ka.corner_summaries)}
    for s in ka.corner_summaries:
        adv = corner_advice(s, recent_by_corner[s.corner.number], ccfg, cfg["braking_margin"]["max_shift_m"])
        if adv is not None:
            out.advice[s.corner.number] = adv
    n = ccfg["session_plan_corners"]
    out.priorities = sorted(out.advice.values(), key=lambda a: (-a.priority, -a.loss_s, a.corner))[:n]
    causes = {s.corner.number: s.cause for s in ka.corner_summaries}
    names = {s.corner.number: s.corner.name for s in ka.corner_summaries}
    losses = {s.corner.number: s.loss_vs_ref for s in ka.corner_summaries}
    for number in ka.top_corners:
        loss = losses[number]
        if loss is None or loss <= 0 or len(out.plan) >= n:
            continue
        adv = out.advice.get(number)
        out.plan.append(PlanItem(number, names[number], loss, adv,
                                 adv.exercise if adv is not None
                                 else _without_advice(causes[number], ka.rival)))
    for prev in previous or []:
        if prev["corner"] in recent_by_corner:
            r = reinforcement(prev, recent_by_corner[prev["corner"]], names[prev["corner"]], ccfg)
            if r is not None:
                out.reinforcements.append(r)
    if not out.advice and not any(causes.values()):
        out.note = M.NO_ADVICE_ANY
    return out
