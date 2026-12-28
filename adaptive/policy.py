"""Decision layer: which reading mode does this unit need for this reader?

Two policies, evaluated in this order:

L0 -- rule policy
    A "zone of proximal development" band. The unit is served in the hardest
    mode whose predicted comprehension probability stays inside the desirable
    difficulty band (0.62 <= p <= 0.90); below that band the reader gets a
    scaffolded BUILD instead. Deterministic, explainable, and safe for a brand
    new user with zero interaction history.

L1 -- LinUCB contextual bandit (Li et al., 2010)
    Once the reader has produced enough feedback events, each arm (mode) keeps
    a ridge-regression estimate of its payoff on a context vector built from
    the ability profile, the unit difficulty and the PMER type. Selection
    maximises ``theta_hat . x + alpha * sqrt(x' A^-1 x)`` -- exploit plus an
    explicit exploration bonus. This is what turns the reader from "a
    questionnaire result" into an online-learning system.

Linear algebra is written by hand because the deployment host has no numpy.
"""

import math

from . import model

MODES = ("SKIM", "BUILD", "DEEP", "CHECK")
MODE_LABEL_ZH = {"SKIM": "\u901f\u8bfb", "BUILD": "\u642d\u5efa", "DEEP": "\u6df1\u8bfb", "CHECK": "\u68c0\u6d4b"}
MODE_LABEL_EN = {"SKIM": "Skim", "BUILD": "Build", "DEEP": "Deep", "CHECK": "Check"}
MODE_HINT_ZH = {
    "SKIM": "\u53ea\u7ed9\u7ed3\u8bba\u548c\u5173\u952e\u8bcd\uff0c\u4e0d\u5c55\u5f00\u63a8\u5bfc",
    "BUILD": "\u5148\u94fa\u4e13\u4e1a\u672f\u8bed\u548c\u524d\u7f6e\u6982\u5ff5\uff0c\u518d\u8bfb\u539f\u53e5",
    "DEEP": "\u9010\u53e5\u5c55\u5f00\uff0c\u8865\u6570\u636e\u8bfb\u6cd5\u4e0e\u5b9e\u9a8c\u7ec6\u8282",
    "CHECK": "\u5148\u505a\u4e00\u9053\u6821\u9a8c\u9898\uff0c\u518d\u51b3\u5b9a\u8981\u4e0d\u8981\u91cd\u8bfb",
}

# A unit whose predicted comprehension is this high is "mastered" and can be
# collapsed in the table of contents (adaptive navigation support).
NAV_MASTERED = 0.85
NAV_SUPPORT = 0.45


def _band_choice(theta_ab, b_unit):
    p = {m: model.p_correct(theta_ab, b_unit, model.MODE_DELTA[m]) for m in MODES}
    if p["DEEP"] >= 0.72:
        return "DEEP", p, "deep_within_reach"
    if p["BUILD"] >= 0.62:
        return "BUILD", p, "band_build"
    if p["SKIM"] >= 0.45:
        return "SKIM", p, "skim_only"
    return "BUILD", p, "scaffold_forced"


def rule_choice(theta_ab, b_unit, unit_type, mastery, concept=None):
    """Return (mode, probabilities, reason_codes)."""
    mode, p, code = _band_choice(theta_ab, b_unit)
    reasons = [code]

    p_mastery = 0.0
    if concept and concept in mastery:
        # Mastery forgets: use the decayed posterior, not the raw value stored
        # the last time the concept was practised.
        p_mastery = float(model.mastery_now(mastery[concept]))

    if p_mastery >= 0.85 and unit_type in ("CLAIM", "TERM"):
        reasons.append("mastery_high_check")
        return "CHECK", p, reasons

    if unit_type == "EVIDENCE" and mode in ("SKIM", "BUILD"):
        # Evidence is where weak statistics hurt most: prefer the scaffolded
        # build even when a skim would technically be "doable".
        if p["DEEP"] >= 0.55:
            reasons.append("evidence_deep")
            return "DEEP", p, reasons
        reasons.append("evidence_scaffold")
        return "BUILD", p, reasons

    if unit_type == "TERM" and mode == "DEEP":
        reasons.append("glossary_downgrade")
        return "BUILD", p, reasons

    return mode, p, reasons


