"""Turn one company's SEC "companyfacts" JSON into normalized statements.

Output (dict):
  annual:    {"ends": [...], "fy": [...], "items": {item: [v, ...]}}      oldest -> newest
  quarterly: {"ends": [...], "label": [...], "items": {item: [v, ...]}}  discrete quarters
  ttm:       {"end": date, "items": {item: v}}           trailing 12 months (flows) / latest (balances)
  ttm_prior: {"end": date, "items": {item: v}}           same, one year earlier
  sources:   {item: tag used for the latest value}
  filings:   [{form, accn, filed, end}]                  10-K / 10-Q filings found
  flags:     [str]                                       data-quality notes
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

from config import (ITEMS, DEI_SHARES, FORMS_OK, PER_SHARE_ITEMS, SHARE_COUNT_ITEMS,
                    ANNUAL_YEARS, QUARTERS)

# Flows that may be missing from 10-Qs; when no TTM value exists, use the last fiscal year
ANNUAL_FALLBACK = {"dna", "sbc", "interest_expense", "interest_paid"}

D = date.fromisoformat
TOL = 3  # days of tolerance when two dates must match


def _close(a: date, b: date, tol: int = TOL) -> bool:
    return abs((a - b).days) <= tol


# Items checked for filer scale errors (a value tagged in thousands or millions by mistake)
SCALE_CHECK = SHARE_COUNT_ITEMS | {"revenue", "total_assets", "current_assets", "current_liabilities",
                                   "total_liabilities", "equity", "cfo", "cash"}


def _fix_scale(best: dict) -> dict:
    vals = sorted(abs(v) for v, _ in best.values() if v)
    if len(vals) < 3:
        return best
    med = vals[len(vals) // 2]
    out = {}
    for k, (v, f) in best.items():
        if v and abs(v) / med < 2e-3:
            for factor in (1e3, 1e6):
                if 0.33 < abs(v) * factor / med < 3:
                    v = v * factor
                    break
        out[k] = (v, f)
    return out


def split_factor(filed: date, splits) -> float:
    """Product of split ratios that took effect after the fact was filed.
    Filings made after a split already show split-adjusted per-share data."""
    f = 1.0
    for d, ratio in splits:
        if d > filed:
            f *= ratio
    return f


class Series:
    """All facts of one tag, after de-duplication (latest filing wins)."""

    def __init__(self, rows, kind, item, splits):
        self.kind = kind
        best = {}
        for r in rows:
            if r.get("form") not in FORMS_OK:
                continue
            end = D(r["end"])
            start = D(r["start"]) if r.get("start") else None
            if kind == "dur" and start is None:
                continue
            if kind == "inst" and start is not None:
                continue
            filed = D(r["filed"])
            key = (start, end)
            if key not in best or filed > best[key][1]:
                best[key] = (float(r["val"]), filed)
        if item in SCALE_CHECK and best:
            best = _fix_scale(best)
        self.by_end = defaultdict(list)          # end -> [(start, val)]
        for (start, end), (val, filed) in best.items():
            if item in PER_SHARE_ITEMS:
                val = val / split_factor(filed, splits)
            elif item in SHARE_COUNT_ITEMS:
                val = val * split_factor(filed, splits)
            self.by_end[end].append((start, val))
        self.ends = sorted(self.by_end)

    @classmethod
    def merged(cls, series_list, kind, agg=None):
        """One series built from several tags: the first tag wins for each period
        (or the largest value when agg == "max"). Covers tag switches over time."""
        m = cls.__new__(cls)
        m.kind = kind
        keyed = {}
        for s in series_list:
            for end, rows in s.by_end.items():
                for start, val in rows:
                    k = (start, end)
                    if k not in keyed or (agg == "max" and val > keyed[k]):
                        keyed[k] = val
        m.by_end = defaultdict(list)
        for (start, end), val in keyed.items():
            m.by_end[end].append((start, val))
        m.ends = sorted(m.by_end)
        return m

    def instant_before(self, end, max_days=370):
        """Latest instant value on or before `end` (within max_days). Returns (value, date)."""
        for e in reversed(self.ends):
            if e <= end + timedelta(days=TOL) and (end - e).days <= max_days:
                return self.by_end[e][0][1], e
        return None, None

    def _at(self, end):
        """Facts that end on (or within TOL days of) a date."""
        if end in self.by_end:
            return self.by_end[end]
        for e in self.ends:
            if _close(e, end):
                return self.by_end[e]
        return []

    def instant(self, end):
        rows = self._at(end)
        return rows[0][1] if rows else None

    def duration(self, end, min_days, max_days, start_near=None):
        for start, val in self._at(end):
            days = (end - start).days
            if min_days <= days <= max_days and (start_near is None or _close(start, start_near, 7)):
                return val, start
        return None, None

    def annual(self, end):
        return self.duration(end, 340, 390)[0]

    def quarter(self, end, prev_end):
        """Discrete 3-month value ending at `end`. Uses a direct 3-month fact,
        or the difference of two year-to-date facts with the same start."""
        v, _ = self.duration(end, 75, 105)
        if v is not None:
            return v
        if prev_end is None:
            return None
        for start, val in self._at(end):
            days = (end - start).days
            if days < 150 or days > 390:
                continue
            for s2, v2 in self._at(prev_end):
                if s2 == start or _close(s2, start, 2):
                    return val - v2
        return None

    def ttm(self, end, fy_end):
        """Trailing 12 months ending at `end`: FY + YTD(current) - YTD(prior year)."""
        if fy_end is not None and _close(end, fy_end):
            return self.annual(fy_end)
        if fy_end is None:
            return None
        fy_val = self.annual(fy_end)
        if fy_val is None:
            return None
        ytd, ytd_start = self.duration(end, 75, 300, start_near=fy_end + timedelta(days=1))
        if ytd is None:
            return None
        ytd_days = (end - ytd_start).days
        target = end - timedelta(days=364)
        for e in self.ends:
            if abs((e - target).days) > 10:
                continue
            for s, v in self.by_end[e]:
                if abs((e - s).days - ytd_days) <= 10:
                    return fy_val + ytd - v
        return None


CLEAN_RATIOS = (1.5, 2, 3, 4, 5, 6, 8, 10, 15, 20, 25, 30, 40, 50, 100)


def _clean_ratio(r):
    for c in CLEAN_RATIOS:
        if abs(r / c - 1) < 0.015:
            return float(c)
        if abs(r * c - 1) < 0.015:
            return 1.0 / c
    return None


def detect_splits(facts):
    """Find stock splits inside the SEC data: a later filing restates the share count
    of an earlier period by a clean ratio (2, 3, 4, 10, ...). Returns [(date, ratio)],
    where `date` is the first filing that shows split-adjusted numbers."""
    found = []
    sources_ = [("WeightedAverageNumberOfDilutedSharesOutstanding", "shares", False),
                ("WeightedAverageNumberOfSharesOutstandingBasic", "shares", False),
                ("EarningsPerShareDiluted", "USD/shares", True),     # EPS moves the other way
                ("EarningsPerShareBasic", "USD/shares", True)]
    for tag, unit, inverse in sources_:
        rows = facts.get("us-gaap", {}).get(tag, {}).get("units", {}).get(unit, [])
        by = defaultdict(list)
        for r in rows:
            if r.get("form") not in FORMS_OK or not r.get("start"):
                continue
            val = float(r["val"])
            if inverse:
                if abs(val) < 0.5:      # small EPS values are too rounded to compare
                    continue
                val = 1.0 / val
            by[(r["start"], r["end"])].append((D(r["filed"]), val))
        for vals in by.values():
            vals.sort()
            vs = [v for _, v in vals]
            if min(vs) <= 0:
                continue
            # a value that changes and later returns to an earlier value is a tagging error
            changed, toggles = [], False
            for i in range(1, len(vs)):
                if abs(vs[i] / vs[i - 1] - 1) > 0.01:
                    if any(abs(vs[i] / x - 1) < 0.01 for x in vs[:i - 1]):
                        toggles = True
                    changed.append(i)
            if toggles:
                continue
            for i in changed:
                (f0, v0), (f1, v1) = vals[i - 1], vals[i]
                if f1 > f0 and 1e-2 < v1 / v0 < 1e2:   # x1000 = scale error, not a split
                    found.append((f0, f1, v1 / v0))
    # Add splits one at a time, earliest first. A restatement that spans two splits
    # is explained by the splits already found (no double counting).
    events = []
    for _ in range(10):
        cands = []
        for f0, f1, ratio in found:
            known = 1.0
            for d, r in events:
                if f0 < d <= f1:
                    known *= r
            res = _clean_ratio(ratio / known)
            if res and res != 1.0:
                cands.append((f1, res))
        # a real split restates several periods at about the same time
        cands = [(f, r) for f, r in cands
                 if sum(1 for f2, r2 in cands if r2 == r and abs((f2 - f).days) <= 120) >= 2]
        if not cands:
            break
        events.append(min(cands))
    return sorted(events)


def _merge_splits(sec, yahoo):
    """SEC-detected splits first; add a Yahoo split only if SEC has no match near it."""
    out = list(sec)
    for d, r in yahoo:
        if not any(abs(r - er) / r < 0.02 and abs((d - ed).days) < 400 for ed, er in sec):
            out.append((d, r))
    return sorted(out)


def _report_periods(facts):
    """Find the period end of each 10-K and 10-Q filing, and the company's
    own fiscal-year label for each 10-K."""
    k_end, q_end = {}, {}
    k_meta, q_meta = {}, {}
    for tag, body in facts.get("us-gaap", {}).items():
        for unit, rows in body.get("units", {}).items():
            for r in rows:
                form = r.get("form", "")
                if not r.get("start") or form not in FORMS_OK:
                    continue
                s, e = D(r["start"]), D(r["end"])
                days = (e - s).days
                accn = r["accn"]
                if form.startswith(("10-K", "20-F", "40-F")) and 340 <= days <= 390:
                    if accn not in k_end or e > k_end[accn]:
                        k_end[accn] = e
                        k_meta[accn] = (r.get("fy"), D(r["filed"]), form)
                elif form.startswith("10-Q") and 75 <= days <= 300:
                    if accn not in q_end or e > q_end[accn]:
                        q_end[accn] = e
                        q_meta[accn] = (r.get("fy"), r.get("fp"), D(r["filed"]), form)
    fy_ends = {}
    for accn, e in k_end.items():
        fy, filed, form = k_meta[accn]
        # keep the original filing's label (earliest filed)
        if e not in fy_ends or filed < fy_ends[e]["filed"]:
            fy_ends[e] = dict(fy=fy, filed=filed, accn=accn, form=form)
    q_ends = {}
    for accn, e in q_end.items():
        fy, fp, filed, form = q_meta[accn]
        if e in fy_ends:
            continue
        if e not in q_ends or filed < q_ends[e]["filed"]:
            q_ends[e] = dict(fy=fy, fp=fp, filed=filed, accn=accn, form=form)
    return fy_ends, q_ends


def _dei_shares(facts, splits):
    """Latest cover-page shares outstanding, summed across share classes."""
    rows = (facts.get("dei", {}).get(DEI_SHARES, {}).get("units", {}).get("shares", []))
    by_accn = defaultdict(dict)
    meta = {}
    for r in rows:
        key = (r["accn"], r["end"])
        by_accn[key][float(r["val"])] = True
        meta[key] = D(r["filed"])
    if not by_accn:
        return None, None
    key = max(by_accn, key=lambda k: (meta[k], k[1]))
    total = sum(by_accn[key].keys())
    total *= split_factor(meta[key], splits)
    return total, D(key[1])


def normalize(cf: dict, splits=(), sector: str = "") -> dict:
    facts = cf.get("facts", {})
    flags = []
    splits = _merge_splits(detect_splits(facts), sorted(splits))

    # Build Series for every tag of every item
    series, merged = {}, {}
    for item, spec in ITEMS.items():
        unit = spec.get("unit", "USD")
        lst = []
        for tag in spec["tags"]:
            rows = facts.get("us-gaap", {}).get(tag, {}).get("units", {}).get(unit)
            if rows:
                lst.append((tag, Series(rows, spec["kind"], item, splits)))
        series[item] = lst
        merged[item] = Series.merged([x[1] for x in lst], spec["kind"], spec.get("agg")) if len(lst) > 1 else None

    fy_ends_map, q_ends_map = _report_periods(facts)
    fy_ends = sorted(fy_ends_map)
    all_ends = sorted(set(fy_ends) | set(q_ends_map))
    if not all_ends:
        return dict(error="no 10-K or 10-Q data found")
    if not fy_ends:
        flags.append("No annual report (10-K) yet; figures come from quarterly reports")

    def pick(item, fn):
        """Apply fn(series) across the item's tags; return (value, tag)."""
        spec = ITEMS[item]
        vals = []
        for tag, s in series[item]:
            v = fn(s)
            if v is not None:
                if spec.get("agg") != "max":
                    return v, tag
                vals.append((v, tag))
        if vals:
            return max(vals, key=lambda x: x[0])
        if merged.get(item) is not None:
            v = fn(merged[item])
            if v is not None:
                return v, "+".join(t for t, _ in series[item][:3]) + " (combined)"
        return None, None

    def prev_end(e):
        i = all_ends.index(e)
        return all_ends[i - 1] if i > 0 else None

    def four_quarters(s, e):
        i = all_ends.index(e)
        if i < 4 or not (350 <= (e - all_ends[i - 4]).days <= 380):
            return None
        vals = [s.quarter(q, all_ends[all_ends.index(q) - 1]) for q in all_ends[i - 3:i + 1]]
        return sum(vals) if all(v is not None for v in vals) else None

    def fy_end_before(e):
        cands = [f for f in fy_ends if f <= e + timedelta(days=TOL)]
        return cands[-1] if cands else None

    sources = {}
    older = {}
    # A company that uses its own (non-standard) revenue tag has no usable revenue line in the SEC data.
    # Then: total revenues = total costs and expenses + pretax income.
    no_revenue_tag = "financ" not in sector.lower() and not any(
        r["val"] and D(r["end"]) >= all_ends[-1] - timedelta(days=3 * 365)
        for tag in ITEMS["revenue"]["tags"]
        for r in facts.get("us-gaap", {}).get(tag, {}).get("units", {}).get("USD", []))

    def values_at(mode, e):
        out = {}
        for item, spec in ITEMS.items():
            if spec["kind"] == "inst":
                v, tag = pick(item, lambda s: s.instant(e))
                if v is None and mode == "ttm" and series[item]:
                    # latest balance-sheet value: use the most recent earlier date (within a year)
                    cand = [(s.instant_before(e), t) for t, s in series[item]]
                    cand = [(vd, t) for vd, t in cand if vd[0] is not None]
                    if cand:
                        (v, d_used), tag = max(cand, key=lambda x: x[0][1])
                        older[item] = d_used
            elif mode == "annual":
                v, tag = pick(item, lambda s: s.annual(e))
            elif item in SHARE_COUNT_ITEMS:
                # weighted-average share counts are not additive: use the latest period as reported
                v, tag = pick(item, lambda s: s.duration(e, 75, 105)[0])
                if v is None and mode == "ttm":
                    v, tag = pick(item, lambda s: s.duration(e, 75, 390)[0])
            elif mode == "quarter":
                pe = prev_end(e)
                v, tag = pick(item, lambda s: s.quarter(e, pe))
            else:  # ttm
                fe = fy_end_before(e)
                v, tag = pick(item, lambda s: s.ttm(e, fe))
                if v is None:
                    v, tag = pick(item, lambda s: four_quarters(s, e))
                if v is None and item in ANNUAL_FALLBACK and fe is not None:
                    v, tag = pick(item, lambda s: s.annual(fe))
            out[item] = v
            if tag and item not in sources:
                sources[item] = tag
        if no_revenue_tag and not out.get("revenue"):
            c, p = out.get("costs_total"), out.get("pretax_income")
            out["revenue"] = c + p if c is not None and p is not None and c + p > 0 else None
            if out["revenue"]:
                sources["revenue"] = "CostsAndExpenses + pretax income (estimate)"
        _derive(out, sector)
        return out

    # ---- annual ----
    a_ends = fy_ends[-ANNUAL_YEARS:]
    annual_rows = [values_at("annual", e) for e in reversed(a_ends)][::-1]
    sources.clear()  # sources should describe the latest period; recompute below

    # ---- TTM (latest) ----
    latest = all_ends[-1]
    ttm = values_at("ttm", latest)
    older_latest = dict(older)
    # balance sheet items at latest date already come from instant()
    # ---- TTM one year earlier ----
    prior_target = latest - timedelta(days=364)
    prior_cands = sorted((e for e in all_ends if abs((e - prior_target).days) <= 12),
                         key=lambda e: abs((e - prior_target).days))
    ttm_prior = values_at("ttm", prior_cands[0]) if prior_cands else None

    # ---- quarterly ----
    q_list = all_ends[-QUARTERS:]
    q_rows = [values_at("quarter", e) for e in q_list]
    q_labels = []
    for e in q_list:
        if e in fy_ends_map:
            q_labels.append(f"Q4 FY{fy_ends_map[e]['fy'] or e.year}")
        else:
            m = q_ends_map[e]
            q_labels.append(f"{m['fp'] or 'Q'} FY{m['fy'] or e.year}")

    if no_revenue_tag and ttm.get("revenue"):
        flags.append("Revenue estimated as total costs + pretax income (no standard revenue tag)")

    # shares outstanding (cover page)
    so, so_date = _dei_shares(facts, splits)
    if so is None or (so_date and (latest - so_date).days > 200):
        so2 = ttm.get("shares_out_bs")
        if so2:
            so, so_date = so2, latest
            flags.append("Shares outstanding from balance sheet (no cover-page count)")
        elif ttm.get("shares_diluted"):
            so, so_date = ttm["shares_diluted"], latest
            flags.append("Shares outstanding estimated from diluted average shares")
        else:
            so, so_date = None, None
            flags.append("Shares outstanding estimated: no current cover-page count")

    # No debt tag at all in 3 years and tiny interest cost: treat as debt-free
    if ttm.get("total_debt") is None:
        debt_items = ("debt_current", "ltd_current", "st_borrowings", "ltd_noncurrent", "ltd_total",
                      "debt_and_leases", "secured_debt", "unsecured_debt", "senior_notes", "notes_payable",
                      "conv_debt", "conv_debt_cur", "credit_lines", "subordinated_debt", "debt_evidence")
        cutoff = latest - timedelta(days=3 * 365)
        any_debt = any(e >= cutoff for k in debt_items for _, s_ in series[k] for e in s_.ends)
        rv = ttm.get("revenue")
        small = lambda x: x is None or (rv and abs(x) / rv < 0.003)  # noqa: E731
        if not any_debt and small(ttm.get("interest_expense")) and small(ttm.get("interest_paid")):
            ttm["total_debt"] = 0.0
            if ttm.get("cash") is not None:
                ttm["net_debt"] = -ttm["cash"] - (ttm.get("st_investments") or 0)
            sources["total_debt"] = "no debt reported"
        else:
            flags.append("Debt not found in standard tags (debt ratios and EV are blank)")
    # data checks
    key_older = [ITEMS[k]["label"] for k in older_latest if k in ("total_assets", "equity", "current_assets",
                                                                     "current_liabilities")]
    if key_older:
        flags.append(f"Latest quarter lacks some balance-sheet lines; used earlier values for: {', '.join(key_older)}")
    if ttm.get("revenue") is None:
        flags.append("No revenue found for the trailing 12 months")
    if ttm.get("eps_diluted") is None:
        flags.append("No diluted EPS found for the trailing 12 months")
    stale = (date.today() - latest).days
    if stale > 200:
        flags.append(f"Latest filing period ended {latest.isoformat()} ({stale} days ago)")

    def cols(rows):
        keys = list(rows[0].keys()) if rows else []
        return {k: [r.get(k) for r in rows] for k in keys}

    filings = []
    for e, m in fy_ends_map.items():
        filings.append(dict(form=m["form"], accn=m["accn"], filed=m["filed"].isoformat(), end=e.isoformat(), fy=m["fy"], fp="FY"))
    for e, m in q_ends_map.items():
        filings.append(dict(form=m["form"], accn=m["accn"], filed=m["filed"].isoformat(), end=e.isoformat(), fy=m["fy"], fp=m["fp"]))
    filings.sort(key=lambda f: f["end"])

    return dict(
        annual=dict(ends=[e.isoformat() for e in a_ends],
                    fy=[fy_ends_map[e]["fy"] or e.year for e in a_ends],
                    items=cols(annual_rows)),
        quarterly=dict(ends=[e.isoformat() for e in q_list], label=q_labels, items=cols(q_rows)),
        ttm=dict(end=latest.isoformat(), items=ttm),
        ttm_prior=dict(end=prior_cands[0].isoformat(), items=ttm_prior) if ttm_prior else None,
        shares_out=so, shares_out_date=so_date.isoformat() if so_date else None,
        sources=sources,
        filings=filings[-24:],
        splits=[[d.isoformat(), r] for d, r in splits],
        flags=flags,
    )


