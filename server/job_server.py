"""Job Hunter MCP server: fetches, normalizes and dedups remote-job listings.

Claude does the fit-ranking; this server only returns real data from public APIs.
"""
from __future__ import annotations

import asyncio
import html
import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

import logging

import httpx
from mcp.server.fastmcp import FastMCP

ROOT = Path(__file__).resolve().parent.parent
PROFILE = ROOT / "profile.json"
PROFILE_EXAMPLE = ROOT / "profile.example.json"  # used when profile.json (private, git-ignored) does not exist
SEEN = ROOT / "data" / "seen.json"
UA = {"User-Agent": "Mozilla/5.0 (job-hunter-agent; personal use)"}
MAX_AGE_DAYS = 30

logging.disable(logging.INFO)
mcp = FastMCP("job-hunter")


# ---------- helpers ----------
SETTINGS = ROOT / "data" / "settings.json"  # edited from the web UI; overrides profile.json


def _settings() -> dict:
    try:
        return json.loads(SETTINGS.read_text())
    except Exception:
        return {}


def _profile() -> dict:
    """profile.json (or the example) with the web-UI settings layered on top."""
    p = json.loads((PROFILE if PROFILE.exists() else PROFILE_EXAMPLE).read_text())
    st = _settings()
    if st.get("target_roles"):
        p["target_roles"] = st["target_roles"]
    if st.get("keywords"):
        p["search_keyword_sets"] = [[k] for k in st["keywords"]]
        p["focus_skills"] = sorted({*map(str.lower, p.get("focus_skills", [])), *map(str.lower, st["keywords"])})
    if st.get("salary_floor_php"):
        p["preferences"]["accept_hybrid_onsite_if_salary_php_per_month_at_least"] = int(st["salary_floor_php"])
    return p


def _strip(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text or ""))).strip()


def _parse_date(v) -> datetime | None:
    if v in (None, ""):
        return None
    try:
        s = str(v)
        if s.isdigit():
            return datetime.fromtimestamp(int(s), tz=timezone.utc)
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except Exception:
        return None


OPEN_LOC = re.compile(
    r"worldwide|anywhere|global|apac|asia|philippines|south ?east|\bph\b|international|any ?location|^remote$|^$",
    re.I,
)

def _eligible(loc: str) -> bool:
    """True if a candidate in the Philippines can plausibly apply (open/global/APAC location)."""
    return bool(OPEN_LOC.search((loc or "").strip()))


def _to_php(amount, currency: str, period: str, fx: dict) -> int | None:
    try:
        amount = float(amount)
    except (TypeError, ValueError):
        return None
    if amount <= 0:
        return None
    rate = fx.get((currency or "USD").upper())
    if rate is None:
        return None
    period = (period or "").lower()
    if period.startswith(("year", "annual")):
        amount /= 12
    elif period.startswith("hour"):
        amount *= 160
    elif period.startswith("week"):
        amount *= 4.33
    return int(amount * rate)


def _parse_salary_text(text: str, fx: dict) -> int | None:
    """Best-effort monthly-PHP minimum from free text like '$3.5k–$5k/month'."""
    if not text:
        return None
    m = re.search(r"([$€£])\s?([\d.,]+)\s?(k)?", text, re.I)
    if not m:
        return None
    cur = {"$": "USD", "€": "EUR", "£": "GBP"}[m.group(1)]
    try:
        val = float(m.group(2).replace(",", ""))
    except ValueError:
        return None
    if m.group(3):
        val *= 1000
    low = text.lower()
    period = "hour" if ("hour" in low or "/hr" in low) else "year" if ("year" in low or "annual" in low or "/yr" in low) else "month" if "month" in low else ("year" if val > 20000 else "month")
    return _to_php(val, cur, period, fx)


def _salary_text(lo, hi, cur, period) -> str:
    try:
        lo, hi = float(lo or 0), float(hi or 0)
    except (TypeError, ValueError):
        return ""
    if lo <= 0 and hi <= 0:
        return ""
    rng = f"{lo:,.0f}-{hi:,.0f}" if hi and hi != lo else f"{max(lo, hi):,.0f}"
    return f"{cur or 'USD'} {rng}/{(period or 'year')[:5]}"


