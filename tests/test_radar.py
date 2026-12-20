"""Offline tests: python tests/test_radar.py"""
import sys, yaml
from datetime import date, timedelta
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import radar

radar.PAUSE = radar.WD_PAUSE = 0
REAL_GET_JSON = radar.get_json
TODAY = "2026-12-19"
radar._today = lambda: date.fromisoformat(TODAY)
def ago(n): return (date.fromisoformat(TODAY) - timedelta(days=n)).isoformat()
cfg = yaml.safe_load((radar.ROOT / "config.yaml").read_text())
cfg["sources"]["greenhouse"] = {"tt": "Tenstorrent"}
cfg["sources"]["lever"] = {"acme": "Acme"}
cfg["sources"]["ashby"] = {"zeta": "Zeta"}
cfg["sources"]["workday"] = {"NVIDIA": {"host": "nvidia.wd5.myworkdayjobs.com", "site": "Site"}}

def epoch(n): return int((date.fromisoformat(ago(n)).toordinal() - date(1970, 1, 1).toordinal()) * 86400)
def S(title, **kw):
    d = dict(id=title, url="https://x.com/" + title.replace(" ", "-"), company_name="Co", title=title,
             active=True, is_visible=True, locations=["Austin, TX"], terms=["Summer 2027"],
             degrees=["Bachelor's"], category="Hardware Engineering", date_posted=epoch(5))
    d.update(kw); return d

SIMPLIFY = [
    S("ASIC Design Intern"), S("Physical Design Intern"), S("Hardware Engineering Intern"),
    S("Software Engineer Intern", category="Software Engineering"), S("Marketing Intern"),
    S("RTL Design Intern", terms=["Summer 2026"]), S("FPGA Intern", degrees=["PhD"]),
    S("Digital Design Intern", active=False), S("Senior ASIC Design Intern"),
    S("Digital Design Intern Overseas", locations=["Bangalore, India"]),
    S("CPU Design Intern", url="https://boards.greenhouse.io/tt/jobs/1?utm_source=x"),
    S("Old ASIC Intern", date_posted=epoch(45)),                       # older than 30 days
    S("Logic Design Intern", url="https://jobs.lever.co/acme/zz"),      # links to a Lever board
    S("FPGA Design Intern", url="https://newco.wd1.myworkdayjobs.com/en-US/Careers/job/x/y_1"),
    S("RTL Intern Brandnew", url="https://job-boards.greenhouse.io/autoco/jobs/9"),   # auto-discovered, board 404s
    S("Verification Intern", url="https://careers.example.com/job/77"),   # plain page, needs enrichment
]
GH = {"jobs": [
    {"id": 1, "title": "CPU Design Intern", "absolute_url": "https://job-boards.greenhouse.io/tt/jobs/1",
     "location": {"name": "Austin, TX"}, "first_published": ago(3) + "T10:00:00-05:00",
     "content": "&lt;p&gt;Design a RISC-V CPU in SystemVerilog &amp;amp; verify with testbenches.&lt;/p&gt;&lt;ul&gt;&lt;li&gt;Python&lt;/li&gt;&lt;/ul&gt;",
     "departments": [{"name": "Silicon"}]},
    {"id": 2, "title": "Design Verification Engineer Intern", "absolute_url": "https://job-boards.greenhouse.io/tt/jobs/2",
     "location": {"name": "Boston, MA"}, "updated_at": ago(2),
     "content": "UVM, formal verification, Perl and Tcl scripting, SystemVerilog, AXI and PCIe."},
    {"id": 3, "title": "Hardware Intern", "absolute_url": "https://job-boards.greenhouse.io/tt/jobs/3",
     "location": {"name": "Toronto, Ontario, Canada"}, "content": "FPGA RTL"},
    {"id": 4, "title": "FPGA Engineer Intern, Summer 2026", "absolute_url": "https://job-boards.greenhouse.io/tt/jobs/4",
     "location": {"name": "Austin, TX"}, "content": "FPGA"},
    {"id": 5, "title": "Business Intern", "absolute_url": "https://job-boards.greenhouse.io/tt/jobs/5",
     "location": {"name": "Austin, TX"}, "content": "Spreadsheets. Graduating Spring 2028 is fine."},
    {"id": 6, "title": "Stale RTL Intern", "absolute_url": "https://job-boards.greenhouse.io/tt/jobs/6",
     "location": {"name": "Austin, TX"}, "updated_at": ago(90), "content": "RTL"},
]}
LEVER = [{"id": "l1", "text": "ASIC Engineer", "hostedUrl": "https://jobs.lever.co/acme/l1",
          "applyUrl": "https://jobs.lever.co/acme/l1/apply", "createdAt": epoch(4) * 1000,
          "categories": {"location": "Austin, TX", "commitment": "Intern", "team": "Silicon"},
          "descriptionPlain": "Write RTL in Verilog.", "lists": [{"text": "Req", "content": "<li>FPGA</li>"}]},
         {"id": "zz", "text": "Logic Design Intern", "hostedUrl": "https://jobs.lever.co/acme/zz",
          "createdAt": epoch(6) * 1000, "categories": {"location": "Austin, TX", "commitment": "Intern"},
          "descriptionPlain": "RTL design with Verilog and FPGA prototyping."}]
