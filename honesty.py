import re

# Each tuple is one tool, with its aliases. A group is "found" if any alias appears.
TERM_GROUPS = [
    ("python",), ("java",), ("javascript", "js"), ("typescript",), ("kotlin",),
    ("swift",), ("php",), ("ruby",), ("rust",), ("go", "golang"), ("c++",), ("c#",),
    ("react", "reactjs", "react.js"), ("angular",), ("vue", "vue.js"),
    ("next.js", "nextjs"), ("node", "node.js", "nodejs"), ("express",),
    ("django",), ("flask",), ("fastapi",), ("spring", "spring boot"),
    ("html",), ("css",), ("tailwind",), ("bootstrap",), ("redux",), ("graphql",),
    ("webpack",), ("jest",), ("cypress",), ("selenium",), ("pytest",), ("junit",),
    ("sql",), ("postgresql", "postgres"), ("mysql",), ("sqlite",), ("mongodb",),
    ("redis",), ("elasticsearch",), ("kafka",), ("rabbitmq",), ("celery",),
    ("docker", "dockerized", "dockerised"), ("kubernetes", "k8s"), ("helm",), ("terraform",), ("ansible",),
    ("jenkins",), ("github actions",), ("gitlab",), ("git", "github"),
    ("aws", "amazon web services"), ("azure",), ("gcp", "google cloud"),
    ("nginx",), ("linux",), ("bash",), ("prometheus",), ("grafana",),
    ("pandas",), ("numpy",), ("scikit-learn", "sklearn"), ("tensorflow",),
    ("pytorch",), ("keras",), ("xgboost",), ("mlflow",), ("spark",),
    ("hadoop",), ("airflow",), ("tableau",), ("power bi", "powerbi"),
    ("jwt",), ("oauth",), ("figma",), ("jira",),
]

NUM_RE = re.compile(r"(?<![A-Za-z0-9.])\d[\d,]*(?:\.\d+)?[kK]?\+?%?")


def _num_key(token):
    t = token.lower().replace(",", "").rstrip("+")
    pct = t.endswith("%")
    t = t.rstrip("%")
    mult = 1
    if t.endswith("k"):
        mult, t = 1000, t[:-1]
    try:
        v = float(t) * mult
    except ValueError:
        return None
    key = str(int(v)) if v == int(v) else str(round(v, 2))
    return key + "%" if pct else key

# These names are also ordinary words or letters, so their capital letter must match.
CASE_SENSITIVE_TERMS = {"r": "R", "c": "C", "go": "Go"}

# Ordinary phrases that start with a tool's name: "Spring 2024", "Go-to-market".
NOT_FOLLOWED_BY = {"spring": r"\s+(?:\d{4}|semester|term)\b", "go": r"-to\b"}


def _term_pattern(term, plural=False):
    """Regex that finds `term` as a whole word, never as part of a longer name."""
    body = r"[\s\-]+".join(re.escape(word) for word in term.split())
    if plural:
        body = re.sub(r"s$", "", body) + "s?"
    start = r"(?<![A-Za-z0-9])" if term[0].isalnum() else ""
    end = r"(?![A-Za-z0-9])"
    if term[-1].isalnum():
        end += r"(?!\+\+|#)"               # "C" is not "C++" or "C#"
    if len(term) == 1:
        start += r"(?<![&\-])"             # "R" is not in "H&R" or "Objective-R"
        end += r"(?!&|\.\s*[A-Z])"         # nor in "R&D" or the initial in "R. Sharma"
    if term.lower() in NOT_FOLLOWED_BY:
        end += f"(?!{NOT_FOLLOWED_BY[term.lower()]})"
    return start + body + end


def _has_term(text, term, plural=False):
    exact = CASE_SENSITIVE_TERMS.get(term.lower())
    if exact:
        return re.search(_term_pattern(exact), text) is not None
    return re.search(_term_pattern(term, plural), text, re.IGNORECASE) is not None

IMPLIED_BY = {
    "sql": ("postgresql", "postgres", "mysql", "sqlite"),
    "javascript": ("react", "node", "express", "angular", "vue", "next.js", "typescript"),
    "python": ("django", "flask", "fastapi", "pandas", "numpy", "pytorch", "scikit-learn", "tensorflow"),
    "java": ("spring",),
    "css": ("tailwind", "bootstrap"),
}


def mentions_skill(text, skill):
    """True if `text` names `skill`, one of its aliases, or a tool that implies it."""
    skill = " ".join(str(skill).split())
    if not skill:
        return False
    for group in TERM_GROUPS:
        if skill.lower() in group:
            names = group + IMPLIED_BY.get(group[0], ())
            return any(_has_term(text, name) for name in names)
    # not a tool we know: allow "REST API" to match "REST APIs" and the reverse
    return _has_term(text, skill, plural=len(skill) > 3)


# Words that say little on their own: "API development" is about APIs, not "development"
GENERIC_WORDS = {
    "and", "basics", "design", "development", "engineering", "experience", "for", "framework",
    "frameworks", "in", "management", "of", "programming", "skills", "systems", "the", "tools",
    "using", "with",
}


def quote_names_skill(quote, skill):
    """True if an evidence quote actually mentions the skill it is meant to prove."""
    skill = str(skill)
    if mentions_skill(quote, skill):
        return True
    # "Python (FastAPI)" or "Docker/Kubernetes": every tool we know must be in the quote
    known = [group[0] for group in TERM_GROUPS if any(_has_term(skill, name) for name in group)]
    if known:
        return all(mentions_skill(quote, name) for name in known)
    # "REST API design": one word that carries meaning is enough
    words = [w for w in re.findall(r"[A-Za-z0-9+#.]+", skill) if w.lower() not in GENERIC_WORDS]
    return any(mentions_skill(quote, w) for w in words)


def find_unsupported(original_resume, new_text):
    """Return numbers and tools that appear in new_text but not in the original resume."""
    original = original_resume or ""
    # placeholders like [X%] are allowed
    new = re.sub(r"\[[^\]]*\]", " ", new_text or "")

    flagged, seen = [], set()

    original_nums = {_num_key(m) for m in NUM_RE.findall(original)}
    for tok in NUM_RE.findall(new):
        key = _num_key(tok)
        if key and key not in original_nums and ("n", key) not in seen:
            seen.add(("n", key))
            flagged.append(f"number: {tok.strip(',')}")

    for group in TERM_GROUPS:
        in_new = any(_has_term(new, a) for a in group)
        in_old = any(_has_term(original, a) for a in group)
        if in_new and not in_old:
            if any(_has_term(original, a) for a in IMPLIED_BY.get(group[0],())):
                continue
            flagged.append(f"term: {group[0]}")

    return flagged