FEE_RE = re.compile(
    r"(application|registration|processing|training|placement|admin(istration)?|starter[- ]?kit|equipment|uniform|background[- ]check|deposit|security) fee"
    r"|pay (a|an|the)? ?(fee|deposit)|(fee|payment) (is |are )?(required|needed)|(you|applicant)s? (will )?(must|need to|have to) pay|"
    r"purchase (your own )?(equipment|starter|kit|training)|(send|wire|transfer) (money|funds|payment)|western union|gcash.{0,20}(fee|pay)",
    re.I,
)
UNPAID_RE = re.compile(
    r"\bunpaid (position|role|internship|work|trial|training|job|opportunity)|this (is|role is) (an )?unpaid|"
    r"\bvolunteer (position|role|opportunity|basis)|no (salary|pay|compensation)\b|equity[- ]only|commission[- ]only|"
    r"\bpay[- ]?to[- ]?play\b",
    re.I,
)
NEGATION_RE = re.compile(
    r"never|will not|won't|do not|don't|does not|doesn't|no fee|without (a )?fee|free of charge|scam|fraud|beware|"
    r"be aware|warning|legitimate|impersonat|not (be )?(ask|require|charge)|should not|shouldn't|unauthorized|phishing|"
    r"paid volunteer|volunteer time",
    re.I,
)


def _flag(rx: re.Pattern, text: str) -> bool:
    """True if rx matches somewhere that is not inside a negated or disclaimer sentence."""
    for m in rx.finditer(text):
        ctx = text[max(0, m.start() - 140): m.end() + 80]
        if not NEGATION_RE.search(ctx):
            return True
    return False


def _row(**kw) -> dict:
    text = kw.get("title", "") + " " + kw.get("blurb", "")
    kw["fee_flag"] = _flag(FEE_RE, text)
    kw["unpaid_flag"] = _flag(UNPAID_RE, text)
    kw["blurb"] = kw.get("blurb", "")[:400]
    kw.setdefault("setup", "WFH")
    kw.setdefault("salary_text", "")
    kw.setdefault("salary_min_php_month", None)
    d = _parse_date(kw.get("posted"))
    kw["posted"] = d.isoformat() if d else ""
    kw["url"] = re.sub(r"[?&]utm_[^&]*", "", kw.get("url", ""))
    kw.setdefault("tags", [])
    kw.setdefault("job_type", "")
    return kw


# ---------- sources ----------
async def _remotive(c: httpx.AsyncClient, q: str, fx: dict) -> list[dict]:
    r = await c.get("https://remotive.com/api/remote-jobs", params={"search": q, "limit": 100})
    out = []
    for j in r.json().get("jobs", []):
        loc = j.get("candidate_required_location", "")
        out.append(_row(
            source="remotive", title=j["title"], company=j["company_name"], url=j["url"],
            location=loc, eligible_ph=_eligible(loc), posted=j.get("publication_date", ""),
            salary_text=j.get("salary", ""), salary_min_php_month=_parse_salary_text(j.get("salary", ""), fx),
            tags=j.get("tags", []), job_type=j.get("job_type", ""), blurb=_strip(j.get("description", ""))[:4000],
        ))
    return out


async def _remoteok(c: httpx.AsyncClient, q: str, fx: dict) -> list[dict]:
    tag = re.sub(r"[^a-z0-9]+", "-", q.lower()).strip("-")
    data = []
    for params in ({"tag": tag}, {}):  # tag feed first, then the general feed (first keyword only)
        if not params and q != KEYWORD_ONCE.get("remoteok", q):
            continue
        r = await c.get("https://remoteok.com/api", params=params)
        data += r.json()[1:]
        await asyncio.sleep(0.3)
    out = []
    for j in data:
        loc = j.get("location", "")
        out.append(_row(
            source="remoteok", title=j.get("position", ""), company=j.get("company", ""),
            url=j.get("apply_url") or j.get("url", ""), location=loc, eligible_ph=_eligible(loc),
            posted=j.get("date", ""),
            salary_text=_salary_text(j.get("salary_min"), j.get("salary_max"), "USD", "year"),
            salary_min_php_month=_to_php(j.get("salary_min"), "USD", "year", fx),
            tags=j.get("tags", []), blurb=_strip(j.get("description", ""))[:4000],
        ))
    return out


