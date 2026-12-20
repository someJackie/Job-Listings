# Internship Radar

A personal job board that refreshes itself twice a day. It pulls internship listings from many
sources, keeps only roles from the last 30 days, scores them against your profile, and publishes one
page where each role has an Apply button and a Details view.

Tabs: **Strong fit** (matches your resume), **Stretch** (the field you want, with skills you do not have yet listed as gaps),
**Hardware and PCB** (fits your resume, lower priority), **Applied**.

## Where listings come from
- Simplify's Summer 2027 internship list.
- Company boards on Greenhouse, Lever, Ashby and Workday. The ones listed in `config.yaml` are always read.
  In addition, any company with a relevant internship has its whole board read automatically (auto-discovery),
  so coverage grows without you adding anything.
- Optional: Adzuna job search (free key, see below).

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

## Job descriptions and privacy
Descriptions are never written to the website or the repo. The pipeline reads a posting only to score it, then discards the text.
- **Details** fetches the description from the company's own job board (Greenhouse or Lever) when you click it. Other sources, such as Workday, have none here, so open the posting with Apply.
- **Mark applied** saves that description in your browser. The Applied tab keeps it after the posting closes.
- If it could not be fetched, use **Add description** on the Applied tab and paste it in from the posting.
- **Export applied jobs** downloads one file with every applied role and its description. Do this now and then as a backup, because browser storage can be cleared and does not sync between devices.
- Your list of applied roles is also only in your browser, not in the repo.

## Tuning
Everything lives in `config.yaml`: how many days back to look (`max_age_days`), companies to watch, target terms, and which
skills count as "on your resume" (`have: true/false`).
To add a company, find its board URL (`boards.greenhouse.io/<token>`, `jobs.lever.co/<token>`, `jobs.ashbyhq.com/<token>`,
or a Workday address like `https://nvidia.wd5.myworkdayjobs.com/NVIDIAExternalCareerSite`) and add it.
The dashboard lists sources that failed. Auto-discovered boards that cannot be read are shown separately and need no action.

Optional: a free Adzuna key (developer.adzuna.com) saved as repo secrets `ADZUNA_APP_ID` and `ADZUNA_APP_KEY` adds a general job-search source.

## If Workday shows "429 Too Many Requests"
That is Workday asking the pipeline to slow down. It now waits and retries, keeps whatever it already read, and stops asking Workday
after a few refusals in one run; it tries again on the next run, and roles from earlier runs stay on the board meanwhile. The dashboard
lists these as temporary. If it never succeeds (Workday may refuse GitHub's servers entirely), set `workday_enabled: false` in `config.yaml`.

## Notes
- Roles that stay open longer than the window disappear from the board. Raise `max_age_days` to see them.
- If GitHub pauses the schedule after a long quiet period, re-enable it from the Actions tab.
- Run the offline tests with `pip install -r requirements.txt && python tests/test_radar.py`.
