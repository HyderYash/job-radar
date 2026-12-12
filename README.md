# Job Radar | Profile-based job search

## Run a free job search

From the project directory on macOS or Linux with Python 3.10 or newer, run

```bash
bash find-jobs.sh
```

The launcher creates a local virtual environment, installs the two Python dependencies and copies missing example settings. It opens `data/jobs.html` in an interactive Mac terminal. On other systems, open the file directly. The job search runs locally using public feeds and employer boards. Telegram, Docker, SearXNG and Ollama are optional.

The primary list shows matching India or worldwide roles sorted by the low end of advertised pay. Each entry includes its source link, location, skills, posting date when available, and employer application instructions when detected. The search keeps a separate **Needs review** section for uncertain pay, location or source evidence. Review entries stay out of job alerts.

| Type | Required monthly pay | Annual equivalent |
| --- | ---: | ---: |
| Job or contract | ₹1,50,000 | ₹18,00,000 |
| Internship | ₹50,000 | ₹6,00,000 |

Annual figures are divided by 12 before deductions. A range must meet the floor at its low end. Explicitly unpaid roles and ranges entirely below the floor are filtered out. Hourly pay counts only with explicitly guaranteed monthly hours. One-off payments, ceilings and unclear cash components require review. A public Frankfurter exchange-rate table supplies INR estimates for explicitly named foreign currencies. It is cached for the day. A failed or stale rate lookup sends affected listings to review. Confirm actual cash pay and location terms with the employer.

Edit `profile.json` to customize `skills`, `target`, `graduationYear`, `salaryTargetINRAnnual` and `internshipMinimumINRMonthly`. A role qualifies for the internship floor when its title or published employment type identifies an internship. Existing private configuration overrides the examples. Keep private JSON, data, logs and `.env` out of Git.

Use `config.json` to edit the India-filtered Himalayas keyword searches in `remote_queries`, the employer URLs in `seed_boards`, source exclusions and the fit score. The default job search also checks YC engineering listings, an India-specific Jobicy feed and the direct feeds below. Per-source cooldowns reuse recent results. The scan details show warnings and cached record counts. Public sources can change or omit openings.

```bash
.venv/bin/python main.py jobs
.venv/bin/python main.py mark LEAD_KEY applied
.venv/bin/python main.py mark LEAD_KEY skipped
.venv/bin/python main.py status
```

The key appears on each card. Marked applications and skipped roles are suppressed on future runs. The script leaves application submission to you. For configured Telegram delivery, use `bash find-jobs.sh --telegram`. The existing `scan` command also covers startup signals, indexed web searches and optional AI assessments. Both commands apply the same job pay floors. The combined scan uses `data/jobs-preview.html` for dry runs.

## Upgrade from Python 1.0 (optional)

Extract this ZIP into a separate folder first. Stop the old schedule (`bash stop_schedule.sh` inside the old project) and make sure no scan is running. In this new folder run `bash migrate_from.sh /absolute/path/to/old/job-radar-python` to copy the existing private Telegram token, candidate profile, supported personal settings, and a consistent SQLite backup. The migration refuses to overwrite existing production data or credentials. The old project is unchanged. Then run `bash setup.sh`, `doctor`, `scan --dry-run`, `scan` and `bash install_schedule.sh` in the new folder. If you have never installed V1, skip migration and follow the quick start.

## Optional combined scan and Telegram setup on macOS

1. Disable old n8n schedules to prevent duplicate alerts. Do not delete the n8n database yet.
2. Start Docker Desktop and Ollama. In the extracted project directory:

```bash
open -a Docker
open -a Ollama
# Once Docker is ready:
bash start-local-search.sh
ollama list
# If qwen2.5:7b is not installed:
ollama pull qwen2.5:7b
bash setup.sh
```

`setup.sh` creates a Python virtual environment, installs two free dependencies, prompts privately for the Telegram bot token, and runs offline tests. Use the regenerated token, not the one previously exposed. If you already have the model and services installed, there is no need to reinstall them. Requires Python 3.10+; Apple Silicon Python from python.org or Homebrew is fine. The project folder must stay in the same location after scheduling. The token is stored in `.env` with owner-only permissions; never share it or the folder containing it. To change the token, edit `.env` locally or delete it and rerun setup.

```bash
.venv/bin/python main.py doctor
.venv/bin/python main.py telegram-test
.venv/bin/python main.py scan
```

The doctor actually parses each feed, checks the local search JSON results and installed Ollama model, and checks the Telegram token. A failure in an optional source is not fatal to a scan. The scan saves records, prints progress, and sends shortlisted opportunities and a report to Telegram. For a non-delivering preview use `scan --dry-run`; it uses a separate database and does not consume production alert caps. If local AI is slow, try `scan --no-ai` or change `ollama_model` to `qwen2.5:3b` after installing it. Do not repeatedly invoke public feeds to test: respect provider cooldowns and usage terms.

Once a real scan works:

```bash
bash install_schedule.sh
```

