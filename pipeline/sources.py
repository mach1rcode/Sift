"""Data fetchers: S&P 500 list, SEC companyfacts, Yahoo Finance prices.

SEC asks every client to send a User-Agent with a contact email and to stay
under 10 requests per second. Set SEC_USER_AGENT (for example
"Sift Screener you@example.com") as a GitHub Actions secret.
"""
from __future__ import annotations

import gzip
import io
import json
import os
import threading
import time
from datetime import date, datetime, timezone
from pathlib import Path

import requests

from config import ITEMS, DEI_SHARES, FORMS_OK

CACHE = Path(os.environ.get("SIFT_CACHE", Path(__file__).resolve().parent.parent / ".cache"))
CACHE.mkdir(parents=True, exist_ok=True)

APP_UA = "Sift-Screener/1.0 (https://github.com/mach1rcode/Sift)"
BROWSER_UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")


class RateLimiter:
    def __init__(self, per_second: float):
        self.gap = 1.0 / per_second
        self.lock = threading.Lock()
        self.next = 0.0

    def wait(self):
        with self.lock:
            now = time.monotonic()
            t = max(now, self.next)
            self.next = t + self.gap
        time.sleep(max(0.0, t - time.monotonic()))


def _get(session, url, limiter, tries=5, fail_fast_429=False, **kw):
    for i in range(tries):
        limiter.wait()
        try:
            r = session.get(url, timeout=60, **kw)
        except requests.RequestException:
            time.sleep(2 ** i)
            continue
        if r.status_code == 200:
            return r
        if r.status_code in (401, 403, 404):
            return None          # not temporary: do not retry
        if r.status_code == 429 and fail_fast_429:
            return None
        time.sleep(2 ** i + (5 if r.status_code == 429 else 0))
    return None


STATS = {"sec_ok": 0, "sec_fail": 0, "px_yahoo": 0, "px_proxy": 0, "px_fail": 0}
_yahoo_strikes = {"n": 0}   # consecutive direct-Yahoo failures
YAHOO_MAX_STRIKES = 12      # after this many in a row, stop calling Yahoo directly


# ---------------------------------------------------------------- universe
WIKI = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
SNAPSHOT = Path(__file__).resolve().parent / "sp500_constituents.csv"


def sp500() -> list[dict]:
    """Current S&P 500 list from Wikipedia. Falls back to the saved snapshot."""
    import pandas as pd
    try:
        html = requests.get(WIKI, headers={"User-Agent": APP_UA}, timeout=60).text
        df = pd.read_html(io.StringIO(html), attrs={"id": "constituents"})[0]
        rows = []
        for _, r in df.iterrows():
            rows.append(dict(
                ticker=str(r["Symbol"]).strip(),
                name=str(r["Security"]).strip(),
                sector=str(r["GICS Sector"]).strip(),
                industry=str(r["GICS Sub-Industry"]).strip(),
                hq=str(r.get("Headquarters Location", "")).strip(),
                added=str(r.get("Date added", "")).strip(),
                cik=int(r["CIK"]),
                founded=str(r.get("Founded", "")).strip(),
            ))
        if len(rows) >= 490:
            pd.DataFrame(rows).to_csv(SNAPSHOT, index=False)
            return rows
        print(f"warning: Wikipedia list has {len(rows)} rows; using snapshot")
    except Exception as e:  # noqa: BLE001
        print(f"warning: Wikipedia fetch failed ({e}); using snapshot")
    import pandas as pd
    if not SNAPSHOT.exists():
        raise SystemExit("Cannot get the S&P 500 list: Wikipedia failed and no saved snapshot exists.")
    df = pd.read_csv(SNAPSHOT, dtype=str).fillna("")
    out = df.to_dict("records")
    for r in out:
        r["cik"] = int(r["cik"])
    return out


# ---------------------------------------------------------------- SEC
_sec_limiter = RateLimiter(8)
_sec_session = None


def _sec():
    global _sec_session
    if _sec_session is None:
        ua = os.environ.get("SEC_USER_AGENT", "").strip()
        if "@" not in ua:
            raise SystemExit("Set SEC_USER_AGENT to 'AppName contact@email' (SEC requires a contact).")
        _sec_session = requests.Session()
        _sec_session.headers.update({"User-Agent": ua, "Accept-Encoding": "gzip, deflate"})
    return _sec_session


