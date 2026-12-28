"""Adaptive reading engine: prepare -> plan -> feedback -> re-plan.

Pipeline for one paper
---------------------
1. **Unitise** (``units.build_units``): cut into PMER-labelled propositions with
   verified source offsets.
2. **Calibrate**: difficulty ``b`` comes from the cold-start surface model, then
   from the Elo item bank if the unit has been attempted before.
3. **Plan** (``policy.choose``): per unit, pick SKIM / BUILD / DEEP / CHECK and
   annotate the navigation (mastered / flow / stretch / support).
4. **Serve**: the reader opens a unit, reads it, optionally answers one check
   item.
5. **Update** (``feedback``): Elo moves the item, IRT moves the reader, BKT moves
   the concept mastery, LinUCB learns the payoff of the chosen mode.

Nothing here calls an LLM: the plan is deterministic and auditable, so it can be
unit-tested offline and cannot hallucinate a sentence that is not in the paper.
"""

import hashlib
import json
import time

from . import model, policy
from . import text_utils as tu
from . import units as unit_mod
from .store import Store, user_key

VERSION = "2.0.2"

BANNER = {
    "prior_questionnaire": {
        "zh": "\u521d\u59cb\u80fd\u529b\u5411\u91cf\u6765\u81ea\u4f60\u7684\u5165\u95ee\u5377\u7ed3\u679c\uff0c\u4e4b\u540e\u6bcf\u6b21\u9605\u8bfb\u90fd\u4f1a\u4fee\u6b63\u5b83\u3002",
        "en": "Initial ability vector comes from your intake questionnaire; every reading session now corrects it.",
    },
    "prior_default": {
        "zh": "\u8fd8\u6ca1\u6709\u80fd\u529b\u6570\u636e\uff0c\u5148\u6309\u96f6\u57fa\u7ebf\u8d77\u6b65\uff0c\u7b2c\u4e00\u6bb5\u9605\u8bfb\u5c31\u4f1a\u5f00\u59cb\u6807\u5b9a\u3002",
        "en": "No ability data yet: starting from a neutral baseline and calibrating on the first unit you read.",
    },
    "cold_start": {
        "zh": "\u5355\u5143\u96be\u5ea6\u5148\u7528\u8868\u9762\u7279\u5f81\u4f30\u8ba1\uff08\u957f\u5ea6/\u672f\u8bed\u5bc6\u5ea6/\u6570\u636e\u5bc6\u5ea6/\u53e5\u6cd5\u8d1f\u8377\uff09\uff0c\u505a\u9898\u540e\u7528 Elo \u6821\u51c6\u3002",
        "en": "Unit difficulty starts from surface features (length, term density, numeric load, syntax) and is re-calibrated by Elo once attempted.",
    },
    "bandit_off": {
        "zh": "\u4ea4\u4e92\u4e0d\u8db3 {n} \u6b21\uff0c\u5f53\u524d\u8d70\u89c4\u5219\u7b56\u7565\uff1b\u6512\u591f\u540e\u81ea\u52a8\u5207\u6362 LinUCB \u4e0a\u4e0b\u6587\u8d1d\u53f6\u65af\u3002",
        "en": "Only {n} interactions so far, so the rule policy runs; the LinUCB contextual bandit takes over automatically later.",
    },
    "bandit_on": {
        "zh": "\u5df2\u542f\u7528 LinUCB \u4e0a\u4e0b\u6587\u8d1d\u53f6\u65af\uff08{arm}\uff09\uff1a\u6bcf\u4e2a\u9605\u8bfb\u6a21\u5f0f\u90fd\u5728\u5b66\u4e60\u5bf9\u4f60\u7684\u6536\u76ca\u3002",
        "en": "LinUCB is active ({arm} arms): each reading mode is learning its payoff for you.",
    },
    "pre_teaching": {
        "zh": "\u5f53\u524d\u80fd\u529b\u4f30\u8ba1\u504f\u4f4e\uff0c\u5df2\u628a\u672f\u8bed\u5355\u5143\u63d0\u5230\u524d\u9762\u5148\u8bb2\u89e3\uff08\u9884\u6559\u5b66\u7b56\u7565\uff09\u3002",
        "en": "Ability estimate is low, so glossary units are pulled to the front (pre-teaching).",
    },
    "support_units": {
        "zh": "{n} \u4e2a\u5355\u5143\u9884\u6d4b\u7406\u89e3\u7387\u4f4e\u4e8e 45%\uff0c\u5df2\u6807\u8bb0\u4e3a\u9700\u8981\u652f\u67b6\u3002",
        "en": "{n} units are predicted below 45% comprehension and are flagged as needing scaffolding.",
    },
    "mastered_units": {
        "zh": "{n} \u4e2a\u5355\u5143\u9884\u6d4b\u5df2\u638c\u63e1\uff0c\u76ee\u5f55\u91cc\u4f1a\u81ea\u52a8\u6536\u8d77\u3002",
        "en": "{n} units look mastered and are collapsed in the contents list.",
    },
}


