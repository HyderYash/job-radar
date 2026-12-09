"""Conservative advertised cash-pay checks. All thresholds are monthly INR."""
import math
import re
from datetime import date, datetime, timezone
from decimal import Decimal

CURRENCY = r"(?:INR|₹|Rs\.?|USD|US\$|EUR|€|GBP|£|CAD|AUD|SGD|AED|JPY|CHF|NZD|HKD)"
NUMBER = r"\d+(?:,\d{2,3})*(?:\.\d+)?"
UNIT = r"(?:lakhs?|lacs?|lpa|k|m(?:illion)?|l)\b"
PERIOD = r"(?:per\s*|/\s*|a\s+)?(?:months?|monthly|mo|mth|year(?:ly)?|yrs?|annum|annual(?:ly)?|p\.?a\.?|p\.?m\.?|hr|hour(?:ly)?|day|week(?:ly)?)\b"
PAY = re.compile(
    rf"(?P<ceiling>up\s+to|max(?:imum)?(?:\s+of)?)?\s*(?:from\s+)?"
    rf"(?P<currency>{CURRENCY})?\s*(?P<low>{NUMBER})\s*(?P<unit>{UNIT})?"
    rf"(?:\s*(?:-|–|—|to)\s*(?P<currency2>{CURRENCY})?\s*(?P<high>{NUMBER})\s*(?P<unit2>{UNIT})?)?"
    rf"\s*(?P<suffix>{CURRENCY})?\s*(?P<period>{PERIOD})?", re.I)
LABEL = re.compile(r"\b(?:base salary|salary|pay|compensation|stipend|remuneration|monthly retainer)"
                   r"(?:\s+(?:range|of|is|starts at))?\s*[:\-–]?\s*", re.I)
UNCERTAIN = re.compile(r"\b(?:CTC|OTE|equity|ESOPs?|bonus|incentives?|commission|stock|total package|"
                       r"on conversion|after conversion|PPO|cost to company|estimated)\b", re.I)
UNPAID = re.compile(r"\b(?:unpaid (?:internship|position|role|opportunity)|(?:equity|commission)[ -]only|"
                    r"no (?:stipend|salary)|without (?:pay|stipend)|pro bono)\b", re.I)


def is_intern(lead):
    return bool(re.search(r"\b(?:intern|internship|internships)\b",
                          lead.title + " " + lead.employment_type, re.I))


REGIONAL = re.compile(
    r"\b(?:US|U\.S\.|USA|United States|Canada|Canadian|UK|London|New York|California|North America)"
    r"(?:[- ]based| residents?| employees?| applicants?| candidates?| only)?\s*[:\-]?\s*$", re.I)


def pay_text(lead):
    """Match only pay phrases. Never treat a future conversion package as a stipend."""
    text = lead.description
    labels = list(LABEL.finditer(text))
    if is_intern(lead):
        labels.sort(key=lambda match: not match.group().lower().startswith("stipend"))
    for label in labels:
        is_stipend = label.group().lower().startswith("stipend")
        if lead.salary.strip() and not (is_intern(lead) and is_stipend):
            break
        before = text[max(0, label.start()-60):label.start()].split(". ")[-1]
        if UNCERTAIN.search(before) or REGIONAL.search(before):
            continue
        if is_intern(lead) and re.search(r"\b(?:full.time|post.internship)\s*$", before, re.I):
            continue
        match = PAY.match(text, label.end())
        if not match:
            continue
        after = text[match.end():match.end()+60].split(".")[0]
        if UNCERTAIN.search(after) or re.search(r"\bup to\s*$", before, re.I):
            return "Unclear cash component: " + match.group().strip()
        value = match.group().strip()
        period = re.search(r"\b(monthly|annual|yearly)\s*$", before, re.I)
        if period and not match["period"]:
            value += " " + period[1]
        return value
    return lead.salary.strip()


def currency_code(value):
    code = (value or "").upper().rstrip(".")
    return {"₹": "INR", "RS": "INR", "£": "GBP", "€": "EUR", "US$": "USD"}.get(code, code)


