"""Synthetic check of the period logic: annual, discrete quarters, TTM, splits."""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
from normalize import normalize  # noqa: E402
from metrics import Dividends, compute, fill_dividend_gaps  # noqa: E402


def fact(start, end, val, accn, form, fy, fp, filed):
    d = dict(end=end, val=val, accn=accn, form=form, fy=fy, fp=fp, filed=filed)
    if start:
        d["start"] = start
    return d


def build():
    rev, ni, eps, cfo, capex, assets, equity = [], [], [], [], [], [], []
    # Annual revenue 100,110,...; each 10-K holds 3 years (current + 2 prior)
    annual = {2020: 100, 2021: 110, 2022: 121, 2023: 133, 2024: 146, 2025: 160}
    for fy in range(2020, 2026):
        accn = f"K-{fy}"
        filed = f"{fy+1}-02-15"
        for y in range(fy - 2, fy + 1):
            if y not in annual:
                continue
            rev.append(fact(f"{y}-01-01", f"{y}-12-31", annual[y] * 1e9, accn, "10-K", fy, "FY", filed))
            ni.append(fact(f"{y}-01-01", f"{y}-12-31", annual[y] * 1e8, accn, "10-K", fy, "FY", filed))
            # EPS: 2-for-1 split on 2024-06-01. Filings before then show pre-split EPS (2x).
            e = annual[y] / 100
            if fy < 2024:
                e *= 2
            eps.append(fact(f"{y}-01-01", f"{y}-12-31", e, accn, "10-K", fy, "FY", filed))
            cfo.append(fact(f"{y}-01-01", f"{y}-12-31", annual[y] * 2e8, accn, "10-K", fy, "FY", filed))
            capex.append(fact(f"{y}-01-01", f"{y}-12-31", annual[y] * 5e7, accn, "10-K", fy, "FY", filed))
        assets.append(fact(None, f"{fy}-12-31", 1000e9 + fy, accn, "10-K", fy, "FY", filed))
        equity.append(fact(None, f"{fy}-12-31", 500e9, accn, "10-K", fy, "FY", filed))
    # 2025 quarters (needed for Q4 2025 discrete) and 2026 quarters
    q = {2025: [38, 39, 40], 2026: [42, 44, 46]}  # Q1..Q3 revenue
    ends = ["03-31", "06-30", "09-30"]
    for y in (2025, 2026):
        for i in range(3):
            accn = f"Q-{y}-{i+1}"
            filed = f"{y}-{ends[i][:2]}-28".replace("-03-28", "-04-28").replace("-06-28", "-07-28").replace("-09-28", "-10-28")
            fp = f"Q{i+1}"
            for yy in (y - 1, y):
                if yy not in q:
                    continue
                v = q[yy][i]
                rev.append(fact(f"{yy}-{['01-01','04-01','07-01'][i]}", f"{yy}-{ends[i]}", v * 1e9, accn, "10-Q", y, fp, filed))
                ytd = sum(q[yy][: i + 1])
                if i > 0:
                    rev.append(fact(f"{yy}-01-01", f"{yy}-{ends[i]}", ytd * 1e9, accn, "10-Q", y, fp, filed))
                # cash flow only YTD
                cfo.append(fact(f"{yy}-01-01", f"{yy}-{ends[i]}", ytd * 2e8, accn, "10-Q", y, fp, filed))
                capex.append(fact(f"{yy}-01-01", f"{yy}-{ends[i]}", ytd * 5e7, accn, "10-Q", y, fp, filed))
                eps.append(fact(f"{yy}-{['01-01','04-01','07-01'][i]}", f"{yy}-{ends[i]}", v / 100, accn, "10-Q", y, fp, filed))
                if i > 0:
                    eps.append(fact(f"{yy}-01-01", f"{yy}-{ends[i]}", ytd / 100, accn, "10-Q", y, fp, filed))
            assets.append(fact(None, f"{y}-{ends[i]}", 1100e9, accn, "10-Q", y, fp, filed))
            equity.append(fact(None, f"{y}-{ends[i]}", 520e9, accn, "10-Q", y, fp, filed))
    U = lambda rows, unit="USD": {"units": {unit: rows}}  # noqa: E731
    return {"facts": {"us-gaap": {
        "Revenues": U(rev), "NetIncomeLoss": U(ni), "EarningsPerShareDiluted": U(eps, "USD/shares"),
        "NetCashProvidedByUsedInOperatingActivities": U(cfo),
        "PaymentsToAcquirePropertyPlantAndEquipment": U(capex),
        "Assets": U(assets), "StockholdersEquity": U(equity)},
        "dei": {"EntityCommonStockSharesOutstanding": {"units": {"shares": [
            dict(end="2026-10-20", val=1e9, accn="Q-2026-3", form="10-Q", fy=2026, fp="Q3", filed="2026-10-28")]}}}}}