A user LaunchAgent runs every hour at minute 07 (00:07, 01:07, ... 23:07) **in the Mac's local timezone**. Set macOS timezone to Asia/Kolkata if you want IST. Enable Docker Desktop and Ollama as login items, keep the Mac logged in and awake (System Settings > Energy). The LaunchAgent does not start Docker or Ollama itself. Automatic login is not required; after reboot, log in. Re-run `bash install_schedule.sh` after updating to replace the installed schedule. To trigger the loaded agent immediately, run `launchctl kickstart gui/$(id -u)/com.local.jobradar` (without `-k`, so an active scan is not interrupted). Source-specific cooldowns still apply; hourly execution does not imply hourly network polling of every feed. Stop with `bash stop_schedule.sh`. To check scheduler use `launchctl print gui/$(id -u)/com.local.jobradar`. A file lock prevents concurrent scans. 

## CLI

```bash
.venv/bin/python main.py status
.venv/bin/python main.py export
.venv/bin/python main.py mark LEAD_KEY applied --notes 'Sent founder DM'
.venv/bin/python -m unittest discover -s tests -v
```

CSV is at `data/opportunities.csv` (includes all observed leads, even rejected ones; check flags and score). Logs in `logs/radar.log` and launchd logs. SQLite `data/radar.sqlite3` persists opportunities, delivery history, health, boards, application statuses, and run reports. Back up this file when no scan is running. Do not delete it unless you want to reset history. The preview database is separate. The main application log rotates at 5 MB with three backups; launchd stdout/stderr are separate and may need periodic cleanup.

## What actually runs

- Direct adapters: Jobicy, Remote OK, Arbeitnow, We Work Remotely RSS, Remotive, Himalayas and actual top-level employer comments in the latest Hacker News hiring thread. Public endpoints can change. No accounts or paid keys required for these integrations as configured. Preserve source attribution and URLs. Remotive at most once every six hours; other feed attempts at most once every two hours. Manual `doctor` makes additional live calls, so use sparingly.
- Ten additional public RSS feeds: Python.org Jobs; Remote First Jobs Python, React and AI; TechCrunch Venture and Startups; EU-Startups Funding; Crunchbase News; Inc42 News; Entrackr. Direct public forum discovery adds HN Launch HN, HN hiring stories, and targeted public GitHub issue search. GitHub results are unverified forum leads, not employer-confirmed vacancies. Source attribution and original URLs are retained. Every source is independently parsed and reported; `disabled_sources` accepts exact source labels, `expanded_sources: false` disables these 13 new integrations, and `doctor` checks enabled endpoints. Some feeds may redirect, return HTML instead of RSS, be blocked, or change schemas; these fail visibly rather than being assumed healthy. These endpoint URLs are based on published docs or feed directories, not live requests from the build sandbox.
- 116 fixed job themes plus profile-based searches and 90 startup themes, balanced across site families and rotated persistently; 24 of each per cycle, up to eight additional page/freshness-fallback requests and 24 targeted follow-up searches. The nominal ceiling is 80 metasearch requests per combined scan and the 20-minute soft budget and source throttling may reduce it. Freshness is requested on alternating queries and falls back to unfiltered results within the extra-request allowance. These are query themes, not 206 dedicated integrations. LinkedIn, X, Reddit, VC sites and niche forums are indexed web search only. No scraping authenticated accounts, CAPTCHAs or private content. SearXNG upstream engines can throttle or return empty results; the run reports this.
- Direct ATS adapters for Greenhouse, Lever, Ashby, Workable and SmartRecruiters, up to 36 discovered boards per cycle and a 1,200-board watchlist. SmartRecruiters listing requests are bounded to the first 100 postings and up to three relevant detail requests per board; incomplete postings are treated as search-quality evidence. The second board pass can check boards discovered during follow-up within the same cycle. `seed_boards` in config accepts public career URLs such as `https://jobs.ashbyhq.com/company-slug`. Boards not reached in the same cycle remain on the persistent watchlist. Do not treat a board name as an independently verified employer identity.
- Profile-based scoring includes scam-pattern rejection, India eligibility, early-career fit and the pay checks above. Some legitimate roles may be rejected by conservative filters; inspect export and tune the rules. Founding/funded startup signals have a separate score, not a guaranteed job, and fundraising is never counted as secured funding. Search result publication dates may be incomplete. Search snippets are explicitly unverified; this version does not retrieve arbitrary original article pages, confirm a founder's identity, verify funding independently or determine actual company runway. ATS listings and HN comments provide fuller descriptions. No automated comments, DMs, applications or emails.
- Ollama reviews up to 9 selected opportunities serially using the configured local model; review failure falls back to deterministic assessment, with warnings. Model cannot send or execute anything, or alter hard screening rules. AI text is advisory and may be inaccurate. Draft outreach is generic by default; personalise with your actual projects and review before sending. 
- Caps: up to 6 jobs and 3 funding signals per run, 18 jobs and 8 funding signals per IST day; at most 2 known-company picks per cycle. Telegram success required before counting delivery. Ambiguous send failures can still lead to a duplicate on a future cycle. Cross-source dedup by normalized company/title/location is approximate. Unknown compensation is capped at 84; unknown location at 64, which is below the default job-alert threshold. Public forum posts remain unverified and are capped at 84. No claims of scam-free opportunities. Never pay a recruiter.
- Per-host pacing, bounded async networking, retries on transient failures, cooldown for 403/429, soft 20-minute research budget (network calls already in progress and Telegram delivery can extend runtime). No artificial two-minute wait. 
- ₹0 paid API calls; existing electricity/internet excluded. No paid service credentials needed. The engine uses public job sources, an optional public exchange-rate feed, local Ollama and SearXNG, and optional Telegram. Public services may change their terms; review if redistributing or using commercially.

