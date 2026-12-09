"""Unit segmentation, proposition typing and cold-start difficulty.

Theory anchors
--------------
* Kintsch's Construction-Integration model: a reader builds a *microstructure*
  of propositions and then a *macrostructure*. We therefore cut the paper into
  proposition-sized units instead of shipping one 8000-character wall.
* PMER schema (Problem / Method / Evidence / Relevance): the four moves a
  research abstract must make. Each unit is labelled with the move it performs,
  which later lets the policy decide *which* move a given reader needs support
  with (e.g. weak statistics -> expand the Evidence units first).
* Cold start: a brand-new paper has no response history, so unit difficulty is
  initialised from surface features (length, terminology density, numeric load,
  syntactic load, script switching, concept novelty) and then refined online by
  the Elo/IRT layer in :mod:`adaptive.model`.

Every unit stores ``start`` / ``end`` offsets into the normalized source text
and the code verifies ``text[start:end] == text`` before the unit is accepted.
That is the "evidence binding" rule: the reader can always jump back to the
exact sentence a claim came from.
"""

import re

from . import text_utils as tu

ALGO_VERSION = "units-1.2"

UNIT_TYPES = ("PROBLEM", "METHOD", "EVIDENCE", "CLAIM", "TERM", "CONTEXT")

TYPE_LABEL_ZH = {
    "PROBLEM": "\u95ee\u9898",
    "METHOD": "\u65b9\u6cd5",
    "EVIDENCE": "\u8bc1\u636e",
    "CLAIM": "\u7ed3\u8bba",
    "TERM": "\u672f\u8bed",
    "CONTEXT": "\u80cc\u666f",
}
TYPE_LABEL_EN = {
    "PROBLEM": "Problem",
    "METHOD": "Method",
    "EVIDENCE": "Evidence",
    "CLAIM": "Claim",
    "TERM": "Term",
    "CONTEXT": "Context",
}

# Difficulty bias per move. Evidence and Method sentences carry the heaviest
# working-memory load for a high-school reader; glossary lines are the lightest.
TYPE_BIAS = {
    "EVIDENCE": 0.38,
    "METHOD": 0.26,
    "CLAIM": -0.06,
    "PROBLEM": -0.12,
    "CONTEXT": -0.24,
    "TERM": -0.42,
}

_CUES = {
    "METHOD": (
        "we used", "was used", "were used", "we performed", "protocol", "assay",
        "incubat", "stain", "quantif", "sample", "sampl", "culture", "extract",
        "measured", "prepared", "antibod", "buffer", "centrifug",
        "\u65b9\u6cd5", "\u91c7\u7528", "\u5b9e\u9a8c\u8bbe\u8ba1", "\u6d41\u7a0b",
        "\u6d4b\u91cf", "\u57f9\u517b", "\u67d3\u8272", "\u63d0\u53d6", "\u5904\u7406",
    ),
    "EVIDENCE": (
        "fig.", "figure", "table", "p=", "p =", "p<", "p <", "n =", "\u00b1",
        "significant", "increase", "decrease", "reduced", "higher than",
        "\u7ed3\u679c", "\u663e\u8457", "\u589e\u52a0", "\u964d\u4f4e", "\u6570\u636e",
    ),
    "CLAIM": (
        "we show", "we found", "we conclude", "we propose", "we argue",
        "suggest", "indicate", "demonstrat", "hypothes", "reveal",
        "\u8868\u660e", "\u63d0\u793a", "\u6211\u4eec\u8ba4\u4e3a", "\u7ed3\u8bba",
        "\u63a8\u65ad", "\u5047\u8bbe", "\u8bc1\u5b9e",
    ),
    "CONTEXT": (
        "recent", "previous stud", "background", "however", "although",
        "has been", "in recent years", "traditionally",
        "\u8fd1\u5e74\u6765", "\u80cc\u666f", "\u5df2\u6709\u7814\u7a76", "\u7136\u800c",
        "\u867d\u7136", "\u4f20\u7edf",
    ),
    "TERM": (
        "is defined as", "refers to", "is called", "is termed", "we define",
        "\u79f0\u4e3a", "\u5b9a\u4e49\u4e3a", "\u662f\u6307",
    ),
}

