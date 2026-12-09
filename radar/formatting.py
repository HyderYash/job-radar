"""Compact Telegram HTML cards. Never render untrusted source text as HTML."""
from datetime import datetime
from html import escape
from urllib.parse import urlsplit


def clean(value, limit=180):
    s = ' '.join(str(value or '').split())
    if len(s) > limit:
        s = s[:limit - 1].rstrip() + '…'
    return escape(s, quote=True)


def link(url, label):
    try:
        if not isinstance(url, str) or len(url) > 1600:
            return ''
        p = urlsplit(url)
        if p.scheme not in ('http', 'https') or not p.hostname or p.username or p.password:
            return ''
        if any(c.isspace() or ord(c) < 32 for c in url):
            return ''
        return f'<a href="{escape(url, quote=True)}">{clean(label)}</a>'
    except ValueError:
        return ''


def date_label(value):
    try:
        d = datetime.fromisoformat(value.replace('Z', '+00:00'))
        return f'{d.day} {d:%b %Y}'
    except (TypeError, ValueError, AttributeError):
        return 'Date unknown'


def lead_message(l, profile=None):
    """Do not display model-generated assessment or outreach in alert cards."""
    job = l.kind == 'job'
    lines = [f'<b>{"💼 JOB OPPORTUNITY" if job else "🚀 STARTUP SIGNAL"} · {int(l.score)}/100</b>',
             '', f'<b>{clean(l.title, 220)}</b>']
    if l.company and l.company.casefold() not in l.title.casefold():
        lines.append(clean(l.company, 100))
    lines.append('')
    if job:
        location = {
            'worldwide stated; confirm India': 'Worldwide stated · India eligibility unconfirmed',
            'India listed; confirm terms': 'India listed · confirm terms',
            'remote stated; country unknown': 'Remote stated · country unknown',
            'unknown': 'Not established',
        }.get(l.eligibility, l.eligibility)
        lines += [f'💰 <b>Pay:</b> {clean(l.salary or "Not disclosed", 140)}',
                  f'🌍 <b>Location:</b> {clean(location, 120)}']
        if l.skills:
            lines.append(f'🛠 <b>Match:</b> {clean(", ".join(l.skills[:6]), 150)}')
    else:
        lines.append(f'💰 <b>Signal:</b> {clean(l.funding_status, 140)}')
    lines += [f'📅 {clean(date_label(l.posted))} · {clean(l.source, 65)}', '']
    notes = []
    if job:
        if l.pay_status == 'unknown' or not l.salary:
            notes.append('Confirm pay')
        elif not l.pay_status.startswith(('meets target (stated INR)', 'range overlaps target (stated INR)')):
            notes.append('Check pay terms')
        notes.append('Confirm location eligibility')
        if l.origin in ('forum', 'search'):
            notes.append('Verify original hiring channel')
    else:
        notes.append('Hiring not confirmed; verify primary source')
    lines.append(f'<i>{clean(" · ".join(notes), 190)}.</i>')
    primary = link(l.url, '🔗 View opportunity' if job else '🔗 View announcement')
    lines.append(primary or 'Source link unavailable')
    # One extra reference, clearly labelled as unverified; never repeat the primary URL.
    for evidence in l.evidence:
        if not isinstance(evidence, dict) or evidence.get('url') == l.url:
            continue
        extra = link(evidence.get('url'), 'Related research (unverified)')
        if extra:
            lines.append(extra)
            break
    return '\n'.join(lines)


def report_message(report):
    stats = report['sources']
    attempted = stats.get('search themes attempted job', 0) + stats.get('search themes attempted funding', 0)
    results = stats.get('search raw job', 0) + stats.get('search raw funding', 0)
    runtime = float(report['runtime_seconds'])
    mins, secs = divmod(round(runtime), 60)
    lines = ['<b>📊 RESEARCH COMPLETE</b>', '',
             f'🔎 Scanned: <b>{report["raw_records"]:,}</b>',
             f'💼 Qualified jobs: <b>{report["qualified_jobs"]}</b>',
             f'🚀 Startup signals: <b>{report["qualified_startups"]}</b>',
             f'📬 Alerts delivered: <b>{report["delivered"]}/{report["selected"]}</b>',
             '', f'⏱ {mins}m {secs:02d}s · {stats.get("boards checked", 0)} boards checked',
             f'🌐 Search themes: {attempted} · discovery results: {results}',
             f'🤖 Local AI reviews: {stats.get("AI reviewed", 0)} · paid API calls: {report["paid_api_calls"]}']
    if attempted and not results:
        lines += ['', '⚠️ <b>Search needs attention:</b> zero discovery results. Check SearXNG upstream engines.']
    if report.get('warnings'):
        lines.append(f'⚠️ {len(report["warnings"])} recorded warnings; see local report for details.')
    lines += ['', '<i>Full source counts, rejection reasons and diagnostics: main.py status</i>']
    return '\n'.join(lines)