ASHBY = {"jobs": [{"id": "a1", "title": "Digital Logic Engineer", "employmentType": "Intern", "isListed": True,
                   "jobUrl": "https://jobs.ashbyhq.com/zeta/a1", "applyUrl": "https://jobs.ashbyhq.com/zeta/a1/application",
                   "location": "Remote", "secondaryLocations": [{"location": "NYC"}], "descriptionPlain": "RTL design",
                   "publishedAt": ago(5) + "T00:00:00.000+00:00"},
                  {"id": "a2", "title": "Hidden Intern ASIC", "employmentType": "Intern", "isListed": False,
                   "jobUrl": "https://jobs.ashbyhq.com/zeta/a2", "location": "Remote"}]}
def wd_post(i, title, posted): return {"title": title, "externalPath": f"/job/US-CA/{i}", "locationsText": "US, CA, Santa Clara", "postedOn": posted}
WD_LIST = [wd_post(1, "NVIDIA 2027 Internships: Hardware ASIC Design", "Posted 3 Days Ago"),
           wd_post(2, "NVIDIA 2027 Internships: Ph.D. Research Hardware", "Posted Today"),
           wd_post(3, "Digital Design Intern", "Posted 30+ Days Ago"),
           wd_post(4, "NVIDIA 2027 Internships: Hardware Physical Design / VLSI", "Posted Yesterday")]
WD_DETAIL = {"jobPostingInfo": {"jobDescription": "<p>RTL Design and HDL, Verilog</p><ul><li>Synthesis</li></ul>"}}
HTML = '<html><script type="application/ld+json">{"@context":"x","@graph":[{"@type":"JobPosting","description":"&lt;p&gt;Write SystemVerilog testbenches and UVM.&lt;/p&gt;"}]}</script></html>'

ROUTES = {"listings.json": SIMPLIFY, "boards/tt/jobs": GH, "api.lever.co/v0/postings/acme": LEVER, "job-board/zeta": ASHBY,
          "nvidia.wd5.myworkdayjobs.com/wday/cxs/nvidia/Site/jobs": {"jobPostings": WD_LIST},
          "wday/cxs/nvidia/Site/job/": WD_DETAIL,
          "newco.wd1": {"jobPostings": [wd_post(9, "Logic Design Intern", "Posted Today")]}}
calls = []
def fake(url, params=None, headers=None, body=None, **kw):
    calls.append(url)
    for k, v in ROUTES.items():
        if k in url:
            if isinstance(v, Exception): raise v
            if isinstance(v, dict) and "jobPostings" in v and body and body["offset"] > 0: return {"jobPostings": []}
            return v
    raise LookupError("404")
radar.get_json = fake
class Resp:
    def __init__(s, text, code=200): s.text, s.status_code, s.headers = text, code, {"content-type": "text/html; charset=utf-8"}
pages = {"careers.example.com/job/77": HTML}
def fake_get(url, **kw):
    for k, v in pages.items():
        if k in url: return Resp(v)
    return Resp("nope", 404)
radar.requests.get = fake_get

def titles(d, tier): return {j["title"] for j in d["jobs"] if j["tier"] == tier}
d = radar.run(cfg, [], {}, TODAY)
by = {j["title"]: j for j in d["jobs"]}
tier = {t: j["tier"] for t, j in by.items()}

# --- classification ---
assert tier["ASIC Design Intern"] == tier["CPU Design Intern"] == tier["ASIC Engineer"] == tier["Digital Logic Engineer"] == "strong", tier
assert tier["Physical Design Intern"] == "stretch" and tier["Design Verification Engineer Intern"] == "stretch"
assert {"UVM", "Tcl/Perl scripting"} <= set(by["Design Verification Engineer Intern"]["gaps"])
assert tier["Hardware Engineering Intern"] == "adjacent"
# --- exclusions ---
for gone in ["Software Engineer Intern", "Marketing Intern", "RTL Design Intern", "FPGA Intern", "Digital Design Intern",
             "Senior ASIC Design Intern", "Digital Design Intern Overseas", "Hardware Intern", "Old ASIC Intern",
             "FPGA Engineer Intern, Summer 2026", "Business Intern", "Hidden Intern ASIC", "Stale RTL Intern",
             "NVIDIA 2027 Internships: Ph.D. Research Hardware"]:
    assert gone not in by, gone
