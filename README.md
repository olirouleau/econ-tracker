# US & Canada Economic Data Tracker

A free, self-updating pipeline: GitHub Actions pulls the latest prints from
FRED (US), Statistics Canada and the Bank of Canada, computes trends and
health signals, and commits JSON files that the dashboard reads.

## Project layout
```
config/indicators.yaml      every indicator: source, series ID, transform, signal rule
pipeline/sources.py         API clients (FRED, StatCan WDS, BoC Valet)
pipeline/transforms.py      y/y, m/m, Sahm rule, yield spread, green/amber/red signals
pipeline/build.py           runs everything -> data/latest.json + data/series/*.json
pipeline/validate.py        checks every series ID against its source
.github/workflows/          scheduled update + manual validation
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
Add one line to `config/indicators.yaml` with its source and series ID.
No code changes needed.