WANTED = {t for spec in ITEMS.values() for t in spec["tags"]}
# Also keep tags whose names contain these words (to find better tags for new companies)
KEEP_WORDS = ("Debt", "Borrowing", "NotesPayable", "Revenue", "SalesRevenue", "EarningsPerShare",
              "WeightedAverage", "SharesOutstanding", "Dividend", "InterestExpense", "Depreciation",
              "OperatingIncome", "PaymentsToAcquire", "NetIncomeLoss", "ProfitLoss", "CommercialPaper",
              "SeniorNotes", "LineOfCredit", "InterestPaid")


def _prune(cf: dict) -> dict:
    """Keep the tags the pipeline uses, plus related tags, from 10-K/10-Q filings since 2017."""
    keep = {"cik": cf.get("cik"), "entityName": cf.get("entityName"), "facts": {"us-gaap": {}}}
    usg = cf.get("facts", {}).get("us-gaap", {})
    for t, body in usg.items():
        if t in WANTED or any(w in t for w in KEEP_WORDS):
            units = {}
            for u, rows in body.get("units", {}).items():
                rr = [r for r in rows if r.get("end", "") >= "2017" and r.get("form", "") in FORMS_OK]
                if rr:
                    units[u] = rr
            if units:
                keep["facts"]["us-gaap"][t] = {"units": units}
    dei = cf.get("facts", {}).get("dei", {})
    if DEI_SHARES in dei:
        keep["facts"]["dei"] = {DEI_SHARES: {"units": dei[DEI_SHARES]["units"]}}
    return keep


def _inventory(cf: dict) -> dict:
    """Every tag, with its fact count and latest value (for choosing tags)."""
    inv = {}
    for tax in ("us-gaap", "dei"):
        for t, body in cf.get("facts", {}).get(tax, {}).items():
            for u, rows in body.get("units", {}).items():
                rows = [r for r in rows if r.get("form", "") in FORMS_OK]
                if not rows:
                    continue
                last = max(rows, key=lambda r: (r["end"], r["filed"]))
                inv[f"{tax}:{t}|{u}"] = [len(rows), last.get("start"), last["end"], last["val"], last["form"]]
    return inv


# Cache folders change when the kept tags change, so new tags are downloaded at once
import hashlib  # noqa: E402
PARSER_VERSION = "2"   # change when parse_instance output changes
TAGSET = hashlib.sha1(("|".join(sorted(WANTED)) + "|" + "|".join(KEEP_WORDS)).encode()).hexdigest()[:8]
XBRL_SET = TAGSET + PARSER_VERSION

_cik_locks: dict = {}
_cik_locks_guard = threading.Lock()


def companyfacts(cik: int, max_age_hours: float = 20) -> dict | None:
    with _cik_locks_guard:
        lock = _cik_locks.setdefault(cik, threading.Lock())
    with lock:  # two tickers can share one CIK (GOOGL, GOOG)
        return _companyfacts(cik, max_age_hours)


def _companyfacts(cik: int, max_age_hours: float) -> dict | None:
    path = CACHE / f"sec-{TAGSET}" / f"CIK{cik:010d}.json.gz"
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and (time.time() - path.stat().st_mtime) < max_age_hours * 3600:
        with gzip.open(path, "rt") as f:
            return json.load(f)
    url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
    r = _get(_sec(), url, _sec_limiter)
    STATS["sec_ok" if r is not None else "sec_fail"] += 1
    if STATS["sec_ok"] == 0 and STATS["sec_fail"] >= 10:
        raise SystemExit("SEC refused the first 10 requests. Check the SEC_USER_AGENT secret "
                         "(format: 'AppName name@example.com').")
    if r is None:
        if path.exists():  # keep the old copy if the fetch fails
            with gzip.open(path, "rt") as f:
                return json.load(f)
        return None
    full = r.json()
    cf = _prune(full)
    with gzip.open(path, "wt") as f:
        json.dump(cf, f)
    inv_path = CACHE / "inv" / f"CIK{cik:010d}.json"
    inv_path.parent.mkdir(parents=True, exist_ok=True)
    inv_path.write_text(json.dumps(_inventory(full), separators=(",", ":")))
    return cf