# Terms every high-school science reader is assumed to know. Anything outside
# this list counts towards "concept novelty" during cold start.
COMMON_SCIENCE = {
    "cell", "cells", "water", "energy", "light", "mass", "force", "acid", "base",
    "salt", "ion", "electron", "atom", "molecule", "protein", "enzyme", "dna",
    "rna", "gene", "plant", "animal", "blood", "heart", "lung", "brain", "muscle",
    "carbon", "oxygen", "nitrogen", "hydrogen", "temperature", "pressure",
    "solution", "reaction", "growth", "study", "result", "results", "method",
    "cell wall", "cell membrane", "nucleus", "chloroplast", "bacteria", "virus",
    "sugar", "lipid", "fat", "starch", "photosynthesis", "respiration",
}


def paragraph_spans(text):
    pos = 0
    for m in re.finditer(r"\n\s*\n", text):
        yield pos, m.start()
        pos = m.end()
    if pos < len(text):
        yield pos, len(text)


def sentence_spans(text, start, end):
    """Yield (s, e) boundaries inside a paragraph, merging tiny fragments."""
    block = text[start:end]
    boundaries = [0]
    for m in tu._SENT_SPLIT_RE.finditer(block):
        if m.end() > boundaries[-1]:
            boundaries.append(m.end())
    boundaries.append(len(block))
    spans = []
    for i in range(len(boundaries) - 1):
        s, e = boundaries[i], boundaries[i + 1]
        piece = block[s:e].strip()
        if not piece:
            continue
        if spans:
            prev_s, prev_e = spans[-1]
            prev = text[start + prev_s:start + prev_e]
            if len(piece) < 12 or (not tu.has_cjk(piece) and len(piece.split()) < 4):
                spans[-1] = (prev_s, e)
                continue
        spans.append((s, e))
    return [(start + s, start + e) for s, e in spans]


def classify(text, sentence_count=1):
    """Assign a PMER move. Definition lines are only TERM when they stand alone."""
    low = text.lower()
    if sentence_count == 1 and len(text) <= 150 and any(c in low for c in _CUES["TERM"]):
        return "TERM", "cue:definition"
    if sentence_count == 1 and len(text) <= 220 and any(c in low for c in _CUES["TERM"]):
        return "TERM", "cue:definition"
    scores = {}
    for kind in ("METHOD", "EVIDENCE", "CLAIM", "CONTEXT"):
        hits = sum(1 for c in _CUES[kind] if c in low)
        if hits:
            scores[kind] = hits
    if scores:
        best = max(scores.items(), key=lambda kv: (kv[1], -("METHOD", "EVIDENCE", "CLAIM", "CONTEXT").index(kv[0])))
        return best[0], "cue:" + best[0].lower()
    if tu.numeric_tokens(text):
        return "EVIDENCE", "numeric-fallback"
    return "CLAIM", "default"


def surface_features(text, concepts=None):
    words = tu.tokenize(text)
    cjk_terms = tu.count_cjk_terms(text)
    tech = tu.technical_tokens(text)
    abbrev = tu.abbreviation_count(text)
    content = max(1, len(words) + cjk_terms)
    sentences = max(1, len(tu.split_sentences(text)))
    concepts = concepts if concepts is not None else tu.concept_candidates(text)

    novelty = 0.0
    if concepts:
        unknown = sum(1 for c in concepts if c.lower() not in COMMON_SCIENCE)
        novelty = unknown / float(len(concepts))

    content_words = max(1, len(words))
    feats = {
        "length": min(1.0, len(text) / 420.0),
        "term": min(1.0, ((len(tech) + abbrev) / float(content_words)) / 0.35),
        "numeric": min(1.0, len(tu.numeric_tokens(text)) / 4.0),
        "syntax": min(
            1.0,
            (len(words) / float(sentences) / 32.0) + 0.12 * tu.clause_markers(text),
        ),
        "switch": tu.mixed_script_ratio(text),
        "novelty": novelty,
    }
    return feats


