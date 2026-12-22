"""Indicator calculations. One function, compute(), per company.

Every metric in METRICS appears in the database and in the app.
fmt:    usd | big | x | pct | num | int
better: "high" or "low" (used for colour hints in the app), or "" if neutral
"""
from __future__ import annotations

import math
from datetime import date, timedelta
from statistics import median

M = []


def _m(key, label, group, fmt, better="", desc="", short=None):
    M.append(dict(key=key, label=label, group=group, fmt=fmt, better=better, desc=desc, short=short or label))


# ---- Overview
_m("price", "Price", "Overview", "usd", "", "Last price")
_m("market_cap", "Market cap", "Overview", "big", "", "Price x shares outstanding", short="Mkt cap")
_m("ev", "Enterprise value", "Overview", "big", "", "Market cap + debt - cash (not for Financials)", short="EV")
# ---- Valuation
_m("pe", "P/E", "Valuation", "x", "low", "Price / diluted EPS, trailing 12 months")
_m("pe_avg_5y", "P/E 5y avg", "Valuation", "x", "low", "Average P/E at the last 5 fiscal-year ends")
_m("pe_vs_avg", "P/E vs 5y avg", "Valuation", "pct", "low", "Current P/E relative to its 5-year average", short="P/E vs avg")
_m("peg_5y", "PEG (5y)", "Valuation", "x", "low", "P/E / 5-year EPS growth rate (historical)")
_m("peg_3y", "PEG (3y)", "Valuation", "x", "low", "P/E / 3-year EPS growth rate (historical)")
_m("ps", "P/S", "Valuation", "x", "low", "Market cap / revenue, TTM")
_m("pb", "P/B", "Valuation", "x", "low", "Market cap / shareholders' equity")
_m("p_fcf", "P/FCF", "Valuation", "x", "low", "Market cap / free cash flow, TTM")
_m("ev_ebitda", "EV/EBITDA", "Valuation", "x", "low", "Enterprise value / EBITDA, TTM")
_m("ev_sales", "EV/Sales", "Valuation", "x", "low", "Enterprise value / revenue, TTM")
_m("earnings_yield", "Earnings yield", "Valuation", "pct", "high", "EPS / price", short="Earn. yield")
_m("fcf_yield", "FCF yield", "Valuation", "pct", "high", "Free cash flow / market cap")
# ---- Growth
_m("rev_growth", "Revenue growth (TTM)", "Growth", "pct", "high", "TTM revenue vs. TTM one year earlier", short="Rev growth")
_m("rev_cagr_3y", "Revenue CAGR 3y", "Growth", "pct", "high", "Annual growth rate over 3 fiscal years", short="Rev 3y")
_m("rev_cagr_5y", "Revenue CAGR 5y", "Growth", "pct", "high", "Annual growth rate over 5 fiscal years", short="Rev 5y")
_m("eps_growth", "EPS growth (TTM)", "Growth", "pct", "high", "TTM diluted EPS vs. one year earlier", short="EPS growth")
_m("eps_cagr_3y", "EPS CAGR 3y", "Growth", "pct", "high", "Annual EPS growth rate over 3 fiscal years", short="EPS 3y")
_m("eps_cagr_5y", "EPS CAGR 5y", "Growth", "pct", "high", "Annual EPS growth rate over 5 fiscal years", short="EPS 5y")
_m("fcf_cagr_5y", "FCF CAGR 5y", "Growth", "pct", "high", "Annual free-cash-flow growth over 5 fiscal years", short="FCF 5y")
_m("bvps_cagr_5y", "Book value/share CAGR 5y", "Growth", "pct", "high", "Annual growth of equity per share", short="BVPS 5y")
_m("share_change_5y", "Share count change 5y", "Growth", "pct", "low", "Annual change in diluted shares (negative = buybacks)", short="Shares 5y")
# ---- Profitability
_m("gross_margin", "Gross margin", "Profitability", "pct", "high", "Gross profit / revenue, TTM", short="Gross mgn")
_m("op_margin", "Operating margin", "Profitability", "pct", "high", "Operating income / revenue, TTM", short="Op margin")
_m("net_margin", "Net margin", "Profitability", "pct", "high", "Net income / revenue, TTM", short="Net margin")
_m("fcf_margin", "FCF margin", "Profitability", "pct", "high", "Free cash flow / revenue, TTM", short="FCF margin")
_m("roe", "ROE", "Profitability", "pct", "high", "Net income / average equity, TTM")
_m("roa", "ROA", "Profitability", "pct", "high", "Net income / average assets, TTM")
_m("roic", "ROIC", "Profitability", "pct", "high", "After-tax EBIT / average (debt + equity), TTM")
_m("roic_avg_5y", "ROIC 5y avg", "Profitability", "pct", "high", "Average ROIC over the last 5 fiscal years", short="ROIC 5y")
# ---- Financial health
_m("current_ratio", "Current ratio", "Health", "x", "high", "Current assets / current liabilities", short="Current")
_m("quick_ratio", "Quick ratio", "Health", "x", "high", "(Cash + short-term investments + receivables) / current liabilities", short="Quick")
_m("debt_equity", "Debt/Equity", "Health", "x", "low", "Total debt / shareholders' equity")
_m("net_debt_ebitda", "Net debt/EBITDA", "Health", "x", "low", "(Debt - cash) / EBITDA, TTM", short="ND/EBITDA")
_m("interest_coverage", "Interest coverage", "Health", "x", "high", "EBIT / interest expense, TTM", short="Int. cover")
_m("altman_z", "Altman Z-score", "Health", "num", "high", "Bankruptcy-risk score; > 3 is safe, < 1.8 is distress (not for Financials)", short="Altman Z")
_m("piotroski", "Piotroski F-score", "Health", "int", "high", "9 tests of profit, leverage and efficiency trends (0-9)", short="F-score")
# ---- Dividends
_m("div_yield", "Dividend yield", "Dividends", "pct", "high", "Dividends paid in the last 12 months / price", short="Yield")
_m("fwd_yield", "Forward yield", "Dividends", "pct", "high", "Latest regular dividend x payments per year / price", short="Fwd yield")
_m("payout_ratio", "Payout ratio", "Dividends", "pct", "low", "Dividends per share / EPS, TTM", short="Payout")
_m("fcf_payout", "FCF payout", "Dividends", "pct", "low", "Dividends paid / free cash flow, TTM")
_m("dgr_1y", "Dividend growth 1y", "Dividends", "pct", "high", "Change in the annual dividend rate over 1 year", short="DGR 1y")
_m("dgr_3y", "Dividend growth 3y", "Dividends", "pct", "high", "Annual dividend growth rate over 3 years", short="DGR 3y")
_m("dgr_5y", "Dividend growth 5y", "Dividends", "pct", "high", "Annual dividend growth rate over 5 years", short="DGR 5y")
_m("dgr_10y", "Dividend growth 10y", "Dividends", "pct", "high", "Annual dividend growth rate over 10 years", short="DGR 10y")
_m("div_streak", "Years of increases", "Dividends", "int", "high", "Consecutive years with a higher dividend rate", short="Streak")
_m("shareholder_yield", "Shareholder yield", "Dividends", "pct", "high", "(Dividends + buybacks) / market cap, TTM", short="Sh. yield")
# ---- Per share
_m("eps", "EPS (TTM)", "Per share", "usd", "", "Diluted EPS, trailing 12 months", short="EPS")
_m("dps", "Dividends/share (TTM)", "Per share", "usd", "", "Dividends in the last 12 months", short="DPS")
_m("fcf_ps", "FCF/share", "Per share", "usd", "", "Free cash flow per share, TTM", short="FCF/sh")
_m("bvps", "Book value/share", "Per share", "usd", "", "Shareholders' equity per share", short="BVPS")
# ---- Returns
_m("ret_1y", "Total return 1y", "Returns", "pct", "high", "Price change plus dividends, 12 months", short="Return 1y")
_m("ret_3y", "Total return 3y (ann.)", "Returns", "pct", "high", "Annualized total return, 3 years", short="Return 3y")
_m("ret_5y", "Total return 5y (ann.)", "Returns", "pct", "high", "Annualized total return, 5 years", short="Return 5y")
_m("off_high", "From 52w high", "Returns", "pct", "", "Price vs. 52-week high", short="vs 52w high")

