"""Read-only interview action queue. No network calls or submissions."""
import json
import math
import os
import sqlite3
import time
from collections import Counter
from datetime import datetime, timezone
from html import escape
from pathlib import Path
from tempfile import NamedTemporaryFile

from .models import Lead
from .report import safe_link, rupees
from .scoring import age_days, matched_skills, score_job, target_match

DIRECT = {"ats", "feed"}
HANDLED = {"applied", "replied", "interview", "offer", "rejected", "skipped"}


def read_profile(root):
    path = root / "profile.json"
    if not path.is_file():
        raise ValueError("A private profile.json is required. Configure your real candidate profile first.")
    defaults = json.loads((root / "profile.example.json").read_text())
    private = json.loads(path.read_text())
    defaults.update(private)
    # Do not inherit sample experience, skills or identity as candidate proof.
    for key in ("skills", "experience", "name", "portfolio"):
        defaults[key] = private.get(key, [] if key in ("skills", "experience") else "")
    if not defaults["skills"]:
        raise ValueError("Add your real skills to profile.json.")
    return defaults


def current_rates(db, now):
    row = db.execute("SELECT value FROM meta WHERE key='daily_fx'").fetchone()
    if not row:
        return {}
    try:
        obj = json.loads(row[0])
        day = datetime.fromisoformat(obj["date"]).date()
        age = (datetime.fromtimestamp(now, timezone.utc).date() - day).days
        if not 0 <= age <= 5:
            return {}
        return {k: v for k, v in obj["rates"].items()
                if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v > 0}
    except (KeyError, ValueError, TypeError, AttributeError):
        return {}


def project_evidence(profile, lead):
    """Return exact, user-supplied statements; never invent outcomes or metrics."""
    entries = profile.get("experience", [])
    if not isinstance(entries, list):
        return []
    skills = set(lead.skills)
    found = []
    for item in entries:
        if isinstance(item, str) and item.strip():
            overlap = skills.intersection(matched_skills(profile, item))
            if overlap:
                found.append((len(overlap), item[:600]))
    return [item for _, item in sorted(found, key=lambda pair: pair[0], reverse=True)[:3]]


def classify(lead, profile, rates, last_seen, now):
    # Re-run hard filters; persisted scores can be stale or belong to old settings.
    result = score_job(lead, profile=profile, rates=rates)
    if result not in ("ok", "review_pay", "review_source"):
        return None
    if not lead.eligibility.startswith(("India listed", "worldwide stated")):
        return None
    if lead.origin not in DIRECT and lead.origin != "forum":
        return None
    if not lead.company.strip() or not safe_link(lead.url, "Listing"):
        return None
    age = age_days(lead.posted)
    if age is not None and not -1 <= age <= 30:
        return None
    if not 0 <= now - last_seen <= 7 * 86400:
        return None
    if len(lead.skills) < 3 and not (len(lead.skills) >= 2 and target_match(profile, lead.title)):
        return None
    proof = project_evidence(profile, lead)
    if result == "ok":
        lane = "advertised_pay"
        floor = 65
    else:
        lane = "confirm_pay" if lead.origin in DIRECT else "verify_forum"
        floor = 55
    if lead.score < floor:
        return None
    # No score is a probability of interview. Bonuses prioritize actionable proof.
    priority = lead.score + min(9, 3 * len(proof))
    if age is not None and 0 <= age <= 3:
        priority += 5
    if lead.origin == "ats":
        priority += 4
    return {"key": lead.key, "fingerprint": lead.fingerprint,
            "title": lead.title, "company": lead.company, "url": lead.url,
            "source": lead.source, "origin": lead.origin, "posted": lead.posted,
            "location": lead.location, "eligibility": lead.eligibility,
            "salary": lead.salary, "pay_status": lead.pay_status,
            "monthly_inr": lead.monthly_inr, "minimum_inr": lead.minimum_inr,
            "skills": lead.skills, "proof": proof, "fit_score": lead.score,
            "priority": priority, "lane": lane,
            "last_seen": datetime.fromtimestamp(last_seen, timezone.utc).isoformat(),
            "next_action": ("Verify vacancy and India terms, then tailor application"
                            if lane == "advertised_pay" else
                            "Verify employer and ask about India eligibility and pay"
                            if lane == "verify_forum" else
                            "Verify vacancy, India terms and fixed compensation before applying")}


