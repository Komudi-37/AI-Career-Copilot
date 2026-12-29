import os
import secrets
import hashlib
import hmac
import re
import threading
from sqlalchemy import func
from werkzeug.middleware.proxy_fix import ProxyFix
from datetime import datetime, timedelta, timezone
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask import Flask, render_template, request, redirect, session
from db import engine, Base, SessionLocal
from ai import analyze_resume ,analyze_resume_range, friendly_error, improve_resume , write_cover_letter, find_best_roles
from job_match import MAX_JOB_CHARS, match_job
import interview
import mailer
import models
import json
from flask_wtf.csrf import CSRFProtect
from dotenv import load_dotenv
from werkzeug.security import generate_password_hash, check_password_hash
from flask import send_file
from privacy import redact_text
from report_pdf import build_report_pdf
from resume_files import ResumeFileError, read_resume
from skill_tracker import track_skills
load_dotenv()
app = Flask(__name__)
# Load environment variables; fails loudly if missing

# On a host behind a proxy (Render, Railway...), set TRUST_PROXY=1 so the limiter sees real IPs
if os.getenv("TRUST_PROXY") == "1":
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)

EMAIL_OK = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

app.secret_key = os.environ["SECRET_KEY"]  # Required secret
# Cookie safety
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,       # JavaScript cannot read the session cookie
    SESSION_COOKIE_SAMESITE="Lax",      # not sent on cross-site POSTs
    SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE") == "1",   # set COOKIE_SECURE=1 once hosted on https
    PERMANENT_SESSION_LIFETIME=timedelta(hours=12),
    MAX_CONTENT_LENGTH=5 * 1024 * 1024,  # reject uploads larger than 5 MB
)

csrf = CSRFProtect(app)
# Rate limiting (in-memory storage: fine for development)
def client_ip():
    """The visitor's address, used to count requests."""
    # Render sits behind Cloudflare, which overwrites this header with the real address. Without it,
    # all visitors would share a few proxy addresses, and so share one rate limit.
    if os.getenv("RENDER"):
        return request.headers.get("CF-Connecting-IP") or get_remote_address()
    return get_remote_address()


def user_or_ip():
    return session.get("user") or client_ip()

limiter = Limiter(
    key_func=client_ip,
    app=app,
    default_limits=[],
    storage_uri=os.getenv("RATELIMIT_STORAGE_URI","memory://"),
)

# The Groq plan has one daily allowance for the whole site, so nobody may use it all up.
# "Score range" asks the AI three times, so it counts as three.
ai_daily_limit = limiter.shared_limit(
    f"{int(os.getenv('AI_DAILY_LIMIT') or 1000)} per day",
    scope="ai",
    key_func=user_or_ip,
    methods=["POST"],
    cost=lambda: 3 if request.form.get("range") else 1,
    error_message="You have used all your AI checks for today. Please try again tomorrow.",
)

# Create database tables
Base.metadata.create_all(bind=engine)

def _password_stamp(user):
    """A code that changes whenever the user's password changes."""
    return hmac.new(app.secret_key.encode(), user.password.encode(), hashlib.sha256).hexdigest()


@app.before_request
def end_old_logins():
    """Log out anyone whose password has changed, or whose account is gone, since they logged in."""
    if "user" not in session or request.endpoint == "static":
        return
    db = SessionLocal()
    try:
        user = db.query(models.User).filter_by(email=session["user"]).first()
        if not user or not hmac.compare_digest(session.get("stamp", ""), _password_stamp(user)):
            session.clear()
    finally:
        db.close()


def _delete_reports(db, *conditions):
    """Delete the reports that fit the conditions, and the job matches saved with them."""
    ids = [row.id for row in db.query(models.Reports.id).filter(*conditions)]
    _delete_matches(db, models.JobMatch.report_id.in_(ids))
    db.query(models.Reports).filter(models.Reports.id.in_(ids)).delete()


