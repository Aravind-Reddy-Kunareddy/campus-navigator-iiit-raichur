"""User-intent agent: turns a sentence into the place(s) the user means.

Runs entirely on this machine (rules + fuzzy matching), so no API key is needed.
Its vocabulary is built from the loaded campus data, so it works for any college.
"""
import re
from difflib import SequenceMatcher

from .models import Intent

NUMBER_WORDS = {"zero": "0", "oh": "0", "one": "1", "two": "2", "three": "3", "four": "4",
                "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9"}
PHRASES = [
    (r"\blecture (hall|theatre|room)\b", "lh"),
    (r"\b(ma'?am|madam|mem)\b", "mam"),
    (r"\b(toilets?|restrooms?|bathrooms?|loo|lavatory|washrooms)\b", "washroom"),
    (r"\b(drinking water|water cooler|water point|water)\b", "waterpoint"),
    (r"\b(canteen|cafeteria|dining hall|dining|food)\b", "mess"),
    (r"\b(ladies|girls|womens?)\b", "female"),
    (r"\b(gents|boys|mens?)\b", "male"),
]
FILLER = set("""i im am need needs want wants wanna to go going get reach take me us please can could
you the a an of at in on is are where wheres how do does find show navigate way route directions
direction for now my hey hello kindly sir from would like visit and""".split())
WEAK = {"sir", "mam", "room", "office", "block", "main", "entrance", "hall", "nearest"}
NEAREST = re.compile(r"\b(nearest|closest|nearby|any|a)\b")


def normalise(text):
    text = str(text).lower().replace("’", "'")
    for pattern, new in PHRASES:
        text = re.sub(pattern, new, text)
    text = re.sub(r"'s\b", "", text)
    words = re.sub(r"[^a-z0-9]+", " ", text).split()
    # "three zero two" -> "302" (only for runs of two or more number words)
    out, run = [], []
    for word in words + [""]:
        if word in NUMBER_WORDS:
            run.append(word)
            continue
        if len(run) > 1:
            out.append("".join(NUMBER_WORDS[w] for w in run))
        else:
            out += run
        run = []
        if word:
            out.append(word)
    text = " ".join(out)
    text = re.sub(r"\bl h\b", "lh", text)
    # "lh 302" -> "lh302"
    return re.sub(r"\b([a-z]{1,3}) (\d{2,4})\b",
                  lambda m: m.group(1) + m.group(2) if m.group(1) not in FILLER else m.group(0), text)


def _content(text):
    return [w for w in text.split() if w not in FILLER]


def _same(a, b):
    if a == b:
        return True
    if any(c.isdigit() for c in a + b) or min(len(a), len(b)) < 4:
        return False                      # never guess room numbers
    return SequenceMatcher(None, a, b).ratio() >= 0.8


def _weight(word):
    return 0.25 if word in WEAK else 1.0


class IntentAgent:
    def __init__(self, places):
        self.places = places
        self.aliases = []
        for p in places:
            names = {normalise(p.name)}
            if p.desc and p.kind in ("room", "poi"):
                names.add(normalise(p.desc))
            if p.category:
                names.add(normalise(p.category))
            self.aliases.append([(a, _content(a)) for a in names if _content(a)])

    def match(self, phrase):
        """Return (candidate places, user is happy with the nearest one)."""
        text = normalise(phrase)
        nearest = bool(NEAREST.search(text))
        words = [w for w in _content(text) if w not in ("nearest", "closest", "nearby", "any")]
        gender = next((w for w in words if w in ("male", "female")), None)
        words = [w for w in words if w not in ("male", "female")]
        if not words:
            return [], nearest

        def suits(p):
            return not gender or gender in normalise(f"{p.name} {p.desc}").split()

        joined = " ".join(words)
        exact = [p for p, al in zip(self.places, self.aliases)
                 if suits(p) and any(" ".join(t) == joined for _, t in al)]
        for kind in ("washroom", "waterpoint"):
            if kind in words:
                exact = [p for p, al in zip(self.places, self.aliases)
                         if suits(p) and any(kind in t for _, t in al)]
                return exact, True
        if exact:
            return exact, nearest or len({normalise(p.name) for p in exact}) == 1

        codes = [w for w in words if re.fullmatch(r"[a-z]*\d{2,}[a-z]?", w)]
        scored = []
        for p, aliases in zip(self.places, self.aliases):
            if not suits(p):
                continue
            tokens_all = [t for _, toks in aliases for t in toks]
            if codes and not all(c in tokens_all or any(t.endswith(c) and c.isdigit()
                                 for t in tokens_all) for c in codes):
                continue
            best = 0.0
            for _, toks in aliases:
                hit = [w for w in words if any(_same(w, t) or
                       (w.isdigit() and len(w) > 1 and t.endswith(w)) for t in toks)]
                if not any(w not in WEAK for w in hit):
                    continue
                asked = sum(map(_weight, hit)) / sum(map(_weight, words))
                covered = sum(_weight(t) for t in toks if any(_same(w, t) for w in words))
                covered /= sum(map(_weight, toks))
                best = max(best, 0.75 * asked + 0.25 * covered)
            if best >= 0.6:
                scored.append((best, p))
        if not scored:
            return [], nearest
        top = max(s for s, _ in scored)
        found = [p for s, p in scored if s >= top - 0.03]
        return found, nearest or len({normalise(p.name) for p in found}) == 1

    def parse(self, query):
        text = " " + str(query).strip() + " "
        origin_text, dest_text = None, text
        m = re.search(r"\bfrom\b(.+?)\bto\b(.+)", text, re.I)
        if m:
            origin_text, dest_text = m.group(1), m.group(2)
        else:
            m = re.search(r"(.+)\bfrom\b(.+)", text, re.I)
            if m and self.match(m.group(2))[0]:
                dest_text, origin_text = m.group(1), m.group(2)
        places, nearest = self.match(dest_text)
        origin = self.match(origin_text)[0] if origin_text else []
        message = ""
        if not places:
            message = "I couldn't find that place. Try a room number, a person's name or a building."
        elif origin_text and not origin:
            message = "I couldn't find your starting point, so I used your current location."
        return Intent(places, origin, nearest, message)