METRICS = M
METRIC_KEYS = [m["key"] for m in M]

# Annual history rows shown in the app's "Ratios" table
HISTORY = [
    ("revenue_growth", "Revenue growth", "pct"),
    ("gross_margin", "Gross margin", "pct"),
    ("op_margin", "Operating margin", "pct"),
    ("net_margin", "Net margin", "pct"),
    ("fcf_margin", "FCF margin", "pct"),
    ("roe", "ROE", "pct"),
    ("roic", "ROIC", "pct"),
    ("eps", "EPS (diluted)", "usd"),
    ("dps", "Dividends/share", "usd"),
    ("payout_ratio", "Payout ratio", "pct"),
    ("fcf_ps", "FCF/share", "usd"),
    ("bvps", "Book value/share", "usd"),
    ("pe", "P/E at year end", "x"),
    ("debt_equity", "Debt/Equity", "x"),
    ("current_ratio", "Current ratio", "x"),
    ("shares", "Diluted shares", "big0"),
]


# ------------------------------------------------------------------ helpers
def div(a, b):
    if a is None or b is None or b == 0:
        return None
    return a / b


def pos_div(a, b):
    """a / b only when b > 0 (multiples on negative earnings are not meaningful)."""
    if a is None or b is None or b <= 0:
        return None
    return a / b