def _delete_matches(db, *conditions):
    """Delete the job matches that fit the conditions, and their practice interviews."""
    ids = [row.id for row in db.query(models.JobMatch.id).filter(*conditions)]
    db.query(models.Interview).filter(models.Interview.match_id.in_(ids)).delete()
    db.query(models.JobMatch).filter(models.JobMatch.id.in_(ids)).delete()


def _saved_matches(db, *conditions):
    """Saved job matches that fit the conditions, newest first, ready for a template."""
    rows = (
        db.query(models.JobMatch)
        .join(models.Reports, models.Reports.id == models.JobMatch.report_id)
        .filter(*conditions)
        .order_by(models.JobMatch.id.desc())
        .all()
    )
    return [{
        "id": m.id,
        "report_id": m.report_id,
        "job_title": m.job_title or "Untitled job",
        "job_text": m.job_text or "",
        "created_at": m.created_at,
        "result": json.loads(m.result),
    } for m in rows]


@app.route("/healthz")
def healthz():
    """The host calls this to see that the app is running."""
    return "ok"


# Home
@app.route("/")
def home():
    if "user" in session:
        return redirect("/dashboard")
    return redirect("/login")

@app.route("/signup", methods=["GET", "POST"])
@limiter.limit("20 per hour", methods=["POST"])     # people on one college network share an address
def signup():
    db = SessionLocal()
    try:
        if request.method == "POST":
            email = (request.form.get("email") or "").strip().lower()
            password = request.form.get("password") or ""
            if not EMAIL_OK.match(email) or len(email) > models.MAX_EMAIL_CHARS:
                return render_template("signup.html", email=email, error="Enter a valid email address.")
            if len(password) < 8:
                return render_template("signup.html", email=email, error="Use at least 8 characters for the password.")
            if db.query(models.User).filter(func.lower(models.User.email) == email).first():
                return render_template("signup.html", email=email, error="An account with this email already exists")
            user = models.User(email=email, password=generate_password_hash(password))
            db.add(user)
            db.commit()
            return redirect("/login?created=1")
        return render_template("signup.html")
    finally:
        db.close()


@app.route("/login", methods=["GET", "POST"])
@limiter.limit("10 per minute", methods=["POST"])
def login():
    db = SessionLocal()
    try:
        if request.method == "POST":
            email = (request.form.get("email") or "").strip().lower()
            password = request.form.get("password") or ""
            user = db.query(models.User).filter(func.lower(models.User.email) == email).first()
            if user and check_password_hash(user.password, password):
                session.clear()                 # drop any old session data
                session["user"] = user.email
                session["stamp"] = _password_stamp(user)
                session.permanent = True        # applies the 12-hour lifetime
                return redirect("/dashboard")
            return render_template("login.html", email=email, error="Invalid email or password")
        return render_template("login.html", created=request.args.get("created") == "1")
    finally:
        db.close()


def _send_reset_email(to, token):
    try:
        mailer.send_reset_email(to, token)
    except Exception as e:
        print(f"Password reset email failed: {type(e).__name__}: {e}")


def _hash_token(token):
    return hashlib.sha256(token.encode()).hexdigest()


@app.route("/forgot", methods=["GET", "POST"])
@limiter.limit("5 per hour", methods=["POST"])
def forgot():
    message = None
    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        db = SessionLocal()
        try:
            user = db.query(models.User).filter(func.lower(models.User.email) == email).first()
            if user:
                token = secrets.token_urlsafe(32)
                user.reset_token_hash = _hash_token(token)
                user.reset_expires = datetime.utcnow() + timedelta(minutes=30)
                db.commit()
                if mailer.is_configured():
                    # in the background, so the response time doesn't reveal which accounts exist
                    threading.Thread(target=_send_reset_email, args=(user.email, token)).start()
                elif os.getenv("FLASK_DEBUG") == "1":
                    print(f"\nPASSWORD RESET LINK for {email}:\nhttp://127.0.0.1:5000/reset/{token}\n")
        finally:
            db.close()
        # same message whether or not the account exists
        if mailer.is_configured():
            message = "If that email has an account, a reset link is on its way. It works for 30 minutes."
        elif os.getenv("FLASK_DEBUG") == "1":
            message = "If that email has an account, a reset link has been created."
        else:
            message = "Password reset by email is not available yet. Please contact the site owner."
    return render_template("forgot.html", message=message)