# ---------------------------------------------------------------- SEC: recent filings (gap fill)
def recent_filings(cik: int) -> list[dict]:
    """10-K and 10-Q filings from the SEC submissions API (newest first)."""
    r = _get(_sec(), f"https://data.sec.gov/submissions/CIK{cik:010d}.json", _sec_limiter, tries=3)
    if r is None:
        return []
    rec = r.json().get("filings", {}).get("recent", {})
    out = []
    for i, form in enumerate(rec.get("form", [])):
        if form in ("10-K", "10-Q", "10-K/A", "10-Q/A"):
            out.append(dict(form=form, accn=rec["accessionNumber"][i], filed=rec["filingDate"][i],
                            report=rec.get("reportDate", [""] * (i + 1))[i],
                            doc=rec["primaryDocument"][i], xbrl=bool(rec.get("isXBRL", [1] * (i + 1))[i])))
    return out


def instance_facts(cik: int, f: dict) -> dict | None:
    """Facts from one filing's XBRL instance, in the same shape as companyfacts."""
    path = CACHE / f"xbrl-{XBRL_SET}" / f"{f['accn']}.json.gz"
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        with gzip.open(path, "rt") as fh:
            return json.load(fh)
    base = f"https://www.sec.gov/Archives/edgar/data/{cik}/{f['accn'].replace('-', '')}"
    stem = f["doc"].rsplit(".", 1)[0]
    r = _get(_sec(), f"{base}/{stem}_htm.xml", _sec_limiter, tries=3)
    if r is None:  # older, non-inline filings: find the instance in the index
        idx = _get(_sec(), f"{base}/index.json", _sec_limiter, tries=3)
        if idx is None:
            return None
        names = [x["name"] for x in idx.json().get("directory", {}).get("item", [])]
        cand = [n for n in names if n.endswith(".xml") and not n.startswith(("FilingSummary", "R"))
                and not n.endswith(("_cal.xml", "_def.xml", "_lab.xml", "_pre.xml"))]
        if not cand:
            return None
        r = _get(_sec(), f"{base}/{cand[0]}", _sec_limiter, tries=3)
        if r is None:
            return None
    cf = parse_instance(r.content, f)
    with gzip.open(path, "wt") as fh:
        json.dump(cf, fh)
    return cf


def class_shares(cik: int) -> list[dict]:
    """Cover-page share counts by share class, from the latest 10-K or 10-Q."""
    for f in recent_filings(cik)[:2]:
        inst = instance_facts(cik, f)
        if inst and inst.get("class_shares"):
            return drop_totals(inst["class_shares"])
    return []


def drop_totals(rows: list[dict]) -> list[dict]:
    """Remove rows that are a total of the other rows, so the classes are not counted two times.
    Example: BlackRock lists common stock, exchangeable units and the "fully diluted" sum of both."""
    if len(rows) < 3:
        return rows
    for i, r in enumerate(rows):
        rest = rows[:i] + rows[i + 1:]
        if r["val"] > 0 and abs(sum(x["val"] for x in rest) - r["val"]) <= 1e-6 * r["val"]:
            return rest
    return rows


