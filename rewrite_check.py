"""Checks that a rewritten resume line says no more than the line it came from,
and that it keeps the real numbers of that line.

find_unsupported() in honesty.py looks for numbers, tools and names that are nowhere in the
resume. That misses a line that only grew: "keen on AWS" turning into "leveraging AWS", or
"35 tests" into "35 automated test suites". So this file compares the two lines word by word.
A new word is fine if it is a plain connecting word or means the same as a word in the old line.
Everything else is reported, and the person decides.
"""
import re

from honesty import (
    NUM_RE, TERM_GROUPS, _has_term, _num_key, _plain, _without_tools, mentions_skill,
)

# Words that add no claim of their own
PLAIN_WORDS = """
    a an the and or but nor so as at by for from in into of off on onto to with within without
    across through via during while when where which who whom whose that this these those it its
    their them they he she his her i my me we our us is are was were be been being has have had
    do did does not no than then also both each per after before between under out up down
    resulting including
""".split()

# Words in one row can replace each other without changing what the person claims
SAME_MEANING = [row.split() for row in """
    built build building developed created wrote write written writing made implemented engineered coded programmed produced authored constructed delivered added
    cut reduced decreased lowered shortened trimmed slashed improved optimized accelerated sped
    fixed resolved corrected repaired debugged solved
    used utilized applied leveraged employed
    staff employees users people members
    team group teammates collaborated together worked members member
    found identified discovered detected
    analyzed analysed examined investigated studied
    presented shared communicated reported
    showing displayed visualized
    deployed released shipped launched
    ran run conducted executed performed
    app application
    login authentication auth
    endpoint route
    rest restful
    developer engineer programmer
    student peer
    help assisted supported contributed aided
    keen interested eager enthusiastic passionate interest
    familiar exposure
    seconds secs sec
    minutes mins min
    hours hrs hr
    years yrs yr
    2 two
    3 three
    4 four
    5 five
    6 six
    7 seven
    8 eight
    9 nine
    10 ten
""".strip().splitlines()]

# Words that make a claim smaller. Dropping them makes the claim bigger.
SOFTENERS = [
    r"keen (?:on|to)|interest(?:ed)? in|eager to|enthusiastic about|passionate about|"
    r"aspiring|hop(?:e|ing) to|want(?:ing)? to|(?<!machine )(?<!deep )learning",
    r"familiar(?:ity)? with|exposure to|basics?|beginner|introductory",
    r"help(?:ed|ing)?|assist(?:ed|ing)?|support(?:ed|ing)?|contribut(?:ed|ing)|aid(?:ed|ing)",
    r"attend(?:ed|ing)|participat(?:ed|ing) in|shadow(?:ed|ing)|observ(?:ed|ing)",
]

WORD_RE = re.compile(r"[A-Za-z]+(?:\.[A-Za-z]+)*|\d+")
YEAR_RE = re.compile(r"\b(?:19|20)\d\d\b")


def _stem(word):
    """A rough root, so that "cutting" matches "cut" and "queries" matches "query"."""
    w = word.lower()
    if len(w) <= 3:
        return w
    w = re.sub(r"ies$|ied$", "y", w)
    w = re.sub(r"(?<=[a-z]{2})(?:ing|ed)$", "", w)
    w = re.sub(r"(?<=[a-z]{3})s$", "", w) if not w.endswith("ss") else w
    w = re.sub(r"(?<=at)ion$", "", w)
    w = re.sub(r"(?<=[a-z]{2})e$", "", w)
    w = re.sub(r"([bdfgkmnprt])\1$", r"\1", w)
    return re.sub(r"(?<=[a-z]{3})is$", "iz", w)      # "optimise" and "optimize"


PLAIN_STEMS = {_stem(w) for w in PLAIN_WORDS}
SAME_STEMS = [{_stem(w) for w in row} for row in SAME_MEANING]


def _loose(text):
    """Only the words, so bullets, line breaks and quote marks do not matter."""
    return " ".join(re.findall(r"[a-z0-9+#%]+", _plain(text).lower()))


def _entry_title(resume, original):
    """The job or project title above a line, such as "Backend Intern, Acme | Jan 2026"."""
    lines = [line.strip() for line in resume.splitlines()]
    target = _loose(original)
    for i, line in enumerate(lines):
        loose = _loose(line)
        if len(loose.split()) < 3 or not (loose in target or target in loose):
            continue
        for above in reversed(lines[:i]):
            if not above or above.isupper():
                break
            if YEAR_RE.search(above):
                return above
        break
    return ""


