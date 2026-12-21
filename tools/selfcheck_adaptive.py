"""Offline self-check for the adaptive engine.

Run:  python tools/selfcheck_adaptive.py
Exits non-zero on the first failed assertion so it can gate a release.
"""

import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from adaptive import engine as engine_mod  # noqa: E402
from adaptive import model, policy  # noqa: E402
from adaptive import units as units_mod  # noqa: E402

SAMPLE = (
    "Cell wall composition in Penium margaritaceum\n\n"
    "The plant cell wall is a dynamic structure that controls growth and defence. "
    "Previous studies have focused on cellulose, although the role of pectin remains unclear.\n\n"
    "We used confocal microscopy and immunolabelling to map homogalacturonan in the wall. "
    "Samples were prepared from 7-day-old cultures and stained with JIM5 antibody.\n\n"
    "Homogalacturonan is defined as a linear polymer of galacturonic acid. "
    "Labelling increased by 38% in the elongation zone (n = 12, p < 0.01). "
    "These results indicate that pectin esterification regulates wall extensibility.\n\n"
    "\u7ec6\u80de\u58c1\u7684\u4e3b\u8981\u6210\u5206\u662f\u7ea4\u7ef4\u7d20\uff0c\u4f46\u679c\u80f6\u5728\u5ef6\u4f38\u751f\u957f\u4e2d\u7684\u4f5c\u7528\u5c1a\u4e0d\u660e\u786e\u3002"
    "\u6211\u4eec\u91c7\u7528\u5171\u805a\u7126\u663e\u5fae\u955c\u5bf9\u679c\u80f6\u8fdb\u884c\u4e86\u514d\u75ab\u6807\u8bb0\u3002"
    "\u7ed3\u679c\u8868\u660e\uff0c\u5728\u4f38\u957f\u533a\u6807\u8bb0\u4fe1\u53f7\u663e\u8457\u589e\u52a0\uff08p < 0.01\uff09\u3002"
)


def check_units():
    units = units_mod.build_units(SAMPLE)
    assert len(units) >= 4, "expected several units, got %d" % len(units)
    ids = [u["unit_id"] for u in units]
    assert len(set(ids)) == len(ids), "unit ids must be unique"
    for u in units:
        assert SAMPLE[u["start"]:u["end"]] == u["text"], "span binding broken for " + u["unit_id"]
        assert -3.0 <= u["b"] <= 3.0
        assert u["type"] in units_mod.UNIT_TYPES
    types = {u["type"] for u in units}
    assert "METHOD" in types and "EVIDENCE" in types, "PMER typing failed: %s" % types
    print("[ok] unitise: %d units, spans verified, types=%s" % (len(units), sorted(types)))
    return units


def check_model():
    assert model.p_correct(0.0, 0.0, 0.0) == 0.5
    assert model.p_correct(1.0, 0.0, 0.0) > 0.7
    b = 0.2
    b2 = model.elo_update(b, 1.0, 0.4, 0)
    assert b2 > b, "correct response must raise item difficulty"
    b3 = model.elo_update(b, 0.0, 0.9, 0)
    assert b3 < b, "failed response must lower item difficulty"
    p0 = model.bkt_update(0.4, True)
    p1 = model.bkt_update(0.4, False)
    assert p0 > 0.4 > p1, "BKT must move mastery in the right direction"
    theta = {d: 0.0 for d in model.THETA_DIMS}
    moved = model.theta_update(theta, {"vocab": 1.0}, 1.0, 0.3)
    assert moved["vocab"] > 0.0 and moved["concept"] == 0.0, "theta update must be dimension-local"
    print("[ok] model: IRT / Elo / BKT / theta all behave")


def check_policy():
    weak = model.new_state({d: -1.2 for d in model.THETA_DIMS})
    hard_unit = {"b": 1.2, "type": "EVIDENCE"}
    decision = policy.choose(weak, hard_unit)
    assert decision["mode"] in ("SKIM", "BUILD"), decision
    strong = model.new_state({d: 1.5 for d in model.THETA_DIMS})
    easy_unit = {"b": -1.0, "type": "CLAIM"}
    d2 = policy.choose(strong, easy_unit)
    assert d2["mode"] in ("DEEP", "CHECK"), d2
    assert d2["policy"] == "L0-rule"
    print("[ok] policy L0: weak reader -> %s, strong reader -> %s" % (decision["mode"], d2["mode"]))


