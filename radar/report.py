"""Offline, static shortlist for one research run."""
import os
from datetime import datetime
from html import escape
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

from .pay import is_intern


REVIEW_REASONS = {
    'pay': 'Confirm the minimum pay with the employer',
    'location': 'Check whether you can work from India',
    'source': 'Verify the opening on the employer’s careers page',
}


STYLE = """
* { box-sizing:border-box }
body { margin:0; background:#f4f6f3; color:#182c27; font:16px/1.5 system-ui,sans-serif }
main { max-width:960px; margin:auto; padding:36px 20px 60px; overflow-wrap:anywhere }
header { border-top:4px solid #11664e; padding:18px 0 24px }
h1,h2,h3,p { margin:0 }
h1 { font-size:clamp(2rem,5vw,3rem); letter-spacing:-.045em }
h2,summary { font-size:1.15rem; font-weight:650 }
h3 { font-size:1.25rem; line-height:1.3; margin:4px 0 8px }
article { background:white; border:1px solid #d5ded8; border-radius:12px; padding:20px; margin:12px 0 }
.body { display:grid; grid-template-columns:3fr 2fr; gap:20px }
.employer,strong { color:#075c46; font-weight:700 }
strong { display:block; font-size:1.2rem }
.pay { padding-left:20px; border-left:1px solid #d5ded8 }
small,footer,header p { color:#50635e; font-size:.875rem }
small { display:block; margin-top:4px }
.reason { margin-bottom:12px; color:#874210; font-weight:600 }
footer { display:flex; align-items:center; flex-wrap:wrap; gap:10px 16px; margin-top:16px }
code { user-select:all }
a { color:#075c46; padding:9px 0; font-weight:650; text-underline-offset:3px }
a:first-child { background:#075c46; color:white; padding:10px 14px; border-radius:7px; text-decoration:none }
a:hover { text-decoration:underline }
:focus-visible { outline:3px solid #ad5508; outline-offset:4px }
details { margin-top:24px; border-top:1px solid #cbd6d0 }
summary { cursor:pointer; padding:14px 0 }
ul { margin:0; padding-left:22px }
@media (max-width:640px) {
  main { padding:18px 12px 36px }
  article { padding:16px }
  .body { grid-template-columns:1fr; gap:12px }
  .pay { border:0; padding:0 }
  footer span { width:100% }
}
"""


def rupees(amount):
    digits = str(int(amount))
    groups = [digits[-3:]]
    for end in range(len(digits) - 3, 0, -2):
        groups.append(digits[max(0, end - 2):end])
    return '₹' + ','.join(reversed(groups))


def safe_link(url, label):
    if not isinstance(url, str) or any(c.isspace() or ord(c) < 32 or c == '\\' for c in url):
        return ''
    try:
        parsed = urlsplit(url)
        if (parsed.scheme not in ('https', 'http') or not parsed.hostname
                or parsed.username is not None or parsed.port == 0):
            return ''
    except ValueError:
        return ''
    return f'<a href="{escape(url)}" rel="noreferrer noopener">{label}</a>'


def card(lead):
    role = 'Internship' if is_intern(lead) else (lead.employment_type or 'Job')
    monthly = 'Monthly pay unclear' if lead.monthly_inr is None else rupees(lead.monthly_inr) + '/month'
    minimum = f' · Target {rupees(lead.minimum_inr)}/month' if lead.minimum_inr else ''
    review = REVIEW_REASONS.get(lead.review_reason, lead.review_reason)
    reason = f'<p class="reason">{escape(review)}</p>' if review else ''
    skills = f'<small>{escape(" · ".join(lead.skills))}</small>' if lead.skills else ''
    links = [safe_link(lead.url, 'Open listing')]
    for item in lead.evidence:
        url = item.get('url')
        if item.get('type') == 'application instructions' and url != lead.url:
            link = safe_link(url, 'Application instructions')
            if link and link not in links:
                links.append(link)
    return f"""
    <article>
      {reason}
      <div class="body">
        <div>
          <p class="employer">{escape(lead.company or 'Employer unlisted')}</p>
          <h3>{escape(lead.title)}</h3>
          <p>{escape(lead.location or 'Location unlisted')} · {escape(lead.eligibility)}</p>
          {skills}
          <small>{escape(lead.source)} · {escape(lead.posted[:10] or 'Date unknown')}</small>
        </div>
        <div class="pay">
          <strong>{monthly}</strong>
          <p>{escape(lead.salary or 'Pay undisclosed')}</p>
          <small>{escape(role)}{minimum}</small>
          <small>{escape(lead.pay_status)}</small>
        </div>
      </div>
      <footer>{''.join(links)}<span>Lead key <code>{escape(lead.key)}</code></span></footer>
    </article>"""


def write_report(path, jobs, review, report):
    generated = datetime.now().astimezone().strftime('%d %b %Y · %H:%M %Z')
    fx = f' · Exchange rates {escape(str(report["fx_date"]))}' if report.get('fx_date') else ''
    matches = ''.join(map(card, jobs)) or '<p>No matches in this scan.</p>'
    warnings = ''.join(f'<li>{escape(str(w))}</li>' for w in report['warnings'])
    sources = ' · '.join(f'{escape(str(k))} {escape(str(v))}' for k, v in report['sources'].items())
    document = f"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
<title>Job Radar · Shortlist</title><style>{STYLE}</style></head>
<body><main>
  <header><p>{escape(generated)} · {int(report['raw_records']):,} records scanned</p>
    <h1>Job Radar</h1>
    <p>Monthly estimates use the low end of advertised pay before deductions.{fx}</p>
  </header>
  <section><h2>Shortlist ({len(jobs)})</h2>{matches}</section>
  <details><summary>Needs review ({len(review)})</summary>{''.join(map(card, review))}</details>
  <details><summary>Scan details ({len(report['warnings'])} warnings)</summary>
    <ul>{warnings}</ul><p>{sources}</p>
  </details>
</main></body></html>"""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = NamedTemporaryFile('w', encoding='utf-8', dir=path.parent, delete=False)
    try:
        with temp:
            temp.write(document)
        os.replace(temp.name, path)
    except BaseException:
        os.unlink(temp.name)
        raise