# Centres are the value a "typical" unit is expected to sit at, so each feature
# contributes a deviation rather than an absolute level.
FEATURE_CENTRES = {
    "length": 0.35,
    "term": 0.35,
    "numeric": 0.25,
    "syntax": 0.30,
    "switch": 0.05,
    "novelty": 0.75,
}

FEATURE_WEIGHTS = {
    "length": 0.55,
    "term": 0.85,
    "numeric": 0.50,
    "syntax": 0.60,
    "switch": 0.30,
    "novelty": 0.50,
}


def cold_difficulty(feats, unit_type=None):
    """Raw (unstandardised) difficulty score for one unit.

    ``build_units`` z-scores these within the paper, which is what keeps the
    scale meaningful for a short abstract as well as a long article: the value
    only claims "this unit is harder than the other units in this paper".
    """
    import math

    total = 0.0
    for key, weight in FEATURE_WEIGHTS.items():
        total += weight * (feats[key] - FEATURE_CENTRES[key])
    return round(math.tanh(1.35 * total), 4)


def build_units(text, max_chars=200, max_sentences=3):
    """Split the paper into PMER-labelled units with exact source offsets.

    Sentences are kept separate by default (one proposition per unit); a second
    sentence is only merged when the first one is very short, which keeps the
    adaptive granularity fine without producing one-line fragments.
    """
    units = []
    idx = 0
    for p_start, p_end in paragraph_spans(text):
        block = text[p_start:p_end]
        if not block.strip():
            continue
        spans = sentence_spans(text, p_start, p_end)
        bucket = []
        for s, e in spans:
            candidate = bucket + [(s, e)]
            cand_text = text[candidate[0][0]:candidate[-1][1]]
            too_long = len(cand_text) > max_chars
            too_many = len(candidate) > max_sentences
            bucket_long_enough = len(text[bucket[0][0]:bucket[-1][1]]) >= 45 if bucket else False
            if bucket and (too_long or too_many or bucket_long_enough):
                units.append(_make_unit(text, bucket, idx))
                idx += 1
                bucket = [(s, e)]
            else:
                bucket = candidate
        if bucket:
            units.append(_make_unit(text, bucket, idx))
            idx += 1
    for u in units:
        if text[u["start"]:u["end"]] != u["text"]:
            raise ValueError("span mismatch at unit %s" % u["unit_id"])
    _standardise(units)
    return units


def _standardise(units):
    """Turn raw difficulty scores into an Elo-scale prior centred on the paper."""
    import math

    raws = [u["b_raw"] for u in units]
    mean = sum(raws) / float(len(raws)) if raws else 0.0
    var = sum((r - mean) ** 2 for r in raws) / float(len(raws)) if raws else 0.0
    std = math.sqrt(var) or 1.0
    for unit in units:
        z = (unit["b_raw"] - mean) / std
        value = z * 0.85 + TYPE_BIAS.get(unit["type"], 0.0) * 0.5
        unit["b"] = round(max(-2.5, min(2.5, value)), 3)
        unit.pop("b_raw", None)


def _make_unit(text, span_list, idx):
    start = span_list[0][0]
    end = span_list[-1][1]
    raw = text[start:end]
    unit_text = raw.strip()
    lead = len(raw) - len(raw.lstrip())
    start += lead
    unit_type, reason = classify(unit_text, len(span_list))
    concepts = tu.concept_candidates(unit_text)
    feats = surface_features(unit_text, concepts)
    b = cold_difficulty(feats, unit_type)
    return {
        "unit_id": "u%02d" % (idx + 1),
        "index": idx,
        "type": unit_type,
        "type_label_zh": TYPE_LABEL_ZH[unit_type],
        "type_label_en": TYPE_LABEL_EN[unit_type],
        "text": unit_text,
        "start": start,
        "end": end,
        "chars": len(unit_text),
        "sentences": len(span_list),
        "concepts": concepts,
        "features": {k: round(v, 4) for k, v in feats.items()},
        "b_raw": b,
        "b": 0.0,
        "b_source": "cold_start",
        "type_reason": reason,
    }
