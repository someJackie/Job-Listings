# Internship Radar

A personal job board that refreshes itself twice a day. It pulls internship and co-op listings for
Summer and Fall 2027 from many sources, keeps recently posted roles, scores them against your profile, and publishes one
page where each role has an Apply button and a Details view.

Tabs: **Strong fit** (matches your resume), **Stretch** (the field you want, with skills you do not have yet listed as gaps),
**Hardware and PCB** (fits your resume, lower priority), **Applied**.

## Where listings come from
- Simplify's Summer 2027 internship list.
- The [vanshb03 internship feed](https://github.com/vanshb03/Summer2027-Internships), with its MIT notice in `THIRD_PARTY_NOTICES.md`.
- [Himalayas](https://himalayas.app/docs/remote-jobs-api) and [Remote OK](https://www.remoteok.com/faq) public APIs. Listings link back to the source.
- Company boards on Greenhouse, Lever, Ashby, and SmartRecruiters. The watchlist now includes more chip, electronics,
  robotics, aerospace, EV, and FPGA/low-latency trading employers; the ones listed in `config.yaml` are read directly.
  In addition, any company with a relevant internship or co-op has its whole supported board read automatically (auto-discovery),
  so coverage grows without you adding anything.
- Optional: Adzuna job search (free key, see below).

- Public job-board APIs from Arbeitnow, Remotive, and Jobicy add another set of listings. They are checked on the same twice-daily schedule,
  filtered through the same internship and hardware-role rules, and keep their source links visible on the dashboard.
- SmartRecruiters public postings are read for companies surfaced by supported source links, with bounded pagination.
- Optional USAJOBS API support adds federal student engineering, hardware, and co-op postings. It needs a registered API key and the email
  used to request it, stored as repository secrets `USAJOBS_API_KEY` and `USAJOBS_USER_AGENT`.

These sources broaden coverage but cannot guarantee every opening. They expose listings made available through published APIs;
the pipeline uses published feeds and does not fetch arbitrary job pages by default. Sources can be turned off in `config.yaml`.
Remotive and Jobicy focus on remote jobs; Arbeitnow includes many European listings. USAJOBS has separate API registration requirements.
Software engineering titles, including backend and full-stack internships, are filtered out unless the title also names a hardware specialty.
Hardware, RTL, FPGA, embedded, firmware, verification, and electrical design terms can qualify a software title for consideration.

## One-time setup (about 10 minutes)
1. On GitHub, create a **public** repository (free GitHub Pages needs a public repo) and upload every file in this folder, keeping the folder structure (including the hidden `.github` folder).
2. Repo **Settings > Pages**: set **Source** to **GitHub Actions**.
3. Repo **Settings > Actions > General > Workflow permissions**: choose **Read and write permissions**, then Save.
4. **Actions** tab > **Update job board** > **Run workflow**. The first run takes longer (10 to 25 minutes) because it reads many boards. When it turns green, your board is live at `https://<your-username>.github.io/<repo-name>/`.

The repo is public, so keep your name, phone, and email out of it. Only skill keywords are in `config.yaml`.
**Anything you mark as Applied is stored in your browser, not in the repo**, so your application list stays private.

## Updating from an earlier version
Replace these files in your repo with the new ones: `radar.py`, `config.yaml`, `site/index.html`, `tests/test_radar.py`, `README.md`, `.github/workflows/update.yml`. Then run the workflow once.
The run deletes `site/descriptions.json` from your repo automatically. Copies of it remain in the repo's earlier commit history; to remove those too,
delete the repository and create a new one with these files. Roles you already marked as applied are kept.

Direct Workday requests are disabled by default. [Workday's site terms](https://www.workday.com/en-us/legal/site-terms.html)
restrict automated extraction and interactions without consent. Workday postings can still appear through the community feeds.
Enable direct access only with authorization for the employer's integration. Authorized requests use rotating batches and a cooldown.

## Job descriptions and privacy
Descriptions are never written to the website or the repo. The pipeline reads a posting only to score it, then discards the text.
- **Details** fetches the description from Greenhouse or Lever when you click it. For other sources, open the posting from its link.
- **Mark applied** saves that description in your browser. The Applied tab keeps it after the posting closes.
- If it could not be fetched, use **Add description** on the Applied tab and paste it in from the posting.
- **Export applied jobs** downloads one file with every applied role and its description. Do this now and then as a backup, because browser storage can be cleared and does not sync between devices.
- Your list of applied roles is also only in your browser, not in the repo.

## Tuning
Everything lives in `config.yaml`: how many days back to look (`max_age_days`), companies to watch, target terms, and which
skills count as "on your resume" (`have: true/false`).
To add a company, find its board URL (`boards.greenhouse.io/<token>`, `jobs.lever.co/<token>`, `jobs.ashbyhq.com/<token>`,
`jobs.smartrecruiters.com/<company>`,
or a Workday address like `https://nvidia.wd5.myworkdayjobs.com/NVIDIAExternalCareerSite`) and add it.
The dashboard lists sources that failed. Auto-discovered boards that cannot be read are shown separately and need no action.

Optional: a free Adzuna key (developer.adzuna.com) saved as repo secrets `ADZUNA_APP_ID` and `ADZUNA_APP_KEY` adds a general job-search source.
Himalayas also recommends a free developer key for ongoing use. Set `HIMALAYAS_API_KEY` as a repository secret to use it.
The pipeline limits its searches and checks individual Himalayas postings for availability before publishing.

Summer and Fall 2027 roles and roles without an identifiable season are included. Autumn is treated as Fall. When a feed gives only a season,
the posting date is used to estimate the year. Roles with conflicting or explicitly out of scope seasons are excluded.

For more direct employer coverage, add companies to the Greenhouse, Lever, Ashby, or SmartRecruiters lists.
Listings from enabled feeds can trigger Greenhouse, Lever, Ashby, and SmartRecruiters discovery.
To use federal listings, request a key from the [USAJOBS developer site](https://developer.usajobs.gov/), then set the two secrets above.
The API returns open announcements, and the dashboard keeps the official USAJOBS announcement URL as the destination.

## If Workday shows "429 Too Many Requests"
Direct access is disabled by default. If you have authorization and enable it, the pipeline keeps partial results and defers a
rate-limited host for at least 24 hours.

## Notes
- Roles that stay open longer than the window disappear from the board. Raise `max_age_days` to see them.
- If GitHub pauses the schedule after a long quiet period, re-enable it from the Actions tab.
- Run the offline tests with `pip install -r requirements.txt && python tests/test_radar.py`.