def _known_stems(text):
    stems = [_stem(w) for w in WORD_RE.findall(text)]
    joined = {_stem(a + b) for a, b in zip(WORD_RE.findall(text), WORD_RE.findall(text)[1:])}
    known = set(stems) | joined | PLAIN_STEMS         # `joined` lets "run time" match "runtime"
    for row in SAME_STEMS:
        if row & set(stems):
            known |= row
    return known


def _new_phrases(source, new):
    """Words of `new` that `source` does not back up, with neighbours joined into one phrase."""
    known = _known_stems(source)
    words = [m for m in WORD_RE.finditer(new) if not m.group().isdigit()]
    ok = [_stem(m.group()) in known for m in words]
    for i in range(len(words) - 1):                   # "front-end" matches "frontend"
        if _stem(words[i].group() + words[i + 1].group()) in known:
            ok[i] = ok[i + 1] = True

    phrases, last = [], None
    for match, fine in zip(words, ok):
        if fine:
            continue
        if last is not None and re.fullmatch(r"[ \-]", new[last:match.start()]):
            phrases[-1] += new[last:match.end()]
        else:
            phrases.append(match.group())
        last = match.end()
    return phrases


def _dropped_softeners(original, new):
    """ "keen on" or "helped", when `new` keeps the subject but not the modest wording."""
    dropped = []
    new_stems = {_stem(w) for w in WORD_RE.findall(new)} - PLAIN_STEMS
    for pattern in SOFTENERS:
        found = re.search(rf"\b(?:{pattern})\b", original, re.I)
        if not found or re.search(rf"\b(?:{pattern})\b", new, re.I):
            continue
        rest = re.split(r"[.;]\s", original[found.end():])[0]
        if {_stem(w) for w in WORD_RE.findall(rest)} & new_stems:
            dropped.append(found.group())
    return dropped


def unbracket_numbers(original, improved):
    """Turn "[40] staff" back into "40 staff" when the original line says 40."""
    real = {_num_key(n) for n in NUM_RE.findall(_plain(original))} - {None}
    return re.sub(rf"\[\s*({NUM_RE.pattern})\s*\]",
                  lambda m: m.group(1) if _num_key(m.group(1)) in real else m.group(), improved)


def _dropped_numbers(original, new):
    """Numbers of the original line that `new` lost. "3 students" may become "three students"."""
    kept = {_num_key(n) for n in NUM_RE.findall(new)}
    stems = {_stem(w) for w in WORD_RE.findall(new)}
    spelled = {n for row in SAME_STEMS if row & stems for n in row if n.isdigit()}
    return [n.strip(",") for n in dict.fromkeys(NUM_RE.findall(original))
            if _num_key(n) not in kept | spelled]


def find_stretches(resume, original, improved):
    """Return short notes on what `improved` adds to the `original` line, or loses from it."""
    resume, original = _plain(resume), _plain(original)
    new = re.sub(r"\[[^\]]*\]", " | ", _plain(improved))       # placeholders are allowed
    notes = []

    if not _loose(original) or _loose(original) not in _loose(resume):
        notes.append("the Before line is not word for word in your resume")
        in_resume = _known_stems(resume)
        original = " ".join(w for w in original.split()
                            if all(_stem(p) in in_resume for p in WORD_RE.findall(w)))

    source = f"{original}\n{_entry_title(resume, original)}"

    # Facts that are in the resume, but belong to another line.
    # find_unsupported() reports the ones that are nowhere in it.
    source_numbers = {_num_key(n) for n in NUM_RE.findall(source)}
    resume_numbers = {_num_key(n) for n in NUM_RE.findall(resume)}
    for number in dict.fromkeys(NUM_RE.findall(new)):
        if _num_key(number) in resume_numbers - source_numbers:
            notes.append(f"adds “{number.strip(',')}” from another line")
    for group in TERM_GROUPS:
        name = next((n for n in group if _has_term(new, n)), None)
        if name and mentions_skill(resume, group[0]) and not mentions_skill(source, group[0]):
            found = re.search(re.escape(name), new, re.I)
            notes.append(f"adds “{found.group() if found else name}” from another line")

    phrases = _new_phrases(source, _without_tools(new, filler=" | "))
    notes += [f"adds “{p}”" for p in dict.fromkeys(phrases)]
    notes += [f"drops “{s}”" for s in _dropped_softeners(original, new)]
    notes += [f"drops the number “{n}”" for n in _dropped_numbers(original, new)]
    return notes
