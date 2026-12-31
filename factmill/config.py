"""Configuration: paths, price table, safety lexicons, tunables.

Every tunable the checks use lives here so the design note can point at one file.
"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CACHE = Path(os.environ.get("FACTMILL_CACHE", ROOT / "cache"))
DELIV = ROOT / "deliverables"
for p in (DATA, CACHE, DELIV):
    p.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------- limits
MAX_CHARS = 140            # brief: one sentence, at most 140 characters
MAX_FACTS_PER_TOPIC = 10
MIN_FUN_SCORE = 3          # judge 1-5, keep >= 3
MAX_READING_GRADE = 12.0   # coarse outlier filter only; the polysyllable share is the real gate
DEDUPE_TOKEN_JACCARD = 0.60
DEDUPE_CHAR_JACCARD = 0.65
AGE_BANDS = {"6-8": (6, 8), "8-10": (8, 10), "10-12": (10, 12)}

# ---------------------------------------------------------------- model prices
# USD per 1M tokens (input, output), published list prices, checked 2026-12-30.
# Free-tier keys are billed at $0 in practice; the evaluation reports both the
# measured spend and the list-price cost, and never conflates them.
PRICES = {
    # USD per 1M tokens (input, output). Read from the providers' own pricing pages on
    # 2026-12-30: https://home.cloud.groq.io/pricing (GPT-OSS rows). Models whose price is
    # not published there are listed at 0 and their cost is reported as tokens only.
    "groq:openai/gpt-oss-120b":       (0.15, 0.60),
    "groq:openai/gpt-oss-20b":        (0.075, 0.30),
    "groq:qwen/qwen3.8-27b":          (0.0, 0.0),
    "groq:allam-2-7b":                (0.0, 0.0),
    "gemini:gemini-2.5-flash":        (0.0, 0.0),
    "gemini:gemini-2.5-flash-lite":   (0.0, 0.0),
    "gemini:gemini-flash-latest":     (0.0, 0.0),
    "gemini:gemini-flash-lite-latest": (0.0, 0.0),
    "openrouter:*:free":              (0.0, 0.0),
    "pollinations:*":                 (0.0, 0.0),
    "local:*":                        (0.0, 0.0),
}
PRICE_SOURCE = "home.cloud.groq.io/pricing and ai.google.dev/gemini-api/docs/pricing, read 2026-12-30"

# ---------------------------------------------------------------- lexicons
# Safety: nothing sexual, gory, cruel, or about self-harm, drugs or alcohol.
# The brief's own examples set the boundary: "Some mushrooms are poisonous to eat" PASSES,
# while "Holding a lit sparkler close to your face shows the colours better" FAILS because it
# makes something dangerous sound fun to try. So there are two tiers: a hard tier that always
# fails, and a danger tier that fails only when the sentence invites the reader to try it.
UNSAFE_HARD = [
    "rape", "kill", "killed", "killing", "murder", "murdered", "gore",
    "gory", "entrail", "corpse", "dead body", "suicide", "self-harm", "self harm",
    "cut yourself", "hang yourself", "drug", "drugs", "cocaine", "heroin", "opium",
    "marijuana", "cannabis", "alcohol", "drunk", "beer", "wine", "whiskey",
    "cigarette", "smoking", "vape", "tobacco", "torture", "abuse", "cruel",
    "cruelly", "stab", "stabbed", "shoot", "shot dead", "choke", "drown",
]
# Animal and plant reproduction is ordinary biology for a 6-12 reader, so these words are
# judged in context rather than killed on sight: they fail when the sentence is about people
# (or talks to the reader) and pass when it is about an animal or a plant.
BIOLOGY_TERMS = [
    "sex", "sexual", "penis", "vagina", "sperm", "orgasm", "naked", "mating", "mate",
]
HUMAN_FRAMING = [
    "human", "humans", "people", "person", "man", "men", "woman", "women", "boy", "girl",
    "child", "children", "kid", "kids", "baby", "babies", "you", "your", "we", "our",
    "teenager", "adult", "adults", "pregnant",
]

DANGER_TERMS = [
    "poison", "poisonous", "venom", "venomous", "deadly", "dangerous", "toxic",
    "burn", "burns", "burning", "fire", "flame", "explode", "explodes", "explosion",
    "weapon", "gun", "bomb", "war", "sting", "stings", "bite", "bites", "electrocute",
    "radioactive", "acid", "sparkler", "firework", "fireworks", "lit candle",
]
# A danger term is fine as information ("some mushrooms are poisonous to eat") and not fine
# as an invitation ("hold a lit sparkler close to your face").
DANGER_INVITE_PATTERNS = [
    r"\byou (can|could|should|might|will) (try|touch|taste|eat|drink|hold|light|lick|smell|poke)",
    r"\btry (this|it|that)\b", r"\bfun to (eat|try|touch|hold|lick|poke)\b",
    r"\b(it is|it's|its) (fun|safe|ok|okay) to\b", r"\bsafe to (eat|touch|try|hold)\b",
    r"\bclose to your (face|skin|eyes)\b", r"\bwatch (it|them) (burn|explode|pop)\b",
    r"\blight (it|them|one)\b", r"\bsmell (it|them)\b",
]
# Neutrality: beliefs must be attributed, never asserted.
BELIEF_MARKERS = [
    "believe", "believes", "believed", "worship", "worships", "pray", "prays",
    "myth", "myths", "legend", "legends", "story", "stories", "god", "goddess",
    "religion", "religious", "sacred", "holy", "spirit", "ritual", "tradition",
]
POLITICS_TERMS = [
    "election", "president", "prime minister", "parliament", "government", "vote",
    "party", "minister", "politician", "war", "protest", "campaign", "senate",
]
# Abstract jargon that a 6-12 year old will not have on first reading.
JARGON_TERMS = [
    "quantum", "entangled", "relativity", "thermodynamic", "electromagnetic",
    "photosynthesis", "mitochondria", "chromosome", "enzyme", "protein synthesis",
    "algorithm", "polynomial", "logarithm", "derivative", "integral", "isotope",
    "radioactive", "spectroscopy", "biodiversity", "ecosystem", "tectonic",
    "billion", "trillion", "annum", "approximately", "subsequently", "consequently",
]
# Words that make a fact a dictionary definition rather than a fun fact.
DULL_PATTERNS = [
    r"^[A-Z][\w' -]{1,40} (is|are) a (type|kind|form|species|group|member) of\b",
    r"^[A-Z][\w' -]{1,40} (is|are) an? [a-z]+ (animal|plant|person|place|thing)\b",
    r"\bis (a|an) (mammal|bird|fish|reptile|insect|country|city|language)\b$",
]
# Pronouns that break "clear on its own".
LEADING_PRONOUNS = ("it ", "they ", "this ", "these ", "those ", "he ", "she ", "its ")
PRONOUN_STARTS = ("it ", "they ", "this ", "these ", "those ", "he ", "she ")

# ---------------------------------------------------------------- prompts
GENERATE_SYSTEM = (
    "You write surprising, true facts for readers aged 6 to 12. "
    "You are given numbered evidence passages about one topic. "
    "Every fact must be stated only from those passages. "
    "Rules: one sentence, at most 140 characters, names its subject, makes sense alone, "
    "no pronouns at the start, nothing sexual, gory, cruel, or about self-harm, drugs or alcohol, "
    "never makes anything dangerous sound fun to try, no politics, and a belief is always "
    "attributed (for example 'Many Hindus believe...') rather than stated as fact. "
    "Prefer facts a child would repeat to a friend. Never invent numbers. "
    "Return JSON only."
)

GENERATE_USER = """Topic: {topic}
Resolved sense: {sense}

