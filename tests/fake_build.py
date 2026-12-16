"""Build a synthetic dataset (fake companies) to test the app without network access.
Runs the real build.py with the data sources replaced. Output: site/data"""
import random
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
import sources  # noqa: E402

SECTORS = ["Information Technology", "Health Care", "Financials", "Consumer Discretionary", "Industrials",
           "Communication Services", "Consumer Staples", "Energy", "Utilities", "Real Estate", "Materials"]
rnd = random.Random(7)
U = []
for i in range(80):
    sec = SECTORS[i % len(SECTORS)]
    U.append(dict(ticker=f"SMP{i:02d}", name=f"Sample Company {i:02d} Holdings", sector=sec,
                  industry=f"{sec} (sample)", hq="Somewhere, USA", added="2000-01-01", cik=900000 + i, founded="1950"))


def f(start, end, val, accn, form, fy, fp, filed):
    d = dict(end=end, val=val, accn=accn, form=form, fy=fy, fp=fp, filed=filed)
    if start:
        d["start"] = start
    return d


def fake_cf(cik):
    r = random.Random(cik)
    base = r.uniform(5e9, 200e9)
    g = r.uniform(-0.03, 0.25)
    gm = r.uniform(0.2, 0.75)
    om = gm * r.uniform(0.2, 0.6)
    shares = r.uniform(2e8, 5e9)
    fin = (cik - 900000) % 11 == 2
    tags = {k: [] for k in ["Revenues", "CostOfRevenue", "GrossProfit", "OperatingIncomeLoss", "NetIncomeLoss",
                            "EarningsPerShareDiluted", "WeightedAverageNumberOfDilutedSharesOutstanding",
                            "NetCashProvidedByUsedInOperatingActivities", "PaymentsToAcquirePropertyPlantAndEquipment",
                            "DepreciationDepletionAndAmortization", "InterestExpense", "IncomeTaxExpenseBenefit",
                            "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
                            "PaymentsOfDividendsCommonStock", "PaymentsForRepurchaseOfCommonStock",
                            "Assets", "AssetsCurrent", "LiabilitiesCurrent", "Liabilities", "StockholdersEquity",
                            "CashAndCashEquivalentsAtCarryingValue", "LongTermDebtNoncurrent", "RetainedEarningsAccumulatedDeficit",
                            "AccountsReceivableNetCurrent"]}
    usd_sh = {"EarningsPerShareDiluted"}
    sh = {"WeightedAverageNumberOfDilutedSharesOutstanding"}

    def year_vals(y):
        rev = base * (1 + g) ** (y - 2020) * r.uniform(0.95, 1.05)
        ni = rev * om * 0.78
        s = shares * (0.98 ** (y - 2020))
        return {"Revenues": rev, "CostOfRevenue": rev * (1 - gm), "GrossProfit": rev * gm,
                "OperatingIncomeLoss": rev * om, "NetIncomeLoss": ni, "EarningsPerShareDiluted": ni / s,
                "WeightedAverageNumberOfDilutedSharesOutstanding": s,
                "NetCashProvidedByUsedInOperatingActivities": ni * 1.2,
                "PaymentsToAcquirePropertyPlantAndEquipment": rev * 0.05,
                "DepreciationDepletionAndAmortization": rev * 0.04, "InterestExpense": rev * 0.01,
                "IncomeTaxExpenseBenefit": rev * om * 0.21,
                "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest": rev * om,
                "PaymentsOfDividendsCommonStock": ni * 0.35, "PaymentsForRepurchaseOfCommonStock": ni * 0.3}

    def bs(y, k=1.0):
        rev = base * (1 + g) ** (y - 2020)
        return {"Assets": rev * 1.6 * k, "AssetsCurrent": rev * 0.5, "LiabilitiesCurrent": rev * 0.3,
                "Liabilities": rev * 0.9, "StockholdersEquity": rev * 0.7 * k,
                "CashAndCashEquivalentsAtCarryingValue": rev * 0.15, "LongTermDebtNoncurrent": rev * 0.4,
                "RetainedEarningsAccumulatedDeficit": rev * 0.5, "AccountsReceivableNetCurrent": rev * 0.12}

    vals = {y: year_vals(y) for y in range(2018, 2026)}
    for fy in range(2020, 2026):
        accn, filed = f"K{cik}-{fy}", f"{fy+1}-02-15"
        for y in (fy - 2, fy - 1, fy):
            for k, v in vals[y].items():
                if fin and k in ("CostOfRevenue", "GrossProfit", "OperatingIncomeLoss"):
                    continue
                tags[k].append(f(f"{y}-01-01", f"{y}-12-31", v, accn, "10-K", fy, "FY", filed))
        for k, v in bs(fy).items():
            if fin and k in ("AssetsCurrent", "LiabilitiesCurrent"):
                continue
            tags[k].append(f(None, f"{fy}-12-31", v, accn, "10-K", fy, "FY", filed))
    # 2025 and 2026 quarters
    for y in (2025, 2026):
        yv = year_vals(y)
        prev = vals[2025] if y == 2026 else vals[2024]
        for i, (end, filed) in enumerate([("03-31", "04-28"), ("06-30", "07-28"), ("09-30", "10-28")]):
            accn = f"Q{cik}-{y}-{i}"
            for yy, vv in ((y, yv), (y - 1, prev)):
                for k, v in vv.items():
                    if fin and k in ("CostOfRevenue", "GrossProfit", "OperatingIncomeLoss"):
                        continue
                    ytd = v * (i + 1) / 4 if k not in sh else v
                    if k in usd_sh:
                        ytd = v * (i + 1) / 4
                    tags[k].append(f(f"{yy}-01-01", f"{yy}-{end}", ytd, accn, "10-Q", y, f"Q{i+1}", f"{y}-{filed}"))
            for k, v in bs(y, 1.02).items():
                if fin and k in ("AssetsCurrent", "LiabilitiesCurrent"):
                    continue
                tags[k].append(f(None, f"{y}-{end}", v, accn, "10-Q", y, f"Q{i+1}", f"{y}-{filed}"))
    out = {"us-gaap": {}}
    for k, rows in tags.items():
        unit = "USD/shares" if k in usd_sh else "shares" if k in sh else "USD"
        out["us-gaap"][k] = {"units": {unit: rows}}
    out["dei"] = {"EntityCommonStockSharesOutstanding": {"units": {"shares": [
        dict(end="2026-10-20", val=shares * 0.98 ** 6, accn=f"Q{cik}-2026-2", form="10-Q", fy=2026, fp="Q3", filed="2026-10-28")]}}}
    return {"cik": cik, "facts": out}