def cagr(old, new, years):
    if old is None or new is None or old <= 0 or new <= 0 or years <= 0:
        return None
    return (new / old) ** (1 / years) - 1


def avg(a, b):
    if a is None:
        return b
    if b is None:
        return a
    return (a + b) / 2


def tax_rate(v):
    t = div(v.get("income_tax"), v.get("pretax_income"))
    if t is None or v.get("pretax_income", 0) <= 0:
        return 0.21
    return min(max(t, 0.0), 0.35)


def roic_of(v, ic_prev=None):
    ebit = v.get("ebit")
    if ebit is None or v.get("equity") is None:
        return None
    ic = (v.get("total_debt") or 0) + v["equity"]
    ic = avg(ic, ic_prev)
    if ic is None or ic <= 0:
        return None
    return ebit * (1 - tax_rate(v)) / ic


def invested_capital(v):
    """Book capital: debt + shareholders' equity. Cash is not subtracted, because cash-rich
    companies would then show ROIC in the hundreds of percent."""
    if v is None or v.get("equity") is None:
        return None
    return (v.get("total_debt") or 0) + v["equity"]


# ---------------------------------------------------------------- dividends
class Dividends:
    """Regular-dividend rate over time, from ex-dividend history."""

    def __init__(self, divs):
        pts = [(date.fromisoformat(d), a) for d, a in divs if a and a > 0]
        pts.sort()
        reg = []
        for i, (d, a) in enumerate(pts):
            window = [x[1] for x in pts[max(0, i - 4):i]] + [x[1] for x in pts[i + 1:i + 3]]
            if len(window) >= 3 and a > 1.8 * median(window):
                continue  # special dividend
            reg.append((d, a))
        self.all = pts
        self.reg = reg

    def freq_at(self, t):
        past = [d for d, _ in self.reg if d <= t]
        gaps = [(b - a).days for a, b in zip(past[-4:], past[-4:][1:])]
        if len(gaps) == 3 and max(gaps) <= 45:
            return 12     # a change to monthly payments shows here before the 12-month count does
        if past and (t - self.reg[0][0]).days < 330:
            # the first year of payments: a 12-month count is too low, so use the spacing of the first payments
            first = [d for d, _ in self.reg[:5]]
            gaps = [(b - a).days for a, b in zip(first, first[1:])]
            if len(gaps) >= 2:
                g = median(gaps)
                return 12 if g <= 45 else 4 if g <= 135 else 2 if g <= 270 else 1
        n = sum(1 for d, _ in self.reg if t - timedelta(days=365) < d <= t)
        # snap to a normal schedule; use 400-day window if the count is borderline
        if n == 0:
            return 0
        for f in (12, 4, 2, 1):
            if n >= f * 0.75:
                return f
        return 1

    def rate_at(self, t):
        prior = [(d, a) for d, a in self.reg if d <= t]
        if not prior:
            return 0.0
        d, a = prior[-1]
        f = self.freq_at(t) or self.freq_at(d)
        if f == 0:
            return 0.0
        gap = 365 / f
        if (t - d).days > gap * 1.6 + 20:
            return 0.0  # suspended
        return a * f

    def ttm(self, t):
        return sum(a for d, a in self.all if t - timedelta(days=365) < d <= t)

    def last_date(self):
        return self.reg[-1][0] if self.reg else None