def check_bandit_switch():
    state = model.new_state({d: 0.2 for d in model.THETA_DIMS})
    assert policy.choose(state, {"b": 0.0, "type": "CLAIM"})["policy"] == "L0-rule"
    for i in range(policy.MIN_EVENTS_FOR_BANDIT):
        theta = state["theta"]
        x = policy.context_vector(theta, model.ability(theta), 0.0, "CLAIM", "BUILD", i)
        policy.LinUCB().update(state, "DEEP", x, 1.0)
    switched = policy.choose(state, {"b": 0.0, "type": "CLAIM"})
    assert switched["policy"] == "L1-LinUCB", switched
    print("[ok] bandit: switched to %s after %d events (pick=%s)" % (
        switched["policy"], policy.MIN_EVENTS_FOR_BANDIT, switched["mode"]))


def check_engine():
    tmp = tempfile.mkdtemp(prefix="ansapra-adaptive-")
    eng = engine_mod.AdaptiveEngine(root=tmp)
    plan = eng.prepare("selfcheck@example.com", SAMPLE, title="Cell wall", language="zh",
                       questionnaire={"grade": "C", "education_system": "A"})
    assert plan["ok"] and plan["units"], "prepare returned nothing"
    assert plan["stats"]["units"] == len(plan["units"])
    for u in plan["units"]:
        assert u["mode"] in policy.MODES
        assert u["nav"] in ("mastered", "flow", "stretch", "support")
        assert 0.0 <= u["p"]["BUILD"] <= 1.0
    first = plan["units"][0]
    item = eng.quiz("selfcheck@example.com", plan["paper_id"], first["unit_id"], "zh")
    assert item["kind"] in ("CLOZE", "ROLE")
    assert len(item["options"]) == 4 and "answer_index" not in item
    again = eng.quiz("selfcheck@example.com", plan["paper_id"], first["unit_id"], "zh")
    assert again["options"] == item["options"], "quiz must be deterministic"
    wrong = 0 if item["options"] else 0
    graded = eng.answer("selfcheck@example.com", plan["paper_id"], first["unit_id"], wrong)
    assert "correct" in graded and "b" in graded
    fb = eng.feedback("selfcheck@example.com", plan["paper_id"], first["unit_id"],
                      mode=first["mode"], dwell_ms=30000, expanded=True, marked=True)
    assert fb["reward"] >= 0.0
    prof = eng.profile("selfcheck@example.com")
    assert prof["events"] >= 2 and prof["quiz"]["attempts"] >= 1
    # persistence round-trip
    eng2 = engine_mod.AdaptiveEngine(root=tmp)
    plan2 = eng2.prepare("selfcheck@example.com", SAMPLE, title="Cell wall")
    assert plan2["stats"]["units"] == plan["stats"]["units"]
    # cached-paper replan must keep the stored units, ids and spans
    cached = eng2.store.load_paper(plan["paper_id"])
    plan3 = eng2.replan("selfcheck@example.com", plan["paper_id"])
    assert [u["unit_id"] for u in plan3["units"]] == [u["unit_id"] for u in cached["units"]]
    assert plan3["stats"]["units"] == len(cached["units"])
    print("[ok] replan: cached paper keeps its stored units and ids")
    print("[ok] engine: prepare/quiz/answer/feedback/profile + persistence")
    print("     first unit -> %s | b=%.2f | p(BUILD)=%.2f | %s" % (
        first["type"], first["b"], first["p"]["BUILD"], first["mode"]))
    print("     reward=%.2f  b_move=%.3f  ability=%.2f" % (
        graded["reward"], graded["b_delta"], graded["ability"]))


def check_reapply_prior():
    tmp = tempfile.mkdtemp(prefix="ansapra-reapply-")
    eng = engine_mod.AdaptiveEngine(root=tmp)
    key, state = eng._state("reapply@example.com", {"grade": "A"})
    state["events"] = 3
    state["elo"] = {"u1": -0.2}
    state["mastery"] = {"c1": 0.7}
    eng.store.save_user(key, state)
    before = dict(state["theta"])
    res = eng.reapply_prior("reapply@example.com", {"grade": "D"})
    stored = eng.store.load_user(key)
    # Evidence side-car fields must survive a prior refresh.
    assert stored["events"] == 3 and stored["elo"] == {"u1": -0.2}
    assert stored["mastery"] == {"c1": 0.7}
    # Theta is a 50/50 blend of the old estimate and the new prior.
    prior = model.prior_from_questionnaire({"grade": "D"})
    for dim in model.THETA_DIMS:
        expect = model.clamp(0.5 * before[dim] + 0.5 * prior[dim])
        assert abs(stored["theta"][dim] - expect) < 1e-9, dim
    assert res["events"] == 3
    print("[ok] reapply prior: theta re-weighted, events/elo/mastery preserved")


if __name__ == "__main__":
    check_units()
    check_model()
    check_policy()
    check_bandit_switch()
    check_engine()
    check_reapply_prior()
    print("\nall adaptive self-checks passed")