def amount(value, unit):
    scale = {"k": 1000, "m": 1000000, "million": 1000000, "": 1}.get(unit, 100000)
    return Decimal(value.replace(",", "")) * scale


def guaranteed_hours(description):
    # Do not extrapolate from a typical full-time schedule or a maximum.
    match = re.search(
        r"\b(?:guaranteed\s+(\d{1,3})|(\d{1,3})\s+guaranteed)\s+(?:paid\s+)?"
        r"(?:hours|hrs)\s*(?:per\s+|/)\s*month\b", description, re.I)
    if not match:
        return None
    hours = int(match[1] or match[2])
    return hours if 0 < hours <= 744 else None


def salary_status(lead, target, rates=None, internship_minimum=50000):
    lead.monthly_inr = None
    lead.minimum_inr = internship_minimum if is_intern(lead) else math.ceil(target / 12)
    if (UNPAID.search(lead.title + " " + lead.description + " " + lead.salary)
            or re.fullmatch(r"unpaid|volunteer", lead.salary.strip(), re.I)):
        return "below target (unpaid or no fixed salary)", 0

    salary = pay_text(lead)
    if not salary:
        return "unknown", 0
    lead.salary = salary
    unclear = ("stated; verify fixed monthly pay", 4)
    match = PAY.fullmatch(salary.strip(" ."))
    if not match:
        return unclear
    units = [(match[key] or "").lower() for key in ("unit", "unit2")]
    codes = {currency_code(match[key]) for key in ("currency", "currency2", "suffix") if match[key]}
    if any(unit.startswith("l") for unit in units):
        codes.add("INR")
    if len(codes) != 1:
        return unclear
    code = codes.pop()
    period = (match["period"] or "").lower()
    annual = bool(re.search(r"annual|annum|year|\byr|p\.?a", period))
    hours = None
    if "lpa" in units:
        if period and not annual:
            return unclear
        annual = True
    elif re.search(r"hour|\bhr\b", period):
        hours = guaranteed_hours(lead.description)
        if hours is None:
            return "hourly; confirm guaranteed monthly hours", 4
    elif not annual and not re.search(r"month|\bmo\b|mth|p\.?m", period):
        return unclear
    rate = 1 if code == "INR" else (rates or {}).get(code)
    if not rate:
        return f"stated in {code}; exchange rate unavailable", 4
    factor = Decimal(str(rate)) * (hours or 1)
    # A missing unit in 18–25 LPA applies to both endpoints. Never inflate
    # a full rupee figure such as 50,000 when the other endpoint says 70k.
    def endpoint(number, own, other):
        inferred = other if Decimal(number.replace(",", "")) < 1000 else ""
        return int(amount(number, own or inferred) * factor / (12 if annual else 1))

    low = endpoint(match["low"], *units)
    high = endpoint(match["high"], *reversed(units)) if match["high"] else low
    if high < low:
        return unclear
    basis = "stated INR" if code == "INR" else f"estimated from {code} at ₹{rate:.4f}"
    if hours:
        basis += f", {hours} guaranteed hours/month"
    if high < lead.minimum_inr:
        return f"below target ({basis})", 0
    if match["ceiling"]:
        return "ceiling only; confirm minimum", 4
    lead.monthly_inr = low
    if low < lead.minimum_inr:
        return f"range overlaps target ({basis})", 10
    return f"meets target ({basis})", 20


async def exchange_rates(net, store):
    """Fetch a public daily reference table once. No job or profile data goes out."""
    today = datetime.now(timezone.utc).date()
    cached = store.get("daily_fx", {})
    if cached.get("checked") == today.isoformat():
        return cached["rates"]
    data = await net.get("https://api.frankfurter.dev/v1/latest", {"base": "INR"})
    age = (today - date.fromisoformat(data["date"])).days
    if data["base"] != "INR" or not 0 <= age <= 5:
        raise ValueError("exchange rates are stale or have unexpected base")
    rates = {code: 1 / value for code, value in data["rates"].items()
             if isinstance(value, (int, float)) and math.isfinite(value) and value > 0}
    if not rates:
        raise ValueError("empty exchange rate table")
    store.set("daily_fx", {"checked": today.isoformat(), "date": data["date"], "rates": rates})
    return rates