def _derive(v: dict, sector: str):
    """Fill derived lines and fallbacks for one period (in place)."""
    def g(k):
        return v.get(k)

    # EPS from net income / diluted shares when no EPS tag exists
    if g("eps_diluted") is None and g("net_income") is not None and g("shares_diluted"):
        v["eps_diluted"] = g("net_income") / g("shares_diluted")
    # Banks: revenue = net interest income + noninterest income. Banks often tag only their
    # fee income as "revenue from contracts with customers", which is a small part.
    if g("net_interest_income") is not None and g("noninterest_income") is not None:
        bank = g("net_interest_income") + g("noninterest_income")
        if bank > 0 and (g("revenue") is None or g("revenue") < 0.6 * bank):
            v["revenue"] = bank
    if g("gross_profit") is None and g("revenue") is not None and g("cost_of_revenue") is not None:
        v["gross_profit"] = g("revenue") - g("cost_of_revenue")
    # EBIT / EBITDA
    if g("operating_income") is not None:
        v["ebit"] = g("operating_income")
    elif g("pretax_income") is not None and g("interest_expense") is not None:
        v["ebit"] = g("pretax_income") + g("interest_expense")
    else:
        v["ebit"] = None
    v["ebitda"] = v["ebit"] + g("dna") if v["ebit"] is not None and g("dna") is not None else None
    # Free cash flow
    if g("cfo") is not None and g("capex") is not None:
        v["fcf"] = g("cfo") - g("capex")
    elif g("cfo") is not None and sector == "Financials":
        v["fcf"] = g("cfo")
    else:
        v["fcf"] = None
    # Debt
    cur = g("debt_current")
    if cur is None and (g("ltd_current") is not None or g("st_borrowings") is not None):
        cur = (g("ltd_current") or 0) + (g("st_borrowings") or 0)
    lt = g("ltd_noncurrent")
    if lt is None and g("ltd_total") is not None:
        lt = g("ltd_total") - (g("ltd_current") or 0)
    if cur is None and lt is None:
        v["total_debt"] = _other_debt(v)   # None = unknown (not zero)
    else:
        v["total_debt"] = (cur or 0) + (lt or 0)
    if v["total_debt"] is not None and g("cash") is not None:
        v["net_debt"] = v["total_debt"] - g("cash") - (g("st_investments") or 0)
    else:
        v["net_debt"] = None
    # Liabilities fallback
    if g("total_liabilities") is None and g("liabilities_and_equity") is not None and g("equity_total") is not None:
        v["total_liabilities"] = g("liabilities_and_equity") - g("equity_total")


def _other_debt(v):
    """Debt from less common tags (REITs, some tech). Groups do not overlap."""
    g = lambda k: v.get(k)  # noqa: E731
    if g("debt_and_leases") is not None:
        return g("debt_and_leases")
    parts = []
    notes = [x for x in (
        g("unsecured_debt"),
        (g("senior_notes") or 0) + (g("senior_notes_cur") or 0) if g("senior_notes") is not None else None,
        (g("notes_payable") or 0) + (g("notes_payable_cur") or 0) if g("notes_payable") is not None else None,
    ) if x is not None]
    if notes:
        parts.append(max(notes))
    for k in ("secured_debt", "subordinated_debt", "credit_lines"):
        if g(k) is not None:
            parts.append(g(k))
    if g("conv_debt") is not None or g("conv_debt_cur") is not None:
        parts.append((g("conv_debt") or 0) + (g("conv_debt_cur") or 0))
    return sum(parts) if parts else None