def build_queue(db, profile, limit=5, now=None):
    now = time.time() if now is None else now
    rates = current_rates(db, now)
    db.row_factory = sqlite3.Row
    # Keep application state separate from current posting quality.
    tracked = db.execute("""SELECT a.key,a.status,a.updated,l.title,l.company,l.fingerprint,l.payload
                            FROM applications a JOIN leads l USING(key)""").fetchall()
    handled = {r["fingerprint"] for r in tracked if r["status"] in HANDLED}
    handled_keys = {r["key"] for r in tracked if r["status"] in HANDLED}
    counts = Counter(r["status"] for r in tracked)
    followups = []
    for r in tracked:
        if r["status"] == "applied" and now - r["updated"] >= 5 * 86400:
            lead = json.loads(r["payload"])
            followups.append({"key": r["key"], "company": r["company"], "title": r["title"],
                              "url": lead.get("url", ""), "days": int((now-r["updated"])/86400),
                              "next_action": "Check for a reply or prior follow-up; prepare one polite follow-up if appropriate."})
    rows = db.execute("""SELECT key,fingerprint,payload,last_seen FROM leads
                         WHERE kind='job' AND last_seen>=?""", (now-7*86400,))
    candidates = []
    for row in rows:
        if row["key"] in handled_keys or row["fingerprint"] in handled:
            continue
        try:
            lead = Lead(**json.loads(row["payload"]))
            item = classify(lead, profile, rates, row["last_seen"], now)
            if item:
                candidates.append(item)
        except (TypeError, ValueError, KeyError, AttributeError, OverflowError):
            continue
    candidates.sort(key=lambda x: (-x["priority"], x["company"].casefold(), x["key"]))
    lanes = {k: [] for k in ("advertised_pay", "confirm_pay", "verify_forum")}
    seen = set()
    companies = Counter()
    # Separate budgets keep unknown-pay roles visible without displacing confirmed-pay roles.
    for lane in lanes:
        for item in candidates:
            if item["lane"] != lane or item["fingerprint"] in seen:
                continue
            company = " ".join(item["company"].casefold().split())
            if companies[company] >= 2:
                continue
            lanes[lane].append(item)
            companies[company] += 1
            seen.add(item["fingerprint"])
            if len(lanes[lane]) >= limit:
                break
    return {"generated": datetime.fromtimestamp(now, timezone.utc).isoformat(),
            "lanes": lanes, "followups": sorted(followups, key=lambda x: -x["days"]),
            "application_status_counts": dict(counts), "eligible_candidates": len(candidates),
            "note": "Local snapshot only. Cached sightings do not prove a vacancy is open; no applications or messages are sent."}


def write_queue(path, queue):
    esc = lambda value: escape(str(value))
    groups = {"advertised_pay": "Priority — advertised compensation meets target",
              "confirm_pay": "High-fit — confirm compensation",
              "verify_forum": "Direct hiring posts — verify employer and terms"}
    sections = []
    for lane, items in queue["lanes"].items():
        cards = []
        for item in items:
            proof = "".join("<li>" + esc(x) + "</li>" for x in item["proof"])
            pay = esc(item["salary"] or "Not disclosed")
            cards.append(f"""<article><h3>{esc(item['title'])}</h3>
<p>{esc(item['company'])} · {esc(item['source'])} · Fit {item['fit_score']}/100</p>
<p>{esc(item['eligibility'])} · {pay} · {esc(item['pay_status'])}</p>
<p>Posting date: {esc(item['posted'][:10] or 'Unknown')} · Last local sighting: {esc(item['last_seen'][:10])}</p>
<p>Matching skills: {esc(', '.join(item['skills']))}</p>
<p>Candidate-provided project evidence:</p><ul>{proof or '<li>No matching project statement recorded; add evidence to your private profile.</li>'}</ul>
<p><strong>Next:</strong> {esc(item['next_action'])}</p>
<p>{safe_link(item['url'], 'Open original listing')} · Key <code>{esc(item['key'])}</code></p></article>""")
        sections.append(f"<section><h2>{esc(groups[lane])} ({len(items)})</h2>{''.join(cards) or '<p>No matches.</p>'}</section>")
    followups = "".join(f"<li>{esc(x['company'])} — {esc(x['title'])} · {x['days']} days · {esc(x['next_action'])} · <code>{esc(x['key'])}</code></li>" for x in queue["followups"])
    statuses = " · ".join(f"{esc(k)}: {v}" for k, v in sorted(queue["application_status_counts"].items()))
    document = f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
<title>Interview queue</title><style>body{{font:16px/1.55 system-ui;background:#f5f6f4;color:#18312b;margin:0}}main{{max-width:900px;margin:auto;padding:24px}}article{{background:white;border:1px solid #ccd8d2;border-radius:12px;padding:18px;margin:14px 0;overflow-wrap:anywhere}}h1,h2,h3{{line-height:1.2}}a{{color:#075d49}}code{{user-select:all}}p{{margin:8px 0}}</style><main>
<h1>Interview action queue</h1><p>{esc(queue['generated'])} · {queue['eligible_candidates']} eligible candidates before caps</p><p>{esc(queue['note'])}</p>
<h2>Application status snapshot</h2><p>{statuses or 'No tracked applications yet.'} (current states, not historical conversion rates)</p>
<h2>Follow-up review ({len(queue['followups'])})</h2><ul>{followups or '<li>None due.</li>'}</ul>
{''.join(sections)}</main></html>"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as temp:
        name = temp.name
        try:
            temp.write(document)
            temp.flush()
            os.fsync(temp.fileno())
        except BaseException:
            os.unlink(name)
            raise
    try:
        os.replace(name, path)
    except BaseException:
        os.unlink(name)
        raise


def run(root, limit):
    root = Path(root)
    profile = read_profile(root)
    path = root / "data" / "radar.sqlite3"
    if not path.is_file():
        raise ValueError("No production database yet. Run the existing discovery engine first.")
    # URI mode=ro prevents accidental database creation or mutation.
    with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5) as db:
        queue = build_queue(db, profile, limit)
    out = root / "data" / "interview-queue.html"
    write_queue(out, queue)
    return out, queue
