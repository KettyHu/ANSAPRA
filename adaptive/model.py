"""Learner model, item calibration and the psychometric core.

Implemented ideas (all standard, none invented):
  * 2PL-style IRT for a reading unit: P(comprehend) = 1/(1+exp(-a*(theta-b-delta)))
  * Elo rating for online item calibration (b_u) and for the coarse ability
    estimate; this is the same trick Duolingo uses to place learners on a
    shared scale.
  * Bayesian Knowledge Tracing (Corbett & Anderson, 1995) for per-concept
    mastery with slip / guess / learn parameters.
  * Exponential forgetting so mastery decays between sessions.

All state lives in plain dicts so it can be serialised to JSON.
"""

import math
import time

THETA_DIMS = ("vocab", "concept", "method", "stat", "lang")
DIM_WEIGHTS = {"vocab": 0.30, "concept": 0.32, "method": 0.16, "stat": 0.14, "lang": 0.08}

# Mode difficulty offsets on the same Elo scale as b_u.
MODE_DELTA = {"SKIM": -0.55, "BUILD": -0.10, "DEEP": 0.22, "CHECK": 0.38}

DEFAULT_THETA = 0.0


def clamp(value, lo=-3.0, hi=3.0):
    return max(lo, min(hi, round(float(value), 4)))


def ability(theta):
    """Collapse the five-dimension profile into one scalar on the Elo scale."""
    total = 0.0
    for dim in THETA_DIMS:
        total += DIM_WEIGHTS[dim] * float(theta.get(dim, DEFAULT_THETA))
    return clamp(total)


def p_correct(theta_ability, b_unit, delta=0.0, a=1.0):
    """Probability that this reader comprehends this unit under this mode."""
    z = a * (theta_ability - (b_unit + delta))
    if z < -30:
        return 0.0
    if z > 30:
        return 1.0
    return 1.0 / (1.0 + math.exp(-z))


def elo_update(b_unit, observed, predicted, n_obs, k0=0.8, shrink=12.0):
    """Move an item's difficulty toward the observed outcome.

    K decays with the number of observations so a single click cannot move a
    unit by a full point. Observed = 1 means the reader coped (unit was too
    easy -> b goes up); observed = 0 means it was too hard (b goes down).
    """
    k = k0 / (1.0 + n_obs / shrink)
    return round(b_unit + k * (observed - predicted), 4)


def theta_update(theta, delta_dims, observed, predicted, eta=0.30):
    """Gradient step on the ability dimensions that the unit actually loads.

    Only the dimensions the unit exercises move, which keeps the vector
    interpretable instead of collapsing into one blob after ten taps.
    """
    updated = dict(theta)
    err = (observed - predicted) * eta
    for dim, load in delta_dims.items():
        if dim not in updated:
            continue
        updated[dim] = clamp(float(updated[dim]) + err * load)
    return updated


def bkt_update(p_know, correct, slip=0.10, guess=0.20, learn=0.12):
    """One Bayesian Knowledge Tracing step, including the learning transition."""
    p = max(0.01, min(0.99, float(p_know)))
    if correct:
        num = p * (1.0 - slip)
        den = num + (1.0 - p) * guess
    else:
        num = p * slip
        den = num + (1.0 - p) * (1.0 - guess)
    posterior = num / den if den else p
    learned = posterior + (1.0 - posterior) * learn
    return round(max(0.01, min(0.99, learned)), 4)


# Half-life (days) of the exponential forgetting curve for concept mastery.
MASTERY_HALF_LIFE_DAYS = 21.0


def decay(p_know, last_seen_ts, now_ts=None, half_life_days=21.0):
    """Exponential forgetting between sessions.

    A reader who mastered a concept 21 days ago keeps only half of that
    mastery if they never practised it again; after 42 days a quarter.
    """
    now_ts = now_ts or time.time()
    days = max(0.0, (now_ts - float(last_seen_ts or now_ts)) / 86400.0)
    if days <= 0:
        return p_know
    return round(p_know * (0.5 ** (days / half_life_days)), 4)


