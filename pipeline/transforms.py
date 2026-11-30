"""Turn raw source series into display series, derived indicators and signals."""
from datetime import date
from statistics import mean

PERIODS_PER_YEAR = {"M": 12, "Q": 4, "W": 52, "D": 260}


def _d(s):
    return date.fromisoformat(s)


def _year_earlier(s):
    d = _d(s)
    try:
        return d.replace(year=d.year - 1).isoformat()
    except ValueError:          # Feb 29
        return d.replace(year=d.year - 1, day=28).isoformat()


def value_at_or_before(points, target_iso):
    """Last value whose date <= target_iso (points sorted ascending)."""
    best = None
    for dt, v in points:
        if dt <= target_iso:
            best = (dt, v)
        else:
            break
    return best


# ------------------------------ transforms ---------------------------------
def _shift_month(iso, k):
    d = _d(iso)
    m = d.month - 1 + k
    return date(d.year + m // 12, m % 12 + 1, 1).isoformat()


def apply_transform(points, transform, freq, estimated=None):
    """`estimated` (optional set) collects base dates that had to be interpolated."""
    if transform in (None, "level"):
        return list(points)
    out = []
    if transform == "yoy":
        lookup = dict(points)
        for i, (dt, v) in enumerate(points):
            base = _year_earlier(dt)
            prev = lookup.get(base)
            if prev is None and freq == "M" and points[0][0] < base:
                # A month the source never published (e.g. US CPI, Oct 2025 shutdown):
                # estimate it as the geometric mean of the neighbouring months.
                a, c = lookup.get(_shift_month(base, -1)), lookup.get(_shift_month(base, 1))
                if a and c:
                    prev = (a * c) ** 0.5
                    if estimated is not None:
                        estimated.add(base)
            if prev is None and freq in ("W", "D"):
                hit = value_at_or_before(points[:i], base)
                prev = hit[1] if hit else None
            if prev:
                out.append((dt, (v / prev - 1) * 100))
        return out
    for (d0, v0), (d1, v1) in zip(points, points[1:]):
        if transform == "mom" and v0:
            out.append((d1, (v1 / v0 - 1) * 100))
        elif transform == "diff":
            out.append((d1, v1 - v0))
        elif transform == "qoq_ann" and v0:
            out.append((d1, ((v1 / v0) ** 4 - 1) * 100))
    if transform not in ("mom", "diff", "qoq_ann"):
        raise ValueError(f"Unknown transform: {transform}")
    return out


# --------------------------- derived indicators ----------------------------
def derive(formula, inputs):
    if formula == "spread":                       # inputs[0] - inputs[1], matched dates
        a, b = dict(inputs[0]), dict(inputs[1])
        return [(dt, a[dt] - b[dt]) for dt in sorted(a.keys() & b.keys())]
    if formula == "sahm":                         # 3m avg unemployment minus its prior-12m low
        u = inputs[0]
        ma3 = [(u[i][0], mean(v for _, v in u[i - 2:i + 1])) for i in range(2, len(u))]
        out = []
        for i in range(12, len(ma3)):
            low = min(v for _, v in ma3[i - 12:i])
            out.append((ma3[i][0], ma3[i][1] - low))
        return out
    raise ValueError(f"Unknown formula: {formula}")


# -------------------------------- signals ----------------------------------
PERIOD_WORD = {"M": "months", "Q": "quarters", "W": "weeks", "D": "days"}


def describe_rule(rule, freq):
    """Plain-language explanation of a signal rule, shown in the dashboard."""
    if not rule:
        return "No health rule: shown for context."
    k = rule["type"]
    if k == "target":
        return (f"Green within {rule['green']} points of the {rule['target']}% target, "
                f"amber within {rule['amber']}, red beyond that.")
    if k == "range":
        (g0, g1), (a0, a1) = rule["green"], rule["amber"]
        g = f"below {g1}" if g0 <= -10 else f"above {g0}" if g1 >= 10 else f"between {g0} and {g1}"
        a = f"below {a1}" if a0 <= -10 else f"above {a0}" if a1 >= 10 else f"between {a0} and {a1}"
        return f"Green {g}, amber {a}, red otherwise."
    if k == "trend":
        w = PERIOD_WORD.get(freq, "periods")
        better = "rising" if rule["good"] == "up" else "falling"
        return (f"Compares the average of the last {rule.get('short', 3)} {w} with the "
                f"{rule.get('long', 12)} before. Green when {better}, amber when roughly flat "
                f"(within {rule.get('tol', 0)}), red when moving the wrong way.")
    return ""
def compute_signal(points, rule):
    """Return 'green' | 'amber' | 'red' | None."""
    if not rule or not points:
        return None
    v = points[-1][1]
    kind = rule["type"]
    if kind == "target":
        gap = abs(v - rule["target"])
        return "green" if gap <= rule["green"] else "amber" if gap <= rule["amber"] else "red"
    if kind == "range":
        g, a = rule["green"], rule["amber"]
        if g[0] <= v <= g[1]:
            return "green"
        return "amber" if a[0] <= v <= a[1] else "red"
    if kind == "trend":
        s, l = rule.get("short", 3), rule.get("long", 12)
        if len(points) < s + l:
            return None
        recent = mean(x for _, x in points[-s:])
        prior = mean(x for _, x in points[-(s + l):-s])
        delta = recent - prior
        if abs(delta) <= rule.get("tol", 0):
            return "amber"
        improving = delta > 0 if rule["good"] == "up" else delta < 0
        return "green" if improving else "red"
    raise ValueError(f"Unknown signal type: {kind}")


SIGNAL_SCORE = {"green": 1.0, "amber": 0.5, "red": 0.0}


def health_score(signals):
    scored = [SIGNAL_SCORE[s] for s in signals if s in SIGNAL_SCORE]
    return round(100 * mean(scored)) if scored else None


# ------------------------------ card summary -------------------------------
SPARK_POINTS = {"M": 36, "Q": 16, "W": 52, "D": 260}


def summarize(points, freq, decimals=1):
    if not points:
        return None
    r = lambda x: None if x is None else round(x, decimals) + 0.0  # +0.0 avoids '-0.0'
    last_dt, last_v = points[-1]
    prior = points[-2] if len(points) > 1 else None
    year_ago = value_at_or_before(points, _year_earlier(last_dt))
    spark = points[-SPARK_POINTS.get(freq, 36):]
    if freq == "D":
        spark = spark[::5] + ([spark[-1]] if spark and spark[-1] != spark[::5][-1] else [])
    return {
        "date": last_dt,
        "value": r(last_v),
        "prior_date": prior[0] if prior else None,
        "prior_value": r(prior[1]) if prior else None,
        "change": r(last_v - prior[1]) if prior else None,
        "year_ago_value": r(year_ago[1]) if year_ago else None,
        "spark": [[d, r(v)] for d, v in spark],
    }