@app.route("/reset/<token>", methods=["GET", "POST"])
@limiter.limit("10 per hour", methods=["POST"])
def reset_password(token):
    db = SessionLocal()
    try:
        user = db.query(models.User).filter_by(reset_token_hash=_hash_token(token)).first()
        if not user or not user.reset_expires or user.reset_expires < datetime.utcnow():
            return render_template("reset.html", invalid=True, error=None)

        if request.method == "POST":
            password = request.form.get("password") or ""
            confirm = request.form.get("confirm") or ""
            if len(password) < 8:
                return render_template("reset.html", invalid=False,
                                       error="Use at least 8 characters.")
            if password != confirm:
                return render_template("reset.html", invalid=False,
                                       error="The two passwords do not match.")
            user.password = generate_password_hash(password)
            user.reset_token_hash = None      # token works only once
            user.reset_expires = None
            db.commit()
            return redirect("/login")

        return render_template("reset.html", invalid=False, error=None)
    finally:
        db.close()

@app.route("/privacy")
def privacy():
    # open to everyone, so people can read it before they sign up
    return render_template("privacy.html", error=None)


@app.route("/privacy/delete-reports", methods=["POST"])
@limiter.limit("5 per hour", key_func=user_or_ip)
def delete_all_reports():
    if "user" not in session:
        return redirect("/login")
    db = SessionLocal()
    try:
        user = db.query(models.User).filter_by(email=session["user"]).first()
        _delete_reports(db, models.Reports.user_id == user.id)
        # if a RoadmapItem table exists later, delete the user's rows here too
        db.commit()
    finally:
        db.close()
    return redirect("/history")


@app.route("/privacy/delete-account", methods=["POST"])
@limiter.limit("5 per hour", key_func=user_or_ip)
def delete_account():
    if "user" not in session:
        return redirect("/login")
    password = request.form.get("password") or ""
    db = SessionLocal()
    try:
        user = db.query(models.User).filter_by(email=session["user"]).first()
        if not check_password_hash(user.password, password):
            return render_template("privacy.html", error="Wrong password. Your account was not deleted.")
        _delete_reports(db, models.Reports.user_id == user.id)
        db.delete(user)
        db.commit()
    finally:
        db.close()
    session.clear()
    return redirect("/signup")

# Dashboard
@app.route("/dashboard", methods=["GET", "POST"])
@limiter.limit("12 per hour", key_func=user_or_ip, methods=["POST"] , cost=lambda: 3 if request.form.get("range") else 1)
@ai_daily_limit
def dashboard():
    if "user" not in session:
        return redirect("/login")

    result = None
    report_id = None
    user_goal = ""
    resume_text = ""
    if request.method == "GET" and request.args.get("report"):
        report_id, result = _saved_result(request.args.get("report", type=int))
    if request.method == "POST":
        user_goal = (request.form.get("role") or "").strip()
        resume_text = request.form.get("resume")
        file = request.files.get("file")

        if file and file.filename != "":
            try:
                resume_text = read_resume(file, file.filename)
            except ResumeFileError as e:
                result = {"error": str(e)}
        elif not (resume_text or "").strip():
            result = {"error": "Paste your resume text or upload a PDF or DOCX file."}
        if not user_goal and not result:
            result = {"error": "Enter the role you are aiming for."}

        if resume_text and user_goal and not result:
            try:
                # Truncate resume text to 8000 characters before sending to the AI
                resume_text = redact_text(resume_text)
                if len(resume_text) > 8000:
                    resume_text = resume_text[:8000]

                if request.form.get("range"):
                    result = analyze_resume_range(resume_text, user_goal)
                else:
                    result = analyze_resume(resume_text, user_goal)

                # only save successful analyses
                if not result.get("error"):
                    db = SessionLocal()
                    try:
                        user = db.query(models.User).filter_by(email=session["user"]).first()
                        report = models.Reports(
                            user_id=user.id,
                            goal = user_goal[:200],
                            score= result.get("score"),
                            resume_text=resume_text,
                            result=json.dumps(result),
                        )
                        db.add(report)
                        db.commit()
                        report_id = report.id
                    finally:
                        db.close()
            except Exception:
                import traceback
                traceback.print_exc()
                result = {"error": "Something went wrong and the analysis wasn't saved. Please try again."}

        if report_id:
            return redirect(f"/dashboard?report={report_id}#result")   # so a page refresh doesn't ask the AI again

    return render_template("dashboard.html", user=session["user"], result=result, report_id=report_id,
                           typed_role=user_goal, typed_resume=resume_text or "")


