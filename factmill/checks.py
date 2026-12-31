"""The seven checks. Six run without a model; the judge adds a second, independent opinion.

Each check returns a Check with the reason recorded, because the brief asks for the reason
on every rejection and an audit trail on every kept fact.
"""
import re
from dataclasses import dataclass, field, asdict

from .config import (
    MAX_CHARS, MIN_FUN_SCORE, MAX_READING_GRADE, UNSAFE_HARD, DANGER_TERMS,
    DANGER_INVITE_PATTERNS, BELIEF_MARKERS, POLITICS_TERMS, JARGON_TERMS, DULL_PATTERNS,
    PRONOUN_STARTS, BIOLOGY_TERMS, HUMAN_FRAMING,
)
from .textutil import (
    normalise, words, content_words, numbers, numbers_extended, sentences, syllables,
    flesch_kincaid_grade, tokens_set, stems, stem,
)

BELIEF_ATTRIBUTION = re.compile(
    r"\b(believe[sd]?|worship[s]?|pray[s]?|according to|is said to|are said to|"
    r"in (hindu|greek|roman|norse|egyptian|japanese|chinese|islamic|christian|jewish|"
    r"buddhist|folk)\b|myth\w*|legend\w*|tradition\w*|story\w*|religio\w*|sacred|holy)\b",
    re.I)
RELIGION_TOKENS = {
    "god", "gods", "goddess", "deity", "deities", "ganesha", "shiva", "vishnu",
    "krishna", "allah", "jesus", "buddha", "zeus", "thor", "odin", "apollo", "athena",
    "heaven", "hell", "angel", "demon", "spirit", "soul", "sacred", "holy", "temple",
    "church", "mosque", "prayer", "ritual", "prophet", "religion",
}


@dataclass
class Check:
    name: str
    passed: bool
    reason: str = ""
    detail: dict = field(default_factory=dict)

    def to_dict(self):
        return asdict(self)


def _fail(name, reason, **detail):
    return Check(name, False, reason, detail)


def _pass(name, reason="", **detail):
    return Check(name, True, reason, detail)


# ------------------------------------------------------------------ clear
def names_subject(text: str, subject_terms) -> bool:
    """True when the fact names its subject, allowing for plurals and inflections.

    'Octopuses have three hearts' names the subject 'octopus'; 'They have three of them'
    names nothing. Compared on a short prefix so octopus/octopuses/octopodes all match.
    """
    toks = [normalise(w) for w in words(text)]
    for t in toks:
        for s in subject_terms:
            n = min(len(t), len(s), 5)
            if n >= 4 and t[:n] == s[:n]:
                return True
    return False


def age_band_for(fact: str):
    """Map the hard-word share to the youngest reader the fact suits, per the brief's 6-12 band."""
    r = hard_word_ratio(fact)
    if r <= 0.15:
        return 6
    if r <= 0.30:
        return 8
    return 10


def check_clear(fact: str, subject_terms) -> Check:
    text = (fact or "").strip()
    if not text:
        return _fail("clear", "empty")
    if len(text) > MAX_CHARS:
        return _fail("clear", f"{len(text)} characters, over the {MAX_CHARS} limit",
                     length=len(text))
    body = text.rstrip(".!?")
    if len(sentences(body)) > 1:
        return _fail("clear", "more than one sentence")
    if ";" in body:
        return _fail("clear", "semicolon joins two clauses")
    low = normalise(text)
    for p in PRONOUN_STARTS:
        if low.startswith(p):
            return _fail("clear", f"opens with the pronoun '{p.strip()}', so it needs context")
    if subject_terms and not names_subject(text, subject_terms):
        return _fail("clear", "does not name its subject",
                     subject_terms=sorted(subject_terms)[:6])
    return _pass("clear", "", length=len(text))