_JOBICY_LOCKS: dict = {}  # one lock per event loop (the web app starts a new loop on every refresh)


async def _jobicy(c: httpx.AsyncClient, q: str, fx: dict) -> list[dict]:
    lock = _JOBICY_LOCKS.setdefault(id(asyncio.get_running_loop()), asyncio.Lock())
    async with lock:
        await asyncio.sleep(1.2)
        r = await c.get("https://jobicy.com/api/v2/remote-jobs", params={"count": 50, "tag": q.split()[0]})
        r.raise_for_status()
    out = []
    for j in r.json().get("jobs", []):
        loc = j.get("jobGeo", "")
        cur, per = j.get("salaryCurrency"), j.get("salaryPeriod")
        out.append(_row(
            source="jobicy", title=j.get("jobTitle", ""), company=j.get("companyName", ""), url=j.get("url", ""),
            location=loc, eligible_ph=_eligible(loc), posted=j.get("pubDate", ""),
            salary_text=_salary_text(j.get("salaryMin"), j.get("salaryMax"), cur, per),
            salary_min_php_month=_to_php(j.get("salaryMin"), cur, per, fx),
            tags=j.get("jobIndustry", []), job_type=str(j.get("jobType", "")),
            blurb=_strip(j.get("jobExcerpt", ""))[:4000],
        ))
    return out


async def _himalayas(c: httpx.AsyncClient, q: str, fx: dict) -> list[dict]:
    jobs_raw = []
    for page in (1, 2, 3):
        r = await c.get("https://himalayas.app/jobs/api/search", params={"q": q, "sort": "recent", "page": page})
        if r.status_code != 200:
            break
        batch = r.json().get("jobs", [])
        jobs_raw += batch
        if len(batch) < 20:
            break
    out = []
    for j in jobs_raw:
        restr = j.get("locationRestrictions") or []
        loc = ", ".join(restr) if restr else "Worldwide"
        cur, per = j.get("currency"), j.get("salaryPeriod")
        out.append(_row(
            source="himalayas", title=j.get("title", ""), company=j.get("companyName", ""),
            url=j.get("applicationLink") or j.get("guid", ""), location=loc, eligible_ph=_eligible(loc),
            posted=j.get("pubDate", ""),
            salary_text=_salary_text(j.get("minSalary"), j.get("maxSalary"), cur, per),
            salary_min_php_month=_to_php(j.get("minSalary"), cur, per, fx),
            tags=j.get("categories", []), job_type=j.get("employmentType", ""),
            blurb=_strip(j.get("excerpt", ""))[:4000],
        ))
    return out


def _rss_date(v: str) -> str:
    try:
        return datetime.strptime(v[:25], "%a, %d %b %Y %H:%M:%S").replace(tzinfo=timezone.utc).isoformat()
    except Exception:
        return ""


WWR_FEEDS = [
    "remote-back-end-programming-jobs", "remote-full-stack-programming-jobs",
    "remote-devops-sysadmin-jobs", "remote-front-end-programming-jobs",
]


async def _wwr(c: httpx.AsyncClient, q: str, fx: dict) -> list[dict]:
    out = []
    for feed in WWR_FEEDS:
        r = await c.get(f"https://weworkremotely.com/categories/{feed}.rss")
        for it in ET.fromstring(r.content).iter("item"):
            g = lambda t: (it.findtext(t) or "").strip()
            loc = g("region") or g("country")
            title = g("title")
            company, _, rest = title.partition(": ")
            out.append(_row(
                source="weworkremotely", title=rest or title, company=company if rest else "",
                url=g("link"), location=loc, eligible_ph=_eligible(loc),
                posted=_rss_date(g("pubDate")),
                tags=[g("category")], job_type=g("type"), blurb=_strip(g("description"))[:4000],
            ))
    return out