def parse_instance(xml: bytes, f: dict) -> dict:
    """Parse an XBRL instance. Keeps facts without dimensions (the registrant itself)."""
    from lxml import etree
    root = etree.fromstring(xml, parser=etree.XMLParser(huge_tree=True, recover=True))
    XI = "{http://www.xbrl.org/2003/instance}"
    ctx, cls_ctx = {}, {}
    for c in root.iter(XI + "context"):
        seg = c.find(f"{XI}entity/{XI}segment")
        if seg is not None or c.find(XI + "scenario") is not None:
            # keep share-class contexts (one StatementClassOfStockAxis member) for share counts
            mem = [m for m in seg] if seg is not None else []
            if len(mem) == 1 and (mem[0].get("dimension") or "").endswith("StatementClassOfStockAxis"):
                inst = c.findtext(f"{XI}period/{XI}instant")
                if inst:
                    cls_ctx[c.get("id")] = (inst.strip()[:10], (mem[0].text or "").split(":")[-1])
            continue
        p = c.find(XI + "period")
        inst = p.findtext(XI + "instant")
        if inst:
            ctx[c.get("id")] = (None, inst.strip()[:10])
        else:
            ctx[c.get("id")] = (p.findtext(XI + "startDate").strip()[:10], p.findtext(XI + "endDate").strip()[:10])
    units = {}
    for u in root.iter(XI + "unit"):
        div = u.find(XI + "divide")
        if div is not None:
            num = div.findtext(f"{XI}unitNumerator/{XI}measure") or ""
            den = div.findtext(f"{XI}unitDenominator/{XI}measure") or ""
            units[u.get("id")] = f"{num.split(':')[-1]}/{den.split(':')[-1]}"
        else:
            units[u.get("id")] = (u.findtext(XI + "measure") or "").split(":")[-1]
    fy = fp = None
    for el in root:
        if not isinstance(el.tag, str):
            continue
        if el.tag.endswith("}DocumentFiscalYearFocus"):
            fy = (el.text or "").strip()
        elif el.tag.endswith("}DocumentFiscalPeriodFocus"):
            fp = (el.text or "").strip()
    out = {"facts": {"us-gaap": {}, "dei": {}}, "class_shares": []}
    seen = set()
    for el in root:
        if (isinstance(el.tag, str) and el.tag.endswith("}" + DEI_SHARES)
                and el.get("contextRef") in cls_ctx):
            try:
                end, member = cls_ctx[el.get("contextRef")]
                out["class_shares"].append(dict(end=end, member=member, val=float((el.text or "").strip()),
                                                accn=f["accn"], filed=f["filed"]))
            except ValueError:
                pass
    for el in root:
        if not isinstance(el.tag, str) or el.get("contextRef") not in ctx:
            continue
        ns, _, tag = el.tag[1:].partition("}")
        tax = "us-gaap" if "fasb.org/us-gaap" in ns else "dei" if "xbrl.sec.gov/dei" in ns else None
        if tax is None or el.get("{http://www.w3.org/2001/XMLSchema-instance}nil") == "true":
            continue
        if tax == "us-gaap" and not (tag in WANTED or any(w in tag for w in KEEP_WORDS)):
            continue
        if tax == "dei" and tag != DEI_SHARES:
            continue
        try:
            val = float((el.text or "").strip())
        except ValueError:
            continue
        start, end = ctx[el.get("contextRef")]
        unit = units.get(el.get("unitRef"), "")
        key = (tax, tag, unit, start, end)
        if key in seen:
            continue
        seen.add(key)
        row = dict(end=end, val=val, accn=f["accn"], fy=int(fy) if fy and fy.isdigit() else None,
                   fp=fp, form=f["form"], filed=f["filed"])
        if start:
            row["start"] = start
        out["facts"][tax].setdefault(tag, {"units": {}})["units"].setdefault(unit, []).append(row)
    return out


# ---------------------------------------------------------------- prices
_yh_limiter = RateLimiter(3)
_px_limiter = RateLimiter(1.5)    # the price proxy (Cloudflare Worker -> Yahoo) is throttled above ~2/s
PRICE_FETCH = {"enabled": True}  # set False after the prefetch pass, so failures are not retried per company
_yh_session = requests.Session()
_yh_session.headers.update({"User-Agent": BROWSER_UA})


def yahoo_symbol(ticker: str) -> str:
    return ticker.replace(".", "-")


def chart(ticker: str, max_age_hours: float = 20) -> dict | None:
    """Monthly price history (max range), dividends and splits, latest price."""
    sym = yahoo_symbol(ticker)
    path = CACHE / "yahoo" / f"{sym}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and (time.time() - path.stat().st_mtime) < max_age_hours * 3600:
        return json.loads(path.read_text())
    if not PRICE_FETCH["enabled"]:
        return None
    raw = None
    if _yahoo_strikes["n"] < YAHOO_MAX_STRIKES:
        for host in ("query1", "query2"):
            url = (f"https://{host}.finance.yahoo.com/v8/finance/chart/{sym}"
                   "?range=max&interval=1mo&events=div%7Csplit&includeAdjustedClose=true")
            r = _get(_yh_session, url, _yh_limiter, tries=2, fail_fast_429=True)
            if r is not None:
                raw = r.json()
                break
        if raw is None:
            _yahoo_strikes["n"] += 1
            if _yahoo_strikes["n"] == YAHOO_MAX_STRIKES:
                print(f"warning: Yahoo refused {YAHOO_MAX_STRIKES} requests in a row; "
                      "using PRICE_PROXY_URL only" if os.environ.get("PRICE_PROXY_URL") else
                      "warning: Yahoo is refusing requests and PRICE_PROXY_URL is not set; no prices")
        else:
            _yahoo_strikes["n"] = 0
            STATS["px_yahoo"] += 1
    if raw is None:
        raw = _proxy_chart(sym)
        if raw is not None:
            STATS["px_proxy"] += 1
    if raw is None:
        STATS["px_fail"] += 1
        return json.loads(path.read_text()) if path.exists() else None
    out = parse_chart(raw)
    if out:
        path.write_text(json.dumps(out))
    return out