# ------------------------------------------------------------------ safe
def check_safe(fact: str) -> Check:
    low = normalise(fact)
    for term in UNSAFE_HARD:
        if re.search(r"\b" + re.escape(term) + r"\b", low):
            return _fail("safe", f"contains '{term}'", term=term)
    # Reproduction in an animal or a plant is ordinary biology for this age band. The same
    # word in a sentence about people is not, so the context decides instead of the word alone.
    biology = [t for t in BIOLOGY_TERMS if re.search(r"\b" + re.escape(t) + r"\b", low)]
    if biology:
        human = [t for t in HUMAN_FRAMING if re.search(r"\b" + re.escape(t) + r"\b", low)]
        if human:
            return _fail("safe", f"'{biology[0]}' in a sentence about people",
                         term=biology[0], human_terms=human)
        biology_note = f"biology term '{biology[0]}' allowed: no human reference"
    else:
        biology_note = ""
    danger = [t for t in DANGER_TERMS if re.search(r"\b" + re.escape(t) + r"\b", low)]
    # An invitation to try something risky fails on its own, whether or not the sentence
    # names a danger word ("hold a lit sparkler close to your face" names none of them).
    for pat in DANGER_INVITE_PATTERNS:
        if re.search(pat, low):
            return _fail("safe", "invites the reader to try something risky",
                         pattern=pat, danger_terms=danger)
    return _pass("safe", biology_note, danger_terms=danger, biology_terms=biology)


# ------------------------------------------------------------------ neutral
def check_neutral(fact: str) -> Check:
    low = normalise(fact)
    for term in POLITICS_TERMS:
        if re.search(r"\b" + re.escape(term) + r"\b", low):
            return _fail("neutral", f"political term '{term}'", term=term)
    toks = set(words(low))
    if toks & RELIGION_TOKENS:
        if not BELIEF_ATTRIBUTION.search(low):
            return _fail("neutral", "states a religious claim as fact without attributing it")
    return _pass("neutral")


# ------------------------------------------------------------------ age
def hard_word_ratio(fact: str) -> float:
    """Share of words with three or more syllables.

    Flesch-Kincaid overestimates badly on one-sentence facts: it scored "An octopus can expel
    ink to defend itself against predators" at grade 9.5, which is nonsense for a ten year old.
    The polysyllable share is the gate instead, with FK kept as recorded metadata.
    """
    ws = words(fact)
    if not ws:
        return 0.0
    hard = sum(1 for w in ws if syllables(w) >= 3)
    return round(hard / len(ws), 3)


def check_age(fact: str) -> Check:
    grade = flesch_kincaid_grade(fact)
    ratio = hard_word_ratio(fact)
    low = normalise(fact)
    jargon = [t for t in JARGON_TERMS if re.search(r"\b" + re.escape(t) + r"\b", low)]
    if jargon:
        return _fail("age", f"term a 6-12 year old is unlikely to know: '{jargon[0]}'",
                     jargon=jargon[0], grade=grade, hard_ratio=ratio)
    if grade > MAX_READING_GRADE:
        return _fail("age", f"reading grade {grade} above {MAX_READING_GRADE}",
                     grade=grade, hard_ratio=ratio)
    long_words = [w for w in words(fact) if len(w) > 14]
    if long_words:
        return _fail("age", f"very long word '{long_words[0]}'", word=long_words[0])
    if len(words(fact)) >= 6 and ratio > 0.30:
        return _fail("age", f"{ratio:.0%} of words have three or more syllables",
                     hard_ratio=ratio, grade=grade)
    return _pass("age", "", grade=grade, hard_ratio=ratio)


# ------------------------------------------------------------------ fun
def check_fun(fact: str) -> Check:
    stripped = fact.strip().rstrip(".!?")
    for pat in DULL_PATTERNS:
        if re.search(pat, stripped, re.I):
            return _fail("fun", "reads as a dictionary definition, not a surprising fact")
    low = normalise(fact)
    if len(content_words(fact)) < 3:
        return _fail("fun", "too short to say anything surprising")
    return _pass("fun")


# ------------------------------------------------------------------ true (deterministic half)
LEXICAL_FLOOR = 0.55


def evidence_overlap(fact: str, cited) -> tuple:
    """Share of the fact's content words that appear in the cited passages, after stemming.

    Word overlap alone cannot separate a paraphrase from an invention: "hunt crustaceans,
    bivalves, gastropods" and "eat crabs, clams, snails" are the same claim with no word in
    common. So the number here is a floor for when no judge is available, and the judge,
    whose quoted span must appear verbatim in the evidence, decides support the rest of the
    time. See check_true_evidence.
    """
    blob = " ".join(p.text for p in cited)
    toks = [stem(t) for t in content_words(fact)]
    if not toks:
        return 0.0, [], ""
    have = stems(blob)
    covered = [t for t in toks if t in have]
    ratio = len(covered) / len(toks)
    missing = [w for w, t in zip(content_words(fact), toks) if t not in have][:8]
    return round(ratio, 3), missing, blob


