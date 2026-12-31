#!/usr/bin/env python3
"""Internship Radar: fetch listings, filter and score them against config.yaml,
write site/jobs.json. Job descriptions are used for scoring only and are never published."""
import hashlib, html, json, os, re, sys, time
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from functools import lru_cache
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import requests
import yaml

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "site" / "jobs.json"
UA = {"User-Agent": "internship-radar (personal job board)"}
TAGS = re.compile(r"<[^>]+>")
LD = re.compile(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', re.S | re.I)
BASE = {"strong": 100, "stretch": 50, "adjacent": 0}
PAUSE = 0.2     # seconds between requests
WD_PAUSE = 1.5  # Workday is stricter: seconds between its pages
RL = {"workday": 0}  # consecutive Workday boards that were rate limited this run
WD_COOLDOWN = {}  # host -> earliest time to request again
WD_NEXT_REQUEST = {}  # host -> earliest monotonic time for the next request
BOARDS = [
    ("greenhouse", re.compile(r"https?://(?:job-boards|boards)\.greenhouse\.io/(?!embed)([\w-]+)", re.I)),
    ("lever", re.compile(r"https?://jobs\.lever\.co/([\w.-]+)", re.I)),
    ("ashby", re.compile(r"https?://jobs\.ashbyhq\.com/([\w.-]+)", re.I)),
    ("smartrecruiters", re.compile(r"https?://(?:jobs|careers)\.smartrecruiters\.com/([\w.-]+)", re.I)),
]
WD = re.compile(r"https?://([\w-]+\.wd\d+\.myworkdayjobs\.com)/(?:[a-z]{2}-[A-Z]{2}/)?([\w%-]+)/", re.I)


@lru_cache(maxsize=None)
def rx(pattern):
    return re.compile(pattern, re.I)


def labels(patterns, text):
    return [k for k, p in patterns.items() if rx(p).search(text)]


def safe_err(e):
    msg = f"{type(e).__name__}: {e}"[:200]
    msg = re.sub(r"(app_id|app_key)=[^&\s'\"]+", r"\1=***", msg)
    for k in ("ADZUNA_APP_ID", "ADZUNA_APP_KEY"):
        if os.environ.get(k):
            msg = msg.replace(os.environ[k], "***")
    return msg


def get_json(url, params=None, headers=None, body=None, tries=3):
    err, hdr = None, {**UA, **(headers or {})}
    for attempt in range(tries):
        try:
            if body is None:
                r = requests.get(url, params=params, headers=hdr, timeout=45)
            else:
                r = requests.post(url, json=body, headers=hdr, timeout=45)
            if r.status_code == 404:
                raise LookupError("404 not found (check the token or URL in config.yaml)")
            if r.status_code == 429:   # told to slow down: wait as long as the server asks (max 60s), then retry
                ra = str(r.headers.get("Retry-After", ""))
                err = requests.HTTPError(f"429 Too Many Requests for url: {url}", response=r)
                if attempt < tries - 1:
                    if ra.isdigit():
                        wait = int(ra)
                    elif ra:
                        try:
                            wait = max(0, int((parsedate_to_datetime(ra) - datetime.now(timezone.utc)).total_seconds()))
                        except (TypeError, ValueError, OverflowError):
                            wait = 10 * 2 ** attempt
                    else:
                        wait = 10 * 2 ** attempt
                    if wait > 60:
                        err = requests.HTTPError(f"429 Too Many Requests; retry deferred to next scheduled run (Retry-After {wait}s)", response=r)
                        break
                    time.sleep(wait)
                continue
            r.raise_for_status()
            return r.json()
        except LookupError:
            raise
        except Exception as e:
            err = e
            if attempt < tries - 1:
                time.sleep(2 * (attempt + 1))
    raise err


def is_transient(err):
    return bool(re.search(r"\b(429|5\d\d)\b|Timeout|ConnectionError|skipped", err or ""))


# ---------- text helpers ----------
def rich(s):
    """HTML (possibly entity-escaped) -> readable plain text that keeps paragraphs and bullets."""
    s = html.unescape(str(s or ""))
    s = re.sub(r"(?i)<li[^>]*>", "\n- ", s)
    s = re.sub(r"(?i)</(p|div|h[1-6]|ul|ol|tr)>|<br\s*/?>", "\n", s)
    s = html.unescape(TAGS.sub("", s))
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    s = re.sub(r" ?\n ?", "\n", s)
    return re.sub(r"\n{3,}", "\n\n", s).strip()


def collapse(s):
    return re.sub(r"\s+", " ", s).strip()


def clean(s):
    return collapse(rich(s))


def day(v):
    try:
        if isinstance(v, (int, float)):
            v = v / 1000 if v > 1e11 else v
            return datetime.fromtimestamp(v, timezone.utc).date().isoformat()
        v = str(v or "")[:10]
        return v if re.fullmatch(r"\d{4}-\d{2}-\d{2}", v) else ""
    except Exception:
        return ""


def seasons(text, body=False):
    found = set()
    pat = re.compile(r"(?:(summer|fall|autumn|winter|spring)\s+(20\d\d)|(20\d\d)\s+(summer|fall|autumn|spring|winter))", re.I)
    for m in pat.finditer(text or ""):
        season, year = (m.group(1), m.group(2)) if m.group(1) else (m.group(4), m.group(3))
        if body and not re.search(r"intern\w*|co-?op|term|session|program|cohort", (text or "")[m.end():m.end() + 60], re.I):
            continue
        found.add(f"{season.lower()} {year}")
    return found


def season_signals(text, posted="", body=False, year_hint=""):
    """Read season names and years, including combined terms such as Summer/Fall 2027."""
    text = str(text or "")
    text = re.sub(r"\b(summer|fall|autumn|spring|winter)\s*[/&]\s*(summer|fall|autumn|spring|winter)\s+(20\d\d)\b",
                  r"\1 \3/\2 \3", text, flags=re.I)
    pattern = r"(?:(20\d\d)\s+)?\b(summer|fall|autumn|spring|winter)\b(?:\s+(20\d\d))?"
    years = set(re.findall(r"\b20\d\d\b", text)) if not body else set()
    result = set()
    for m in re.finditer(pattern, text, re.I):
        if body and not re.search(r"intern\w*|co-?op|term|session|program|cohort",
                                  text[max(0, m.start() - 40):m.end() + 45], re.I):
            continue
        season = m.group(2).lower().replace("autumn", "fall")
        year = m.group(1) or m.group(3) or (next(iter(years)) if len(years) == 1 else "") or year_hint
        if not year and re.match(r"^20\d\d-\d\d", posted or ""):
            year = str(int(posted[:4]) + (1 if int(posted[5:7]) >= 7 else 0))
        result.add(f"{season} {year}".strip())
    return result


def job_seasons(j):
    title = j.get("title") or ""
    years = set(re.findall(r"\b20\d\d\b", title))
    title_year = next(iter(years)) if len(years) == 1 else ""
    found = season_signals(title, j.get("posted", ""))
    for term in j.get("terms") or []:
        value = f"{term} {title_year}" if title_year and not re.search(r"\b20\d\d\b", term) else term
        found |= season_signals(value, j.get("posted", ""))
    found |= season_signals((j.get("text") or "")[:3000], j.get("posted", ""), body=True, year_hint=title_year)
    return found | set(j.get("season_evidence") or [])


def allowed_seasons(cfg):
    return {x.lower().replace("autumn", "fall") for x in cfg["filters"]["terms"]}


def seasons_ok(j, cfg):
    allowed = allowed_seasons(cfg)
    without_year = {term.split()[0] for term in allowed}
    return all(term in allowed or term in without_year for term in job_seasons(j))


def _today():
    return datetime.now(timezone.utc).date()


def rel_day(s):
    """Workday's 'Posted 3 Days Ago' -> ISO date ('30+ days' is treated as 31)."""
    s = (s or "").lower()
    if "today" in s:
        n = 0
    elif "yesterday" in s:
        n = 1
    else:
        m = re.search(r"(\d+)(\+?)\s*days?", s)
        if not m:
            return ""
        n = int(m.group(1)) + (1 if m.group(2) else 0)
    return (_today() - timedelta(days=n)).isoformat()


def mk(source, company, title, url, locs, text="", posted="", jid="", category="",
       degrees=(), terms=(), intern=False, detail=None, ref=None):
    desc = rich(text)[:10000]
    return {
        "id": hashlib.sha1(f"{source}|{jid or url}".encode()).hexdigest()[:16],
        "source": source, "company": clean(company), "title": clean(title), "url": url or "",
        "locations": [clean(l) for l in locs if l and clean(l)],
        "desc": desc, "text": collapse(desc)[:8000], "posted": posted, "category": category or "",
        "degrees": list(degrees or []), "terms": list(terms or []), "intern": bool(intern), "detail": detail, "ref": ref,
    }


# ---------- sources ----------
def greenhouse(token, name):
    d = get_json(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs", {"content": "true"})
    for j in d.get("jobs", []):
        dept = ", ".join(x.get("name", "") for x in j.get("departments") or [])
        yield mk(f"greenhouse:{token}", name, j.get("title"), j.get("absolute_url"),
                 [(j.get("location") or {}).get("name")], j.get("content"),
                 day(j.get("first_published") or j.get("updated_at")), j.get("id"), dept,
                 ref={"kind": "greenhouse", "board": token, "jid": str(j.get("id"))})


def lever(slug, name):
    for j in get_json(f"https://api.lever.co/v0/postings/{slug}", {"mode": "json"}):
        c = j.get("categories") or {}
        lists = " ".join(f"<p>{l.get('text', '')}</p>{l.get('content', '')}" for l in j.get("lists") or [])
        text = f"{j.get('descriptionPlain') or ''}\n{lists}\n{j.get('additionalPlain') or ''}"
        yield mk(f"lever:{slug}", name, j.get("text"), j.get("applyUrl") or j.get("hostedUrl"),
                 c.get("allLocations") or [c.get("location")], text, day(j.get("createdAt")),
                 j.get("id"), c.get("team") or c.get("department"),
                 intern=(c.get("commitment") or "").lower().startswith("intern"),
                 ref={"kind": "lever", "board": slug, "jid": str(j.get("id"))})


def ashby(slug, name):
    for j in get_json(f"https://api.ashbyhq.com/posting-api/job-board/{slug}").get("jobs", []):
        if j.get("isListed") is False:
            continue
        sec = [s.get("location") if isinstance(s, dict) else s for s in j.get("secondaryLocations") or []]
        yield mk(f"ashby:{slug}", name, j.get("title"), j.get("applyUrl") or j.get("jobUrl"),
                 [j.get("location")] + sec, j.get("descriptionPlain") or j.get("descriptionHtml"),
                 day(j.get("publishedAt")), j.get("id"), j.get("department") or j.get("team"),
                 intern=(j.get("employmentType") == "Intern"))


def smartrecruiters(slug, name, max_pages=5):
    """Read a company's public SmartRecruiters Posting API, with bounded pagination."""
    offset, total, jobs = 0, None, []
    for _ in range(max_pages):
        d = get_json(f"https://api.smartrecruiters.com/v1/companies/{slug}/postings",
                     {"limit": 100, "offset": offset})
        rows = d.get("content", [])
        total = int(d.get("totalFound", 0))
        for j in rows:
            loc = j.get("location") or {}
            location = ", ".join(x for x in (loc.get("city"), loc.get("region"), loc.get("country")) if x)
            identifier = (j.get("company") or {}).get("name") or name
            url = f"https://jobs.smartrecruiters.com/{slug}/{j.get('id')}"
            yield mk(f"smartrecruiters:{slug}", identifier, j.get("name"), url, [location],
                     "", day(j.get("releasedDate")), j.get("id"),
                     (j.get("department") or {}).get("label", ""),
                     intern="intern" in ((j.get("typeOfEmployment") or {}).get("label", "").lower()) or "co-op" in ((j.get("typeOfEmployment") or {}).get("label", "").lower()),
                     detail={"kind": "smartrecruiters", "api": f"https://api.smartrecruiters.com/v1/companies/{slug}/postings/{j.get('id')}"})
        offset += len(rows)
        if not rows or offset >= total:
            break
        time.sleep(PAUSE)


def usajobs(queries, api_key, email, max_pages=3):
    """Use USAJOBS' registered Search API for open public federal opportunities."""
    headers = {"Host": "data.usajobs.gov", "User-Agent": email, "Authorization-Key": api_key}
    jobs = []
    for q in queries:
        for page in range(1, max_pages + 1):
            data = get_json("https://data.usajobs.gov/api/Search",
                            {"Keyword": q, "DatePosted": 60, "ResultsPerPage": 100,
                             "Page": page, "Fields": "Full"}, headers=headers)
            result = data.get("SearchResult") or {}
            rows = result.get("SearchResultItems") or []
            for row in rows:
                j = row.get("MatchedObjectDescriptor") or {}
                details = ((j.get("UserArea") or {}).get("Details") or {})
                text = " ".join(str(details.get(k) or "") for k in ("JobSummary", "MajorDuties", "Education", "Requirements"))
                locations = [j.get("PositionLocationDisplay") or ""]
                url = j.get("PositionURI")
                jobs.append(mk("usajobs", j.get("OrganizationName"), j.get("PositionTitle"), url,
                               locations, text, day(j.get("PublicationStartDate")), j.get("MatchedObjectId"),
                               j.get("DepartmentName"), intern=True))
            if page >= int(((result.get("UserArea") or {}).get("NumberOfPages")) or 1) or not rows:
                break
            time.sleep(1)
        time.sleep(1)
    return jobs


def workday_json(host, url, **kwargs):
    if WD_COOLDOWN.get(host, 0) > time.time():
        raise RuntimeError("skipped: Workday cooldown is active")
    wait = WD_NEXT_REQUEST.get(host, 0) - time.monotonic()
    if wait > 0:
        time.sleep(wait)
    try:
        return get_json(url, tries=1, **kwargs)
    except requests.HTTPError as e:
        if e.response is not None and e.response.status_code == 429:
            ra = str(e.response.headers.get("Retry-After", ""))
            wait = 0
            if ra.isdigit():
                wait = int(ra)
            elif ra:
                try:
                    wait = max(0, (parsedate_to_datetime(ra) - datetime.now(timezone.utc)).total_seconds())
                except (TypeError, ValueError, OverflowError):
                    pass
            WD_COOLDOWN[host] = time.time() + max(wait, WD_COOLDOWN_SECONDS)
        raise
    finally:
        WD_NEXT_REQUEST[host] = time.monotonic() + WD_PAUSE


WD_COOLDOWN_SECONDS = 24 * 3600


def workday(host, site, name, queries=("intern", "co-op"), max_pages=4):
    """Returns (jobs, error). Pages already read are kept even if a later page is refused."""
    if RL["workday"] >= 3:
        raise RuntimeError("skipped: Workday is rate-limiting this run, will retry next run")
    tenant = host.split(".")[0]
    base = f"https://{host}/wday/cxs/{tenant}/{site}"
    jobs, seen, err = [], set(), None
    try:
        for q in queries:
            for page in range(max_pages):
                d = workday_json(host, f"{base}/jobs", body={"appliedFacets": {}, "limit": 20, "offset": page * 20, "searchText": q})
                posts = d.get("jobPostings") or []
                for p in posts:
                    path = p.get("externalPath")
                    if not path or path in seen:
                        continue
                    seen.add(path)
                    jobs.append(mk(f"workday:{tenant}/{site}", name, p.get("title"), f"https://{host}/{site}{path}",
                                   [p.get("locationsText")], "", rel_day(p.get("postedOn")), path,
                                   detail={"kind": "workday", "api": f"{base}{path}"}))
                if len(posts) < 20:
                    break
        RL["workday"] = 0
    except Exception as e:
        if "429" in str(e):
            RL["workday"] += 1
        if not jobs:
            raise
        err = "partial results kept; " + safe_err(e)
    return jobs, err


def simplify(urls):
    last = None
    for u in urls:
        try:
            data = get_json(u)
            break
        except Exception as e:
            last = e
    else:
        raise last
    for l in data:
        if not l.get("active", True) or not l.get("is_visible", True):
            continue
        yield mk("simplify", l.get("company_name"), l.get("title"), l.get("url"),
                 l.get("locations") or [], "", day(l.get("date_posted")), l.get("id"),
                 l.get("category"), l.get("degrees"), l.get("terms"), intern=True, detail={"kind": "html"})


def vansh_internships():
    """Read the MIT licensed community feed without following its short links."""
    rows = get_json("https://raw.githubusercontent.com/vanshb03/Summer2027-Internships/dev/.github/scripts/listings.json")
    for j in rows:
        if not j.get("active", True) or not j.get("is_visible", True):
            continue
        yield mk("vanshb03", j.get("company_name"), j.get("title"), j.get("url"),
                 j.get("locations") or [], posted=day(j.get("date_posted")), jid=j.get("id"),
                 terms=[j["season"]] if j.get("season") else [], intern=True)


def remoteok():
    """Remote OK requires a visible source name and a followed link to each original post."""
    rows = get_json("https://remoteok.com/api", tries=1)
    for j in rows:
        if not j.get("position") or not (j.get("url") or "").lower().startswith("https://remoteok.com/remote-jobs/"):
            continue
        yield mk("remoteok", j.get("company"), j.get("position"), j.get("url"),
                 [j.get("location")], j.get("description"), day(j.get("epoch")), j.get("id"),
                 ", ".join(j.get("tags") or []))


def himalayas(queries, pages=2, max_checks=30, api_key=""):
    """Search the public API and check matching jobs individually before publishing."""
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    jobs, seen, checks = [], set(), 0
    try:
        for q in queries:
            for page in range(1, pages + 1):
                data = get_json("https://himalayas.app/jobs/api/search",
                                {"q": q, "country": "US", "page": page, "limit": 20}, headers=headers, tries=1)
                rows = data.get("jobs") or []
                for j in rows:
                    guid, link = j.get("guid") or "", j.get("applicationLink") or ""
                    if not guid or guid in seen or not re.search(r"intern|co-?op", j.get("title") or "", re.I):
                        continue
                    seen.add(guid)
                    parts = urlsplit(guid)
                    path = re.fullmatch(r"/companies/([\w-]+)/jobs/([\w-]+)/?", parts.path)
                    if parts.hostname != "himalayas.app" or not path or not link.startswith("https://himalayas.app/"):
                        continue
                    if checks >= max_checks:
                        return jobs, None
                    checks += 1
                    time.sleep(1.5)
                    try:
                        detail = get_json(f"https://himalayas.app/jobs/api/companies/{path[1]}/jobs/{path[2]}",
                                          headers=headers, tries=1).get("job") or {}
                    except LookupError:
                        continue
                    except requests.HTTPError as e:
                        if e.response is not None and e.response.status_code == 410:
                            continue
                        raise
                    if not detail:
                        continue
                    j = detail
                    if isinstance(j.get("expiryDate"), (int, float)) and j["expiryDate"] < time.time():
                        continue
                    jobs.append(mk("himalayas", j.get("companyName"), j.get("title"), link,
                                   j.get("locationRestrictions") or ["Remote"], j.get("description"),
                                   day(j.get("pubDate")), guid, ", ".join(j.get("categories") or []),
                                   intern=j.get("employmentType") == "Intern"))
                if not rows:
                    break
                time.sleep(1.5)
    except Exception as e:
        return jobs, safe_err(e)
    return jobs, None


def adzuna(queries, app_id, app_key):
    jobs, errs = [], []
    for q in queries:
        for page in (1, 2):
            try:
                d = get_json(f"https://api.adzuna.com/v1/api/jobs/us/search/{page}",
                             {"app_id": app_id, "app_key": app_key, "what": q, "results_per_page": 50,
                              "max_days_old": 30, "sort_by": "date"})
                for r in d.get("results", []):
                    jobs.append(mk("adzuna", (r.get("company") or {}).get("display_name"), r.get("title"),
                                   r.get("redirect_url"), [(r.get("location") or {}).get("display_name")],
                                   r.get("description"), day(r.get("created")), r.get("id"),
                                   detail={"kind": "html"}))
            except Exception as e:
                errs.append(f"{q}: {safe_err(e)}")
                break
    return jobs, "; ".join(errs[:3]) or None


def arbeitnow(pages=3):
    """Read Arbeitnow's published job-board API (no page scraping)."""
    for page in range(1, pages + 1):
        data = get_json("https://www.arbeitnow.com/api/job-board-api", {"page": page})
        rows = data.get("data", [])
        for j in rows:
            yield mk("arbeitnow", j.get("company_name"), j.get("title"), j.get("url"),
                     [j.get("location")], j.get("description"), day(j.get("created_at")),
                     j.get("slug") or j.get("url"), ", ".join(j.get("tags") or []),
                     intern=any(re.search(r"intern|co-?op", x, re.I) for x in (j.get("job_types") or [])))
        if not data.get("links", {}).get("next"):
            break


def remotive():
    """Read Remotive's public API, which asks consumers to poll no more than 4x/day."""
    data = get_json("https://remotive.com/api/remote-jobs")
    for j in data.get("jobs", []):
        yield mk("remotive", j.get("company_name"), j.get("title"), j.get("url"),
                 [j.get("candidate_required_location")], j.get("description"), day(j.get("publication_date")),
                 j.get("id"), j.get("category"), intern="intern" in (j.get("job_type") or "").lower())


def jobicy(max_pages=5):
    """Read Jobicy's public remote-jobs API at the documented twice-daily cadence."""
    seen = set()
    for filter_ in ({"type": "internship"}, {"tag": "co-op"}):
        cursor = None
        for _ in range(max_pages):
            params = {"count": 100, "order": "newest", **filter_}
            if cursor:
                params["cursor"] = cursor
            data = get_json("https://jobicy.com/api/jobs", params)
            for j in data.get("jobs", []):
                jid = str(j.get("id") or j.get("url"))
                if jid in seen:
                    continue
                seen.add(jid)
                yield mk("jobicy", j.get("companyName"), j.get("jobTitle"), j.get("url"),
                         [j.get("jobGeo")], j.get("jobDescription"), day(j.get("pubDate")),
                         jid, ", ".join(j.get("jobIndustry") or []),
                         intern=filter_.get("type") == "internship" or filter_.get("tag") == "co-op")
            cursor = data.get("nextCursor")
            if not cursor:
                break


FETCH = {"greenhouse": greenhouse, "lever": lever, "ashby": ashby, "smartrecruiters": smartrecruiters}


def tasks(cfg, env, prior_sources=()):
    s = cfg["sources"]
    if s.get("simplify"):
        yield "simplify", lambda: simplify(s["simplify_urls"])
    if s.get("vansh_internships"):
        yield "vanshb03", vansh_internships
    if s.get("remoteok"):
        yield "remoteok", remoteok
    if s.get("himalayas"):
        yield "himalayas", lambda: himalayas(s.get("himalayas_queries", ["hardware", "electrical", "FPGA", "ASIC", "semiconductor", "embedded"]),
                                              s.get("himalayas_pages", 2), s.get("himalayas_max_checks", 30),
                                              env.get("HIMALAYAS_API_KEY", ""))
    for kind, fn in FETCH.items():
        for slug, name in (s.get(kind) or {}).items():
            yield f"{kind}:{slug}", (lambda fn=fn, slug=slug, name=name: fn(slug, name))
    workday_items = list((s.get("workday") or {}).items()) if s.get("workday_enabled", False) else []
    prior = {p["key"]: p for p in prior_sources}
    now = time.time()
    workday_items = [(name, w) for name, w in workday_items
                     if prior.get(f"workday:{w['host'].split('.')[0]}/{w['site']}", {}).get("retry_at", 0) <= now]
    workday_items.sort(key=lambda item: prior.get(
        f"workday:{item[1]['host'].split('.')[0]}/{item[1]['site']}", {}).get("checked_at", 0))
    workday_items = workday_items[:max(1, int(s.get("workday_max_boards_per_run", 2)))]
    for name, w in workday_items:
        queries = tuple(s.get("workday_queries", ["intern", "co-op"]))
        pages = int(s.get("workday_max_pages", 4))
        yield f"workday:{w['host'].split('.')[0]}/{w['site']}", (lambda w=w, name=name, queries=queries, pages=pages: workday(w["host"], w["site"], name, queries, pages))
    aid, key = env.get("ADZUNA_APP_ID"), env.get("ADZUNA_APP_KEY")
    if aid and key and s.get("adzuna_queries"):
        yield "adzuna", lambda: adzuna(s["adzuna_queries"], aid, key)
    if s.get("arbeitnow"):
        yield "arbeitnow", lambda: arbeitnow(s.get("arbeitnow_pages", 3))
    if s.get("remotive"):
        yield "remotive", remotive
    if s.get("jobicy"):
        yield "jobicy", lambda: jobicy(s.get("jobicy_max_pages", 5))
    key, email = env.get("USAJOBS_API_KEY"), env.get("USAJOBS_USER_AGENT")
    if key and email and s.get("usajobs_queries"):
        yield "usajobs", lambda: usajobs(s["usajobs_queries"], key, email)


def gather(it, raw, status, failed, deadline, auto=False):
    for key, fn in it:
        if time.time() > deadline:
            status.append({"key": key, "ok": False, "fetched": 0, "auto": auto, "transient": True,
                           "error": "skipped: run-time budget reached (will be retried next run)"})
            failed.append(key)
            continue
        try:
            res = fn()
            jobs, err = res if isinstance(res, tuple) else (list(res), None)
        except Exception as e:
            jobs, err = [], safe_err(e)
        raw += [j for j in jobs if j["url"] and j["title"]]
        status.append({"key": key, "ok": err is None, "fetched": len(jobs), "error": err, "auto": auto,
                       "transient": is_transient(err)})
        if err:
            failed.append(key)
        time.sleep(PAUSE)


# ---------- processing ----------
def norm_url(u):
    p = urlsplit(u)
    q = [(k, v) for k, v in parse_qsl(p.query) if not k.lower().startswith("utm_") and k.lower() not in ("ref", "source")]
    host = p.netloc.lower().replace("job-boards.", "boards.")
    return urlunsplit((p.scheme.lower(), host, p.path.rstrip("/").lower(), urlencode(q), "")).lower()


def dedupe(jobs):
    out, seen = [], set()
    for j in sorted(jobs, key=lambda j: -len(j["text"])):  # prefer records that have a description
        ks = {norm_url(j["url"]), f"{j['company']}|{j['title']}|{sorted(l.lower() for l in j['locations'])}".lower()}
        if ks & seen:
            continue
        seen |= ks
        out.append(j)
    return out


def software_excluded(title, cfg):
    f = cfg["filters"]
    return bool(rx(f.get("software_title", r"(?!)")).search(title)
                and not rx(f.get("hardware_title", r"(?!)")).search(title))


def keep(j, cfg):
    f, t = cfg["filters"], j["title"]
    if not (j["intern"] or rx(f["intern_title"]).search(t)) or rx(f["exclude_title"]).search(t):
        return False
    if software_excluded(t, cfg):
        return False
    if j["degrees"] and not any("bachelor" in d.lower() for d in j["degrees"]):
        return False
    if not seasons_ok(j, cfg):
        return False
    excl = r"\b(" + "|".join(re.escape(w) for w in f["exclude_locations"]) + r")\b"
    return not j["locations"] or any(not rx(excl).search(l) for l in j["locations"])


def score(j, cfg):
    s, t, body = cfg["scoring"], j["title"], j["text"]
    both = f"{t} {body}"
    st, sb, wb = labels(s["domain_strong"], t), labels(s["domain_strong"], body), labels(s["domain_weak"], body)
    rel = min(100, (55 + 10 * min(len(st) - 1, 2) if st else 0) + min(60, 8 * len(sb) + 3 * len(wb)))
    found = {k: v for k, v in s["skills"].items() if rx(v["re"]).search(both)}
    wh = sum(v.get("w", 1) for v in found.values() if v["have"])
    wm = sum(v.get("w", 1) for v in found.values() if not v["have"])
    core, stretch_t = bool(rx(s["core_title"]).search(t)), bool(rx(s["stretch_title"]).search(t))
    fit = wh / (wh + wm) if wh + wm else (0.7 if core else 0.4)
    if rel >= s["min_relevance"]:
        need = s["strong_fit_stretch_title"] if stretch_t else s["strong_fit"]
        tier = "strong" if fit >= need else "stretch"
    elif rx(s["adjacent_title"]).search(t):
        tier = "adjacent"
    else:
        return None
    tags = list(dict.fromkeys(st + sb + wb))[:8]
    return {"tier": tier, "rel": rel, "fit": round(fit, 2), "score": round(BASE[tier] + 0.3 * rel + 20 * fit, 1),
            "tags": tags, "have": [k for k, v in found.items() if v["have"]],
            "gaps": [k for k, v in found.items() if not v["have"]]}


def prefilter(raw, cfg, today, old, first_run, use_age=True):
    oldest = (date.fromisoformat(today) - timedelta(days=cfg["filters"].get("max_age_days", 30))).isoformat()
    items = []
    for j in dedupe(raw):
        if not keep(j, cfg):
            continue
        first = old.get(j["id"], {}).get("first_seen") or (j["posted"] if first_run and j["posted"] else today)
        if use_age and (j["posted"] or first) < oldest:
            continue
        sc = score(j, cfg)
        if sc:
            items.append({"j": j, "sc": sc, "first": first})
    return items


def discover(items, cfg, known):
    """Yield fetch tasks for company boards that relevant listings link to."""
    cnt, info = {}, {}
    for it in items:
        j = it["j"]
        for kind, pat in BOARDS:
            m = pat.match(j["url"])
            if m:
                key, info_ = f"{kind}:{m.group(1)}", (kind, (m.group(1), j["company"]))
                break
        else:
            m = WD.match(j["url"])
            if not m:
                continue
            kind = "workday"
            key = f"workday:{m.group(1).split('.')[0]}/{m.group(2)}"
            info_ = ("workday", (m.group(1), m.group(2), j["company"]))
        if it["sc"]["tier"] == "adjacent" and kind != "smartrecruiters":
            continue
        if key.lower() in known:
            continue
        cnt[key] = cnt.get(key, 0) + 1
        info[key] = info_
    for key in sorted(cnt, key=lambda k: -cnt[k])[:cfg["sources"].get("discover_max_boards", 100)]:
        kind, a = info[key]
        if kind == "workday" and not cfg["sources"].get("workday_enabled", False):
            continue
        if kind == "workday" and not cfg["sources"].get("workday_discovery_enabled", False):
            continue
        if kind == "workday":
            yield key, (lambda a=a: workday(*a))
        else:
            fn = smartrecruiters if kind == "smartrecruiters" else FETCH[kind]
            yield key, (lambda fn=fn, a=a: fn(*a))


def find_posting(o):
    if isinstance(o, list):
        for x in o:
            r = find_posting(x)
            if r:
                return r
    elif isinstance(o, dict):
        t = o.get("@type")
        if (t == "JobPosting" or (isinstance(t, list) and "JobPosting" in t)) and o.get("description"):
            return o["description"]
        for v in o.values():
            if isinstance(v, (list, dict)):
                r = find_posting(v)
                if r:
                    return r
    return ""


def page_description(page):
    for m in LD.findall(page):
        try:
            d = find_posting(json.loads(m))
        except ValueError:
            continue
        if d:
            return rich(d)[:10000]
    m = re.search(r'<meta[^>]+(?:property=["\']og:description["\']|name=["\']description["\'])[^>]+content=["\']([^"\']{200,})["\']', page, re.I)
    return rich(m.group(1)) if m else ""


def fetch_detail(j):
    d = j["detail"]
    if d["kind"] == "workday":
        if RL["workday"] >= 3:
            return ""
        host = urlsplit(d["api"]).netloc
        return rich((workday_json(host, d["api"]).get("jobPostingInfo") or {}).get("jobDescription"))[:10000]
    if d["kind"] == "smartrecruiters":
        post = get_json(d["api"])
        sections = ((post.get("jobAd") or {}).get("sections") or {})
        return rich("\n".join(str((v or {}).get("text") or "") for v in sections.values()))[:10000]
    r = requests.get(j["url"], headers=UA, timeout=15)
    if r.status_code != 200 or "html" not in r.headers.get("content-type", ""):
        return ""
    return page_description(r.text[:2_000_000])


SCORE_KEYS = ("tier", "rel", "fit", "score", "tags", "have", "gaps")


def enrich(items, old, cfg, today):
    """Read the posting page of listings that have no description, so they can be scored properly.
    Only the resulting score is kept (never the text): each record notes whether its page was read."""
    e = cfg.get("enrich", {})
    cap, stop = e.get("max_per_run", 80), time.time() + e.get("time_budget_seconds", 420)
    d = date.fromisoformat(today)
    retry = (d - timedelta(days=e.get("retry_days", 7))).isoformat()
    refresh = (d - timedelta(days=e.get("refresh_days", 14))).isoformat()
    n = 0
    for it in sorted(items, key=lambda i: -i["sc"]["score"]):
        j = it["j"]
        if j["text"] or not j["detail"]:
            continue
        if j["detail"]["kind"] == "html" and not e.get("allow_html", False):
            continue
        p = old.get(j["id"]) or {}
        if p.get("page") == "read":
            it["reuse"] = p
            j["season_evidence"] = p.get("season_evidence", [])
            if p.get("page_on", "") >= refresh:
                continue
        elif p.get("page") == "failed" and p.get("page_on", "") >= retry:
            it["page"], it["page_on"] = "failed", p["page_on"]
            continue
        if n >= cap or time.time() > stop:
            continue
        n += 1
        try:
            text = fetch_detail(j)
        except Exception:
            text = ""
        if text:
            j["desc"], j["text"] = text, collapse(text)[:8000]
            j.pop("season_evidence", None)
            it["page"], it["page_on"] = "read", today
            it.pop("reuse", None)
        elif "reuse" not in it:
            it["page"], it["page_on"] = "failed", today
        time.sleep(PAUSE)


def run(cfg, prev, env, today=None, prior_sources=()):
    global WD_COOLDOWN_SECONDS
    today = today or datetime.now(timezone.utc).date().isoformat()
    old, first_run = {p["id"]: p for p in prev}, not prev
    deadline = time.time() + cfg.get("max_runtime_minutes", 25) * 60
    RL["workday"] = 0
    WD_COOLDOWN_SECONDS = max(1, cfg["sources"].get("workday_cooldown_hours", 24)) * 3600
    WD_COOLDOWN.clear()
    WD_NEXT_REQUEST.clear()
    prior = {s["key"]: s for s in prior_sources}
    boards = {f"workday:{w['host'].split('.')[0]}/{w['site']}": w["host"]
              for w in (cfg["sources"].get("workday") or {}).values()}
    for key, host in boards.items():
        if key in prior and "429" in (prior[key].get("error") or "") and not prior[key].get("retry_at"):
            prior[key]["retry_at"] = time.time() + WD_COOLDOWN_SECONDS
        if prior.get(key, {}).get("retry_at", 0) > time.time():
            WD_COOLDOWN[host] = prior[key]["retry_at"]
    raw, status, failed = [], [], []
    gather(tasks(cfg, env, prior.values()), raw, status, failed, deadline)
    if cfg["sources"].get("discover"):
        known = {s["key"].lower() for s in status}
        found = prefilter(raw, cfg, today, old, first_run, use_age=False)
        gather(discover(found, cfg, known), raw, status, failed, deadline, auto=True)
    items = prefilter(raw, cfg, today, old, first_run)
    enrich(items, old, cfg, today)
    items = [it for it in items if keep(it["j"], cfg)]
    if cfg["sources"].get("workday_enabled", False):
        checked = {s["key"] for s in status}
        for key, host in boards.items():
            if key not in checked:
                status.append({"key": key, "ok": False, "fetched": 0, "auto": False,
                               "transient": True, "deferred": True,
                               "error": "skipped: waiting for the next scheduled check",
                               "checked_at": prior.get(key, {}).get("checked_at", 0),
                               "retry_at": prior.get(key, {}).get("retry_at", 0)})
                failed.append(key)
        for s in status:
            key = s["key"]
            if key in boards:
                if not s.get("deferred"):
                    s["checked_at"] = time.time()
                if boards[key] in WD_COOLDOWN:
                    s["retry_at"] = WD_COOLDOWN[boards[key]]
    out = []
    for it in items:
        j = it["j"]
        if "reuse" in it:
            p = it["reuse"]
            sc, page = {k: p[k] for k in SCORE_KEYS}, {"page": p["page"], "page_on": p["page_on"]}
        else:
            sc = score(j, cfg) or it["sc"]
            page = {"page": it["page"], "page_on": it["page_on"]} if "page" in it else {}
        out.append({k: j[k] for k in ("id", "source", "company", "title", "url", "locations", "posted")}
                   | ({"ref": j["ref"]} if j["ref"] else {}) | sc | page
                   | {"season_evidence": sorted(job_seasons(j))}
                   | {"first_seen": it["first"], "last_seen": today})
    ids = {o["id"] for o in out}
    delta = timedelta(days=cfg["filters"].get("max_age_days", 30))
    oldest = (date.fromisoformat(today) - delta).isoformat()
    cutoff = (date.fromisoformat(today) - timedelta(days=cfg.get("carry_days", 7))).isoformat()
    out += [p for p in prev if p["source"] in failed and p["id"] not in ids and p.get("last_seen", "") >= cutoff
            and seasons_ok(p, cfg) and not software_excluded(p["title"], cfg)
            and (p.get("posted") or p["first_seen"]) >= oldest]
    out.sort(key=lambda o: (-o["score"], o["company"].lower(), o["title"]))
    counts = {t: sum(o["tier"] == t for o in out) for t in BASE}
    return {"generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "window_days": cfg["filters"].get("max_age_days", 30), "sources": status, "counts": counts, "jobs": out}


def load(path, default):
    try:
        return json.loads(path.read_text())
    except Exception:
        return default


def main():
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text())
    previous = load(OUT, {})
    data = run(cfg, previous.get("jobs", []), os.environ, prior_sources=previous.get("sources", []))
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(data, separators=(",", ":")))
    srcs = data["sources"]
    bad = [s for s in srcs if not s["ok"] and not s["auto"] and not s["transient"]]
    temp = [s for s in srcs if not s["ok"] and s["transient"] and not s.get("deferred")]
    auto_bad = [s for s in srcs if not s["ok"] and s["auto"] and not s["transient"]]
    print(f"{len(data['jobs'])} jobs {data['counts']}; {sum(s['ok'] for s in srcs)} of {len(srcs)} sources ok "
          f"({sum(s['auto'] for s in srcs)} auto-discovered)")
    for s in bad:
        print(f"  FAILED {s['key']}: {s['error']}")
    for s in temp:
        print(f"  TEMPORARY (will retry next run) {s['key']}: {s['error']}")
    if auto_bad:
        print(f"  {len(auto_bad)} auto-discovered boards could not be read (informational): "
              + ", ".join(s["key"] for s in auto_bad[:15]))
    if srcs and not any(s["ok"] for s in srcs):
        sys.exit("Every source failed; nothing to publish.")


if __name__ == "__main__":
    main()
