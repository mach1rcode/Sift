"""Build the Sift database.

    python pipeline/build.py --out site/data            # full S&P 500
    python pipeline/build.py --out site/data --tickers AAPL,JPM,KO

Writes:
    screen.json      one row per company, every metric (the app's main table)
    co/<TICKER>.json statements, ratio history, dividends, prices (company page)
    meta.json        metric definitions, statement layout, build info
    sift.db          the same data as SQLite (for Excel, Python, DB Browser)
    screen.csv       screen.json as CSV
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import sqlite3
import sys
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import sources  # noqa: E402
from config import ITEMS, STATEMENTS, DERIVED_LABELS  # noqa: E402
from metrics import METRICS, METRIC_KEYS, HISTORY, compute  # noqa: E402
from normalize import normalize  # noqa: E402

HERE = Path(__file__).resolve().parent
OVERRIDES = json.loads((HERE / "overrides.json").read_text())
STATEMENT_ITEMS = [i for rows in STATEMENTS.values() for i in rows]


def rnd(v, sig=6):
    if v is None or isinstance(v, (int, str)):
        return v
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return None
    if v == 0:
        return 0
    return float(f"{v:.{sig}g}")


def item_label(k):
    return ITEMS[k]["label"] if k in ITEMS else DERIVED_LABELS.get(k, k)


def merge_facts(a: dict, b: dict) -> dict:
    out = {"cik": a.get("cik"), "entityName": a.get("entityName"), "facts": {}}
    for src in (a, b):
        for tax, tags in src.get("facts", {}).items():
            for tag, body in tags.items():
                for unit, rows in body.get("units", {}).items():
                    out["facts"].setdefault(tax, {}).setdefault(tag, {"units": {}})["units"].setdefault(unit, []).extend(rows)
    return out


def accessions(cf: dict) -> set:
    out = set()
    for body in cf.get("facts", {}).get("us-gaap", {}).values():
        for rows in body.get("units", {}).values():
            for r in rows:
                out.add(r["accn"])
    return out


def fill_gap(cik: int, cf: dict, today: date):
    """SEC's company-facts summary sometimes leaves out filings (seen for utilities, REITs
    and some others). Compare it with the company's filing list; read any 10-K/10-Q from
    the last two years that is missing directly from its XBRL document."""
    try:
        have = accessions(cf)
        cutoff = (today - timedelta(days=800)).isoformat()
        missing = [f for f in sources.recent_filings(cik)
                   if f["filed"] >= cutoff and f["accn"] not in have and f["xbrl"]][:6]
        added = 0
        for f in missing:
            inst = sources.instance_facts(cik, f)
            if inst:
                cf = merge_facts(cf, inst)
                added += 1
    except Exception as e:  # noqa: BLE001
        print(f"warning: gap fill failed for CIK {cik}: {e!r}")
        return None
    if added:
        return cf, f"{added} filing(s) missing from SEC summary data were read from their XBRL documents"
    return None


def process(info: dict, today: date):
    t0 = time.time()
    ov = OVERRIDES.get(info["ticker"], {})
    cf = sources.companyfacts(info["cik"])
    px = sources.chart(info["ticker"])
    if cf is None:
        return dict(info=info, error="SEC companyfacts not found")
    for old_cik in ov.get("prior_ciks", []):   # company moved to a new CIK (e.g. re-incorporation)
        old = sources.companyfacts(old_cik)
        if old:
            cf = merge_facts(cf, old)
    gap_note = fill_gap(info["cik"], cf, today)
    if gap_note:
        cf = gap_note[0]
    splits = [(date.fromisoformat(d), r) for d, r in (px or {}).get("splits", [])]
    norm = normalize(cf, splits=splits, sector=info.get("sector", ""))
    if "error" in norm:
        return dict(info=info, error=norm["error"])
    if gap_note:
        norm["flags"].insert(0, gap_note[1])
    # Several share classes (BRK.B, V, GOOGL ...): add the classes from the cover page
    weak = any(f.startswith(("Shares outstanding estimated", "Shares outstanding from balance")) for f in norm["flags"])
    if weak or ov.get("class_ratios"):
        try:
            cs = sources.class_shares(info["cik"])
        except Exception:  # noqa: BLE001
            cs = []
        if cs:
            ratios = ov.get("class_ratios", {})
            total = sum(c["val"] * ratios.get(c["member"], 1) for c in cs)
            if total > 0:
                norm["shares_out"], norm["shares_out_date"] = total, cs[0]["end"]
                norm["flags"] = [f for f in norm["flags"] if not f.startswith("Shares outstanding")]
                norm["flags"].append("Shares outstanding = sum of share classes on the cover page"
                                     + (" (converted to the listed class)" if ratios else ""))
    m, hist, flags = compute(info, norm, px, today, ov)
    if px is None:
        flags.append("No price data (valuation and dividend metrics are blank)")
    return dict(info=info, norm=norm, px=px, metrics=m, history=hist,
                flags=norm["flags"] + flags, secs=time.time() - t0)


def company_json(r):
    info, norm, px = r["info"], r["norm"], r["px"] or {}
    keep = set(STATEMENT_ITEMS) | {"ebit", "net_debt"}

    def slim(block):
        return {k: [rnd(x) for x in v] for k, v in block["items"].items() if k in keep}

    cik = info["cik"]
    filings = []
    for f in norm["filings"]:
        acc = f["accn"].replace("-", "")
        f = dict(f, url=f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/{f['accn']}-index.htm")
        filings.append(f)
    cutoff_div = str(date.today().year - 25)
    cutoff_px = str(date.today().year - 10)
    return dict(
        ticker=info["ticker"], name=info["name"], sector=info["sector"], industry=info["industry"],
        hq=info.get("hq"), added=info.get("added"), founded=info.get("founded"), cik=cik,
        price_time=px.get("price_time"), high52=px.get("high52"), low52=px.get("low52"),
        metrics={k: rnd(v) for k, v in r["metrics"].items()},
        annual=dict(ends=norm["annual"]["ends"], fy=norm["annual"]["fy"], items=slim(norm["annual"])),
        quarterly=dict(ends=norm["quarterly"]["ends"], label=norm["quarterly"]["label"],
                       items=slim(norm["quarterly"])),
        ttm=dict(end=norm["ttm"]["end"],
                 items={k: rnd(v) for k, v in norm["ttm"]["items"].items() if k in keep}),
        history={k: [rnd(x) for x in v] for k, v in r["history"].items()},
        dividends=[d for d in px.get("dividends", []) if d[0] >= cutoff_div],
        splits=px.get("splits") or norm.get("splits", []),
        prices=[[m[0], m[1]] for m in px.get("months", []) if m[0] >= cutoff_px],
        shares_out=rnd(norm.get("shares_out")), shares_out_date=norm.get("shares_out_date"),
        sources=norm["sources"], filings=filings, flags=r["flags"],
    )


SCREEN_INFO = ["ticker", "name", "sector", "industry"]
# notes that are information only (no orange dot in the app)
INFO_FLAGS = ("Dividend history starts", "Shares outstanding = sum")


def write_db(path: Path, results, built_at):
    if path.exists():
        path.unlink()
    db = sqlite3.connect(path)
    c = db.cursor()
    mcols = ", ".join(f'"{k}" REAL' for k in METRIC_KEYS)
    c.executescript(f"""
    CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
    CREATE TABLE companies (ticker TEXT PRIMARY KEY, cik INTEGER, name TEXT, sector TEXT, industry TEXT,
        hq TEXT, added TEXT, founded TEXT, latest_period_end TEXT, shares_out REAL, price_time TEXT, flags TEXT);
    CREATE TABLE screen (ticker TEXT PRIMARY KEY, {mcols});
    CREATE TABLE statements (ticker TEXT, period_type TEXT, period_end TEXT, label TEXT,
        item TEXT, value REAL);
    CREATE TABLE ratio_history (ticker TEXT, fiscal_year TEXT, period_end TEXT, key TEXT, value REAL);
    CREATE TABLE dividends (ticker TEXT, ex_date TEXT, amount REAL);
    CREATE TABLE splits (ticker TEXT, date TEXT, ratio REAL);
    CREATE TABLE prices_monthly (ticker TEXT, month TEXT, close REAL, adj_close REAL);
    CREATE TABLE item_sources (ticker TEXT, item TEXT, xbrl_tag TEXT);
    CREATE TABLE metric_defs (key TEXT PRIMARY KEY, label TEXT, grp TEXT, fmt TEXT, better TEXT, description TEXT);
    CREATE TABLE item_defs (item TEXT PRIMARY KEY, label TEXT, statement TEXT);
    """)
    c.execute("INSERT INTO meta VALUES ('built_at', ?)", (built_at,))
    c.execute("INSERT INTO meta VALUES ('source', 'SEC EDGAR companyfacts (XBRL); Yahoo Finance prices')")
    c.executemany("INSERT INTO metric_defs VALUES (?,?,?,?,?,?)",
                  [(m["key"], m["label"], m["group"], m["fmt"], m["better"], m["desc"]) for m in METRICS])
    c.executemany("INSERT INTO item_defs VALUES (?,?,?)",
                  [(i, item_label(i), s) for s, rows in STATEMENTS.items() for i in rows])
    ph = ",".join("?" * (len(METRIC_KEYS) + 1))
    for r in results:
        info, norm, px = r["info"], r["norm"], r["px"] or {}
        tk = info["ticker"]
        c.execute("INSERT INTO companies VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                  (tk, info["cik"], info["name"], info["sector"], info["industry"], info.get("hq"),
                   info.get("added"), info.get("founded"), norm["ttm"]["end"], norm.get("shares_out"),
                   px.get("price_time"), " | ".join(r["flags"])))
        c.execute(f"INSERT INTO screen VALUES ({ph})", [tk] + [r["metrics"].get(k) for k in METRIC_KEYS])
        rows = []
        for ptype, block, labels in (("annual", norm["annual"], [f"FY{x}" for x in norm["annual"]["fy"]]),
                                     ("quarter", norm["quarterly"], norm["quarterly"]["label"])):
            for item, vals in block["items"].items():
                for j, v in enumerate(vals):
                    if v is not None:
                        rows.append((tk, ptype, block["ends"][j], labels[j], item, v))
        for item, v in norm["ttm"]["items"].items():
            if v is not None:
                rows.append((tk, "ttm", norm["ttm"]["end"], "TTM", item, v))
        c.executemany("INSERT INTO statements VALUES (?,?,?,?,?,?)", rows)
        hrows = []
        for k, vals in r["history"].items():
            for j, v in enumerate(vals):
                if v is not None:
                    hrows.append((tk, f"FY{norm['annual']['fy'][j]}", norm["annual"]["ends"][j], k, v))
        c.executemany("INSERT INTO ratio_history VALUES (?,?,?,?,?)", hrows)
        c.executemany("INSERT INTO dividends VALUES (?,?,?)", [(tk, d, a) for d, a in px.get("dividends", [])])
        c.executemany("INSERT INTO splits VALUES (?,?,?)", [(tk, d, x) for d, x in px.get("splits", [])])
        c.executemany("INSERT INTO prices_monthly VALUES (?,?,?,?)",
                      [(tk, m[0], m[1], m[2]) for m in px.get("months", []) if m[0] >= "2000"])
        c.executemany("INSERT INTO item_sources VALUES (?,?,?)", [(tk, i, g) for i, g in norm["sources"].items()])
    c.executescript("""
    CREATE INDEX ix_st ON statements(ticker, period_type, item);
    CREATE INDEX ix_rh ON ratio_history(ticker);
    CREATE INDEX ix_dv ON dividends(ticker);
    CREATE INDEX ix_px ON prices_monthly(ticker);
    CREATE VIEW screen_full AS SELECT c.ticker, c.name, c.sector, c.industry, s.* FROM companies c
        JOIN screen s USING(ticker);
    """)
    db.commit()
    db.execute("VACUUM")
    db.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="site/data")
    ap.add_argument("--tickers", default="")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args()

    import os
    if "@" not in os.environ.get("SEC_USER_AGENT", ""):
        raise SystemExit("SEC_USER_AGENT is not set. Add it as a repository secret: "
                         "'AppName contact@email' (SEC requires a contact email).")
    out = Path(args.out)
    (out / "co").mkdir(parents=True, exist_ok=True)
    today = sources.today()
    universe = sources.sp500()
    if args.tickers:
        want = {t.strip().upper() for t in args.tickers.split(",")}
        universe = [u for u in universe if u["ticker"].upper() in want]
    if args.limit:
        universe = universe[: args.limit]
    print(f"Building {len(universe)} companies")

    t0 = time.time()
    no_price = sources.prefetch_prices([u["ticker"] for u in universe])
    sources.STATS["px_missing"] = len(no_price)
    print(f"Prices: {len(universe) - len(no_price)} of {len(universe)} in {time.time() - t0:.0f}s. "
          f"{sources.STATS}", flush=True)
    results, errors = [], []
    with ThreadPoolExecutor(args.workers) as ex:
        futs = {ex.submit(process, u, today): u for u in universe}
        for n, f in enumerate(as_completed(futs), 1):
            u = futs[f]
            try:
                r = f.result()
            except Exception as e:  # noqa: BLE001
                traceback.print_exc()
                errors.append(dict(ticker=u["ticker"], error=repr(e)))
                continue
            if "error" in r:
                errors.append(dict(ticker=u["ticker"], error=r["error"]))
            else:
                results.append(r)
            if n % 25 == 0:
                print(f"  {n}/{len(universe)}  {sources.STATS}", flush=True)
    results.sort(key=lambda r: r["info"]["ticker"])
    built_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")

    # screen.json
    fields = SCREEN_INFO + ["period_end", "flags", "streak_capped"] + METRIC_KEYS
    rows = []
    for r in results:
        i = r["info"]
        rows.append([i["ticker"], i["name"], i["sector"], i["industry"], r["norm"]["ttm"]["end"],
                     len([f for f in r["flags"] if not f.startswith(INFO_FLAGS) and "read from their XBRL" not in f]),
                     r["metrics"].get("_streak_capped", 0)] + [rnd(r["metrics"].get(k), 5) for k in METRIC_KEYS])
    (out / "screen.json").write_text(json.dumps(dict(built=built_at, fields=fields, rows=rows),
                                                separators=(",", ":")))
    with open(out / "screen.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(fields)
        w.writerows(rows)
    for r in results:
        (out / "co" / f"{r['info']['ticker']}.json").write_text(
            json.dumps(company_json(r), separators=(",", ":")))
    meta = dict(
        built=built_at, count=len(results), errors=errors,
        metrics=METRICS,
        statements={k: [[i, item_label(i)] for i in v] for k, v in STATEMENTS.items()},
        history=[list(h) for h in HISTORY],
        sources="SEC EDGAR XBRL company facts (10-K, 10-Q); prices, dividends and splits from Yahoo Finance.",
    )
    (out / "meta.json").write_text(json.dumps(meta, separators=(",", ":")))
    write_db(out / "sift.db", results, built_at)

    # build report (coverage per metric) for checks
    cov = {k: sum(1 for r in results if r["metrics"].get(k) is not None) for k in METRIC_KEYS}
    report = dict(built=built_at, companies=len(results), errors=errors, coverage=cov, downloads=sources.STATS,
                  flagged={r["info"]["ticker"]: r["flags"] for r in results if r["flags"]})
    (out / "report.json").write_text(json.dumps(report, indent=1))
    print(f"Done: {len(results)} companies, {len(errors)} errors. Downloads: {sources.STATS}")
    for e in errors[:20]:
        print("  error:", e)


if __name__ == "__main__":
    main()