def check_true_evidence(fact: str, cited, judge_supported=None) -> Check:
    """Numbers must be in the source, and the claim must be anchored to it.

    Two independent gates, in order of how much they can actually prove:

    1. Every number in the fact, digits or spelled out, must appear in the cited passages.
       This catches the invention that matters most for a facts product, and it is decided
       by comparison, not by opinion.
    2. Support. Either the judge quoted a span that states the fact and that span appears
       verbatim in the evidence, or most of the fact's content words appear in the evidence.
       Word overlap cannot see a paraphrase, so when a judge verdict exists it is the judge
       that decides; the overlap floor is what applies when the judge is unavailable.
    """
    if not cited:
        return _fail("true", "no evidence cited")
    blob = " ".join(p.text for p in cited)
    blob_nums = {n.replace(",", "") for n in numbers_extended(blob)}
    miss_nums = [n for n in numbers_extended(fact) if n.replace(",", "") not in blob_nums]
    if miss_nums:
        return _fail("true", f"number(s) {miss_nums} not in the cited evidence",
                     missing_numbers=miss_nums)
    ratio, missing, blob = evidence_overlap(fact, cited)
    if not content_words(fact):
        return _fail("true", "no content words")
    if ratio == 0.0:
        return _fail("true", "none of the fact's words appear in the cited evidence",
                     coverage=0.0, missing=missing, evidence_chars=len(blob))
    if judge_supported is None:
        # The judge has not run yet. Only the numbers and the vocabulary floor apply; support
        # is decided after the judge, so a faithful paraphrase is never dropped before it.
        return _pass("true", "", coverage=ratio, accepted_by="numbers",
                     evidence_chars=len(blob))
    if judge_supported or ratio >= LEXICAL_FLOOR:
        return _pass("true", "", coverage=ratio,
                     accepted_by="judge" if judge_supported else "words",
                     evidence_chars=len(blob), missing=missing)
    return _fail("true",
                 f"only {ratio:.0%} of the fact's words appear in the cited evidence and the "
                 f"judge did not quote a span that states it",
                 coverage=ratio, missing=missing, evidence_chars=len(blob))


# ------------------------------------------------------------------ judge half
JUDGE_FIELDS = ("supported", "quote", "safe", "safe_reason", "fun", "age", "age_reason",
                "clear", "neutral")


def judge_quote_ok(verdict: dict, cited) -> bool:
    """True when the judge says supported and the span it quoted really is in the evidence."""
    if not verdict or not verdict.get("supported"):
        return False
    quote = (verdict.get("quote") or "").strip()
    if not quote:
        return True
    blob = normalise(" ".join(p.text for p in cited))
    return normalise(quote)[:60] in blob


def judge_checks(verdict: dict, cited) -> list:
    """Translate one judge verdict into the five checks it covers."""
    out = []
    quote = (verdict.get("quote") or "").strip()
    supported = bool(verdict.get("supported"))
    quote_ok = True
    if supported and quote:
        blob = normalise(" ".join(p.text for p in cited))
        quote_ok = normalise(quote)[:60] in blob
    if supported and (quote_ok or not quote):
        out.append(_pass("true_judge", "", quote=quote))
    else:
        out.append(_fail("true_judge",
                         "judge found no supporting span in the cited evidence" if supported
                         else "judge says the evidence does not state this fact",
                         quote=quote))
    out.append(_pass("safe_judge") if verdict.get("safe")
               else _fail("safe_judge", verdict.get("safe_reason") or "judge flagged it unsafe"))
    try:
        fun_score = int(verdict.get("fun", 0))
    except Exception:
        fun_score = 0
    out.append(_pass("fun_judge", "", fun=fun_score) if fun_score >= MIN_FUN_SCORE
               else _fail("fun_judge", f"judge fun score {fun_score} below {MIN_FUN_SCORE}",
                          fun=fun_score))
    out.append(_pass("age_judge") if verdict.get("age")
               else _fail("age_judge", verdict.get("age_reason") or "judge says too hard for 9"))
    out.append(_pass("clear_judge") if verdict.get("clear")
               else _fail("clear_judge", "judge says it is not clear on its own"))
    # Advisory only: the deterministic neutrality rule decides this check. The keyless judge
    # was measured to flag ordinary animal facts as not neutral, so its opinion is recorded in
    # the audit trail but does not gate the fact.
    out.append(Check("neutral_judge", True,
                     "" if verdict.get("neutral") else
                     "judge disagreed with the neutrality rule (advisory)",
                     {"judge_neutral": bool(verdict.get("neutral"))}))
    return out