def fill_dividend_gaps(divs, quarterly):
    """Put back quarterly dividends that the price source left out.

    A gap of two or three quarters is filled only if the company paid a steady quarterly dividend before and after,
    did not cut it, and the filings show dividend payments in the gap. (In a real suspension the filings show no
    payment.) Some filers have no separate Q4 value: one confirmed quarter is then enough. The amount is the old or the new rate, whichever is nearer to the filings.
    Returns (dividends, number added)."""
    pts = sorted((date.fromisoformat(d), a) for d, a in divs if a and a > 0)
    ends = [date.fromisoformat(str(e)[:10]) for e in quarterly.get("ends") or []]
    it = quarterly.get("items") or {}
    paid, shares = it.get("dividends_paid") or [], it.get("shares_diluted") or []
    declared = it.get("dps_declared") or []
    add = []
    for i in range(3, len(pts) - 1):
        (d0, a0), (d1, a1) = pts[i], pts[i + 1]
        missing = round((d1 - d0).days / 91.3) - 1
        before = [(y[0] - x[0]).days for x, y in zip(pts[i - 3:i], pts[i - 2:i + 1])]
        if missing not in (1, 2) or a1 < a0 or any(not 45 <= g <= 135 for g in before):
            continue
        step, new, seen, est = (d1 - d0) / (missing + 1), [], 0, a0
        for k in range(1, missing + 1):
            d = d0 + step * k
            q = next((j for j, e in enumerate(ends) if e - timedelta(days=92) < d <= e), None)
            p = paid[q] if q is not None and q < len(paid) else None
            if p is not None and p <= 0:
                break
            if p:
                seen += 1
                if q < len(shares) and shares[q]:
                    est = p / shares[q]
            elif q is not None and q < len(declared) and declared[q] and declared[q] > 0:
                seen, est = seen + 1, declared[q]
            new.append((d, min((a0, a1), key=lambda a: abs(a - est))))
        if len(new) == missing and seen:
            add += new
    return [[d.isoformat(), a] for d, a in sorted(pts + add)], len(add)


def _years_ago(t, n):
    return t - timedelta(days=round(365.25 * n))