def _t(key, language, **kw):
    entry = BANNER[key]
    text = entry["en"] if language == "en" else entry["zh"]
    return text.format(**kw) if kw else text


class AdaptiveEngine:
    def __init__(self, root=None):
        self.store = Store(root)

    # ------------------------------------------------------------ helpers
    @staticmethod
    def _elo_key(paper_id, unit_id):
        """Per-paper key for the reader's personal Elo estimate.

        Unit ids are only unique inside one paper (``u01``, ``u02`` ...), so a
        bare unit id would let one paper's calibration leak into every other
        paper that happens to have a unit with the same id (2.2.23).
        """
        return "%s:%s" % (paper_id or "", unit_id)

    def _state(self, raw_key, questionnaire=None):
        key = user_key(raw_key)
        state = self.store.load_user(key)
        if not state:
            prior = model.prior_from_questionnaire(questionnaire) if questionnaire else None
            state = model.new_state(prior)
            state["prior_source"] = "questionnaire" if questionnaire else "default"
            self.store.save_user(key, state)
        return key, state

    def reapply_prior(self, raw_key, questionnaire):
        """Re-weight an existing learner's stored theta toward a refreshed intake
        prior, without discarding observed events, Elo, mastery or bandit state.

        The questionnaire sets a prior; behaviour afterwards already moved theta.
        A later questionnaire update therefore shrinks the existing estimate
        halfway toward the new prior instead of replacing it. Evidence side-car
        fields (events, elo, mastery, bandit, quiz counters, progress) are
        preserved untouched.
        """
        key, state = self._state(raw_key, questionnaire)
        prior = model.prior_from_questionnaire(questionnaire)
        for dim in model.THETA_DIMS:
            old = float(state["theta"].get(dim, 0.0))
            state["theta"][dim] = model.clamp(0.5 * old + 0.5 * prior.get(dim, 0.0))
        state["prior_source"] = "questionnaire"
        state["updated"] = time.time()
        self.store.save_user(key, state)
        return {
            "theta": state["theta"],
            "ability": model.ability(state["theta"]),
            "events": state.get("events", 0),
        }

    def _plan(self, paper, state, language):
        theta = state.get("theta", {})
        ab = model.ability(theta)
        mastery = state.get("mastery", {})
        prev_mode = None
        planned = []
        elo_map = state.get("elo") or {}
        pid = paper.get("paper_id", "")
        for unit in paper["units"]:
            ekey = self._elo_key(pid, unit["unit_id"])
            b = float(elo_map.get(ekey, unit["b"]))
            unit_view = dict(unit)
            unit_view["b"] = round(b, 3)
            unit_view["b_source"] = "elo" if ekey in elo_map else "cold_start"
            concept = unit["concepts"][0] if unit["concepts"] else None
            decision = policy.choose(state, unit_view, concept)
            unit_view.update(
                {
                    "mode": decision["mode"],
                    "policy": decision["policy"],
                    "reasons": decision["reasons"],
                    "p": decision["p"],
                    "nav": policy.nav_flag(decision["p"]["BUILD"]),
                }
            )
            prev_mode = decision["mode"]
            planned.append(unit_view)

        order = [u["unit_id"] for u in planned]
        if ab < -0.8:
            terms = [u["unit_id"] for u in sorted(
                [u for u in planned if u["type"] == "TERM"], key=lambda u: u["b"])]
            order = terms + [uid for uid in order if uid not in terms]
        return planned, order, ab

    def _banner(self, planned, state, ab, language):
        items = []
        items.append({
            "code": "prior_questionnaire" if state.get("prior_source") == "questionnaire" else "prior_default",
            "text": _t("prior_questionnaire" if state.get("prior_source") == "questionnaire" else "prior_default", language),
        })
        cold = sum(1 for u in planned if u["b_source"] == "cold_start")
        if cold == len(planned):
            items.append({"code": "cold_start", "text": _t("cold_start", language)})
        n_total = int(state.get("bandit", {}).get("n_total", 0))
        if n_total < policy.MIN_EVENTS_FOR_BANDIT:
            items.append({"code": "bandit_off", "text": _t("bandit_off", language, n=n_total)})
        else:
            items.append({"code": "bandit_on", "text": _t("bandit_on", language, arm=len(policy.MODES))})
        if ab < -0.8:
            items.append({"code": "pre_teaching", "text": _t("pre_teaching", language)})
        support = sum(1 for u in planned if u["nav"] == "support")
        if support:
            items.append({"code": "support_units", "text": _t("support_units", language, n=support)})
        mastered = sum(1 for u in planned if u["nav"] == "mastered")
        if mastered:
            items.append({"code": "mastered_units", "text": _t("mastered_units", language, n=mastered)})
        return items

    def _public_unit(self, unit, language):
        label = unit["type_label_en"] if language == "en" else unit["type_label_zh"]
        mode_label = policy.MODE_LABEL_EN[unit["mode"]] if language == "en" else policy.MODE_LABEL_ZH[unit["mode"]]
        preview = unit["text"]
        truncated = len(preview) > 1200
        if truncated:
            preview = preview[:1200] + " ..."
        return {
            "unit_id": unit["unit_id"],
            "index": unit["index"],
            "type": unit["type"],
            "type_label": label,
            "text": preview,
            "text_truncated": truncated,
            "chars": unit["chars"],
            "b": unit["b"],
            "b_source": unit["b_source"],
            "p": unit["p"],
            "mode": unit["mode"],
            "mode_label": mode_label,
            "mode_hint": policy.MODE_HINT_ZH[unit["mode"]] if language != "en" else "",
            "policy": unit["policy"],
            "reasons": unit["reasons"],
            "nav": unit["nav"],
            "concepts": unit["concepts"][:5],
            "start": unit["start"],
            "end": unit["end"],
        }

    def _assemble(self, paper, planned, order, ab, state, language):
        counts = {}
        for u in planned:
            counts[u["type"]] = counts.get(u["type"], 0) + 1
        modes = {}
        for u in planned:
            modes[u["mode"]] = modes.get(u["mode"], 0) + 1
        return {
            "ok": True,
            "version": VERSION,
            "paper_id": paper["paper_id"],
            "title": paper["title"],
            "language": "en" if language == "en" else "zh",
            "stats": {
                "chars": paper["chars"],
                "units": len(planned),
                "types": counts,
                "modes": modes,
                "avg_b": round(sum(u["b"] for u in planned) / max(1, len(planned)), 3),
                "ability": ab,
            },
            "state": {
                "theta": state.get("theta", {}),
                "ability": ab,
                "bandit_events": int(state.get("bandit", {}).get("n_total", 0)),
                "policy": "L1-LinUCB" if int(state.get("bandit", {}).get("n_total", 0)) >= policy.MIN_EVENTS_FOR_BANDIT else "L0-rule",
            },
            "banner": self._banner(planned, state, ab, language),
            "order": order,
            "units": [self._public_unit(u, language) for u in planned],
            "resume": self._resume(state, paper["paper_id"]),
        }

    def _resume(self, state, paper_id):
        """Last unit read in this paper, so the reader can resume next time."""
        entry = (state.get("progress") or {}).get(paper_id)
        if not entry:
            return None
        return {"last_unit": entry.get("last_unit"), "updated": entry.get("updated")}

    def replan(self, raw_key, paper_id, language="zh"):
        """Re-plan a cached paper against the current learner state.

        The stored paper keeps its original units and spans; only the mode
        assignment and navigation labels are refreshed. This is what the
        GET-paper endpoint should call -- it must not re-unitise from a
        single unit's text.
        """
        paper = self.store.load_paper(paper_id)
        if not paper:
            raise ValueError("unknown paper")
        key, state = self._state(raw_key)
        planned, order, ab = self._plan(paper, state, language)
        return self._assemble(paper, planned, order, ab, state, language)

    # ------------------------------------------------------------ prepare
    def prepare(self, raw_key, text, title="", language="zh", questionnaire=None, max_units=160):
        text = tu.normalize_text(text)
        if len(text) < 40:
            raise ValueError("paper too short to unitise")
        digest = hashlib.sha1((unit_mod.ALGO_VERSION + "|" + text).encode("utf-8")).hexdigest()[:12]
        paper_id = digest
        paper = self.store.load_paper(paper_id)
        if not paper:
            built = unit_mod.build_units(text)
            if len(built) > max_units:
                built = built[:max_units]
            paper = {
                "paper_id": paper_id,
                "title": (title or "")[:160],
                "chars": len(text),
                "units": built,
                "created": time.time(),
                "version": VERSION,
                "algo": unit_mod.ALGO_VERSION,
            }
            self.store.save_paper(paper)
        else:
            for unit in paper["units"]:
                if text[unit["start"]:unit["end"]] != unit["text"]:
                    raise ValueError("stored paper failed span verification")

        key, state = self._state(raw_key, questionnaire)
        planned, order, ab = self._plan(paper, state, language)
        return self._assemble(paper, planned, order, ab, state, language)

    # ----------------------------------------------------------- feedback
    def feedback(self, raw_key, paper_id, unit_id, mode=None, quiz_correct=None,
                 dwell_ms=0, expanded=False, marked=False, language="zh"):
        key, state = self._state(raw_key)
        paper = self.store.load_paper(paper_id)
        if not paper:
            raise ValueError("unknown paper")
        unit = None
        for candidate in paper["units"]:
            if candidate["unit_id"] == unit_id:
                unit = candidate
                break
        if unit is None:
            raise ValueError("unknown unit")

        ekey = self._elo_key(paper_id, unit_id)
        elo_map = state.setdefault("elo", {})
        obs_map = state.setdefault("elo_obs", {})
        b = float(elo_map.get(ekey, unit["b"]))
        n_obs = int(obs_map.get(ekey, 0))
        mode = mode or state.get("last_mode") or "BUILD"
        delta = model.MODE_DELTA.get(mode, 0.0)
        ab = model.ability(state.get("theta", {}))
        predicted = model.p_correct(ab, b, delta)

        expected_ms = max(4000, int(unit["chars"] * 55))
        completion = 1.0 if (expanded and dwell_ms >= 0.5 * expected_ms) else 0.0
        if quiz_correct is not None:
            observed = 1.0 if quiz_correct else 0.0
            reward = 0.5 * observed + 0.3 * completion + 0.2 * (1.0 if marked else 0.0)
        else:
            observed = 1.0 if completion else 0.0
            reward = 0.6 * completion + 0.4 * (1.0 if marked else 0.0)

        k_scale = 1.0 if quiz_correct is not None else 0.45
        new_b = model.elo_update(b, observed, predicted, n_obs, k0=0.55 * k_scale)
        elo_map[ekey] = new_b
        obs_map[ekey] = n_obs + 1

        theta = model.theta_update(
            state.get("theta", {}),
            model.unit_dims(unit["type"]),
            observed,
            predicted,
            eta=0.30 if quiz_correct is not None else 0.12,
        )
        state["theta"] = theta

        mastery = state.setdefault("mastery", {})
        now = time.time()
        for concept in unit["concepts"][:3]:
            entry = mastery.get(concept) or {"p": 0.35, "n": 0, "t": now}
            # BKT with forgetting: walk the stored posterior down to "now"
            # before conditioning on the new observation, so a concept last
            # practised weeks ago is not treated as if it were just drilled.
            prior_p = model.mastery_now(entry, now_ts=now)
            entry["p"] = model.bkt_update(prior_p, bool(observed))
            entry["n"] = int(entry.get("n", 0)) + 1
            entry["t"] = now
            mastery[concept] = entry

        if quiz_correct is not None:
            state["quiz_attempts"] = int(state.get("quiz_attempts", 0)) + 1
            if quiz_correct:
                state["quiz_correct"] = int(state.get("quiz_correct", 0)) + 1

        x = policy.context_vector(
            theta, model.ability(theta), b, unit["type"], state.get("last_mode"),
            int(state.get("bandit", {}).get("n_total", 0)),
        )
        policy.LinUCB().update(state, mode, x, reward)
        state["last_mode"] = mode
        state["events"] = int(state.get("events", 0)) + 1

        progress = state.setdefault("progress", {})
        progress[paper_id] = {"last_unit": unit_id, "updated": now}

        self.store.save_user(key, state)

        # Keep the paper-level Elo bank in sync so later readers inherit it.
        for candidate in paper["units"]:
            if candidate["unit_id"] == unit_id:
                candidate["b"] = new_b
                candidate["b_source"] = "elo"
                candidate["n_obs"] = n_obs + 1
        self.store.save_paper(paper)

        self.store.append_event(key, {
            "kind": "unit_feedback",
            "paper_id": paper_id,
            "unit_id": unit_id,
            "unit_type": unit["type"],
            "mode": mode,
            "quiz_correct": quiz_correct,
            "dwell_ms": dwell_ms,
            "expanded": bool(expanded),
            "marked": bool(marked),
            "reward": round(reward, 4),
            "b_before": round(b, 3),
            "b_after": new_b,
            "p_predicted": round(predicted, 3),
        })

        next_p = model.p_correct(model.ability(theta), new_b, delta)
        return {
            "ok": True,
            "unit_id": unit_id,
            "b": new_b,
            "b_delta": round(new_b - b, 4),
            "ability": model.ability(theta),
            "theta": theta,
            "reward": round(reward, 4),
            "p_predicted": round(predicted, 3),
            "p_next_same_mode": round(next_p, 3),
            "policy": "L1-LinUCB" if int(state.get("bandit", {}).get("n_total", 0)) >= policy.MIN_EVENTS_FOR_BANDIT else "L0-rule",
            "mastery": {c: mastery[c]["p"] for c in unit["concepts"][:3] if c in mastery},
        }

    # --------------------------------------------------------------- quiz
    @staticmethod
    def _pick_term(unit):
        text = unit["text"]
        candidates = []
        for tok in tu.technical_tokens(text):
            if len(tok) < 4:
                continue
            if text.lower().count(tok.lower()) == 1:
                candidates.append(tok)
        for term in unit.get("concepts", []):
            if len(term) >= 2 and text.count(term) == 1:
                candidates.append(term)
        candidates.sort(key=lambda t: -len(t))
        return candidates[0] if candidates else None

    def _build_item(self, paper, unit, language):
        term = self._pick_term(unit)
        if term:
            blanked = unit["text"].replace(term, "____", 1)
            ranked = []
            seen = set()
            target_b = float(unit.get("b", 0.0))
            for other in paper["units"]:
                if other["unit_id"] == unit["unit_id"]:
                    continue
                other_term = self._pick_term(other)
                if not other_term or other_term.lower() == term.lower():
                    continue
                if other_term.lower() in seen:
                    continue
                seen.add(other_term.lower())
                same_type = 1 if other.get("type") == unit.get("type") else 0
                b_gap = abs(float(other.get("b", 0.0)) - target_b)
                ranked.append((same_type, -b_gap, len(other_term), other_term))
            # Same-type distractors first, then closest difficulty, then length.
            ranked.sort(key=lambda c: (c[0], c[1], c[2]), reverse=True)
            distractors = [c[3] for c in ranked[:3]]
            if len(distractors) == 3:
                options = [term] + distractors
                order = int(hashlib.sha1((unit["unit_id"] + term).encode()).hexdigest(), 16) % 24
                import random
                rnd = random.Random(order)
                rnd.shuffle(options)
                return {
                    "kind": "CLOZE",
                    "question": ("\u586b\u7a7a\uff1a\u4e0b\u9762\u8fd9\u53e5\u8bdd\u91cc\u7f3a\u5931\u7684\u5173\u952e\u672f\u8bed\u662f\uff1f"
                                 if language != "en" else "Fill the gap: which key term is missing?"),
                    "stem": blanked,
                    "options": options,
                    "answer_index": options.index(term),
                    "explain": ("\u539f\u53e5\uff1a" if language != "en" else "Source: ") + unit["text"][:220],
                }
        labels = [unit_mod.TYPE_LABEL_ZH[t] if language != "en" else unit_mod.TYPE_LABEL_EN[t] for t in unit_mod.UNIT_TYPES]
        import random
        rnd = random.Random(int(hashlib.sha1(unit["unit_id"].encode()).hexdigest(), 16) % 97)
        options = list(labels)
        rnd.shuffle(options)
        correct_label = labels[unit_mod.UNIT_TYPES.index(unit["type"])]
        return {
            "kind": "ROLE",
            "question": ("\u8fd9\u4e00\u6bb5\u5728\u8bba\u6587\u91cc\u4e3b\u8981\u627f\u62c5\u4ec0\u4e48\u529f\u80fd\uff1f"
                         if language != "en" else "What role does this passage play in the paper?"),
            "stem": unit["text"][:220],
            "options": options,
            "answer_index": options.index(correct_label),
            "explain": ("\u5224\u5b9a\u4f9d\u636e\uff1a" if language != "en" else "Rule used: ") + unit["type_reason"],
        }

    def quiz_bank(self, paper_id, order=None, language="zh"):
        """Every unit's check item for a stored paper, with answer keys.

        Used by the downloadable question set. Units follow the adaptive plan
        order when ``order`` is supplied, then fall back to the stored paper
        order so no unit is ever dropped.
        """
        paper = self.store.load_paper(paper_id)
        if not paper:
            raise ValueError("unknown paper")
        units = list(paper["units"])
        if order:
            by_id = {u["unit_id"]: u for u in units}
            ordered, seen = [], set()
            for uid in order:
                if uid in by_id and uid not in seen:
                    ordered.append(by_id[uid])
                    seen.add(uid)
            for u in units:
                if u["unit_id"] not in seen:
                    ordered.append(u)
            units = ordered
        items = []
        for i, unit in enumerate(units):
            item = self._build_item(paper, unit, language)
            label = unit.get("type_label_en") if language == "en" else unit.get("type_label_zh")
            items.append({
                "index": i + 1,
                "unit_id": unit["unit_id"],
                "type": unit.get("type"),
                "type_label": label or unit.get("type", ""),
                "kind": item.get("kind"),
                "question": item.get("question", ""),
                "stem": item.get("stem", ""),
                "options": list(item.get("options") or []),
                "answer_index": int(item.get("answer_index") or 0),
                "explain": item.get("explain", ""),
            })
        return {
            "paper_id": paper_id,
            "title": paper.get("title", ""),
            "language": "en" if language == "en" else "zh",
            "items": items,
        }

    def quiz(self, raw_key, paper_id, unit_id, language="zh"):
        paper = self.store.load_paper(paper_id)
        if not paper:
            raise ValueError("unknown paper")
        for unit in paper["units"]:
            if unit["unit_id"] == unit_id:
                item = self._build_item(paper, unit, language)
                safe = {k: v for k, v in item.items() if k != "answer_index"}
                safe.update({"ok": True, "paper_id": paper_id, "unit_id": unit_id})
                return safe
        raise ValueError("unknown unit")

    def answer(self, raw_key, paper_id, unit_id, choice_index, mode=None,
               dwell_ms=0, expanded=True, marked=False, language="zh"):
        paper = self.store.load_paper(paper_id)
        if not paper:
            raise ValueError("unknown paper")
        for unit in paper["units"]:
            if unit["unit_id"] == unit_id:
                item = self._build_item(paper, unit, language)
                try:
                    ci = int(choice_index)
                except (TypeError, ValueError):
                    raise ValueError("choice_index must be an integer")
                n_opts = len(item.get("options") or [])
                if ci < 0 or ci >= n_opts:
                    raise ValueError("choice_index out of range")
                correct = ci == int(item["answer_index"])
                result = self.feedback(
                    raw_key, paper_id, unit_id, mode=mode,
                    quiz_correct=1 if correct else 0,
                    dwell_ms=dwell_ms, expanded=expanded, marked=marked, language=language,
                )
                result.update({
                    "correct": correct,
                    "answer_index": item["answer_index"],
                    "explain": item["explain"],
                    "kind": item["kind"],
                })
                return result
        raise ValueError("unknown unit")

    # ------------------------------------------------------------ profile
    def profile(self, raw_key):
        key, state = self._state(raw_key)
        mastery = state.get("mastery", {})
        # Rank concepts by their forgetting-adjusted mastery so a skill left
        # untouched for weeks no longer shows up as "strong".
        now = time.time()
        effective = {c: model.mastery_now(entry, now_ts=now) for c, entry in mastery.items()}
        top = sorted(effective.items(), key=lambda kv: -kv[1])[:8]
        weak = sorted(effective.items(), key=lambda kv: kv[1])[:8]
        attempts = int(state.get("quiz_attempts", 0))
        correct = int(state.get("quiz_correct", 0))
        return {
            "ok": True,
            "theta": state.get("theta", {}),
            "ability": model.ability(state.get("theta", {})),
            "prior_source": state.get("prior_source", "default"),
            "events": int(state.get("events", 0)),
            "bandit_events": int(state.get("bandit", {}).get("n_total", 0)),
            "policy": "L1-LinUCB" if int(state.get("bandit", {}).get("n_total", 0)) >= policy.MIN_EVENTS_FOR_BANDIT else "L0-rule",
            "quiz": {"attempts": attempts, "correct": correct,
                     "accuracy": round(correct / attempts, 3) if attempts else None},
            "concepts_strong": [{"concept": k, "p": v} for k, v in top],
            "concepts_weak": [{"concept": k, "p": v} for k, v in weak],
            "recent_events": self.store.recent_events(key, 12),
            "progress": state.get("progress", {}),
        }


_ENGINE = None


def get_engine():
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = AdaptiveEngine()
    return _ENGINE
