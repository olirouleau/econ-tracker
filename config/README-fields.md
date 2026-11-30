# Indicator fields

```
=====================================================================
Indicator map for the US / Canada economic tracker

source:    fred | statcan | boc | derived
series:    FRED series ID, StatCan vector number, or BoC Valet series name
           (null = not mapped yet; the pipeline skips it)
freq:      D (daily) | W (weekly) | M (monthly) | Q (quarterly)
transform: level | yoy | mom | diff | qoq_ann
             level   = value as published
             yoy     = % change vs same period a year earlier
             mom     = % change vs prior period
             diff    = change vs prior period (e.g. payroll gains)
             qoq_ann = quarter-over-quarter % change, annualized
signal:    rule that colours the card green / amber / red
             target: distance from a target (green within `green`, amber within `amber`)
             range:  green if inside green range, amber if inside amber range, else red
                     (use -.inf / .inf for an open end, e.g. green: [1.5, .inf] = "above 1.5")
             real:   value minus another indicator (`deflator`, e.g. CPI) must clear `green`/`amber`
           optional `smooth: N` judges the average of the last N periods instead of the latest
             trend:  recent avg (`short` periods) vs prior avg (`long` periods);
                     moving in the `good` direction = green, within `tol` = amber
verify:    true = series ID needs confirming with pipeline/validate.py
=====================================================================

```

New in Phase 8: `subcategory` (from taxonomy.yaml) and `cycle` (leading, coincident, lagging).
Each file in config/indicators/ declares its `pillar`; the old `category` field is gone.

Shared settings (history length) are in config/settings.yaml.
