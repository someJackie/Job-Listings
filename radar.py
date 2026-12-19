#!/usr/bin/env python3
"""Internship Radar: fetch listings, filter and score them against config.yaml, write site/jobs.json."""
import hashlib, html, json, os, re, sys, time
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import requests
import yaml

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "site" / "jobs.json"
UA = {"User-Agent": "internship-radar (personal job board)"}
TAGS = re.compile(r"<[^>]+>")
SEASON = r"(summer|fall|autumn|winter|spring)\s+(20\d\d)"
BASE = {"strong": 100, "stretch": 50, "adjacent": 0}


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


def get_json(url, params=None):
    err = None
    for attempt in range(3):
        try:
            r = requests.get(url, params=params, headers=UA, timeout=45)
            if r.status_code == 404:
                raise LookupError("404 not found (check the token or URL in config.yaml)")
            r.raise_for_status()
            return r.json()
        except LookupError:
            raise
        except Exception as e:
            err = e
            time.sleep(2 * (attempt + 1))
    raise err


def clean(s):
    s = TAGS.sub(" ", html.unescape(str(s or "")))
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def day(v):
    try:
        if isinstance(v, (int, float)):
            v = v / 1000 if v > 1e11 else v
            return datetime.fromtimestamp(v, timezone.utc).date().isoformat()
        v = str(v or "")[:10]
        return v if re.fullmatch(r"\d{4}-\d{2}-\d{2}", v) else ""
    except Exception:
        return ""


def mk(source, company, title, url, locs, text="", posted="", jid="", category="",
       degrees=(), terms=(), intern=False):
    return {
        "id": hashlib.sha1(f"{source}|{jid or url}".encode()).hexdigest()[:16],
        "source": source, "company": clean(company), "title": clean(title), "url": url or "",
        "locations": [clean(l) for l in locs if l and clean(l)],
        "text": clean(text)[:8000], "posted": posted, "category": category or "",
        "degrees": list(degrees or []), "terms": list(terms or []), "intern": bool(intern),
    }


# ---------- sources ----------
def greenhouse(token, name):
    d = get_json(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs", {"content": "true"})
    for j in d.get("jobs", []):
        dept = ", ".join(x.get("name", "") for x in j.get("departments") or [])
        yield mk(f"greenhouse:{token}", name, j.get("title"), j.get("absolute_url"),
                 [(j.get("location") or {}).get("name")], j.get("content"),
                 day(j.get("first_published") or j.get("updated_at")), j.get("id"), dept)


def lever(slug, name):
    for j in get_json(f"https://api.lever.co/v0/postings/{slug}", {"mode": "json"}):
        c = j.get("categories") or {}
        lists = " ".join(f"{l.get('text', '')} {l.get('content', '')}" for l in j.get("lists") or [])
        text = f"{j.get('descriptionPlain') or ''} {lists} {j.get('additionalPlain') or ''}"
        yield mk(f"lever:{slug}", name, j.get("text"), j.get("applyUrl") or j.get("hostedUrl"),
                 c.get("allLocations") or [c.get("location")], text, day(j.get("createdAt")),
                 j.get("id"), c.get("team") or c.get("department"),
                 intern=(c.get("commitment") or "").lower().startswith("intern"))


def ashby(slug, name):
    for j in get_json(f"https://api.ashbyhq.com/posting-api/job-board/{slug}").get("jobs", []):
        if j.get("isListed") is False:
            continue
        sec = [s.get("location") if isinstance(s, dict) else s for s in j.get("secondaryLocations") or []]
        yield mk(f"ashby:{slug}", name, j.get("title"), j.get("applyUrl") or j.get("jobUrl"),
                 [j.get("location")] + sec, j.get("descriptionPlain") or j.get("descriptionHtml"),
                 day(j.get("publishedAt")), j.get("id"), j.get("department") or j.get("team"),
                 intern=(j.get("employmentType") == "Intern"))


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
                 l.get("category"), l.get("degrees"), l.get("terms"), intern=True)