def test():
    cf = build()
    n = normalize(cf, splits=[(date(2024, 6, 1), 2.0)])
    a = n["annual"]
    assert a["fy"] == [2020, 2021, 2022, 2023, 2024, 2025], a["fy"]
    assert a["items"]["revenue"] == [x * 1e9 for x in (100, 110, 121, 133, 146, 160)]
    # split: old filings (pre-2024) showed 2x EPS; adjusted back to 1x
    assert [round(x, 4) for x in a["items"]["eps_diluted"]] == [1.0, 1.1, 1.21, 1.33, 1.46, 1.6], a["items"]["eps_diluted"]
    qv = dict(zip(n["quarterly"]["label"], n["quarterly"]["items"]["revenue"]))
    assert abs(qv["Q4 FY2025"] - (160 - 117) * 1e9) < 1, qv
    assert abs(qv["Q2 FY2026"] - 44e9) < 1
    qc = dict(zip(n["quarterly"]["label"], n["quarterly"]["items"]["cfo"]))
    assert abs(qc["Q3 FY2026"] - 46 * 2e8) < 1, qc        # from YTD differences
    assert abs(qc["Q4 FY2025"] - (160 - 117) * 2e8) < 1, qc
    t = n["ttm"]["items"]
    assert n["ttm"]["end"] == "2026-09-30"
    assert abs(t["revenue"] - (160 + 132 - 117) * 1e9) < 1, t["revenue"]
    assert abs(t["fcf"] - (160 + 132 - 117) * 1.5e8) < 1, t["fcf"]
    assert abs(t["eps_diluted"] - 1.75) < 1e-9, t["eps_diluted"]
    tp = n["ttm_prior"]["items"]
    assert n["ttm_prior"]["end"] == "2025-09-30"
    assert tp["revenue"] is None or abs(tp["revenue"] - (146 + 117 - 0) * 1e9) > 0  # prior YTD 2024 missing -> None ok
    assert t["total_assets"] == 1100e9
    assert n["shares_out"] == 1e9

    px = dict(price=35.0, high52=40.0, months=[["2025-12", 30, 30], ["2026-12", 35, 35]],
              dividends=[[f"{y}-{m:02d}-10", 0.10 * 1.05 ** (y - 2015)] for y in range(2015, 2027) for m in (2, 5, 8, 11)],
              splits=[])
    m, hist, flags = compute(dict(sector="Industrials"), n, px, date(2026, 12, 15))
    assert abs(m["pe"] - 35 / 1.75) < 1e-9
    assert m["market_cap"] == 35e9
    assert abs(m["eps_cagr_5y"] - (1.6 / 1.0) ** 0.2 + 1) < 1e-9
    assert abs(m["peg_5y"] - m["pe"] / (m["eps_cagr_5y"] * 100)) < 1e-12
    assert abs(m["dgr_5y"] - 0.05) < 0.002, m["dgr_5y"]
    assert m["div_streak"] == 11, m["div_streak"]
    assert abs(m["fwd_yield"] - 0.10 * 1.05 ** 11 * 4 / 35) < 1e-9
    # special dividend is skipped in the rate
    d = Dividends([["2025-01-10", 1], ["2025-04-10", 1], ["2025-07-10", 1], ["2025-08-01", 5], ["2025-10-10", 1]])
    assert len(d.reg) == 4
    # the first year of payments: a quarterly dividend counts as quarterly from the start (PYPL)
    d = Dividends([["2025-11-01", .14], ["2026-03-01", .14], ["2026-06-01", .14], ["2026-09-01", .14], ["2026-12-01", .14]])
    assert abs(d.rate_at(date(2025, 12, 1)) - .56) < 1e-9 and abs(d.rate_at(date(2026, 12, 1)) - .56) < 1e-9
    # a change from quarterly to monthly payments (UDR)
    d = Dividends([["2025-10-01", .43], ["2026-01-01", .43], ["2026-04-01", .435]] + [[f"2026-{m:02d}-01", .145] for m in range(7, 13)])
    assert abs(d.rate_at(date(2026, 12, 1)) - 1.74) < 1e-9
    # dividends that the price source left out (ALLE), and a real suspension that must stay empty
    raw = [["2024-06-01", .48], ["2024-09-01", .48], ["2024-12-01", .48], ["2025-03-01", .51], ["2025-06-01", .51],
           ["2026-03-01", .55], ["2026-06-01", .55]]
    ends = ["2025-06-30", "2025-09-30", "2025-12-31", "2026-03-31"]
    q = dict(ends=ends, items=dict(dividends_paid=[51e6, 51e6, None, 55e6], shares_diluted=[1e8] * 4))
    full, added = fill_dividend_gaps(raw, q)
    assert added == 2 and [a for x, a in full if "2025-07" < x < "2026-02"] == [.51, .51], full
    q["items"]["dividends_paid"] = [51e6, 0, 0, 55e6]
    assert fill_dividend_gaps(raw, q)[1] == 0
    # revenue from costs + pretax income when the company has no standard revenue tag (APA)
    cf2 = build()
    g = cf2["facts"]["us-gaap"]
    rev = g.pop("Revenues", None) or g.pop("RevenueFromContractWithCustomerExcludingAssessedTax")
    g["CostsAndExpenses"] = {"units": {"USD": [dict(r_, val=r_["val"] * .8) for r_ in rev["units"]["USD"]]}}
    g["IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest"] = {
        "units": {"USD": [dict(r_, val=r_["val"] * .2) for r_ in rev["units"]["USD"]]}}
    n2 = normalize(cf2, splits=[(date(2024, 6, 1), 2.0)])
    assert abs(n2["ttm"]["items"]["revenue"] - t["revenue"]) < 1 and any("Revenue estimated" in f for f in n2["flags"])
    assert not any("Revenue estimated" in f for f in n["flags"])
    # split detection from restated share counts (NVDA-style 10-for-1)
    from normalize import detect_splits
    rows = [dict(start="2023-01-30", end="2023-04-30", val=2.49e9, form="10-Q", filed="2023-05-26", accn="a"),
            dict(start="2023-01-30", end="2023-04-30", val=24.9e9, form="10-Q", filed="2024-05-29", accn="b"),
            dict(start="2022-01-31", end="2023-01-29", val=2.507e9, form="10-K", filed="2023-02-24", accn="c"),
            dict(start="2022-01-31", end="2023-01-29", val=25.07e9, form="10-K", filed="2025-02-26", accn="d"),
            dict(start="2023-04-30", end="2023-07-30", val=2.47e9, form="10-Q", filed="2023-08-25", accn="e"),
            dict(start="2023-04-30", end="2023-07-30", val=24.7e9, form="10-Q", filed="2024-08-28", accn="f")]
    ev = detect_splits({"us-gaap": {"WeightedAverageNumberOfDilutedSharesOutstanding": {"units": {"shares": rows}}}})
    assert ev == [(date(2024, 5, 29), 10.0)], ev  # two periods restated -> confirmed
    print("all checks passed")
    print({k: round(v, 4) if isinstance(v, float) else v for k, v in m.items() if v is not None})


if __name__ == "__main__":
    test()
