# Internship Radar

A personal job board that refreshes itself twice a day. It pulls internship listings from several
sources, filters and scores them against your profile, and publishes one page where each role has an
Apply button.

Tabs: **Strong fit** (matches your resume), **Stretch** (the field you want, with skills you do not have yet listed as gaps),
**Hardware and PCB** (fits your resume, lower priority), **Applied**.

## One-time setup (about 10 minutes)
1. On GitHub, create a **public** repository (free GitHub Pages needs a public repo) and upload every file in this folder, keeping the folder structure (including the hidden `.github` folder).
2. Repo **Settings > Pages**: set **Source** to **GitHub Actions**.
3. Repo **Settings > Actions > General > Workflow permissions**: choose **Read and write permissions**, then Save.
4. **Actions** tab > **Update job board** > **Run workflow**. When it turns green, your board is live at `https://<your-username>.github.io/<repo-name>/`.

It then updates on its own. Bookmark the page.

The repo is public, so keep your name, phone, and email out of it. Only skill keywords in `config.yaml` are in there.

## Tuning
Everything lives in `config.yaml`: companies to watch, target terms, and which skills count as "on your resume" (`have: true/false`).
Add a company by finding its board URL (`boards.greenhouse.io/<token>`, `jobs.lever.co/<token>`, `jobs.ashbyhq.com/<token>`) and adding the token.
The dashboard lists any source that failed, usually a wrong token.

Optional: a free Adzuna key (developer.adzuna.com) saved as repo secrets `ADZUNA_APP_ID` and `ADZUNA_APP_KEY` adds a general job-search source.

## Notes
- "Applied" and "Hide" are saved in your browser only (not synced between devices).
- If GitHub pauses the schedule after a long quiet period, re-enable it from the Actions tab.
- Run the offline tests with `pip install -r requirements.txt && python tests/test_radar.py`.