# --- 30-day window (dated by source date) ---
assert all((j["posted"] or j["first_seen"]) >= ago(30) for j in d["jobs"])
# --- dedupe: simplify copy and greenhouse copy of the same job ---
assert sum(j["title"] == "CPU Design Intern" for j in d["jobs"]) == 1 and by["CPU Design Intern"]["source"].startswith("greenhouse")
assert by["ASIC Engineer"]["url"].endswith("/apply") and by["Digital Logic Engineer"]["url"].endswith("/application")
# --- Workday: titles 'Internships:' accepted, relative dates parsed, descriptions fetched ---
assert tier["NVIDIA 2027 Internships: Hardware ASIC Design"] == "strong"
assert tier["NVIDIA 2027 Internships: Hardware Physical Design / VLSI"] == "stretch"
assert by["NVIDIA 2027 Internships: Hardware ASIC Design"]["posted"] == ago(3)
assert radar.rel_day("Posted 30+ Days Ago") == ago(31) and radar.rel_day("Posted 5 Days Ago") == ago(5)
nv = by["NVIDIA 2027 Internships: Hardware ASIC Design"]
assert nv["page"] == "read" and "Synthesis" in nv["tags"]      # description was read and used for scoring
# --- discovery: boards linked from relevant listings are read; unreadable ones are marked auto ---
st = {s["key"]: s for s in d["sources"]}
assert st["lever:acme"]["ok"] and not st["lever:acme"]["auto"]
assert "Logic Design Intern" in by and by["Logic Design Intern"]["source"] in ("lever:acme", "workday:newco/Careers")
assert st["workday:newco/Careers"]["auto"] and st["workday:newco/Careers"]["ok"]
assert st["greenhouse:autoco"]["auto"] and not st["greenhouse:autoco"]["ok"]
assert sum(k.lower() == "lever:acme" for k in st) == 1          # configured board is not fetched twice
assert not any(s["key"].startswith("lever:") and s["auto"] for s in d["sources"])
# --- enrichment: plain career page read once for scoring only ---
v = by["Verification Intern"]; assert v["tier"] == "stretch" and "UVM" in v["gaps"] and v["page"] == "read", v
# --- PRIVACY: no description text anywhere in the published data ---
blob = __import__("json").dumps(d)
for text in ["SystemVerilog testbenches", "verify with testbenches", "RTL Design and HDL", "Write RTL in Verilog", "Spreadsheets"]:
    assert text not in blob, text
assert by["CPU Design Intern"]["ref"] == {"kind": "greenhouse", "board": "tt", "jid": "1"}
assert by["ASIC Engineer"]["ref"] == {"kind": "lever", "board": "acme", "jid": "l1"}
assert "ref" not in by["Digital Logic Engineer"]
# --- caching: pages are read once; failures are remembered; refresh only after refresh_days ---
fetched = []
radar.requests.get = lambda url, **kw: (fetched.append(url), fake_get(url))[1]
d2 = radar.run(cfg, d["jobs"], {}, ago(-1))
assert not fetched, fetched
b2 = {j["title"]: j for j in d2["jobs"]}
assert b2["Verification Intern"]["tier"] == "stretch" and b2["Verification Intern"]["gaps"] == v["gaps"]   # score reused
assert b2["Verification Intern"]["first_seen"] == v["first_seen"]
radar.run(cfg, d["jobs"], {}, ago(-20)); assert fetched                     # 14+ days later: refreshed
cfg2 = yaml.safe_load(yaml.safe_dump(cfg)); cfg2["enrich"]["max_per_run"] = 0
d3 = radar.run(cfg2, [], {}, TODAY)
assert "page" not in {j["title"]: j for j in d3["jobs"]}["Verification Intern"]   # skipped for budget, so retried next run
radar.requests.get = lambda url, **kw: Resp("", 500)
d4 = radar.run(cfg, [], {}, TODAY)
f4 = {j["title"]: j for j in d4["jobs"]}["Verification Intern"]; assert f4["page"] == "failed" and f4["page_on"] == TODAY
fetched.clear(); radar.requests.get = lambda url, **kw: (fetched.append(url), fake_get(url))[1]
radar.run(cfg, d4["jobs"], {}, ago(-3)); assert not fetched                  # failure remembered for 7 days
radar.run(cfg, d4["jobs"], {}, ago(-9)); assert fetched                      # then retried
# --- failed feeds: previous jobs carried, expire after carry_days; keys never leak ---
radar.requests.get = fake_get
prev = d["jobs"]
ROUTES["boards/tt/jobs"] = RuntimeError("boom app_key=SECRET123")
d5 = radar.run(cfg, prev, {}, ago(-1))
assert "CPU Design Intern" in {j["title"] for j in d5["jobs"]} and "SECRET123" not in str(d5)
d6 = radar.run(cfg, prev, {}, ago(-30))
assert not any(j["source"] == "greenhouse:tt" for j in d6["jobs"])
ROUTES["boards/tt/jobs"] = GH
# --- filters ---
assert radar.keep(radar.mk("s", "Co", "CPU Design Intern", "https://a.b/1", ["Indianapolis, IN"], intern=True), cfg)
assert not radar.keep(radar.mk("s", "Co", "CPU Design Intern", "https://a.b/1", ["Hyderabad, India"], intern=True), cfg)
for t in ["NVIDIA 2027 Internships: Hardware", "Hardware Co-ops", "ASIC Intern"]:
    assert radar.rx(cfg["filters"]["intern_title"]).search(t), t