def _solve(matrix, vector):
    """Gaussian elimination with partial pivoting; returns None if singular."""
    n = len(vector)
    a = [row[:] + [vector[i]] for i, row in enumerate(matrix)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(a[r][col]))
        if abs(a[pivot][col]) < 1e-12:
            return None
        if pivot != col:
            a[col], a[pivot] = a[pivot], a[col]
        pv = a[col][col]
        for j in range(col, n + 1):
            a[col][j] /= pv
        for r in range(n):
            if r == col:
                continue
            factor = a[r][col]
            if factor == 0.0:
                continue
            for j in range(col, n + 1):
                a[r][j] -= factor * a[col][j]
    return [a[i][n] for i in range(n)]


class LinUCB:
    """Disjoint linear UCB: one ridge model per arm."""

    def __init__(self, alpha=0.55, lam=1.0):
        self.alpha = alpha
        self.lam = lam

    def _arm(self, state, mode, dim):
        arms = state.setdefault("bandit", {}).setdefault("arms", {})
        arm = arms.get(mode)
        if not arm or arm.get("dim") != dim:
            arm = {
                "dim": dim,
                "A": [[self.lam if i == j else 0.0 for j in range(dim)] for i in range(dim)],
                "b": [0.0] * dim,
                "n": 0,
                "reward_sum": 0.0,
            }
            arms[mode] = arm
        return arm

    def scores(self, state, x):
        dim = len(x)
        out = {}
        for mode in MODES:
            arm = self._arm(state, mode, dim)
            theta_hat = _solve(arm["A"], arm["b"]) or [0.0] * dim
            exploit = sum(theta_hat[i] * x[i] for i in range(dim))
            w = _solve(arm["A"], x) or [0.0] * dim
            variance = sum(x[i] * w[i] for i in range(dim))
            bonus = self.alpha * math.sqrt(max(0.0, variance))
            out[mode] = round(exploit + bonus, 6)
        return out

    def update(self, state, mode, x, reward):
        dim = len(x)
        arm = self._arm(state, mode, dim)
        for i in range(dim):
            if x[i] == 0.0:
                continue
            for j in range(dim):
                arm["A"][i][j] += x[i] * x[j]
        for i in range(dim):
            arm["b"][i] += reward * x[i]
        arm["n"] += 1
        arm["reward_sum"] = round(arm["reward_sum"] + reward, 4)
        state.setdefault("bandit", {})["n_total"] = int(state["bandit"].get("n_total", 0)) + 1


def context_vector(theta, ability, b_unit, unit_type, prev_mode, n_total):
    from . import units as _units

    x = [1.0]
    for dim in model.THETA_DIMS:
        x.append(float(theta.get(dim, 0.0)))
    x.append(float(b_unit))
    for t in _units.UNIT_TYPES:
        x.append(1.0 if unit_type == t else 0.0)
    for m in MODES:
        x.append(1.0 if prev_mode == m else 0.0)
    x.append(min(1.0, n_total / 50.0))
    return x


MIN_EVENTS_FOR_BANDIT = 16


def choose(state, unit, concept=None):
    """Pick a mode plus a human-readable rationale."""
    theta = state.get("theta", {})
    ab = model.ability(theta)
    b_unit = float(unit.get("b", 0.0))
    unit_type = unit.get("type", "CLAIM")
    prev_mode = state.get("last_mode")
    n_total = int(state.get("bandit", {}).get("n_total", 0))

    rule_mode, probs, reasons = rule_choice(ab, b_unit, unit_type, state.get("mastery", {}), concept)

    if n_total < MIN_EVENTS_FOR_BANDIT:
        return {
            "mode": rule_mode,
            "policy": "L0-rule",
            "reasons": reasons,
            "p": {k: round(v, 3) for k, v in probs.items()},
            "bandit_scores": None,
        }

    x = context_vector(theta, ab, b_unit, unit_type, prev_mode, n_total)
    scores = LinUCB().scores(state, x)
    best = max(scores, key=lambda m: scores[m])
    # Keep the bandit on a leash while it is still cold: it may only override
    # the rule policy by one step of intensity.
    order = list(MODES)
    if abs(order.index(best) - order.index(rule_mode)) > 1:
        best = rule_mode
        reasons = reasons + ["bandit_clipped"]
    else:
        reasons = reasons + ["bandit_pick"]
    return {
        "mode": best,
        "policy": "L1-LinUCB",
        "reasons": reasons,
        "p": {k: round(v, 3) for k, v in probs.items()},
        "bandit_scores": scores,
    }


def nav_flag(prob_build):
    if prob_build >= NAV_MASTERED:
        return "mastered"
    if prob_build >= 0.62:
        return "flow"
    if prob_build >= NAV_SUPPORT:
        return "stretch"
    return "support"