# ------------------------------------------------------------------- compute
def compute(info: dict, norm: dict, px: dict | None, today: date, overrides: dict | None = None):
    """Return (latest metrics dict, annual history dict, extra flags)."""
    ov = overrides or {}
    flags = []
    fin = info.get("sector") == "Financials"
    t = norm["ttm"]["items"]
    tp = (norm.get("ttm_prior") or {}).get("items") or {}
    ann = norm["annual"]["items"]
    n_years = len(norm["annual"]["ends"])
    ratio = ov.get("share_class_ratio", 1)

    def A(k, i):
        """Annual value; i counts back from the latest year (0 = latest)."""
        s = ann.get(k) or []
        j = len(s) - 1 - i
        return s[j] if 0 <= j < len(s) else None

    price = px.get("price") if px else None
    if px and px.get("months"):   # one row per month (some sources repeat the current month)
        dedup = {}
        for m_ in px["months"]:
            dedup[m_[0]] = m_
        px = dict(px, months=[dedup[k] for k in sorted(dedup)])
    extra = {"streak_capped": False}
    out = {k: None for k in (m["key"] for m in METRICS)}
    out["price"] = price

    # ---- per share basics (adjust for share-class conversion, e.g. BRK.B)
    eps = t.get("eps_diluted")
    if eps is None and t.get("net_income") is not None and t.get("shares_diluted"):
        eps = t["net_income"] / t["shares_diluted"]
    eps_prior = tp.get("eps_diluted")
    if eps is not None:
        eps /= ratio
    if eps_prior is not None:
        eps_prior /= ratio
    shares = norm.get("shares_out")
    if ratio != 1 and t.get("shares_diluted") and not ov.get("class_ratios"):
        shares = t["shares_diluted"] * ratio
    if eps is None and t.get("net_income") is not None and shares:
        eps = t["net_income"] / shares   # no EPS or share tags (several share classes)
        flags.append("EPS estimated as net income / shares outstanding")
    # sanity: compare share count with net income / EPS
    if shares and eps and t.get("net_income") and eps * ratio != 0:
        implied = t["net_income"] / eps
        if implied > 0 and not (0.6 < shares / implied < 1.6):
            flags.append(f"Share count ({shares/1e6:,.0f}M) differs from NI/EPS ({implied/1e6:,.0f}M)")
    out["eps"] = eps

    mcap = price * shares if price and shares else None
    out["market_cap"] = mcap
    ev = None
    if mcap is not None and not fin and t.get("total_debt") is not None:
        ev = mcap + t["total_debt"] - (t.get("cash") or 0) - (t.get("st_investments") or 0)
    out["ev"] = ev

    # ---- valuation
    out["pe"] = pos_div(price, eps) if price else None
    out["earnings_yield"] = div(eps, price)
    out["ps"] = pos_div(mcap, t.get("revenue"))
    out["pb"] = pos_div(mcap, t.get("equity"))
    out["p_fcf"] = pos_div(mcap, t.get("fcf"))
    out["fcf_yield"] = div(t.get("fcf"), mcap)
    out["ev_ebitda"] = pos_div(ev, t.get("ebitda"))
    out["ev_sales"] = pos_div(ev, t.get("revenue"))

    # ---- growth
    eps_a = lambda i: (A("eps_diluted", i) / ratio) if A("eps_diluted", i) is not None else None  # noqa: E731
    out["rev_growth"] = cagr(tp.get("revenue"), t.get("revenue"), 1)
    out["eps_growth"] = cagr(eps_prior, eps, 1)
    out["rev_cagr_3y"] = cagr(A("revenue", 3), A("revenue", 0), 3)
    out["rev_cagr_5y"] = cagr(A("revenue", 5), A("revenue", 0), 5)
    out["eps_cagr_3y"] = cagr(eps_a(3), eps_a(0), 3)
    out["eps_cagr_5y"] = cagr(eps_a(5), eps_a(0), 5)
    out["fcf_cagr_5y"] = cagr(A("fcf", 5), A("fcf", 0), 5)
    bv = lambda i: div(A("equity", i), A("shares_diluted", i))  # noqa: E731
    out["bvps_cagr_5y"] = cagr(bv(5), bv(0), 5)
    out["share_change_5y"] = cagr(A("shares_diluted", 5), A("shares_diluted", 0), 5)
    for n in (5, 3):
        g = out[f"eps_cagr_{n}y"]
        if out["pe"] is not None and g is not None and g > 0:
            out[f"peg_{n}y"] = out["pe"] / (g * 100)

    # ---- profitability
    rev = t.get("revenue")
    out["gross_margin"] = pos_div(t.get("gross_profit"), rev)
    if out["gross_margin"] is not None and (out["gross_margin"] > 0.97 or info.get("sector") in ("Utilities", "Real Estate")):
        out["gross_margin"] = None  # cost lines for utilities and REITs are partial
    out["op_margin"] = pos_div(t.get("operating_income"), rev)
    if out["op_margin"] is None and not fin and t.get("operating_income") is None:
        out["op_margin"] = pos_div(t.get("ebit"), rev)  # no operating-income line: use EBIT
    out["net_margin"] = pos_div(t.get("net_income"), rev)
    out["fcf_margin"] = pos_div(t.get("fcf"), rev)
    e_avg = avg(t.get("equity"), tp.get("equity"))
    out["roe"] = pos_div(t.get("net_income"), e_avg)
    out["roa"] = pos_div(t.get("net_income"), avg(t.get("total_assets"), tp.get("total_assets")))
    if not fin:
        out["roic"] = roic_of(t, invested_capital(tp) if tp else None)
        rs = []
        for i in range(min(5, n_years)):
            v = {k: A(k, i) for k in ann}
            vp = {k: A(k, i + 1) for k in ann}
            r = roic_of(v, invested_capital(vp))
            if r is not None:
                rs.append(r)
        out["roic_avg_5y"] = sum(rs) / len(rs) if len(rs) >= 3 else None

    # ---- health
    if not fin:
        out["current_ratio"] = pos_div(t.get("current_assets"), t.get("current_liabilities"))
        q = None
        if t.get("cash") is not None:
            q = t["cash"] + (t.get("st_investments") or 0) + (t.get("receivables") or 0)
        out["quick_ratio"] = pos_div(q, t.get("current_liabilities"))
        out["net_debt_ebitda"] = pos_div(t.get("net_debt"), t.get("ebitda"))
        if t.get("net_debt") is not None and t["net_debt"] < 0 and (t.get("ebitda") or 0) > 0:
            out["net_debt_ebitda"] = t["net_debt"] / t["ebitda"]  # net cash shows as negative
        ie = t.get("interest_expense")
        out["interest_coverage"] = pos_div(t.get("ebit"), ie) if ie and ie > 0 else None
    out["debt_equity"] = pos_div(t.get("total_debt"), t.get("equity"))
    if t.get("equity") is not None and t["equity"] <= 0:
        flags.append("Negative shareholders' equity (P/B, ROE and Debt/Equity not shown)")

    if not fin:
        ta = t.get("total_assets")
        need = [t.get("current_assets"), t.get("current_liabilities"), ta, t.get("retained_earnings"),
                t.get("ebit"), mcap, t.get("total_liabilities"), rev]
        if all(x is not None for x in need) and ta > 0 and t["total_liabilities"] > 0:
            out["altman_z"] = (1.2 * (t["current_assets"] - t["current_liabilities"]) / ta
                               + 1.4 * t["retained_earnings"] / ta
                               + 3.3 * t["ebit"] / ta
                               + 0.6 * mcap / t["total_liabilities"]
                               + 1.0 * rev / ta)
    out["piotroski"] = piotroski(A)

    # ---- dividends
    if px and px.get("dividends"):
        filled, n_add = fill_dividend_gaps(px["dividends"], norm.get("quarterly") or {})
        if n_add:
            px = dict(px, dividends=filled)
            flags.append(f"{n_add} dividend(s) missing from the price source were filled in from the filings")
    dv = Dividends(px.get("dividends", []) if px else [])
    last = dv.last_date()
    if price and dv.all:
        dps = dv.ttm(today)
        out["dps"] = dps
        out["div_yield"] = dps / price if dps else 0.0
        if last and (today - last).days < 400:
            f = dv.freq_at(today) or dv.freq_at(last)
            out["fwd_yield"] = dv.reg[-1][1] * f / price if f else None
        else:
            out["fwd_yield"] = 0.0
        out["payout_ratio"] = pos_div(dps, eps) if dps else None
        if last:
            r0 = dv.rate_at(last)
            for n in (1, 3, 5, 10):
                out[f"dgr_{n}y"] = cagr(dv.rate_at(_years_ago(last, n)), r0, n) if r0 else None
            streak, capped = 0, False
            first = dv.reg[0][0]
            for k in range(0, 80):
                a, b = dv.rate_at(_years_ago(last, k)), dv.rate_at(_years_ago(last, k + 1))
                if b > 0 and a > b * 1.0001:
                    streak += 1
                else:
                    # stopped only because the dividend history starts here: count is a minimum
                    capped = streak > 0 and _years_ago(last, k + 1) < first + timedelta(days=200)
                    break
            out["div_streak"] = streak
            extra["streak_capped"] = capped
    elif price:
        out["div_yield"] = 0.0
        out["fwd_yield"] = 0.0
        out["dps"] = 0.0
        out["div_streak"] = 0
    if out["dps"] is None and t.get("dps_declared") is not None:
        out["dps"] = t["dps_declared"] / ratio   # from the filings when there is no price data
    out["fcf_payout"] = pos_div(t.get("dividends_paid"), t.get("fcf"))
    if mcap:
        out["shareholder_yield"] = ((t.get("dividends_paid") or 0) + (t.get("buybacks") or 0)) / mcap

    # ---- per share
    if shares:
        out["fcf_ps"] = div(t.get("fcf"), shares)
        out["bvps"] = div(t.get("equity"), shares)

    # ---- returns (monthly adjusted closes; last row is the current month)
    if px and px.get("months"):
        adj = [m[2] for m in px["months"]]
        for n, k in ((1, "ret_1y"), (3, "ret_3y"), (5, "ret_5y")):
            i = len(adj) - 1 - 12 * n
            if i >= 0 and adj[i] and adj[-1]:
                out[k] = (adj[-1] / adj[i]) ** (1 / n) - 1
        if px.get("high52") and price:
            out["off_high"] = price / px["high52"] - 1

    # ---- P/E history at fiscal-year ends
    hist = history(norm, px, dv, ratio, fin)
    pes = [p for p in hist.get("pe", [])[-5:] if p is not None and p > 0]
    if len(pes) >= 3:
        out["pe_avg_5y"] = sum(pes) / len(pes)
        if out["pe"] is not None:
            out["pe_vs_avg"] = out["pe"] / out["pe_avg_5y"] - 1

    # clean NaN / inf
    for k, v in out.items():
        if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
            out[k] = None
    if extra["streak_capped"] and dv.reg:
        flags.append(f"Dividend history starts {dv.reg[0][0].year}: years of increases is a minimum")
    out["_streak_capped"] = 1 if extra["streak_capped"] else 0
    return out, hist, flags