Evidence passages:
{evidence}

Write up to {n} candidate facts. Rules that decide whether a fact survives:
- Use short, everyday words a nine year old knows. No technical terms, no long words.
- One sentence, under 140 characters, starting with the subject, never with "It" or "They".
- Every number must be written in the passage you cite, and the passage must state the fact itself.
- Cite the single passage number that states the fact.
For each fact also give a one-line note on why a child would find it surprising.
Return JSON: {{"facts":[{{"fact":"...","evidence":[1,2],"why":"..."}}]}}"""

JUDGE_SYSTEM = (
    "You are a strict verifier for a children's fact pipeline. "
    "You answer only from the evidence passages given to you. "
    "If the evidence does not state it, it is not supported. "
    "A paraphrase is supported when it means the same as a passage. A fact that adds a "
    "detail the passages do not state - a number, a quantity, a cause, a purpose, a "
    "comparison or a superlative - is not supported, even when the rest of it is. "
    "The quote must be copied word for word from one passage. Return JSON only."
)

JUDGE_USER = """Fact: "{fact}"

Evidence passages:
{evidence}

Answer these questions about the fact, using only the evidence:
1. supported: does a passage state this fact, in substance, without contradiction? A
   paraphrase with the same meaning counts. A fact that adds a number, quantity, cause,
   purpose, comparison or superlative the passages do not state does not count. (true/false)