def _saved_result(report_id):
    """(id, result) of one of the logged-in user's own reports, or (None, None)."""
    db = SessionLocal()
    try:
        user = db.query(models.User).filter_by(email=session["user"]).first()
        r = db.query(models.Reports).filter_by(id=report_id, user_id=user.id).first()
        return (r.id, json.loads(r.result)) if r else (None, None)
    finally:
        db.close()

# History
@app.route("/history")
def history():
    if "user" not in session:
        return redirect("/login")

    db = SessionLocal()
    try:
        user = db.query(models.User).filter_by(email=session["user"]).first()
        reports = (
            db.query(models.Reports)
            .filter_by(user_id=user.id)
            .order_by(models.Reports.id.desc())     # newest first
            .all()
        )

        matches = {}
        for m in _saved_matches(db, models.Reports.user_id == user.id):
            matches.setdefault(m["report_id"], []).append(m)

        parsed_reports = []
        for r in reports:
            try:
                parsed_result = json.loads(r.result)
            except Exception:
                parsed_result = {}
            parsed_reports.append({
                "id": r.id,
                "goal": r.goal or "Not recorded",
                "score": r.score,
                "resume": r.resume_text or "",
                "result": parsed_result,
                "matches": matches.get(r.id, []),
            })
    finally:
        db.close()

    # oldest first, so the chart reads left to right in time order
    chart_data = [
        {"id": p["id"], "goal": p["goal"], "score": p["score"]}
        for p in reversed(parsed_reports)
        if p["score"] is not None
    ]

    return render_template("history.html", reports=parsed_reports, chart_data=chart_data)
# Delete a report
@app.route("/delete/<int:report_id>", methods=["POST"])
def delete_report(report_id):
    if "user" not in session:
        return redirect("/login")

    db = SessionLocal()
    try:
        user = db.query(models.User).filter_by(email=session["user"]).first()
        # only delete if the report belongs to the logged-in user
        _delete_reports(db, models.Reports.id == report_id, models.Reports.user_id == user.id)
        db.commit()
    finally:
        db.close()

    return redirect("/history")

# Download a report as PDF
@app.route("/report/<int:report_id>/pdf")
def download_report(report_id):
    if "user" not in session:
        return redirect("/login")

    db = SessionLocal()
    try:
        user = db.query(models.User).filter_by(email=session["user"]).first()
        # only allow downloading your own reports
        r = db.query(models.Reports).filter_by(id=report_id, user_id=user.id).first()
        if not r:
            return redirect("/history")
        goal = r.goal or "Not recorded"
        score = r.score
        try:
            data = json.loads(r.result)
        except Exception:
            data = {}
    finally:
        db.close()

    buf = build_report_pdf(report_id, goal, score, data)
    return send_file(buf, mimetype="application/pdf", as_attachment=True,
                     download_name=f"career-report-{report_id}.pdf")


def _only_in_first(first, second):
    """Items in `first` that are not in `second` (case-insensitive)."""
    second_set = {str(s).lower() for s in second}
    return [s for s in first if str(s).lower() not in second_set]