def mastery_now(entry, now_ts=None, half_life_days=MASTERY_HALF_LIFE_DAYS):
    """Effective mastery of a stored BKT entry at ``now_ts``.

    ``entry`` is ``{"p": posterior after the last observation, "n": count,
    "t": timestamp of that observation}``. Between observations the posterior
    walks down the exponential forgetting curve, so a concept practised long
    ago is not treated as freshly mastered by the planner or the profile.
    Returns 0.0 for a missing entry and the stored ``p`` unchanged when the
    entry carries no timestamp.
    """
    if not entry:
        return 0.0
    if isinstance(entry, (int, float)):
        # Tolerate a bare probability written by older or hand-edited state.
        return round(float(entry), 4)
    p = float(entry.get("p", 0.0))
    last = entry.get("t")
    if not last:
        return round(p, 4)
    return decay(p, last, now_ts=now_ts, half_life_days=half_life_days)


def unit_dims(unit_type):
    """Which ability dimensions a PMER move loads, used for the theta update."""
    if unit_type == "METHOD":
        return {"method": 1.0, "vocab": 0.4, "lang": 0.2}
    if unit_type == "EVIDENCE":
        return {"stat": 1.0, "method": 0.35, "concept": 0.25}
    if unit_type == "TERM":
        return {"vocab": 1.0, "concept": 0.5}
    if unit_type == "CONTEXT":
        return {"vocab": 0.8, "concept": 0.3}
    return {"concept": 1.0, "vocab": 0.3, "lang": 0.2}


def prior_from_questionnaire(questionnaire):
    """Map the intake questionnaire onto a starting theta vector.

    This is a *prior*, i.e. it sets the starting point before any behaviour is
    observed. Every later tap on the reader moves it. Values are on the same
    [-3, 3] scale as the rest of the model.
    """
    q = questionnaire or {}
    theta = {dim: 0.0 for dim in THETA_DIMS}

    grade_map = {"A": -0.5, "B": 0.0, "C": 0.5, "D": 0.9}
    theta["vocab"] += grade_map.get(q.get("grade", "B"), 0.0)

    freq = {"A": 0.6, "B": 0.2, "C": -0.3}.get(q.get("learning_frequency", "B"), 0.0)
    theta["vocab"] += freq * 0.5
    theta["concept"] += freq

    interests = q.get("interests") or {}
    if isinstance(interests, dict) and interests:
        try:
            avg = sum(float(v) for v in interests.values() if v) / max(1, len(interests))
            theta["concept"] += (avg - 3.0) * 0.35
        except (TypeError, ValueError):
            pass

    abilities = q.get("scientific_abilities") or {}
    if isinstance(abilities, dict):
        try:
            vals = [float(abilities.get(k, 3)) for k in ("thinking", "insight", "sensitivity", "interdisciplinary")]
            mean = sum(vals) / max(1, len(vals))
            theta["method"] += (mean - 3.0) * 0.45
            theta["concept"] += (mean - 3.0) * 0.20
        except (TypeError, ValueError):
            pass

    criteria = q.get("evaluation_criteria") or []
    if isinstance(criteria, list):
        if "C" in criteria:
            theta["stat"] += 0.6
        if "B" in criteria:
            theta["method"] += 0.3
        if "D" in criteria:
            theta["concept"] += 0.3

    try:
        score = int(q.get("paper_evaluation_score", 3))
        # Lower score = better calibration in the current instrument.
        theta["stat"] += (3 - score) * 0.25
    except (TypeError, ValueError):
        pass

    system = q.get("education_system")
    if system == "A":
        theta["lang"] += 0.5
        theta["vocab"] += 0.2

    correct = 0
    asked = 0
    for key in ("physics_question", "chemistry_question", "biology_question", "astronomy_question", "geology_question"):
        if key in q:
            asked += 1
            if str(q[key]).upper() == "B":
                correct += 1
    if asked:
        theta["concept"] += (correct / float(asked) - 0.5) * 1.2

    for dim in THETA_DIMS:
        theta[dim] = clamp(theta[dim])
    return theta


def new_state(prior_theta=None):
    theta = prior_theta or {dim: 0.0 for dim in THETA_DIMS}
    return {
        "theta": {dim: clamp(theta.get(dim, 0.0)) for dim in THETA_DIMS},
        "mastery": {},
        "elo": {},
        "bandit": {"n_total": 0, "arms": {}},
        "events": 0,
        "quiz_attempts": 0,
        "quiz_correct": 0,
        "created": time.time(),
        "updated": time.time(),
    }