assert radar.rel_day("Posted Today") == radar.rel_day("posted today") and radar.rel_day("") == ""
# --- rate limiting (HTTP 429): honour Retry-After, back off, give up politely ---
class R:
    def __init__(s, code, headers=None, data=None): s.status_code, s.headers, s._d = code, headers or {}, data
    def json(s): return s._d
    def raise_for_status(s):
        if s.status_code >= 400: raise radar.requests.HTTPError(f"{s.status_code} error")
def seq(*rs):
    it = iter(rs); return lambda *a, **k: next(it)
sleeps = []; radar.time.sleep = lambda x: sleeps.append(x)
radar.requests.post = seq(R(429, {"Retry-After": "7"}), R(429), R(200, data={"ok": 1}))
assert REAL_GET_JSON("https://w/x", body={}) == {"ok": 1} and sleeps == [7, 20], sleeps
sleeps.clear(); radar.requests.post = seq(R(429), R(429), R(429))
try: REAL_GET_JSON("https://w/x", body={}); assert False
except radar.requests.HTTPError as e: assert "429" in str(e) and len(sleeps) == 2, sleeps
radar.requests.get = seq(R(404)); sleeps.clear()
try: REAL_GET_JSON("https://w/x"); assert False
except LookupError: assert not sleeps
radar.requests.get = fake_get
# --- Workday partial results survive a later 429; repeated 429s stop the run's Workday calls ---
def wd_fake(url, params=None, headers=None, body=None, **kw):
    if "big.wd1" in url:
        if body["offset"] == 0: return {"jobPostings": [wd_post(i, f"Digital Design Intern {i}", "Posted Today") for i in range(20)]}
    if "big.wd1" in url or "limited" in url:
        raise radar.requests.HTTPError("429 Client Error: Too Many Requests for url: " + url)
    return fake(url, params, headers, body)
radar.get_json = wd_fake; radar.RL["workday"] = 0
jobs, err = radar.workday("big.wd1.myworkdayjobs.com", "Site", "Big")
assert len(jobs) == 20 and err.startswith("partial results kept") and "429" in err and radar.RL["workday"] == 1
cfg3 = yaml.safe_load(yaml.safe_dump(cfg)); cfg3["sources"]["discover"] = False
cfg3["sources"]["workday"] = {f"L{i}": {"host": f"limited{i}.wd1.myworkdayjobs.com", "site": "S"} for i in range(5)}
d7 = radar.run(cfg3, [], {}, TODAY)
w7 = [x for x in d7["sources"] if x["key"].startswith("workday:")]
assert [x["ok"] for x in w7] == [False] * 5 and all(x["transient"] for x in w7)
assert "429" in w7[0]["error"] and "skipped" in w7[3]["error"] and "skipped" in w7[4]["error"], [x["error"] for x in w7]
assert next(x for x in d7["sources"] if x["key"] == "lever:acme")["transient"] is False
cfg3["sources"]["workday_enabled"] = False
d8 = radar.run(cfg3, [], {}, TODAY); assert not any(x["key"].startswith("workday:") for x in d8["sources"])
assert radar.is_transient("HTTPError: 429 Client Error") and not radar.is_transient("LookupError: 404 not found")
radar.get_json = fake
# --- Adzuna: keys never leak ---
def boom(url, params=None, headers=None, body=None, **kw): raise RuntimeError("https://api.adzuna.com/x?app_id=AAA&app_key=BBB&what=q")
radar.get_json = boom
jobs, err = radar.adzuna(["q"], "AAA", "BBB"); assert "BBB" not in err and "AAA" not in err, err
print("all tests passed")