@app.route("/report/<int:report_id>/improve", methods=["POST"])
@limiter.limit("5 per hour", key_func=user_or_ip)
@ai_daily_limit
def improve_report(report_id):
    if "user" not in session:
        return redirect("/login")

    db = SessionLocal()
    try:
        user = db.query(models.User).filter_by(email=session["user"]).first()
        r = db.query(models.Reports).filter_by(id=report_id, user_id=user.id).first()
        if not r:
            return redirect("/history")
        resume_text = r.resume_text or ""
        goal = r.goal or "the target role"
    finally:
        db.close()

    tips = improve_resume(resume_text, goal)
    return render_template("improve.html", tips=tips, goal=goal, report_id=report_id)

@app.route("/report/<int:report_id>/cover", methods=["GET", "POST"])
@limiter.limit("5 per hour", key_func=user_or_ip, methods=["POST"])
@ai_daily_limit
def cover_letter(report_id):
    if "user" not in session:
        return redirect("/login")

    db = SessionLocal()
    try:
        user = db.query(models.User).filter_by(email=session["user"]).first()
        r = db.query(models.Reports).filter_by(id=report_id, user_id=user.id).first()
        if not r:
            return redirect("/history")
        resume_text = r.resume_text or ""
        goal = r.goal or "the target role"
    finally:
        db.close()

    letter = None
    company = ""
    if request.method == "POST":
        company = (request.form.get("company") or "").strip()[:100]
        jd = (request.form.get("jd") or "").strip()
        letter = write_cover_letter(resume_text, goal, company, jd)

    return render_template("cover.html", report_id=report_id, goal=goal,
                           company=company, letter=letter)

@app.route("/report/<int:report_id>/match", methods=["GET", "POST"])
@limiter.limit("10 per hour", key_func=user_or_ip, methods=["POST"])
@ai_daily_limit
def job_match(report_id):
    if "user" not in session:
        return redirect("/login")

    db = SessionLocal()
    try:
        user = db.query(models.User).filter_by(email=session["user"]).first()
        r = db.query(models.Reports).filter_by(id=report_id, user_id=user.id).first()
        if not r:
            return redirect("/history")
        resume_text = r.resume_text or ""
        goal = r.goal or "Not recorded"
        saved = _saved_matches(db, models.Reports.id == report_id)
    finally:
        db.close()

    match = None
    jd = ""
    if request.method == "POST":
        jd = (request.form.get("jd") or "").strip()
        if jd:
            job_text = redact_text(jd)
            match = match_job(resume_text, job_text)
            if not match.get("error"):
                match_id = _save_match(report_id, job_text, match)
                if match_id:
                    return redirect(f"/match/{match_id}")   # so a page refresh doesn't ask the AI again
        else:
            match = {"error": "Paste the job post first."}

    return render_template("match.html", report_id=report_id, goal=goal, jd=jd, match=match, saved=saved)


def _save_match(report_id, job_text, match):
    """Save a job match and return its id, or None if that failed."""
    db = SessionLocal()
    try:
        # the report may have been deleted while the AI was reading the post
        if not db.get(models.Reports, report_id):
            return None
        row = models.JobMatch(
            report_id=report_id,
            job_title=match["job_title"],
            job_text=job_text[:MAX_JOB_CHARS],
            result=json.dumps(match),
            created_at=datetime.now(timezone.utc).replace(tzinfo=None),
        )
        db.add(row)
        db.commit()
        return row.id
    except Exception:
        # the page still shows the result, and says it wasn't saved
        app.logger.exception("Could not save the job match")
        return None
    finally:
        db.close()


@app.route("/match/<int:match_id>")
def saved_match(match_id):
    if "user" not in session:
        return redirect("/login")

    db = SessionLocal()
    try:
        user = db.query(models.User).filter_by(email=session["user"]).first()
        # only open your own matches
        found = _saved_matches(db, models.JobMatch.id == match_id, models.Reports.user_id == user.id)
        if not found:
            return redirect("/history")
        report = db.get(models.Reports, found[0]["report_id"])
        goal = report.goal or "Not recorded"
    finally:
        db.close()
    return render_template("saved_match.html", m=found[0], match=found[0]["result"], goal=goal)