def adzuna(queries, app_id, app_key):
    jobs, errs = [], []
    for q in queries:
        try:
            d = get_json("https://api.adzuna.com/v1/api/jobs/us/search/1",
                         {"app_id": app_id, "app_key": app_key, "what": q, "results_per_page": 50,
                          "max_days_old": 30, "sort_by": "date"})
            for r in d.get("results", []):
                jobs.append(mk("adzuna", (r.get("company") or {}).get("display_name"), r.get("title"),
                               r.get("redirect_url"), [(r.get("location") or {}).get("display_name")],
                               r.get("description"), day(r.get("created")), r.get("id")))
        except Exception as e:
            errs.append(f"{q}: {safe_err(e)}")
    return jobs, "; ".join(errs) or None


def tasks(cfg, env):
    s = cfg["sources"]
    if s.get("simplify"):
        yield "simplify", lambda: simplify(s["simplify_urls"])
    for kind, fn in (("greenhouse", greenhouse), ("lever", lever), ("ashby", ashby)):
        for slug, name in (s.get(kind) or {}).items():
            yield f"{kind}:{slug}", (lambda fn=fn, slug=slug, name=name: fn(slug, name))
    aid, key = env.get("ADZUNA_APP_ID"), env.get("ADZUNA_APP_KEY")
    if aid and key and s.get("adzuna_queries"):
        yield "adzuna", lambda: adzuna(s["adzuna_queries"], aid, key)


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


def keep(j, cfg):
    f, t = cfg["filters"], j["title"]
    if not (j["intern"] or rx(f["intern_title"]).search(t)) or rx(f["exclude_title"]).search(t):
        return False
    if j["degrees"] and not any("bachelor" in d.lower() for d in j["degrees"]):
        return False
    allowed = {x.lower() for x in f["terms"]}
    if j["terms"]:
        if not allowed & {x.lower() for x in j["terms"]}:
            return False
    else:
        seen = {f"{a.lower()} {b}" for a, b in re.findall(SEASON, t, re.I)}
        seen |= {f"{a.lower()} {b}" for a, b, _ in re.findall(
            SEASON + r"\s+(intern\w*|co-?op|term|session|program|cohort)", j["text"][:3000], re.I)}
        if seen and not allowed & seen:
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


def run(cfg, prev, env, today=None):
    today = today or datetime.now(timezone.utc).date().isoformat()
    old, first_run = {p["id"]: p for p in prev}, not prev
    raw, status, failed = [], [], []
    for key, fn in tasks(cfg, env):
        try:
            res = fn()
            jobs, err = res if isinstance(res, tuple) else (list(res), None)
        except Exception as e:
            jobs, err = [], safe_err(e)
        raw += [j for j in jobs if j["url"] and j["title"]]
        status.append({"key": key, "ok": err is None, "fetched": len(jobs), "error": err})
        if err:
            failed.append(key)
    out = []
    for j in dedupe(raw):
        if not keep(j, cfg):
            continue
        sc = score(j, cfg)
        if sc:
            first = old.get(j["id"], {}).get("first_seen") or (j["posted"] if first_run and j["posted"] else today)
            out.append({k: j[k] for k in ("id", "source", "company", "title", "url", "locations")}
                       | sc | {"first_seen": first, "last_seen": today})
    ids = {o["id"] for o in out}
    cutoff = (date.fromisoformat(today) - timedelta(days=cfg.get("carry_days", 7))).isoformat()
    out += [p for p in prev if p["source"] in failed and p["id"] not in ids and p.get("last_seen", "") >= cutoff]
    out.sort(key=lambda o: (-o["score"], o["company"].lower(), o["title"]))
    counts = {t: sum(o["tier"] == t for o in out) for t in BASE}
    return {"generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "sources": status, "counts": counts, "jobs": out}


def main():
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text())
    try:
        prev = json.loads(OUT.read_text())["jobs"]
    except Exception:
        prev = []
    data = run(cfg, prev, os.environ)
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(data, separators=(",", ":")))
    bad = [s for s in data["sources"] if not s["ok"]]
    print(f"{len(data['jobs'])} jobs {data['counts']}; {len(data['sources']) - len(bad)} sources ok, {len(bad)} failed")
    for s in bad:
        print(f"  FAILED {s['key']}: {s['error']}")
    if data["sources"] and not any(s["ok"] for s in data["sources"]):
        sys.exit("Every source failed; nothing to publish.")


if __name__ == "__main__":
    main()
