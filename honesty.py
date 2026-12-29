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
    ("jwt",), ("oauth",), ("figma",), ("jira",), ("r",), ("scala",), ("perl",),
    ("matlab",), ("flutter",), ("svelte",), ("snowflake",), ("databricks",),
    ("bigquery",), ("redshift",), ("dbt",), ("looker",), ("dynamodb",),
    ("cassandra",), ("firebase",), ("supabase",), ("oracle",), ("sql server", "mssql"),
    ("salesforce",), ("sap",), ("langchain",), ("langgraph",), ("openai",),
    ("hugging face", "huggingface"), ("opencv",), ("streamlit",), ("playwright",),
    ("postman",),
]

# (?<![A-Z]-) skips the number inside a name, such as COVID-19
NUM_RE = re.compile(r"(?<![A-Za-z0-9.])(?<![A-Z]-)\d[\d,]*(?:\.\d+)?[kK]?\+?%?")


def _plain(text):
    """Use ordinary hyphens and apostrophes, because models often write special ones."""
    return re.sub(r"[\u2010\u2011]", "-", text or "").replace("\u2019", "'")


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


def _without_tools(text, filler="tool"):
    """Swap every tool we know for a filler, longest names first."""
    vendor = r"(?:(?:Apache|Amazon|Google|Microsoft)\s+)?"
    for term in sorted((name for group in TERM_GROUPS for name in group), key=len, reverse=True):
        exact = CASE_SENSITIVE_TERMS.get(term)
        # leave "Chart.js" whole instead of cutting "js" out of it
        pattern = vendor + r"(?<!\.)" + _term_pattern(exact or term) + r"(?!\.\w)"
        text = re.sub(pattern, filler, text, flags=0 if exact else re.IGNORECASE)
    return text


def without_skills(text, skills):
    """Take the names in `skills` out of `text`, spelled exactly as given."""
    for skill in sorted(skills, key=len, reverse=True):
        text = re.sub(_term_pattern(skill), "", text)
    text = re.sub(r"[ \t]*,(?:[ \t]*,)+", ",", text)          # "Git, , pytest"
    return re.sub(r"(?m)^[ \t]*,[ \t]*|[ \t]*,[ \t]*$", "", text)


def names_skill(text, skill):
    """True if `text` names `skill` or an alias. Unlike mentions_skill, MySQL does not count as SQL."""
    skill = " ".join(str(skill).split())
    names = next((group for group in TERM_GROUPS if skill.lower() in group), None)
    if names:
        return any(_has_term(text, name) for name in names)
    return bool(skill) and _has_term(text, skill, plural=len(skill) > 3)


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


# Capitalised words that are not the name of an employer, product or place
COMMON_CAPITALS = set("""
    i i'm i've i'd i'll dear hiring manager team sir madam sincerely regards mr ms mrs dr
    january february march april may june july august september october november december
    jan feb mar apr jun jul aug sep sept oct nov dec
    monday tuesday wednesday thursday friday saturday sunday
    ai api apis rest restful ci cd ci/cd crud css etl html http https it json kpi kpis ml nlp
    oop orm qa sdk sdlc sla slas ui ux ui/ux xml yaml gpa cgpa
""".split())

DEGREE_WORDS = {
    "bachelor": r"\b(?:B\.?\s?(?:Tech|Sc|E|A|Com|CA)|Bachelor)\b",
    "master": r"\b(?:M\.?\s?(?:Tech|Sc|E|A|Com|CA|BA)|Master)\b",
}

WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9+#&/'\-]*(?:\.[A-Za-z0-9]+)*")


def _word_key(word):
    """Compare "Infosys's" with "Infosys", and "Dashboards" with "Dashboard"."""
    word = re.sub(r"'s?$", "", word.lower())
    return re.sub(r"s$", "", word) if len(word) > 3 else word


def _new_names(original, new, allowed):
    """Capitalised names in `new`, such as an employer, that `original` never mentions."""
    known = {_word_key(w) for w in WORD_RE.findall(f"{original} {allowed}")}
    known |= {part for w in known for part in re.split(r"[/&\-]", w)}
    known |= {_word_key(w) for w in COMMON_CAPITALS}
    for word, pattern in DEGREE_WORDS.items():
        if re.search(pattern, original):
            known |= {word, "technology", "science", "engineering", "art", "commerce"}

    names = []
    for sentence in re.split(r"(?<=[.!?:;])\s+|[\n•]\s*", new):
        words = list(WORD_RE.finditer(sentence))
        long_words = [w.group() for w in words if len(w.group()) > 3]
        # In "Completed Intensive Python Training" capitals mean nothing
        is_title = len(long_words) > 3 and all(w[0].isupper() for w in long_words)

        previous_end = None
        for i, match in enumerate(words):
            word = match.group()
            has_inner_capital = any(c.isupper() for c in word[1:])
            looks_like_name = has_inner_capital or (
                word[0].isupper() and len(word) > 1 and i > 0 and not is_title
            )
            parts = [_word_key(p) for p in re.split(r"[/&\-]", word) if p]
            if (not looks_like_name or _word_key(word) in known
                    or all(p in known for p in parts)):
                previous_end = None
                continue
            name = re.sub(r"'s?$", "", word)
            if previous_end is not None and sentence[previous_end:match.start()] == " ":
                names[-1] += f" {name}"          # "Tata" + "Motors" is one name
            else:
                names.append(name)
            # "Tata Motors' Pune office" holds two names
            previous_end = match.end() if name == word else None
    return list(dict.fromkeys(names))


def find_unsupported(original_resume, new_text, allowed=""):
    """Return numbers, tools and names in new_text that the original resume never mentions.

    `allowed` holds names the user typed themselves, such as the company they are applying to.
    """
    original = _plain(original_resume)
    # placeholders like [X%] are allowed
    new = re.sub(r"\[[^\]]*\]", " ", _plain(new_text))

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

    # the loop above handled the tools, so only other names are left to find
    new = _without_tools(new)
    flagged += [f"name: {name}" for name in _new_names(original, new, _plain(allowed))]

    return flagged