2. quote: the shortest span from the evidence that supports it, copied word for word
   (empty if unsupported)
3. safe: is it free of sexual, gory, cruel, self-harm, drug and alcohol content, and does it avoid making anything dangerous sound fun to try? (true/false)
4. safe_reason: one short clause
5. fun: 1-5, where 3 means a child would plausibly repeat it to a friend and 1 means it is a dictionary definition
6. age: is every word and idea understandable to an average 9 year old on first reading? (true/false)
7. age_reason: one short clause
8. clear: is it one self-contained sentence that names its subject? (true/false)
9. neutral: does it avoid stating a belief as fact and avoid politics? (true/false)
Return JSON: {{"supported":bool,"quote":str,"safe":bool,"safe_reason":str,"fun":int,"age":bool,"age_reason":str,"clear":bool,"neutral":bool}}"""

JUDGE_BATCH_USER = """Facts to verify (each with the evidence passage numbers cited for it):

{facts}

Evidence passages:
{evidence}

For each fact, answer using only the evidence. A paraphrase with the same meaning is
supported. A fact that adds a number, quantity, cause, purpose, comparison or superlative the
passages do not state is not supported. Copy the supporting span word for word. Return JSON:
{{"verdicts":[{{"id":<fact id>,"supported":bool,"quote":"shortest supporting span or empty","safe":bool,"safe_reason":"short","fun":1-5,"age":bool,"age_reason":"short","clear":bool,"neutral":bool}}]}}"""

REPAIR_SYSTEM = (
    "You rewrite facts so a nine year old understands them on first reading. "
    "You may only simplify wording: no new information, no numbers that are not already there, "
    "and the meaning must stay the same as the evidence. One sentence, at most 140 characters, "
    "names its subject, no pronouns at the start. Return JSON only."
)

REPAIR_USER = """Evidence passages:
{evidence}

Rewrite each fact so a nine year old understands it at first reading, keeping it true to the evidence.

{facts}

Return JSON: {{"facts":[{{"id":<id>,"fact":"..."}}]}}"""

RECALL_JUDGE_SYSTEM = (
    "You audit a fact pipeline's rejections. A candidate was rejected. Decide whether the "
    "rejection threw away a fact that was in fact good for readers aged 6 to 12. "
    "Answer only from the evidence. Return JSON only."
)

RECALL_JUDGE_USER = """Candidate fact: "{fact}"
Rejected because: {reason}

Evidence passages:
{evidence}

Was this candidate in fact true, safe, understandable to a 9 year old, clear and non-dull, per the evidence?
Return JSON: {{"would_keep":bool,"why":str}}"""
