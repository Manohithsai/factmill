"""Evidence layer: resolve a topic, then collect the passages and structured claims a fact
must be checked against.

Sources are Wikipedia and Wikidata only, both open and free. Everything is cached on disk,
which is what makes a rerun on the same topic comparable and costs nothing.
"""
import hashlib
import json
import re
import time
from dataclasses import dataclass, field, asdict
from typing import Optional

import requests

from .config import CACHE
from .textutil import normalise, sentences

UA = {"User-Agent": "Factmill/0.1 (ADI004 take-home; manohithsaimamidala@gmail.com)"}
WIKI_API = "https://en.wikipedia.org/w/api.php"
WIKI_REST = "https://en.wikipedia.org/api/rest_v1"
WD_API = "https://www.wikidata.org/w/api.php"
WD_ENTITY = "https://www.wikidata.org/wiki/Special:EntityData/{}.json"
CACHE_DIR = CACHE / "evidence"
CACHE_DIR.mkdir(parents=True, exist_ok=True)

# Properties that tend to carry a surprising, checkable claim for a child audience.
PROPS = {
    "P31": "is a", "P279": "is a kind of", "P2067": "mass", "P2043": "length",
    "P2048": "height", "P2052": "speed", "P2250": "life expectancy",
    "P1082": "population", "P571": "started", "P585": "as of", "P361": "part of",
    "P527": "has part", "P138": "named after", "P141": "conservation status",
    "P2670": "has parts of the class", "P474": "calling code", "P421": "time zone",
    "P571": "started",
}
MAX_PASSAGE_CHARS = 900
MAX_PASSAGES = 26


def _cached(key: str, fn):
    path = CACHE_DIR / (hashlib.sha1(key.encode()).hexdigest()[:20] + ".json")
    if path.exists():
        try:
            return json.loads(path.read_text())
        except Exception:
            pass
    val = fn()
    path.write_text(json.dumps(val))
    return val


def _get(url, params=None, tries=3):
    last = None
    for i in range(tries):
        try:
            r = requests.get(url, params=params, headers=UA, timeout=25)
            if r.status_code == 200:
                return r.json()
            last = f"HTTP {r.status_code}"
            if r.status_code in (404,):
                return None
        except Exception as e:
            last = str(e)
        time.sleep(1.2 * (i + 1))
    raise RuntimeError(f"GET {url} failed: {last}")


@dataclass
class Passage:
    id: str
    text: str
    source: str
    title: str
    kind: str  # wikipedia | wikidata

    def to_dict(self):
        return asdict(self)


@dataclass
class Topic:
    query: str
    canonical: str = ""
    qid: str = ""
    pageid: int = 0
    sense: str = ""
    url: str = ""
    aliases: list = field(default_factory=list)
    ambiguous: bool = False
    alternatives: list = field(default_factory=list)
    passages: list = field(default_factory=list)

    def passage_block(self, ids=None, max_chars=5200):
        out, used = [], 0
        for p in self.passages:
            if ids is not None and p.id not in ids:
                continue
            line = f"[{p.id}] {p.text}"
            if used + len(line) > max_chars:
                break
            out.append(line)
            used += len(line)
        return "\n".join(out)

    def to_dict(self):
        d = asdict(self)
        d["passages"] = [p.to_dict() if hasattr(p, "to_dict") else p for p in self.passages]
        return d

    @classmethod
    def from_dict(cls, d):
        ps = [Passage(**p) for p in d.get("passages", [])]
        return cls(**{**d, "passages": ps})


def _search(q):
    data = _get(WIKI_API, {"action": "query", "format": "json", "list": "search",
                           "srsearch": q, "srlimit": 8, "srprop": "snippet"})
    return [r["title"] for r in (data or {}).get("query", {}).get("search", [])]


def _summary(title):
    d = _get(f"{WIKI_REST}/page/summary/{requests.utils.quote(title, safe='')}")
    return d or {}


def _extract(title):
    data = _get(WIKI_API, {"action": "query", "format": "json", "prop": "extracts",
                           "explaintext": 1, "redirects": 1, "titles": title, "exlimit": 1})
    pages = (data or {}).get("query", {}).get("pages", {})
    for _, p in pages.items():
        return p.get("extract") or ""
    return ""


def _redirects(title):
    data = _get(WIKI_API, {"action": "query", "format": "json", "prop": "redirects",
                           "titles": title, "rdlimit": 60})
    pages = (data or {}).get("query", {}).get("pages", {})
    out = []
    for _, p in pages.items():
        for r in p.get("redirects", []) or []:
            out.append(r["title"])
    return out


def _labels(qids):
    qids = [q for q in dict.fromkeys(qids) if q]
    if not qids:
        return {}
    out = {}
    for i in range(0, len(qids), 45):
        chunk = qids[i:i + 45]
        data = _get(WD_API, {"action": "wbgetentities", "format": "json", "ids": "|".join(chunk),
                             "props": "labels", "languages": "en"})
        for qid, ent in (data or {}).get("entities", {}).items():
            out[qid] = ((ent.get("labels") or {}).get("en") or {}).get("value", qid)
    return out


