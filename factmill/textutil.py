"""Small, dependency-free text helpers shared by the checks and the catalogue."""
import hashlib
import math
import re
import unicodedata

_WORD = re.compile(r"[A-Za-z][A-Za-z'\-]*")
_NUM = re.compile(r"\d[\d,\.]*")
_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+")

STOPWORDS = set("""a an the of in on at to for from by with and or but is are was were be been
being has have had do does did this that these those it its as into than then there their they
them he she his her you your we our not no can could may might will would should than too very
most more much many some any each other such only also just about over under between during""".split())


def normalise(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = s.lower().replace("\u2019", "'").replace("\u2018", "'")
    s = s.replace("\u201c", '"').replace("\u201d", '"')
    return re.sub(r"\s+", " ", s).strip()


def words(s: str):
    """Word tokens with edge punctuation dropped.

    The regex keeps an apostrophe or hyphen inside a token, which is right for "octopus'"
    and "soft-bodied", but a quoted word like 'eight' came back as "eight'" and then matched
    no dictionary entry, so a spelled-out number in quotes was invisible to the number check.
    """
    out = []
    for w in _WORD.findall(s or ""):
        w = w.strip("'-")
        if w:
            out.append(w)
    return out


def content_words(s: str):
    return [w.lower() for w in words(s) if w.lower() not in STOPWORDS and len(w) > 1]


def numbers(s: str):
    """Numeric tokens, commas and decimal points removed, for evidence matching."""
    out = []
    for n in _NUM.findall(s or ""):
        n = n.rstrip(".,")
        out.append(n.replace(",", ""))
    return out


NUM_WORDS = {
    "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6",
    "seven": "7", "eight": "8", "nine": "9", "ten": "10", "eleven": "11", "twelve": "12",
    "thirteen": "13", "fourteen": "14", "fifteen": "15", "sixteen": "16", "seventeen": "17",
    "eighteen": "18", "nineteen": "19", "twenty": "20", "thirty": "30", "forty": "40",
    "fifty": "50", "sixty": "60", "seventy": "70", "eighty": "80", "ninety": "90",
    "hundred": "100", "thousand": "1000", "million": "1000000", "billion": "1000000000",
    "dozen": "12", "half": "0.5", "single": "1", "pair": "2", "twice": "2", "double": "2",
}


def numbers_extended(s: str):
    """Digits and spelled-out numbers, so 'three hearts' and '3 hearts' compare equal.

    Hyphenated compounds count too: the article says "eight-limbed", which is the number 8.
    """
    out = numbers(s)
    for w in words(s):
        for part in re.split(r"[-']", w.lower()):
            d = NUM_WORDS.get(part)
            if d:
                out.append(d)
    return out


# ------------------------------------------------------------------ stemming
class _Porter:
    """Porter (1980) stemmer. Words that differ only in inflection stem the same, so
    "squirting" matches "squirt" and "changing" matches "change"."""

    def stem(self, p: str) -> str:
        if len(p) <= 2:
            return p
        self.b = p.lower()
        self._step1ab(); self._step1c(); self._step2(); self._step3(); self._step4()
        self._step5()
        return self.b.replace("?", "")

    def _cons(self, i):
        ch = self.b[i]
        if ch in "aeiou":
            return False
        if ch == "y":
            return True if i == 0 else not self._cons(i - 1)
        return True

    def _m(self):
        n = 0; i = 0; ln = len(self.b)
        while True:
            if i >= ln: return n
            if not self._cons(i): break
            i += 1
        i += 1
        while True:
            while True:
                if i >= ln: return n
                if self._cons(i): break
                i += 1
            i += 1; n += 1
            while True:
                if i >= ln: return n
                if not self._cons(i): break
                i += 1
            i += 1

    def _vowel_in_stem(self):
        return any(not self._cons(i) for i in range(len(self.b)))

    def _doublec(self, j):
        if j < 1: return False
        if self.b[j] != self.b[j - 1]: return False
        return self._cons(j)

    def _cvc(self, i):
        if i < 2 or not self._cons(i) or self._cons(i - 1) or not self._cons(i - 2):
            return False
        return self.b[i] not in "wxy"

    def _ends(self, s):
        return self.b.endswith(s)

    def _setto(self, s):
        self.b = self.b[:len(self.b) - len(s)] + s

    def _r(self, s):
        if self._m() > 0:
            self._setto(s)

    def _step1ab(self):
        if self.b.endswith("s"):
            if self._ends("sses"): self.b = self.b[:-2]
            elif self._ends("ies"): self._setto("i")
            elif len(self.b) > 1 and self.b[-2] != "s": self.b = self.b[:-1]
        if self._ends("eed"):
            if self._m() > 0: self._setto("ee")
        elif (self._ends("ed") or self._ends("ing")) and self._vowel_in_stem():
            self.b = self.b[:-2] if self.b.endswith("ed") else self.b[:-3]
            if self._ends("at"): self._setto("ate")
            elif self._ends("bl"): self._setto("ble")
            elif self._ends("iz"): self._setto("ize")
            elif self._doublec(len(self.b) - 1):
                self.b = self.b[:-1]
                if self.b[-1] in "lsz": self.b += "?"
            elif self._m() == 1 and self._cvc(len(self.b) - 1): self.b += "e"

    def _step1c(self):
        if self._ends("y") and self._vowel_in_stem():
            self.b = self.b[:-1] + "i"

    def _step2(self):
        for suf, rep in (("ational", "ate"), ("tional", "tion"), ("enci", "ence"),
                         ("anci", "ance"), ("izer", "ize"), ("bli", "ble"), ("alli", "al"),
                         ("entli", "ent"), ("eli", "e"), ("ousli", "ous"),
                         ("ization", "ize"), ("ation", "ate"), ("ator", "ate"),
                         ("alism", "al"), ("iveness", "ive"), ("fulness", "ful"),
                         ("ousness", "ous"), ("aliti", "al"), ("iviti", "ive"),
                         ("biliti", "ble"), ("logi", "log")):
            if self._ends(suf):
                self._r(rep); return

    def _step3(self):
        for suf, rep in (("icate", "ic"), ("ative", ""), ("alize", "al"), ("iciti", "ic"),
                         ("ical", "ic"), ("ful", ""), ("ness", "")):
            if self._ends(suf):
                self._r(rep); return

    def _step4(self):
        for suf in ("al", "ance", "ence", "er", "ic", "able", "ible", "ant", "ement", "ment",
                    "ent", "ou", "ism", "ate", "iti", "ous", "ive", "ize"):
            if self._ends(suf):
                if self._m() > 1: self.b = self.b[:-len(suf)]
                return
        if self._ends("ion"):
            j = len(self.b) - 4
            if self._m() > 1 and j >= 0 and self.b[j] in "st":
                self.b = self.b[:-3]

    def _step5(self):
        if self.b.endswith("e"):
            a = self._m()
            if a > 1 or (a == 1 and not self._cvc(len(self.b) - 2)):
                self.b = self.b[:-1]
        if self.b.endswith("ll") and self._m() > 1:
            self.b = self.b[:-1]


_PORTER = _Porter()


def stem(word: str) -> str:
    return _PORTER.stem(word.lower())


def stems(s: str) -> set:
    """Stemmed content words, the unit the evidence check compares on."""
    return {stem(w) for w in content_words(s)}


def sentences(s: str):
    return [p.strip() for p in _SENT_SPLIT.split((s or "").strip()) if p.strip()]


def syllables(word: str) -> int:
    w = word.lower()
    if not w:
        return 0
    if len(w) <= 3:
        return 1
    w = re.sub(r"(?:[^laeiouy]es|ed|[^laeiouy]e)$", "", w)
    w = re.sub(r"^y", "", w)
    groups = re.findall(r"[aeiouy]{1,2}", w)
    return max(1, len(groups))


def flesch_kincaid_grade(text: str) -> float:
    ws = words(text)
    if not ws:
        return 0.0
    sents = max(1, len(sentences(text)))
    syl = sum(syllables(w) for w in ws)
    return round(0.39 * (len(ws) / sents) + 11.8 * (syl / len(ws)) - 15.59, 2)


def tokens_set(s: str):
    """Content tokens with a light plural fold, so 'cats are mammals' matches 'a cat is a mammal'."""
    return {singular(w) if len(w) > 4 else w for w in content_words(s)}


def jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def char_ngrams(s: str, n: int = 4):
    s = re.sub(r"[^a-z0-9 ]", " ", normalise(s))
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) < n:
        return {s}
    return {s[i:i + n] for i in range(len(s) - n + 1)}


def signature(text: str) -> str:
    """Stable dedupe key: sorted content tokens plus the numbers in the sentence."""
    toks = sorted(tokens_set(text))
    nums = sorted(numbers(text))
    return hashlib.sha1(("|".join(toks) + "#" + "|".join(nums)).encode()).hexdigest()[:16]


def trigrams(s: str):
    s = " " + normalise(s).strip() + " "
    return {s[i:i + 3] for i in range(max(1, len(s) - 2))}


def levenshtein(a: str, b: str, cap: int = 3) -> int:
    if a == b:
        return 0
    if abs(len(a) - len(b)) > cap:
        return cap + 1
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        best = i
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
            best = min(best, cur[j])
        if best > cap:
            return cap + 1
        prev = cur
    return prev[-1]


def singular(w: str) -> str:
    lw = w.lower()
    if len(lw) > 4 and lw.endswith("ies"):
        return lw[:-3] + "y"
    if len(lw) > 4 and lw.endswith(("ches", "shes", "sses", "xes")):
        return lw[:-2]
    if len(lw) > 4 and lw.endswith("oes"):
        return lw[:-2]
    if len(lw) > 3 and lw.endswith("s") and not lw.endswith(("ss", "us", "is")):
        return lw[:-1]
    return lw
