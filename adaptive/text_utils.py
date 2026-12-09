"""Text utilities for the ANSAPRA adaptive reader.

Standard library only: the production host runs a bare Flask install, so the
adaptive engine must not import numpy or nltk.

The functions here are intentionally conservative. They never rewrite the
source text -- every unit keeps exact character offsets into the original
string, which is what makes the "evidence binding" rule enforceable.
"""

import re

CJK_RANGE = "\u4e00-\u9fff"

_CJK_RE = re.compile("[" + CJK_RANGE + "]")
_LATIN_WORD_RE = re.compile(r"[A-Za-z][A-Za-z\-']{2,}")
_CJK_TERM_RE = re.compile("[" + CJK_RANGE + "]{2,6}")
_NUM_RE = re.compile(r"\d+(?:[.,]\d+)?\s*%?|[±+\-]\s*\d")

# Words that look like content but carry no teaching value: they would win the
# frequency/length ranking and push the real technical terms out of the list.
_CONCEPT_STOP = set("""
this that these those with from were was have has had been being which their there
then than also such when where while whose what whether using used use uses based
study studies research result results data method methods analysis approach paper
table figure fig sample samples prepare prepared culture cultures stain stained
increase increased decrease decreased lower higher shown show shows suggest suggests
according however therefore moreover between among after before during other others
may can could would should must our they them its it's not nor but and the for are
first second third finally thus hence also additionally furthermore overall
""".split())

# Sentence boundaries: CJK end marks, or Latin . ! ? followed by whitespace.
_SENT_SPLIT_RE = re.compile(r"(?<=[\u3002\uff01\uff1f\uff1b])(?![\u201d\u2019)])|(?<=[.!?])(?=\s)")

# Morphological cues for technical vocabulary (Latin/Greek suffixes, acronyms).
_TECH_SUFFIX_RE = re.compile(
    r"\b[A-Za-z]{4,}(?:ase|in|ins|ic|ous|ity|tion|sion|lysis|genic|philic|phobic|"
    r"cyte|plasm|some|zyme|mer|metry|graph|scope|phore|troph|stasis)\b"
)
_ACRONYM_RE = re.compile(r"\b[A-Z]{2,6}\b")
_ABBREV_RE = re.compile(r"\(([A-Z]{2,6}|[A-Za-z]{1,4})\)")

# Clauses that raise syntactic load in scientific prose.
_CLAUSE_CUES = (
    "which", "whereas", "although", "while", "thereby", "whereby", "such that",
    "in order to", "given that", "provided that",
    "\u4ece\u800c", "\u4f46\u662f", "\u5c3d\u7ba1", "\u7531\u4e8e", "\u56e0\u6b64",
)


def split_sentences(text):
    """Split a block of prose into sentences, preserving order.

    Fragments shorter than 12 characters are glued back onto the previous
    sentence so that headings such as "2.1" do not become their own unit.
    """
    sentences = []
    for chunk in _SENT_SPLIT_RE.split(text):
        if chunk is None:
            continue
        piece = chunk.strip()
        if not piece:
            continue
        if sentences and (len(piece) < 12 or not _CJK_RE.search(piece) and len(piece.split()) < 4):
            sentences[-1] = sentences[-1] + " " + piece
        else:
            sentences.append(piece)
    return sentences


def tokenize(text):
    return _LATIN_WORD_RE.findall(text.lower())


def has_cjk(text):
    return bool(_CJK_RE.search(text))


def count_cjk_terms(text):
    return len(_CJK_TERM_RE.findall(text))


def numeric_tokens(text):
    return _NUM_RE.findall(text)


def technical_tokens(text):
    return _TECH_SUFFIX_RE.findall(text) + _ACRONYM_RE.findall(text)


def abbreviation_count(text):
    return len(_ABBREV_RE.findall(text))


def clause_markers(text):
    low = text.lower()
    return sum(1 for cue in _CLAUSE_CUES if cue in low)


def latin_letters(text):
    return len(re.findall(r"[A-Za-z]", text))


def mixed_script_ratio(text):
    """Share of the text written in the script that is *not* dominant.

    Used to flag units that switch between Chinese prose and English
    terminology, which is a real comprehension cost for high-school readers.
    """
    cjk = len(_CJK_RE.findall(text))
    latin = latin_letters(text)
    total = cjk + latin
    if total == 0:
        return 0.0
    return min(cjk, latin) / float(total)


def concept_candidates(text, limit=8):
    """Cheap key-concept extraction: repeated Latin terms and CJK bigrams.

    Not a parser. It only needs to be stable enough to drive mastery tracking
    and prerequisite checks, and it must never invent a term that is absent
    from the sentence.
    """
    counts = {}
    for tok in _LATIN_WORD_RE.findall(text):
        low = tok.lower()
        if len(low) < 6 or low in _CONCEPT_STOP:
            continue
        counts[low] = counts.get(low, 0) + 1
    for term in _CJK_TERM_RE.findall(text):
        if term in _CONCEPT_STOP:
            continue
        counts[term] = counts.get(term, 0) + 1
    tech = set(t.lower() for t in technical_tokens(text))

    def score(item):
        term, count = item
        bonus = 3.0 if term in tech else 0.0
        return -(bonus + min(len(term), 18) / 6.0 + count * 0.6)

    ranked = sorted(counts.items(), key=score)
    out = []
    for term, _n in ranked:
        if term not in out:
            out.append(term)
        if len(out) >= limit:
            break
    return out


def normalize_text(text):
    """Collapse whitespace without changing character content of sentences."""
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()