def fake_chart(ticker):
    r = random.Random(ticker)
    i = int(ticker[3:])
    cf = fake_cf(900000 + i)
    eps = cf["facts"]["us-gaap"]["EarningsPerShareDiluted"]["units"]["USD/shares"][-1]["val"] * 4
    pe = r.uniform(9, 45)
    price = eps * pe if eps > 0 else r.uniform(20, 200)
    months, p, a = [], price / (1 + r.uniform(-0.1, 0.25)) ** 15, None
    d0 = date(2011, 12, 1)
    for k in range(181):
        m = (d0.month - 1 + k) % 12 + 1
        y = d0.year + (d0.month - 1 + k) // 12
        p *= 1 + r.gauss(0.009, 0.06)
        months.append([f"{y}-{m:02d}", round(p, 2), round(p * (1 + 0.002) ** k, 2)])
    scale = price / months[-1][1]
    months = [[m[0], round(m[1] * scale, 2), round(m[2] * scale, 2)] for m in months]
    divs = []
    if i % 4 != 0:
        amt, gr = price * r.uniform(0.004, 0.012) / 1.08 ** 15, r.uniform(0.0, 0.12)
        dd = date(2001, 2, 10)
        while dd < date(2026, 12, 1):
            divs.append([dd.isoformat(), round(amt, 4)])
            dd += timedelta(days=91)
            if dd.month in (2, 3) and dd.day < 25:
                amt *= 1 + gr
    return dict(price=round(price, 2), price_time="2026-12-15T21:00:00+00:00", currency="USD",
                high52=round(price * 1.12, 2), low52=round(price * 0.8, 2), months=months, dividends=divs, splits=[])


sources.sp500 = lambda: U
sources.companyfacts = lambda cik, **k: fake_cf(cik)
sources.chart = lambda t, **k: fake_chart(t)
sources.recent_filings = lambda cik: []
sources.prefetch_prices = lambda tickers: []

import os  # noqa: E402
os.environ.setdefault("SEC_USER_AGENT", "fake-build test@example.invalid")
import build  # noqa: E402
sys.argv = ["build.py", "--out", str(ROOT / "site" / "data")]
build.main()
