# AI Career Copilot

**A resume checker that shows its proof.** It scores your resume for the job you want, and backs each skill with the line of your resume that proves it. If nothing proves a skill, it says so.

### [Try the live app →](https://ai-career-copilot-hjef.onrender.com)

It runs on free hosting, so the first page can take about a minute to load.

![A resume report with a match score, each skill next to the resume line that proves it, and Docker marked as an unsupported claim](docs/images/report.jpg)

## Why it is different

Many AI resume tools ask a language model for an opinion and print the answer. Here the AI only suggests, and ordinary Python code checks what it says:

- **Quotes must be real.** A resume line counts as proof only if it really is in your resume and names the skill.
- **Listing a skill is not proving it.** Skills that appear only in your skills list are marked as unsupported.
- **Rewrites can't quietly exaggerate.** If a suggested line adds a tool, number or employer you never mentioned, you get a warning.

## What you can do with it

| Feature | What you get |
|---|---|
| **Resume report** | A score from 0 to 100, proven and unsupported skills, missing skills, a learning roadmap and five interview questions |
| **Job match** | Each skill in a job post marked as proven, claimed only or missing |
| **Resume rewrites** | Your weakest lines rewritten, with a warning when a new line claims too much |
| **Mock interview** | Up to five questions for a saved job, with feedback that quotes your own answer |
| **Skill tracker** | The gaps from all your saved jobs, which close when a new resume proves them |
| **Cover letter and best-fit roles** | A letter based on your resume, and how well you fit eight common tech roles |
| **History** | Compare two reports, or download one as a PDF |

### Match a job post

![A job match showing two skills proven with resume lines, one claimed only and one missing](docs/images/job-match.jpg)

### Rewrite weak lines without inventing things

![Two rewritten resume lines. The first has a warning because it added Kubernetes, which is not in the resume](docs/images/rewrites.jpg)

### Practise the interview

![Interview feedback quoting three points from the answer, and a follow-up question about the missing result](docs/images/interview.jpg)

*The screenshots use an invented person and example AI replies. The checks and warnings are the app's own.*

## How it works

```mermaid
flowchart LR
    A["Resume<br/>PDF, DOCX or text"] --> B["Remove emails,<br/>phones and links"]
    B --> C["AI model<br/>on Groq"]
    C --> D["Python checks<br/>quotes and claims"]
    D --> E["Your report"]
    D --> F[("Database")]
```

| File | Job |
|---|---|
| `app.py` | Pages, accounts, limits and saving |
| `ai.py` | Prompts, calls to Groq and the evidence check |
| `honesty.py`, `rewrite_check.py` | Find claims that the resume does not support |
| `job_match.py`, `skill_tracker.py`, `interview.py` | Job match, skill tracker and mock interview |
| `privacy.py`, `resume_files.py` | Remove contact details, and read PDF and DOCX files |
| `report_pdf.py`, `mailer.py` | PDF reports and password reset emails |
| `models.py`, `db.py` | Database tables and connection |

**Built with** Python, Flask, SQLAlchemy, TiDB Cloud (works like MySQL), the Groq API, ReportLab, HTML, CSS and JavaScript. Hosted on Render.

## Run it on your computer

You need Python 3.10 or newer and a free [Groq API key](https://console.groq.com/keys).

1. Get the code and install what it needs:

   ```bash
   git clone https://github.com/Komudi-37/AI-Career-Copilot.git
   cd AI-Career-Copilot
   python -m venv venv
   source venv/bin/activate        # Windows: venv\Scripts\activate
   pip install -r requirements.txt
   ```

2. Copy `.env.example` to a new file named `.env`, and change these three lines:

   ```ini
   DATABASE_URL=sqlite:///local.db
   SECRET_KEY=any-long-random-text
   GROQ_API_KEY=your-groq-key
   ```

   SQLite needs no setup. To use TiDB or MySQL instead, keep the `mysql+pymysql://` form shown in `.env.example`.

3. Start the app, then open <http://127.0.0.1:5000>:

   ```bash
   python app.py
   ```

Never commit `.env`, because it holds your keys. To host your own copy on Render, choose **New > Blueprint** there. It reads the settings in `render.yaml`.

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

The tests use a temporary database and never call Groq, so they need no keys.

## How well does the AI do?

I tested the AI on 10 invented resumes, each scored three times for two different roles (58 of the 60 runs worked):

- **178 of 190** quotes (94%) were word for word in the resume. The app flags the rest.
- Scores for the same resume differed by **8 points on average**, and by 25 at most. The "confidence range" option runs the analysis three times and shows this spread.
- **10 of 100** rewritten lines were flagged for adding something the resume did not say.

This is a small test. It was run in November 2026 with the larger `gpt-oss-120b` model, before the checks were made stricter. The live app uses `gpt-oss-20b`. The data is in `eval_results.csv`, and the research paper is in `paper/`.

## Privacy and security

- Emails, phone numbers and links are removed before your resume is saved or sent to the AI. **Names, employers and schools are not removed.**
- Passwords are stored as hashes, never as plain text.
- You can delete one report, all your reports or your whole account.
- Forms have CSRF protection, and requests are rate limited.

## Known limits

- The score is an AI opinion, not what a real recruiter or hiring system would give.
- Scanned resumes can't be read. The file must contain real text.
- The checks look for names of skills, so they can miss a skill you describe in other words.
- The live app allows 25 AI checks per person per day, and all visitors share one free Groq allowance.
- Password reset emails need an email provider, which the live app does not have yet.