@app.route("/match/<int:match_id>/delete", methods=["POST"])
def delete_match(match_id):
    if "user" not in session:
        return redirect("/login")

    db = SessionLocal()
    try:
        user = db.query(models.User).filter_by(email=session["user"]).first()
        row = (
            db.query(models.JobMatch)
            .join(models.Reports, models.Reports.id == models.JobMatch.report_id)
            .filter(models.JobMatch.id == match_id, models.Reports.user_id == user.id)
            .first()
        )
        if not row:
            return redirect("/history")
        report_id = row.report_id
        _delete_matches(db, models.JobMatch.id == match_id)
        db.commit()
    finally:
        db.close()
    return redirect(f"/report/{report_id}/match")


@app.route("/skills")
def skill_tracker():
    if "user" not in session:
        return redirect("/login")

    db = SessionLocal()
    try:
        user = db.query(models.User).filter_by(email=session["user"]).first()
        # newest first, and only your own
        reports = (
            db.query(models.Reports)
            .filter_by(user_id=user.id)
            .order_by(models.Reports.id.desc())
            .all()
        )
        matches = _saved_matches(db, models.Reports.user_id == user.id)
    finally:
        db.close()

    # check the resume they picked, or the newest one
    picked = request.args.get("report", type=int)
    report = next((r for r in reports if r.id == picked), reports[0] if reports else None)
    skills = track_skills(report.resume_text or "", matches) if matches else []
    counts = {s: sum(t["status"] == s for t in skills) for s in ("proven", "claimed", "missing")}
    return render_template("skills.html", reports=reports, report=report, skills=skills,
                           counts=counts, has_matches=bool(matches))


def _interviews(db, *conditions):
    """Practice interviews that fit the conditions, newest first, ready for a template."""
    rows = (
        db.query(models.Interview, models.JobMatch, models.Reports)
        .join(models.JobMatch, models.JobMatch.id == models.Interview.match_id)
        .join(models.Reports, models.Reports.id == models.JobMatch.report_id)
        .filter(*conditions)
        .order_by(models.Interview.id.desc())
        .all()
    )
    found = []
    for row, match, report in rows:
        questions = json.loads(row.questions)
        found.append({
            "id": row.id,
            "match_id": match.id,
            "job_title": match.job_title or "Untitled job",
            "job_text": match.job_text or "",
            "resume_text": report.resume_text or "",
            "created_at": row.created_at,
            "questions": questions,
            "summary": interview.summary(questions),
        })
    return found


def _my_interview(interview_id):
    """One of the logged-in user's own interviews, or None."""
    db = SessionLocal()
    try:
        user = db.query(models.User).filter_by(email=session["user"]).first()
        found = _interviews(db, models.Interview.id == interview_id, models.Reports.user_id == user.id)
        return found[0] if found else None
    finally:
        db.close()


def _show_interviews(error=None):
    db = SessionLocal()
    try:
        user = db.query(models.User).filter_by(email=session["user"]).first()
        matches = _saved_matches(db, models.Reports.user_id == user.id)
        past = _interviews(db, models.Reports.user_id == user.id)
        newest = (
            db.query(models.Reports.id)
            .filter_by(user_id=user.id)
            .order_by(models.Reports.id.desc())
            .first()
        )
    finally:
        db.close()
    return render_template("interviews.html", matches=matches, past=past, error=error,
                           newest_report=newest.id if newest else None)


@app.route("/interviews")
def interviews():
    if "user" not in session:
        return redirect("/login")
    return _show_interviews()