def piotroski(A):
    def g(k, i):
        return A(k, i)

    ni0, ni1 = g("net_income", 0), g("net_income", 1)
    ta0, ta1 = g("total_assets", 0), g("total_assets", 1)
    cfo0 = g("cfo", 0)
    tests = []
    roa0, roa1 = div(ni0, ta0), div(ni1, ta1)
    tests.append(None if roa0 is None else roa0 > 0)
    tests.append(None if cfo0 is None else cfo0 > 0)
    tests.append(None if roa0 is None or roa1 is None else roa0 > roa1)
    tests.append(None if cfo0 is None or ni0 is None else cfo0 > ni0)
    lev0, lev1 = div(g("total_debt", 0), ta0), div(g("total_debt", 1), ta1)
    tests.append(None if lev0 is None or lev1 is None else lev0 <= lev1)
    cr0 = div(g("current_assets", 0), g("current_liabilities", 0))
    cr1 = div(g("current_assets", 1), g("current_liabilities", 1))
    tests.append(None if cr0 is None or cr1 is None else cr0 > cr1)
    s0, s1 = g("shares_diluted", 0), g("shares_diluted", 1)
    tests.append(None if s0 is None or s1 is None else s0 <= s1 * 1.005)
    gm0 = div(g("gross_profit", 0), g("revenue", 0))
    gm1 = div(g("gross_profit", 1), g("revenue", 1))
    tests.append(None if gm0 is None or gm1 is None else gm0 > gm1)
    at0, at1 = div(g("revenue", 0), ta0), div(g("revenue", 1), ta1)
    tests.append(None if at0 is None or at1 is None else at0 > at1)
    done = [x for x in tests if x is not None]
    if len(done) < 7:
        return None
    # scale to 9 when one or two tests cannot run (e.g. no gross margin)
    return round(sum(done) * 9 / len(done))