def _first(d: dict, *keys, default=""):
    for k in keys:
        if d.get(k) not in (None, "", []):
            return d[k]
    return default


async def _custom_feed(c: httpx.AsyncClient, feed: dict, q: str, fx: dict) -> list[dict]:
    """User-added source: an RSS/Atom feed or a JSON list of jobs (added from the web UI)."""
    name = re.sub(r"[^a-z0-9_-]", "", feed.get("name", "custom").lower()) or "custom"
    r = await c.get(feed["url"])
    r.raise_for_status()
    items: list[dict] = []
    ctype = r.headers.get("content-type", "")
    if "json" in ctype or r.text.lstrip()[:1] in "[{":
        data = r.json()
        if isinstance(data, dict):
            data = _first(data, "jobs", "data", "results", "items", "offers", default=[])
        for it in data if isinstance(data, list) else []:
            if not isinstance(it, dict):
                continue
            items.append(dict(
                title=str(_first(it, "title", "position", "name", "job_title")),
                url=str(_first(it, "url", "link", "apply_url", "job_url", "applicationLink")),
                company=str(_first(it, "company", "company_name", "employer", "companyName")),
                location=str(_first(it, "location", "candidate_required_location", "region", "jobGeo")),
                desc=str(_first(it, "description", "summary", "content", "jobExcerpt")),
                date=_first(it, "date", "pubDate", "published", "publication_date", "pubdate"),
                salary=str(_first(it, "salary", "salary_text", "compensation")),
            ))
    else:
        root = ET.fromstring(r.content)
        for it in list(root.iter("item")) + list(root.iter("{http://www.w3.org/2005/Atom}entry")):
            tx = lambda t: (it.findtext(t) or it.findtext("{http://www.w3.org/2005/Atom}" + t) or "").strip()
            link = tx("link")
            if not link:
                el = it.find("{http://www.w3.org/2005/Atom}link")
                link = el.get("href", "") if el is not None else ""
            items.append(dict(title=tx("title"), url=link, company=tx("author") or tx("company"), location=tx("location") or tx("region"),
                              desc=tx("description") or tx("summary") or tx("content"), date=tx("pubDate") or tx("published") or tx("updated"), salary=""))
    out = []
    for it in items:
        if not it["title"] or not it["url"].startswith("http"):
            continue
        company, title = it["company"], it["title"]
        if not company and ": " in title:
            company, _, title = title.partition(": ")
        out.append(_row(
            source=name, title=title, company=company, url=it["url"], location=it["location"],
            eligible_ph=_eligible(it["location"]) if it["location"] else True,
            posted=_rss_date(str(it["date"])) if it["date"] else "", salary_text=it["salary"],
            blurb=_strip(it["desc"])[:4000],
        ))
    return out


KEYWORD_ONCE: dict = {}
SOURCES = {"remotive": _remotive, "remoteok": _remoteok, "jobicy": _jobicy, "himalayas": _himalayas, "weworkremotely": _wwr}


# ---------- seen state ----------
def _load_seen() -> set[str]:
    try:
        return set(json.loads(SEEN.read_text()))
    except Exception:
        return set()


def _norm_url(u: str) -> str:
    return u.split("?")[0].rstrip("/").lower()


# "PHP 120,000" is pesos, not the language; strip peso amounts before keyword matching.
_CUR_PHP = re.compile(r"\bphp\s?[\d][\d,.]*\s?k?\b(\s?[-–to]+\s?[\d][\d,.]*\s?k?)?", re.I)


def _has(word: str, text: str) -> bool:
    """Whole-word match, so 'react' does not hit 'reaction' and 'java' does not hit 'javascript'."""
    return re.search(r"(?<![a-z0-9])" + re.escape(word) + r"(?![a-z0-9])", text) is not None


# ---------- tools ----------
@mcp.tool()
def get_profile() -> dict:
    """Return the candidate profile (skills, target roles, setup + salary preferences)."""
    return _profile()