@app.route("/match/<int:match_id>/interview", methods=["POST"])
@limiter.limit("10 per hour", key_func=user_or_ip)
@ai_daily_limit
def start_interview(match_id):
    if "user" not in session:
        return redirect("/login")

    db = SessionLocal()
    try:
        user = db.query(models.User).filter_by(email=session["user"]).first()
        # only your own matches
        found = _saved_matches(db, models.JobMatch.id == match_id, models.Reports.user_id == user.id)
        if not found:
            return redirect("/interviews")
        m = found[0]
        resume_text = db.get(models.Reports, m["report_id"]).resume_text or ""
        asked = [q["asked_as"] for past in _interviews(db, models.Interview.match_id == match_id)
                 for q in past["questions"]]
    finally:
        db.close()

    new = interview.write_questions(resume_text, m["job_text"], m["result"], asked)
    if new.get("error"):
        return _show_interviews(error=new["error"])

    db = SessionLocal()
    try:
        # the match may have been deleted while the AI was writing
        if not db.get(models.JobMatch, match_id):
            return redirect("/interviews")
        row = models.Interview(
            match_id=match_id,
            questions=json.dumps(new["questions"]),
            created_at=datetime.now(timezone.utc).replace(tzinfo=None),
        )
        db.add(row)
        db.commit()
        return redirect(f"/interview/{row.id}")
    finally:
        db.close()


@app.route("/interview/<int:interview_id>")
def open_interview(interview_id):
    if "user" not in session:
        return redirect("/login")
    found = _my_interview(interview_id)
    if not found:
        return redirect("/interviews")
    return render_template("interview.html", i=found, now=interview.current(found["questions"]),
                           max_chars=interview.MAX_ANSWER_CHARS)


def _asked_now(questions):
    """True if the form was for the question that is open now, not one already answered."""
    now = interview.current(questions)
    return (now is not None and request.form.get("question", type=int) == now
            and request.form.get("turn", type=int) == len(questions[now]["turns"]))


def _save_question(interview_id, question):
    """Save the open question of an interview, unless it was answered in the meantime."""
    db = SessionLocal()
    try:
        row = db.get(models.Interview, interview_id, with_for_update=True)
        if row:
            questions = json.loads(row.questions)
            if _asked_now(questions):
                questions[interview.current(questions)] = question
                row.questions = json.dumps(questions)
                db.commit()
    finally:
        db.close()


@app.route("/interview/<int:interview_id>/answer", methods=["POST"])
@limiter.limit("40 per hour", key_func=user_or_ip)
@ai_daily_limit
def answer_question(interview_id):
    if "user" not in session:
        return redirect("/login")
    found = _my_interview(interview_id)
    if not found:
        return redirect("/interviews")
    questions = found["questions"]
    if not _asked_now(questions):
        return redirect(f"/interview/{interview_id}")

    now = interview.current(questions)
    typed = (request.form.get("answer") or "").replace("\r\n", "\n").strip()[:interview.MAX_ANSWER_CHARS]
    error = None
    if not typed:
        error = "Type an answer first, or skip this question."
    else:
        try:
            checked = interview.add_answer(
                questions[now], redact_text(typed), found["resume_text"], found["job_text"])
        except Exception as e:
            app.logger.exception("Could not check an interview answer")
            error = f"Your answer couldn't be checked, so it isn't saved yet. {friendly_error(e)}"
    if error:
        return render_template("interview.html", i=found, now=now, error=error, typed=typed,
                               max_chars=interview.MAX_ANSWER_CHARS)

    _save_question(interview_id, checked)
    return redirect(f"/interview/{interview_id}#feedback")


@app.route("/interview/<int:interview_id>/skip", methods=["POST"])
def skip_question(interview_id):
    if "user" not in session:
        return redirect("/login")
    found = _my_interview(interview_id)
    if not found:
        return redirect("/interviews")
    if _asked_now(found["questions"]):
        _save_question(interview_id, interview.skip(found["questions"][interview.current(found["questions"])]))
    return redirect(f"/interview/{interview_id}#question")


@app.route("/interview/<int:interview_id>/delete", methods=["POST"])
def delete_interview(interview_id):
    if "user" not in session:
        return redirect("/login")
    if _my_interview(interview_id):
        db = SessionLocal()
        try:
            db.query(models.Interview).filter_by(id=interview_id).delete()
            db.commit()
        finally:
            db.close()
    return redirect("/interviews")


