"""Offline tests: python tests/test_radar.py"""
import sys, yaml
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import radar

cfg = yaml.safe_load((radar.ROOT / "config.yaml").read_text())
cfg["sources"]["lever"] = {"acme": "Acme"}
cfg["sources"]["ashby"] = {"zeta": "Zeta"}

def S(title, **kw):
    d = dict(id=title, url="https://x.com/" + title.replace(" ", "-"), company="Co", title=title,
             active=True, is_visible=True, locations=["Austin, TX"], terms=["Summer 2027"],
             degrees=["Bachelor's"], category="Hardware Engineering", date_posted=1790000000)
    d["company_name"] = d.pop("company"); d.update(kw); return d

SIMPLIFY = [
    S("ASIC Design Intern"), S("Physical Design Intern"), S("Hardware Engineering Intern"),
    S("Software Engineer Intern", category="Software Engineering"), S("Marketing Intern"),
    S("RTL Design Intern", terms=["Summer 2026"]), S("FPGA Intern", degrees=["PhD"]),
    S("Digital Design Intern", active=False), S("Senior ASIC Design Intern"),
    S("Digital Design Intern Overseas", locations=["Bangalore, India"]),
    S("CPU Design Intern", locations=["Indianapolis, IN"], url="https://boards.greenhouse.io/tt/jobs/1?utm_source=x"),
]
GH = {"jobs": [
    {"id": 1, "title": "CPU Design Intern", "absolute_url": "https://job-boards.greenhouse.io/tt/jobs/1",
     "location": {"name": "Austin, TX"}, "updated_at": "2026-12-01T10:00:00-05:00",
     "content": "&lt;p&gt;Design a RISC-V CPU in SystemVerilog &amp;amp; verify with testbenches. Python.&lt;/p&gt;",
     "departments": [{"name": "Silicon"}]},
    {"id": 2, "title": "Design Verification Engineer Intern", "absolute_url": "https://job-boards.greenhouse.io/tt/jobs/2",
     "location": {"name": "Boston, MA"}, "updated_at": "2026-12-02",
     "content": "UVM, formal verification, Perl and Tcl scripting, SystemVerilog, AXI and PCIe."},
    {"id": 3, "title": "Hardware Intern", "absolute_url": "https://job-boards.greenhouse.io/tt/jobs/3",
     "location": {"name": "Toronto, Ontario, Canada"}, "content": "FPGA RTL"},
    {"id": 4, "title": "FPGA Engineer Intern, Summer 2026", "absolute_url": "https://job-boards.greenhouse.io/tt/jobs/4",
     "location": {"name": "Austin, TX"}, "content": "FPGA"},
    {"id": 5, "title": "Business Intern", "absolute_url": "https://job-boards.greenhouse.io/tt/jobs/5",
     "location": {"name": "Austin, TX"}, "content": "Spreadsheets. Graduating Spring 2028 is fine."},
]}
LEVER = [{"id": "l1", "text": "ASIC Engineer", "hostedUrl": "https://jobs.lever.co/acme/l1",
          "applyUrl": "https://jobs.lever.co/acme/l1/apply", "createdAt": 1790000000000,
          "categories": {"location": "Austin, TX", "commitment": "Intern", "team": "Silicon"},
          "descriptionPlain": "Write RTL in Verilog.", "lists": [{"text": "Req", "content": "<li>FPGA</li>"}]}]
ASHBY = {"jobs": [{"id": "a1", "title": "Digital Logic Engineer", "employmentType": "Intern", "isListed": True,
                   "jobUrl": "https://jobs.ashbyhq.com/zeta/a1", "applyUrl": "https://jobs.ashbyhq.com/zeta/a1/application",
                   "location": "Remote", "secondaryLocations": [{"location": "NYC"}], "descriptionPlain": "RTL design",
                   "publishedAt": "2026-12-05T00:00:00.000+00:00"},
                  {"id": "a2", "title": "Hidden Intern ASIC", "employmentType": "Intern", "isListed": False,
                   "jobUrl": "https://jobs.ashbyhq.com/zeta/a2", "location": "Remote"}]}
