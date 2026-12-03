"""Web UI for the job hunter. Run: python3 web/app.py  ->  http://localhost:8765"""
import asyncio, json, re, sys, time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))
import job_server as js  # noqa: E402

PROFILE = js._profile()
SETTINGS = js.SETTINGS
HIDDEN = ROOT / "data" / "hidden.json"
BLOCKED = ROOT / "data" / "blocked_sources.json"
APPLIED = ROOT / "data" / "applied.json"   # {normalized_url: "YYYY-MM-DD"}
CACHE: dict = {}


def load_applied():
    try:
        return json.loads(APPLIED.read_text())
    except Exception:
        return {}



def load_blocked():
    try:
        return set(json.loads(BLOCKED.read_text()))
    except Exception:
        return set()



def load_hidden():
    try:
        return set(json.loads(HIDDEN.read_text()))
    except Exception:
        return set()


def save_hidden(h):
    HIDDEN.parent.mkdir(exist_ok=True)
    HIDDEN.write_text(json.dumps(sorted(h)))

TTL = 300
FOCUS: set = set()
SKILLS: list = []


def apply_settings():
    """Re-read profile.json + data/settings.json (target roles, keywords, salary floor) into the live profile."""
    global FOCUS, SKILLS
    PROFILE.clear()
    PROFILE.update(js._profile())
    FOCUS = {s.lower() for s in PROFILE.get("focus_skills", [])}
    SKILLS = sorted({s.lower() for g in PROFILE["skills"].values() for s in g if len(s) > 2} | FOCUS)
    CACHE.clear()


apply_settings()

BUILTIN = list(js.SOURCES)


