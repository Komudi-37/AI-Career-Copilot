"""Follow the skills your saved job matches ask for, until your resume proves them.

Nothing extra is stored and the AI is not asked. Each time the page opens, the code below
collects the skills that were missing or only claimed in any saved match, and checks them
again in the resume you choose. So a gap closes by itself once a new resume proves it.
"""
from honesty import TERM_GROUPS
from job_match import check_skill

ORDER = ("proven", "claimed", "missing")


def _skill_key(names):
    """The same key for "Postgres" and "PostgreSQL", or for "REST API" and "REST APIs"."""
    keys = set()
    for name in names:
        name = " ".join(name.lower().split())
        group = next((g for g in TERM_GROUPS if name in g), None)
        if group:
            name = group[0]
        elif len(name) > 3 and name.endswith("s"):
            name = name[:-1]
        keys.add(name)
    return frozenset(keys)


def _collect(matches):
    """Group the requirements of every match by skill, oldest match first."""
    skills = {}
    for m in sorted(matches, key=lambda m: m["id"]):
        # the same post checked against two resumes is still one job
        job_key = " ".join(m["job_text"].lower().split()) or m["id"]
        for r in m["result"].get("requirements", []):
            names = r["skill"].split(" or ")      # job_match joins a choice this way
            entry = skills.setdefault(_skill_key(names), {
                "skill": r["skill"], "names": names, "jobs": {}, "quotes": [], "gap": None,
            })
            job = entry["jobs"].setdefault(job_key, {"must": False})
            job.update(match_id=m["id"], title=m["job_title"], must=job["must"] or r["must"])
            if r["status"] == "proven":
                entry["quotes"].append(r["evidence"])
            elif not entry["gap"]:
                entry["gap"] = {"status": r["status"], "report_id": m["report_id"]}
    return skills.values()


def _check(resume_text, names, quotes):
    """The best (status, resume line, name) for a skill, or for any one of several skills."""
    # A saved quote can prove a skill the resume words differently, such as
    # "REST endpoints" for "REST API design". It only counts if this resume has it too.
    checks = [(*check_skill(resume_text, name, quote), name)
              for name in names for quote in dict.fromkeys(["", *quotes])]
    return min(checks, key=lambda c: ORDER.index(c[0]))


def track_skills(resume_text, matches):
    """Return every skill that was a gap in a saved match, or is one in this resume.

    `matches` are saved matches as app.py loads them. The skills most jobs need come first.
    """
    tracked = []
    for entry in _collect(matches):
        status, evidence, matched = _check(resume_text, entry["names"], entry["quotes"])
        if status == "proven" and not entry["gap"]:
            continue            # never a gap, so there is nothing to follow
        gap = entry["gap"]
        jobs = list(entry["jobs"].values())
        tracked.append({
            "skill": entry["skill"],
            "status": status,
            "evidence": evidence,
            "matched": matched if len(entry["names"]) > 1 and status != "missing" else "",
            "jobs": jobs,
            "must": sum(job["must"] for job in jobs),
            # where it started, when that differs from now
            "was": gap if gap and gap["status"] != status else None,
        })
    tracked.sort(key=lambda t: (-t["must"], -len(t["jobs"]), t["skill"].lower()))
    return tracked