ROUTES = {"listings.json": SIMPLIFY, "boards/tenstorrentuniversity": GH, "api.lever.co/v0/postings/acme": LEVER,
          "job-board/zeta": ASHBY}
def fake(url, params=None):
    for k, v in ROUTES.items():
        if k in url:
            if isinstance(v, Exception): raise v
            return v
    raise LookupError("404")
radar.get_json = fake

def titles(d, tier): return {j["title"] for j in d["jobs"] if j["tier"] == tier}

d = radar.run(cfg, [], {}, "2026-12-19")
by = {j["title"]: j for j in d["jobs"]}
assert titles(d, "strong") >= {"ASIC Design Intern", "CPU Design Intern", "ASIC Engineer", "Digital Logic Engineer"}, titles(d, "strong")
assert "Physical Design Intern" in titles(d, "stretch")
assert by["Design Verification Engineer Intern"]["tier"] == "stretch"
assert {"UVM", "Tcl/Perl scripting"} <= set(by["Design Verification Engineer Intern"]["gaps"])
assert "Hardware Engineering Intern" in titles(d, "adjacent")
for gone in ["Software Engineer Intern", "Marketing Intern", "RTL Design Intern", "FPGA Intern", "Digital Design Intern",
             "Senior ASIC Design Intern", "Digital Design Intern Overseas", "Hardware Intern",
             "FPGA Engineer Intern, Summer 2026", "Business Intern", "Hidden Intern ASIC"]:
    assert gone not in by, gone
assert sum(j["title"] == "CPU Design Intern" for j in d["jobs"]) == 1          # cross-source dedupe
assert by["CPU Design Intern"]["source"].startswith("greenhouse")             # description-bearing copy wins
assert by["ASIC Engineer"]["url"].endswith("/apply") and by["Digital Logic Engineer"]["url"].endswith("/application")
assert by["ASIC Design Intern"]["first_seen"] <= "2026-12-19"
failed = {s["key"] for s in d["sources"] if not s["ok"]}
assert "greenhouse:anduril" in failed and "simplify" not in failed
# Indiana must not be treated as India
assert radar.keep(radar.mk("s","Co","CPU Design Intern","https://a.b/1",["Indianapolis, IN"],intern=True), cfg)
assert not radar.keep(radar.mk("s","Co","CPU Design Intern","https://a.b/1",["Hyderabad, India"],intern=True), cfg)
# carry-forward when a source fails, and first_seen is preserved
prev = d["jobs"]
ROUTES["boards/tenstorrentuniversity"] = RuntimeError("boom app_key=SECRET123")
d3 = radar.run(cfg, prev, {}, "2026-12-20")
assert "CPU Design Intern" in {j["title"] for j in d3["jobs"]}
assert "SECRET123" not in str(d3)
ROUTES["boards/tenstorrentuniversity"] = GH
d4 = radar.run(cfg, prev, {}, "2026-12-21")
assert {j["id"]: j["first_seen"] for j in d4["jobs"]}[by["ASIC Engineer"]["id"]] == by["ASIC Engineer"]["first_seen"]
ROUTES["boards/tenstorrentuniversity"] = RuntimeError("down")
d6 = radar.run(cfg, prev, {}, "2027-01-15")
assert not any(j["source"].startswith("greenhouse") for j in d6["jobs"])   # carried jobs expire after carry_days
# Adzuna: keys never leak
def boom(url, params=None): raise RuntimeError(f"https://api.adzuna.com/x?app_id=AAA&app_key=BBB&what=q")
radar.get_json = boom
jobs, err = radar.adzuna(["q"], "AAA", "BBB"); assert "BBB" not in err and "AAA" not in err, err
print("all tests passed")
