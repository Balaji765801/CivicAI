"""Priority scoring and fairness logic (plain Python, no AI needed)."""
import re, time

CATS = {"Drainage": 45, "Water Supply": 45, "Roads": 40, "Street Lighting": 35, "Waste": 35}
# Normalization references per ward. Replace these sample numbers with census / survey data.
# Expected support for a typical complaint = online residents x PARTICIPATION_RATE.
# Dividing a complaint's support by this "base" makes wards comparable, so low-internet wards are not penalised.
PARTICIPATION_RATE = 0.0009
WARDS = {"A": {"name": "Ward A – Kothrud", "population": 85000, "internet": 0.85},
         "B": {"name": "Ward B – Hadapsar", "population": 55000, "internet": 0.40},
         "C": {"name": "Ward C – Yerawada", "population": 38000, "internet": 0.35}}
for _w in WARDS.values():
    _w["base"] = round(_w["population"] * _w["internet"] * PARTICIPATION_RATE, 1)
STATUSES = ["Not started", "In progress", "Pending", "Resolved"]
WEIGHTS = {"sev": .4, "wait": .2, "aff": .2, "com": .2}
RULES = [(28, "safety hazard", r"accident|sparking|live wire|manhole|electrocut|collapse|fire|exposed wire"),
         (12, "vulnerable people nearby", r"school|child|hospital|elderly|patient|senior"),
         (10, "wide-area impact", r"overflow|flood|sewage|entire|no water|blocked|disease|stench"),
         (-8, "minor nuisance", r"flicker|tiles|minor|cosmetic|paint")]

def clamp(x):
    return max(0, min(100, x))

def rule_severity(category, text):
    """Keyword baseline. Also used as a safety net around the LLM answer."""
    s, hits, t = CATS.get(category, 35), [], text.lower()
    for w, label, pat in RULES:
        if re.search(pat, t):
            s += w
            hits.append(label)
    return clamp(s), hits

def band(total):
    return "Critical" if total >= 65 else "High" if total >= 55 else "Medium" if total >= 42 else "Low"

def priority(c, likes, ncom, fair=True):
    """c = complaint row. Returns score, band and the weighted parts (used for explanations)."""
    days = (time.time() - c["created_at"]) / 86400
    raw = likes + 0.5 * ncom
    com = clamp(raw / WARDS[c["ward"]]["base"] / 2 * 100) if fair else clamp(raw / 90 * 100)
    import math
    vals = {"sev": c["severity"], "wait": clamp(days / 14 * 100),
            "aff": clamp(math.log(1 + c["affected"]) / math.log(501) * 100), "com": com}
    parts = {k: WEIGHTS[k] * v for k, v in vals.items()}
    total = sum(parts.values())
    return {"score": round(total, 1), "band": band(total), "parts": {k: round(v, 1) for k, v in parts.items()},
            "community": round(com), "days": round(days, 1)}