def _month_close(px, end: date):
    if not px:
        return None
    key = end.strftime("%Y-%m")
    for m in px["months"]:
        if m[0] == key:
            return m[1]
    return None


def history(norm, px, dv, ratio, fin):
    ann = norm["annual"]["items"]
    ends = [date.fromisoformat(e) for e in norm["annual"]["ends"]]
    n = len(ends)
    out = {k: [None] * n for k, _, _ in HISTORY}

    def a(k, i):
        s = ann.get(k) or []
        return s[i] if i < len(s) else None

    for i, e in enumerate(ends):
        rev = a("revenue", i)
        out["revenue_growth"][i] = cagr(a("revenue", i - 1), rev, 1) if i > 0 else None
        out["gross_margin"][i] = pos_div(a("gross_profit", i), rev)
        out["op_margin"][i] = pos_div(a("operating_income", i), rev)
        out["net_margin"][i] = pos_div(a("net_income", i), rev)
        out["fcf_margin"][i] = pos_div(a("fcf", i), rev)
        out["roe"][i] = pos_div(a("net_income", i), a("equity", i))
        if not fin:
            v = {k: a(k, i) for k in ann}
            out["roic"][i] = roic_of(v)
            out["current_ratio"][i] = pos_div(a("current_assets", i), a("current_liabilities", i))
        eps = a("eps_diluted", i)
        eps = eps / ratio if eps is not None else None
        out["eps"][i] = eps
        dps = dv.ttm(e) if dv.all else (a("dps_declared", i) / ratio if a("dps_declared", i) else None)
        out["dps"][i] = dps
        out["payout_ratio"][i] = pos_div(dps, eps) if dps else None
        sh = a("shares_diluted", i)
        sh = sh * ratio if sh else sh
        out["shares"][i] = sh
        out["fcf_ps"][i] = div(a("fcf", i), sh)
        out["bvps"][i] = div(a("equity", i), sh)
        out["pe"][i] = pos_div(_month_close(px, e), eps)
        out["debt_equity"][i] = pos_div(a("total_debt", i), a("equity", i))
    return out