def _public_http(url: str) -> bool:
    """Only plain http(s) URLs to public hosts (a custom feed must not point at this machine or the LAN)."""
    import ipaddress, socket
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        return False
    try:
        for fam, _, _, _, addr in socket.getaddrinfo(u.hostname, None):
            ip = ipaddress.ip_address(addr[0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                return False
    except OSError:
        return False
    return True


def settings_view():
    st = js._settings()
    ext = sorted(f.stem for f in EXT_DIR.glob("*.json")) if EXT_DIR.exists() else []
    return {
        "target_roles": PROFILE["target_roles"],
        "keywords": [k for s in PROFILE["search_keyword_sets"] for k in s],
        "salary_floor_php": PROFILE["preferences"]["accept_hybrid_onsite_if_salary_php_per_month_at_least"],
        "custom_feeds": st.get("custom_feeds", []),
        "disabled_sources": st.get("disabled_sources", []),
        "builtin_sources": BUILTIN,
        "snapshot_sources": ext,
    }


def save_settings(body):
    kw = [re.sub(r"\s+", " ", str(k)).strip().lower() for k in body.get("keywords", [])]
    kw = list(dict.fromkeys(k for k in kw if 0 < len(k) <= 40))
    roles = [str(r).strip()[:80] for r in body.get("target_roles", []) if str(r).strip()]
    feeds, errs = [], []
    for f in body.get("custom_feeds", []):
        name = re.sub(r"[^a-z0-9_-]", "", str(f.get("name", "")).lower())[:30]
        url = str(f.get("url", "")).strip()
        if not name or name in BUILTIN:
            errs.append(f"feed name '{f.get('name','')}' is empty or reserved"); continue
        if not _public_http(url):
            errs.append(f"{name}: URL must be a public http(s) address"); continue
        feeds.append({"name": name, "url": url})
    if errs:
        return None, errs
    st = {
        "target_roles": roles, "keywords": kw,
        "salary_floor_php": max(0, int(body.get("salary_floor_php") or 0)),
        "custom_feeds": feeds,
        "disabled_sources": [str(x) for x in body.get("disabled_sources", [])],
    }
    SETTINGS.parent.mkdir(exist_ok=True)
    SETTINGS.write_text(json.dumps(st, indent=1))
    apply_settings()
    return settings_view(), []


def score(j):
    hay = " ".join([j["title"], " ".join(map(str, j["tags"])), j["blurb"]]).lower()
    hits = [s for s in SKILLS if re.search(r"(?<!\w)" + re.escape(s) + r"(?!\w)", hay)]
    t = j["title"].lower()
    for f in PROFILE.get("focus_keywords", []):
        if re.search(r"(?<!\w)" + re.escape(f), t):
            hits = [f] + [h for h in hits if h != f]
            title_boost = 25
            break
    else:
        title_boost = 0
    pts = title_boost + min(len(hits), 4) * 8 + (35 if j.get("title_match") else 0) + (10 if "senior" in t or "lead" in t or "architect" in t else 0)
    if not j.get("title_match") and not title_boost:
        pts = min(pts, 45)
    if (j.get("salary_min_php_month") or 0) >= PROFILE["preferences"]["accept_hybrid_onsite_if_salary_php_per_month_at_least"]:
        pts += 10
    hits.sort(key=lambda h: h not in FOCUS)
    return min(pts, 100), hits[:6]


EXT_DIR = ROOT / "data" / "external"
PESO = re.compile(r"(?:₱|php\s?)\s?([\d][\d,.]*)\s?(k)?", re.I)


def _ago(s):
    m = re.match(r"\s*(\d+)\s*(h|d|w|mo|m)\b", (s or "").lower())
    if not m:
        return ""
    n, u = int(m.group(1)), m.group(2)
    secs = n * {"h": 3600, "d": 86400, "w": 604800, "mo": 2592000, "m": 2592000}[u]
    return datetime.fromtimestamp(time.time() - secs, tz=timezone.utc).isoformat()


def _php_month(text, fx):
    """Monthly PHP minimum from text like '₱50,000 per month', '₱320 – ₱350 per hour', 'Up to PHP180K'."""
    t = text or ""
    m = PESO.search(t)
    if m:
        v = float(m.group(1).replace(",", ""))
        if m.group(2):
            v *= 1000
        low = t.lower()
        if "hour" in low or "/hr" in low:
            v *= 160
        elif "year" in low or "annum" in low:
            v /= 12
        return int(v)
    return js._parse_salary_text(t, fx)


def load_external():
    rows = []
    fx = PROFILE["fx_to_php"]
    floor = PROFILE["preferences"]["accept_hybrid_onsite_if_salary_php_per_month_at_least"]
    for f in sorted(EXT_DIR.glob("*.json")) if EXT_DIR.exists() else []:
        try:
            src = f.stem
            for e in json.loads(f.read_text()):
                setup = {"remote": "WFH", "hybrid": "Hybrid", "on-site": "On-site", "onsite": "On-site"}.get((e.get("setup") or "").lower(), "Unknown")
                sal = e.get("salary", "")
                pmin = _php_month(sal, fx)
                blurb = (e.get("snippet") or "")[:400]
                j = js._row(source=src, title=e["title"], company=e.get("company", ""), url=e["url"],
                            location=e.get("location", ""), eligible_ph=True, setup=setup,
                            posted=_ago(e.get("posted", "")) or e.get("posted", ""), salary_text=sal,
                            salary_min_php_month=pmin, tags=[], blurb=blurb, job_type=e.get("type", ""))
                rows.append(j)
        except Exception:
            continue
    return rows


FIRST_SEEN = ROOT / "data" / "first_seen.json"


def stamp_first_seen(jobs):
    """Remember when each job first appeared, so NEW survives page reloads. The very first run is baseline (0)."""
    try:
        seen = json.loads(FIRST_SEEN.read_text())
        baseline = False
    except Exception:
        seen, baseline = {}, True
    now = time.time()
    for j in jobs:
        k = js._norm_url(j["url"])
        if k not in seen:
            seen[k] = 0 if baseline else now
        j["first_seen"] = seen[k]
    FIRST_SEEN.parent.mkdir(exist_ok=True)
    FIRST_SEEN.write_text(json.dumps(seen))


def fetch(role_idx):
    key = role_idx
    if key in CACHE and time.time() - CACHE[key][0] < TTL:
        return CACHE[key][1]
    sets = PROFILE["search_keyword_sets"]
    want = None if role_idx is None else {int(x) for x in role_idx.split(",")}
    kws = [k for i, s in enumerate(sets) if want is None or i in want for k in s]
    r = asyncio.run(js.search_jobs(kws, include_seen=True, max_results=300))
    keep = []
    for j in r["jobs"]:
        tags = " ".join(map(str, j["tags"])).lower()
        focus_tag = any(re.search(r"(?<![a-z0-9])" + re.escape(f) + r"(?![a-z0-9])", tags) for f in FOCUS)
        if j.get("title_match") or focus_tag:
            keep.append(j)
    names = [s[0] for s in PROFILE["search_keyword_sets"]]
    floor = PROFILE["preferences"]["accept_hybrid_onsite_if_salary_php_per_month_at_least"]
    have = {js._norm_url(j["url"]) for j in keep}
    for j in load_external():
        k = js._norm_url(j["url"])
        txt = js._CUR_PHP.sub(" ", (j["title"] + " " + j["blurb"]).lower())
        if k in have or not any(js._has(n, txt) for n in names):
            continue  # duplicate, or not about the target stack
        if j["setup"] in ("Hybrid", "On-site", "Unknown") and (j["salary_min_php_month"] or 0) < floor:
            continue  # user rule: hybrid/on-site only with disclosed salary >= floor
        j["title_match"] = any(js._has(n, j["title"].lower()) for n in names)
        have.add(k)
        keep.append(j)
    keep.sort(key=lambda j: j["posted"] or "", reverse=True)
    for j in keep:
        hay = js._CUR_PHP.sub(" ", " ".join([j["title"], " ".join(map(str, j["tags"])), j["blurb"]]).lower())
        j["focus"] = [n for n in names if js._has(n, hay)]
    r["jobs"] = keep
    r["count"] = len(keep)
    for j in r["jobs"]:
        j["fit"], j["matched_skills"] = score(j)
        j.pop("blurb", None)
    r["jobs"].sort(key=lambda j: j["fit"], reverse=True)
    stamp_first_seen(r["jobs"])
    r["fetched_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    CACHE[key] = (time.time(), r)
    return r


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def send(self, code, body, ctype):
        b = body if isinstance(body, bytes) else body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self):
        u = urlparse(self.path)
        if u.path == "/api/ingest":
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}")
            src = re.sub(r"[^a-z0-9_-]", "", str(body.get("source", "")).lower())
            jobs = [j for j in body.get("jobs", []) if j.get("title") and str(j.get("url", "")).startswith("http")]
            EXT_DIR.mkdir(parents=True, exist_ok=True)
            (EXT_DIR / f"{src}.json").write_text(json.dumps(jobs))
            CACHE.clear()
            return self.send(200, json.dumps({"saved": len(jobs), "source": src}), "application/json")
        if u.path == "/api/settings":
            n = int(self.headers.get("Content-Length") or 0)
            res, errs = save_settings(json.loads(self.rfile.read(n) or b"{}"))
            return self.send(400 if errs else 200, json.dumps({"errors": errs} if errs else res), "application/json")
        if u.path in ("/api/apply", "/api/unapply"):
            n = int(self.headers.get("Content-Length") or 0)
            key = js._norm_url(json.loads(self.rfile.read(n) or b"{}").get("url", ""))
            d = load_applied()
            if key and u.path == "/api/apply":
                d[key] = time.strftime("%Y-%m-%d")
            elif u.path == "/api/unapply":
                d.pop(key, None)
            APPLIED.parent.mkdir(exist_ok=True)
            APPLIED.write_text(json.dumps(d))
            return self.send(200, json.dumps(d), "application/json")
        if u.path in ("/api/block_source", "/api/unblock_source"):
            n = int(self.headers.get("Content-Length") or 0)
            src = str(json.loads(self.rfile.read(n) or b"{}").get("source", "")).lower()
            b = load_blocked()
            b.add(src) if u.path == "/api/block_source" else b.discard(src)
            BLOCKED.parent.mkdir(exist_ok=True)
            BLOCKED.write_text(json.dumps(sorted(b)))
            return self.send(200, json.dumps(sorted(b)), "application/json")
        if u.path not in ("/api/hide", "/api/unhide", "/api/unhide_all"):
            return self.send(404, "not found", "text/plain")
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        h = load_hidden()
        key = js._norm_url(body.get("url", ""))
        if u.path == "/api/hide" and key:
            h.add(key)
        elif u.path == "/api/unhide":
            h.discard(key)
        elif u.path == "/api/unhide_all":
            h = set()
        save_hidden(h)
        self.send(200, json.dumps(sorted(h)), "application/json")

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/api/jobs":
            q = parse_qs(u.query)
            try:
                role = q["role"][0] if "role" in q else None
                if q.get("refresh"):
                    CACHE.clear()
                self.send(200, json.dumps(fetch(role)), "application/json")
            except Exception as e:
                self.send(500, json.dumps({"error": str(e)}), "application/json")
        elif u.path == "/api/applied":
            self.send(200, json.dumps(load_applied()), "application/json")
        elif u.path == "/api/blocked":
            self.send(200, json.dumps(sorted(load_blocked())), "application/json")
        elif u.path == "/api/hidden":
            self.send(200, json.dumps(sorted(load_hidden())), "application/json")
        elif u.path == "/api/settings":
            self.send(200, json.dumps(settings_view()), "application/json")
        elif u.path == "/api/profile":
            self.send(200, json.dumps({"roles": PROFILE["target_roles"], "sets": PROFILE["search_keyword_sets"]}), "application/json")
        elif u.path in ("/", "/index.html"):
            self.send(200, (ROOT / "web" / "index.html").read_text(), "text/html; charset=utf-8")
        else:
            self.send(404, "not found", "text/plain")


if __name__ == "__main__":
    print("Job Hunter on http://localhost:8765")
    ThreadingHTTPServer(("127.0.0.1", 8765), H).serve_forever()