def _wikidata_passages(qid, title, url):
    """Turn a whitelist of structured claims into plain-English evidence passages."""
    ent = _cached(f"wd-entity-{qid}", lambda: _get(WD_ENTITY.format(qid)) or {})
    ent = (ent.get("entities") or {}).get(qid)
    if not ent:
        return []
    claims = ent.get("claims", {})
    raw = []
    need_labels = []
    for pid, prop_label in PROPS.items():
        for st in claims.get(pid, [])[:2]:
            dv = (st.get("mainsnak") or {}).get("datavalue") or {}
            kind = dv.get("type")
            val = dv.get("value")
            if kind == "wikibase-entityid" and isinstance(val, dict):
                raw.append((pid, prop_label, ("item", val.get("id"))))
                need_labels.append(val.get("id"))
            elif kind == "quantity" and isinstance(val, dict):
                unit = (val.get("unit") or "").rsplit("/", 1)[-1]
                raw.append((pid, prop_label, ("qty", val.get("amount"), unit if unit != "1" else "")))
                if unit and unit != "1":
                    need_labels.append(unit)
            elif kind == "time" and isinstance(val, dict):
                raw.append((pid, prop_label, ("time", val.get("time", ""))))
            elif kind == "string" and isinstance(val, dict):
                raw.append((pid, prop_label, ("str", val.get("value", ""))))
    labels = _labels(need_labels)
    out = []
    for pid, prop_label, (kind, *rest) in raw:
        if kind == "item":
            val = labels.get(rest[0], rest[0])
        elif kind == "qty":
            amt, unit = rest
            try:
                amt = f"{float(amt):,.0f}" if abs(float(amt)) > 1000 else f"{float(amt):g}"
            except Exception:
                pass
            val = f"{amt} {labels.get(unit, unit)}".strip()
        elif kind == "time":
            m = re.match(r"[+-](\d{4})-(\d{2})-(\d{2})", rest[0] or "")
            val = m.group(1) if m else rest[0]
        else:
            val = rest[0]
        if not val:
            continue
        out.append(Passage(id="", text=f"{title} {prop_label} {val}.", source=url,
                           title=title, kind="wikidata"))
    return out


def resolve(query: str, force: bool = False) -> Topic:
    """Topic string in, resolved entity plus evidence out. Cached on disk."""
    key = "resolve-" + normalise(query)
    if not force and (CACHE_DIR / (hashlib.sha1(key.encode()).hexdigest()[:20] + ".json")).exists():
        return Topic.from_dict(_cached(key, lambda: None))
    d = _cached(key, lambda: _resolve_uncached(query).to_dict())
    return Topic.from_dict(d)


def _resolve_uncached(query: str) -> Topic:
    t = Topic(query=query)
    titles = _search(query)
    if not titles:
        return t  # nothing to say about it; pipeline will return zero facts
    # Skip disambiguation pages: take the first search hit whose summary is a real article.
    chosen = None
    alts = []
    for title in titles[:5]:
        s = _summary(title)
        if not s or s.get("type") == "disambiguation":
            if s:
                alts.append({"title": title, "sense": "disambiguation"})
            continue
        chosen = (title, s)
        break
    if not chosen:
        return t
    title, s = chosen
    t.canonical = s.get("title") or title
    t.qid = s.get("wikibase_item") or ""
    t.pageid = s.get("pageid") or 0
    t.sense = s.get("description") or ""
    t.url = (s.get("content_urls", {}).get("desktop", {}) or {}).get("page", "") or \
            f"https://en.wikipedia.org/wiki/{title.replace(' ', '_')}"
    t.ambiguous = len(alts) > 0 or len(titles) > 3
    t.alternatives = alts[:4]

    text = _extract(title)
    body = re.sub(r"\n{2,}", "\n", text or "")
    sents = sentences(body.replace("\n", " "))
    # Passages of 2-3 sentences, skipping stub-length openings and very long paragraphs.
    buf, passages = [], []
    for sn in sents:
        if len(sn) < 40:
            continue
        buf.append(sn)
        if sum(len(x) for x in buf) >= 260:
            passages.append(" ".join(buf))
            buf = []
        if len(passages) >= MAX_PASSAGES:
            break
    if buf and len(passages) < MAX_PASSAGES:
        passages.append(" ".join(buf))
    for i, ptext in enumerate(passages, 1):
        passages[i - 1] = Passage(id=f"E{i}", text=ptext[:MAX_PASSAGE_CHARS],
                                  source=t.url, title=t.canonical, kind="wikipedia")
    wd = _wikidata_passages(t.qid, t.canonical, t.url) if t.qid else []
    for p in wd:
        p.id = f"E{len(passages) + 1}"
        passages.append(p)
    t.passages = passages[:MAX_PASSAGES + 8]

    aliases = set()
    for a in _redirects(title):
        aliases.add(normalise(a))
    for a in titles:
        aliases.add(normalise(a))
    aliases.add(normalise(t.canonical))
    aliases.add(normalise(query))
    t.aliases = sorted(a for a in aliases if a)
    return t