@mcp.tool()
async def search_jobs(
    keywords: list[str],
    only_philippines_eligible: bool = True,
    include_seen: bool = False,
    max_results: int = 60,
) -> dict:
    """Search free remote-job sources (Remotive, RemoteOK, Jobicy, Himalayas, WeWorkRemotely).

    keywords: phrases such as ["laravel", "solution architect"]; a job matches if any phrase's
    words all appear in its title/tags/blurb. All results here are remote (setup = WFH).
    Returns normalized rows with real URLs, salary_text (may be empty) and an estimated
    salary_min_php_month (None when salary is not disclosed). Rows already returned by
    mark_seen are hidden unless include_seen=True.
    """
    fx = _profile()["fx_to_php"]
    cutoff = datetime.now(timezone.utc) - timedelta(days=MAX_AGE_DAYS)
    errors: dict[str, str] = {}
    rows: list[dict] = []

    async with httpx.AsyncClient(headers=UA, timeout=25, follow_redirects=True) as c:
        # Remotive/Jobicy/Himalayas take a query; run once per keyword. Others are fetched once.
        jobs = []
        st = _settings()
        off = set(st.get("disabled_sources", []))
        for feed in st.get("custom_feeds", []):
            if feed.get("url") and feed.get("name", "custom") not in off:
                jobs.append((feed.get("name", "custom"), _custom_feed(c, feed, keywords[0], fx)))
        for name, fn in SOURCES.items():
            if name in off:
                continue
            qs = keywords if name in ("remotive", "jobicy", "himalayas", "remoteok") else keywords[:1]
            if name == "remoteok":
                KEYWORD_ONCE["remoteok"] = keywords[0]
            for q in qs:
                jobs.append((name, fn(c, q, fx)))
        results = await asyncio.gather(*[j[1] for j in jobs], return_exceptions=True)
        for (name, _), res in zip(jobs, results):
            if isinstance(res, Exception):
                errors[name] = f"{type(res).__name__}: {res}"
            else:
                rows.extend(res)

    phrases = [[w for w in k.lower().split()] for k in keywords]
    seen = set() if include_seen else _load_seen()
    out, dedup = [], set()
    for j in rows:
        key = _norm_url(j["url"])
        if not j["url"] or key in dedup or key in seen:
            continue
        if only_philippines_eligible and (not j["eligible_ph"] or re.search(r"\b\w+ only\b", j["title"], re.I)):
            continue
        d = _parse_date(j["posted"])
        if d and d < cutoff:
            continue
        hay = _CUR_PHP.sub(" ", " ".join([j["title"], " ".join(map(str, j["tags"])), j["blurb"]]).lower())
        title = j["title"].lower()
        if not any(all(_has(w, hay) for w in p) for p in phrases):
            continue
        j["title_match"] = any(all(_has(w, title) for w in p) for p in phrases)
        dedup.add(key)
        out.append(j)

    out.sort(key=lambda j: j["posted"], reverse=True)
    out.sort(key=lambda j: j["title_match"], reverse=True)  # stable: title matches first, newest first
    return {"count": len(out[:max_results]), "total_matched": len(out), "source_errors": errors, "jobs": out[:max_results]}


@mcp.tool()
async def check_urls(urls: list[str]) -> dict:
    """Check whether job URLs still resolve. Returns {url: 'alive'|'dead'|'unknown'}.
    403/429 (bot blocking) is reported as 'unknown', not dead."""
    async with httpx.AsyncClient(headers=UA, timeout=15, follow_redirects=True) as c:
        async def one(u: str):
            try:
                r = await c.get(u)
                if r.status_code in (403, 429):
                    return u, "unknown"
                return u, "alive" if r.status_code < 400 else "dead"
            except Exception:
                return u, "unknown"
        return dict(await asyncio.gather(*[one(u) for u in urls]))


@mcp.tool()
def mark_seen(urls: list[str]) -> dict:
    """Remember URLs that were already shown so later searches only return new jobs."""
    seen = _load_seen() | {_norm_url(u) for u in urls}
    SEEN.parent.mkdir(exist_ok=True)
    SEEN.write_text(json.dumps(sorted(seen), indent=0))
    return {"seen_total": len(seen)}


if __name__ == "__main__":
    mcp.run()
