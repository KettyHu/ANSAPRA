"""HTTP layer for the adaptive reader (API v2).

Mounted on the existing Flask app via a blueprint, so a failure to import the
package degrades to "feature missing" instead of taking the whole site down -
the same guard style already used for ``rate_limit``.

Endpoints
---------
POST /api/v2/paper/prepare   unitise a paper and return an adaptive plan
GET  /api/v2/paper/<pid>     re-fetch the plan for a stored paper
GET  /api/v2/unit/<pid>/<uid> full text of one unit (for the expanded view)
POST /api/v2/quiz            build a deterministic check item for a unit
POST /api/v2/answer          grade an item and update the learner model
POST /api/v2/feedback        record read / expand / mark without a quiz
GET  /api/v2/profile         theta, mastery, policy state, recent events
GET  /api/v2/health          engine version and configuration
"""

import logging
import time

from flask import Blueprint, jsonify, request, session

from .engine import VERSION, get_engine

logger = logging.getLogger(__name__)

adaptive_bp = Blueprint("adaptive_v2", __name__, url_prefix="/api/v2")


def _require_user():
    return session.get("user_email") or session.get("user_id")


def _payload():
    return request.get_json(silent=True) or {}


def _language(body=None):
    body = body if body is not None else _payload()
    value = body.get("language") or session.get("language") or "zh"
    return "en" if str(value).lower().startswith("en") else "zh"


def _fail(message, code=400):
    return jsonify({"ok": False, "success": False, "message": message}), code


@adaptive_bp.route("/health", methods=["GET"])
def health():
    return jsonify({"ok": True, "version": VERSION, "engine": "adaptive-reading",
                    "modes": ["SKIM", "BUILD", "DEEP", "CHECK"]})


@adaptive_bp.route("/paper/prepare", methods=["POST"])
def prepare():
    user = _require_user()
    if not user:
        return _fail("\u672a\u767b\u5f55", 401)
    body = _payload()
    text = (body.get("text") or "").strip()
    if len(text) < 40:
        return _fail("\u6b63\u6587\u592a\u77ed\uff0c\u65e0\u6cd5\u5207\u5206\u5355\u5143", 400)
    try:
        data = get_engine().prepare(
            user, text,
            title=body.get("title") or "",
            language=_language(body),
            questionnaire=body.get("questionnaire"),
        )
        data["success"] = True
        return jsonify(data)
    except Exception as exc:  # pragma: no cover - defensive
        logger.exception("adaptive prepare failed")
        return _fail("adaptive prepare failed: %s" % exc, 500)


@adaptive_bp.route("/paper/<paper_id>", methods=["GET"])
def get_paper(paper_id):
    user = _require_user()
    if not user:
        return _fail("\u672a\u767b\u5f55", 401)
    paper = get_engine().store.load_paper(paper_id)
    if not paper:
        return _fail("unknown paper", 404)
    try:
        data = get_engine().prepare(user, paper["units"][0]["text"], title=paper.get("title", ""),
                                    language=_language({}))
        return jsonify(data)
    except Exception as exc:
        return _fail(str(exc), 500)


@adaptive_bp.route("/unit/<paper_id>/<unit_id>", methods=["GET"])
def get_unit(paper_id, unit_id):
    if not _require_user():
        return _fail("\u672a\u767b\u5f55", 401)
    paper = get_engine().store.load_paper(paper_id)
    if not paper:
        return _fail("unknown paper", 404)
    for unit in paper["units"]:
        if unit["unit_id"] == unit_id:
            return jsonify({"ok": True, "success": True, "unit": {
                "unit_id": unit["unit_id"],
                "type": unit["type"],
                "text": unit["text"],
                "start": unit["start"],
                "end": unit["end"],
                "chars": unit["chars"],
                "concepts": unit["concepts"][:6],
                "b": unit.get("b"),
            }})
    return _fail("unknown unit", 404)


@adaptive_bp.route("/quiz", methods=["POST"])
def quiz():
    user = _require_user()
    if not user:
        return _fail("\u672a\u767b\u5f55", 401)
    body = _payload()
    try:
        data = get_engine().quiz(user, body.get("paper_id"), body.get("unit_id"), _language(body))
        data["success"] = True
        return jsonify(data)
    except Exception as exc:
        return _fail(str(exc), 400)


@adaptive_bp.route("/answer", methods=["POST"])
def answer():
    user = _require_user()
    if not user:
        return _fail("\u672a\u767b\u5f55", 401)
    body = _payload()
    try:
        data = get_engine().answer(
            user, body.get("paper_id"), body.get("unit_id"),
            body.get("choice_index", -1),
            mode=body.get("mode"),
            dwell_ms=int(body.get("dwell_ms") or 0),
            expanded=bool(body.get("expanded", True)),
            marked=bool(body.get("marked")),
            language=_language(body),
        )
        data["success"] = True
        return jsonify(data)
    except Exception as exc:
        return _fail(str(exc), 400)


@adaptive_bp.route("/feedback", methods=["POST"])
def feedback():
    user = _require_user()
    if not user:
        return _fail("\u672a\u767b\u5f55", 401)
    body = _payload()
    try:
        data = get_engine().feedback(
            user, body.get("paper_id"), body.get("unit_id"),
            mode=body.get("mode"),
            quiz_correct=body.get("quiz_correct"),
            dwell_ms=int(body.get("dwell_ms") or 0),
            expanded=bool(body.get("expanded")),
            marked=bool(body.get("marked")),
            language=_language(body),
        )
        data["success"] = True
        return jsonify(data)
    except Exception as exc:
        return _fail(str(exc), 400)


@adaptive_bp.route("/profile", methods=["GET"])
def profile():
    user = _require_user()
    if not user:
        return _fail("\u672a\u767b\u5f55", 401)
    try:
        data = get_engine().profile(user)
        data["success"] = True
        return jsonify(data)
    except Exception as exc:
        return _fail(str(exc), 500)