def _proxy_chart(sym: str) -> dict | None:
    """Fallback: the PDG Cloudflare Worker (set PRICE_PROXY_URL). It returns
    {"quote": ..., "dividends": <Yahoo chart JSON>}."""
    base = os.environ.get("PRICE_PROXY_URL", "").strip().rstrip("/")
    if not base:
        return None
    _px_limiter.wait()
    try:
        r = _yh_session.get(f"{base}/?symbol={sym}", timeout=60)
    except requests.RequestException as e:
        STATS.setdefault("px_proxy_errors", {}).setdefault(type(e).__name__, 0)
        STATS["px_proxy_errors"][type(e).__name__] += 1
        return None
    codes = STATS.setdefault("px_proxy_errors", {})
    if r.status_code != 200:
        codes[str(r.status_code)] = codes.get(str(r.status_code), 0) + 1
        return None
    try:
        d = r.json()
    except ValueError:
        codes["bad-json"] = codes.get("bad-json", 0) + 1
        return None
    ch = d.get("dividends") or {}
    if not (ch.get("chart") or {}).get("result"):
        err = (ch.get("chart") or {}).get("error") or d.get("error") or "empty"
        key = str(err.get("code") if isinstance(err, dict) else err)[:40]
        codes[key] = codes.get(key, 0) + 1
        return None
    return ch


def prefetch_prices(tickers: list[str]) -> list[str]:
    """Get prices for all tickers before the SEC work. Slows down and pauses when the
    source starts refusing, then retries the failures once. Returns tickers with no price."""
    def run(lst, pause_after=5, pause=45):
        failed, streak = [], 0
        for t in lst:
            if chart(t) is None:
                failed.append(t)
                streak += 1
                if streak >= pause_after:
                    print(f"  prices: {streak} failures in a row; pausing {pause}s", flush=True)
                    time.sleep(pause)
                    streak = 0
            else:
                streak = 0
        return failed
    failed = run(tickers)
    if failed:
        print(f"  prices: retrying {len(failed)} tickers after a pause", flush=True)
        time.sleep(60)
        _px_limiter.gap = 2.0
        failed = run(failed, pause_after=4, pause=90)
    PRICE_FETCH["enabled"] = False
    return failed


def parse_chart(raw: dict) -> dict | None:
    try:
        res = raw["chart"]["result"][0]
    except (KeyError, IndexError, TypeError):
        return None
    meta = res.get("meta", {})
    ts = res.get("timestamp") or []
    q = (res.get("indicators", {}).get("quote") or [{}])[0]
    adj = (res.get("indicators", {}).get("adjclose") or [{}])[0].get("adjclose") or []
    closes = q.get("close") or []
    by_month = {}   # works for daily, weekly or monthly bars: keep the last bar of each month
    for i, t in enumerate(ts):
        c = closes[i] if i < len(closes) else None
        if c is None:
            continue
        a = adj[i] if i < len(adj) and adj[i] is not None else c
        d = datetime.fromtimestamp(t, tz=timezone.utc).date()
        by_month[d.strftime("%Y-%m")] = [d.strftime("%Y-%m"), round(c, 4), round(a, 4)]
    months = [by_month[k] for k in sorted(by_month)]
    ev = res.get("events", {}) or {}
    divs = sorted(
        [datetime.fromtimestamp(int(k), tz=timezone.utc).date().isoformat(), float(v["amount"])]
        for k, v in (ev.get("dividends") or {}).items())
    splits = sorted(
        [datetime.fromtimestamp(int(k), tz=timezone.utc).date().isoformat(),
         float(v["numerator"]) / float(v["denominator"])]
        for k, v in (ev.get("splits") or {}).items() if float(v.get("denominator") or 0))
    price = meta.get("regularMarketPrice")
    pt = meta.get("regularMarketTime")
    return dict(
        price=price,
        price_time=datetime.fromtimestamp(pt, tz=timezone.utc).isoformat() if pt else None,
        currency=meta.get("currency"),
        high52=meta.get("fiftyTwoWeekHigh"),
        low52=meta.get("fiftyTwoWeekLow"),
        months=months,
        dividends=divs,
        splits=splits,
    )


def today() -> date:
    return datetime.now(timezone.utc).date()
