# US & Canada Economic Data Tracker

A free, self-updating pipeline: GitHub Actions pulls the latest prints from
FRED (US), Statistics Canada and the Bank of Canada, computes trends and
health signals, and commits JSON files that the dashboard reads.

## Project layout
```
config/taxonomy.yaml        the 6 pillars, their subcategories, cycle roles and research tools
config/indicators/*.yaml    one file per pillar: source, series ID, transform, signal rule,
                            subcategory and cycle role for every indicator
config/settings.yaml        shared settings (history length)
config/breakdowns.yaml      drill-downs (CPI, jobs, GDP, producer prices)
config/calendar_manual.yaml extra calendar events
pipeline/                   fetch, transform, score, calendar, breakdowns, validation
index.html + assets/        the dashboard (overview, pillars, cycle, monitor, calendar)
.github/workflows/          scheduled update, validation, lookups
data/                       output (written by the bot)
```

## One-time setup (~20-30 min)
1. **FRED API key** - create a free account at fred.stlouisfed.org, then request
   an API key from your account page. StatCan and the Bank of Canada need no key.
2. **GitHub repo** - create a new repository (public if you want free GitHub Pages
   hosting for the dashboard later). Upload all files from this project, keeping
   the folder structure, including the hidden `.github/workflows/` folder.
3. **Add the key as a secret** - repo Settings -> Secrets and variables -> Actions
   -> New repository secret. Name: `FRED_API_KEY`, value: your key.
4. **Allow the bot to commit** - Settings -> Actions -> General -> Workflow
   permissions -> "Read and write permissions".
5. **Validate** - Actions tab -> "Validate series IDs" -> Run workflow. Open the
   finished run; its summary page shows a table of every series and what the
   source calls it. Rows flagged `check` need a quick look, `TODO` are unmapped.
6. **First data run** - Actions tab -> "Update economic data" -> Run workflow.
   Afterwards it runs on its own every weekday (see the cron times in the file).

## Run locally (optional)
```
pip install -r requirements.txt
export FRED_API_KEY=your_key
python pipeline/validate.py
python pipeline/build.py
```

## Adding an indicator
Add one line to the right file in `config/indicators/` with its source, series ID,
subcategory (from `config/taxonomy.yaml`) and, if it applies, its cycle role.
Run "Validate series IDs" before "Update economic data". No code changes needed.