## Architecture and next iterations

`radar/sources.py` adapters and discovery themes; `net.py` bounded HTTP; `scoring.py` evidence-aware heuristic filters; `engine.py` research orchestration and local AI; `models.py` normalized records; `store.py` SQLite; `main.py` command line. Add new source adapters individually rather than replacing the whole app. Next milestones: evidence retrieval and independent source verification, founder profiles, Telegram interactive commands, Gmail/Google Alerts, web dashboard, portfolio-specific tailoring, and application follow-up. These are not implemented in 1.1. The app already stores manual application statuses.

## References for public interfaces

- https://docs.searxng.org/dev/search_api.html
- https://hn.algolia.com/api
- https://github.com/Jobicy/remote-jobs-api
- https://github.com/remotive-com/remote-jobs-api
- https://developers.ashbyhq.com/docs/public-job-posting-api
- https://developers.greenhouse.io/job-board.html
- https://github.com/lever/postings-api
- https://docs.ollama.com/api

## Test scope

The offline suite uses generated fixtures and mock HTTP responses to exercise source parsing, compensation floors and conversions, profile scoring, repeat scans, HTML output and Telegram delivery failures. Run it with `.venv/bin/python -m unittest discover -s tests -v`.

## Additional references

- https://docs.searxng.org/dev/search_api.html (pagination, time filters)
- https://remotefirstjobs.com/rss/ (public skill RSS feeds and attribution)
- https://www.python.org/jobs/ (RSS link)
- https://docs.github.com/en/rest/search/search (public issue search and limits)
- https://developers.smartrecruiters.com/docs/endpoints (public posting API)
- https://help.workable.com/hc/en-us/articles/115012771647-Using-the-Workable-API-to-create-a-careers-page (public published jobs endpoint)

### 1.1 release notes

36 offline tests pass (21 retained, 15 new). New tests exercise RSS/Atom, unsafe XML rejection, source-family balancing, Workable/SmartRecruiters, HN/GitHub, fallback search, cursor handling, watchlist limits, funding roundup filtering and application status suppression. The expanded integration test uses simulated HTTP responses. Existing database schema is compatible. No true independent funding/company verification or universal original-page crawling is claimed.


## V3 preview: interview action queue

After an existing discovery scan, run:

```bash
.venv/bin/python interview_queue.py
open data/interview-queue.html
```

This optional local report reads the production SQLite database in read-only mode and
re-screens recent job records with the private profile. Separate lanes cover advertised
pay that meets the target, direct-source roles needing compensation confirmation, and
forum hiring posts needing verification. It never treats unknown pay as meeting the
target. It highlights exact candidate-provided project statements that share skills
with a listing, prioritizes fit and recent dates, and suppresses already-handled jobs.
The report shows current application states and applied records older than five days
for manual follow-up review. It does not infer conversion rates from current states,
verify vacancy liveness, contact employers, send messages, or submit applications.
Cached observations are not proof a job is open. Review the original posting first.
Use the existing mark command to record actual outcomes. Personal output stays in data/.
No changes to scheduling, the production scan, or notification formats are required.


## Gmail-only notifications (optional)

On a trusted Mac, enable Google 2-Step Verification, create an app password at
https://myaccount.google.com/apppasswords, then run:

```bash
.venv/bin/python setup_email.py --recipient YOUR_GMAIL_ADDRESS
.venv/bin/python main.py email-test
```

The sender defaults to the recipient (or specify another personal Gmail address
you control using --sender). The password is entered interactively, never passed
on the command line. Setup sends a test email before saving the configuration.
The private, ignored .env.email file selects email-only mode. Invalid email
configuration fails closed rather than falling back to Telegram. Existing Telegram
settings remain unused while email mode is enabled. Gmail SMTP uses TLS and
requires no paid API. Google may restrict app-password availability by account.

Hourly scans send one status digest after every completed live scan, even if there
are zero qualifying opportunities. The digest includes IST scan timestamps, record
and review counts, and a warning indicator. A zero-record scan is distinguished
from a scan with no qualifying jobs. Startup signals are separately labeled.
Previous delivery history remains intact. Dry runs do not send email. A scan that
never starts or crashes before generating a report cannot send its status digest. Successful SMTP acceptance marks the included
leads delivered; inbox placement is not guaranteed. Failed sends stay undelivered.
Run `main.py jobs --email` for a manual job-only discovery with email delivery.
The existing schedule needs no reinstall. The email change does not add live
vacancy verification or change the salary/fit filters. No emails go to employers.