@app.route("/report/<int:report_id>/roles", methods=["POST"])
@limiter.limit("5 per hour", key_func=user_or_ip)
@ai_daily_limit
def best_roles(report_id):
    if "user" not in session:
        return redirect("/login")

    db = SessionLocal()
    try:
        user = db.query(models.User).filter_by(email=session["user"]).first()
        r = db.query(models.Reports).filter_by(id=report_id, user_id=user.id).first()
        if not r:
            return redirect("/history")
        resume_text = r.resume_text or ""
        goal = r.goal or ""
    finally:
        db.close()

    data = find_best_roles(resume_text, goal)
    return render_template("roles.html", data=data, goal=goal, report_id=report_id)

@app.route("/compare")
def compare():
    if "user" not in session:
        return redirect("/login")

    a_id = request.args.get("a", type=int)
    b_id = request.args.get("b", type=int)
    if not a_id or not b_id or a_id == b_id:
        return redirect("/history")

    db = SessionLocal()
    try:
        user = db.query(models.User).filter_by(email=session["user"]).first()
        rows = (
            db.query(models.Reports)
            .filter(models.Reports.user_id == user.id,
                    models.Reports.id.in_([a_id, b_id]))
            .all()
        )
        by_id = {r.id: r for r in rows}
        if a_id not in by_id or b_id not in by_id:
            return redirect("/history")

        def pack(r):
            try:
                data = json.loads(r.result)
            except Exception:
                data = {}
            return {"id": r.id, "goal": r.goal or "Not recorded",
                    "score": r.score, "data": data}

        a, b = pack(by_id[a_id]), pack(by_id[b_id])
    finally:
        db.close()

    delta = None
    if a["score"] is not None and b["score"] is not None:
        delta = b["score"] - a["score"]

    diff = {
        "new_skills": _only_in_first(b["data"].get("skills", []), a["data"].get("skills", [])),
        "lost_skills": _only_in_first(a["data"].get("skills", []), b["data"].get("skills", [])),
        "closed_gaps": _only_in_first(a["data"].get("missing_skills", []), b["data"].get("missing_skills", [])),
        "new_gaps": _only_in_first(b["data"].get("missing_skills", []), a["data"].get("missing_skills", [])),
    }
    return render_template("compare.html", a=a, b=b, delta=delta, diff=diff)


# Logout
@app.route("/logout")
def logout():
    session.pop("user", None)
    return redirect("/login")


@app.errorhandler(429)
def too_many_requests(e):
    return render_template(
        "error.html",
        message=e.limit.error_message or "Too many requests. Please wait a bit and try again.",
    ), 429
    
from flask_wtf.csrf import CSRFError

@app.errorhandler(CSRFError)
def csrf_error(e):
    return render_template(
        "error.html",
        message="Your session expired or the form was invalid. Please go back, refresh the page and try again.",
    ), 400


@app.errorhandler(404)
def not_found(e):
    return render_template("error.html", message="This page doesn't exist."), 404


@app.errorhandler(405)
def wrong_method(e):
    # for example, opening the address of "Improve resume" instead of pressing the button
    return render_template("error.html", message="This page can't be opened from its address."), 405


@app.errorhandler(500)
def server_error(e):
    return render_template("error.html", message="Something went wrong on our side."), 500


@app.errorhandler(413)
def too_large(e):
    return render_template("error.html", message="That file is too large (maximum 5 MB)."), 413


@app.after_request
def set_security_headers(resp):
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    resp.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline' https://cdnjs.cloudflare.com; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; "
        "base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
    )
    if os.getenv("COOKIE_SECURE") == "1":
        resp.headers["Strict-Transport-Security"] = "max-age=31536000"
    return resp

if __name__ == "__main__":
    # Debug mode controlled by FLASK_DEBUG env var (optional)
    debug_mode = os.getenv("FLASK_DEBUG") == "1"
    app.run(debug=debug_mode)