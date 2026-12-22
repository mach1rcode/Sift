# Sift

A stock screener for the S&P 500. The data comes from the companies' SEC filings.

Open: https://mach1rcode.github.io/Sift/

- Screen all S&P 500 companies on 57 metrics: valuation, growth, profitability, financial health, dividends and returns.
- Use a preset screen (Dividend growth, Quality compounders, GARP, Value, Fortress balance sheet, Covered high yield, Buyback machines, Growth + momentum), or make your own filters.
- Save your screens on the phone.
- Open a company to see 5 years of income statements, balance sheets and cash flows, the last 12 quarters, ratio history, dividend history and the price chart.
- Export the results as CSV, or download the full SQLite database.

## Add to an iPhone Home Screen

1. Open the link above in Safari.
2. Tap Share, then "Add to Home Screen".

## How the data works

A GitHub Actions job runs each weekday at 22:30 UTC (after the market close). The job:

1. Gets the S&P 500 list from Wikipedia. If Wikipedia is not available, it uses the saved list in `pipeline/sp500_constituents.csv`.
2. Gets each company's XBRL "company facts" from SEC EDGAR (`data.sec.gov`). These are the values from the 10-K and 10-Q filings.
3. Gets prices and dividends from Yahoo Finance. SEC does not publish prices. Yahoo often refuses GitHub's servers, so set the repository variable `PRICE_PROXY_URL` to a Cloudflare Worker that forwards Yahoo requests (the PDG worker works).
4. Normalizes the statements (see below) and calculates the metrics.
5. Publishes the app and the data to GitHub Pages.

The job also pushes a short build report to the `report` branch (`report.json`, `screen.csv`).

### Normalization

Companies use different XBRL tags for the same line. `pipeline/config.py` maps each standard line (for example, Revenue) to a priority list of tags. For each period, the pipeline uses the first tag that has a value. For revenue, it uses the largest value, because some companies tag both a total and a part of the total.

- **Annual values** come from 10-K facts that cover 340 to 390 days. The fiscal-year label is the company's own label.
- **Quarterly values** come from 3-month facts. If a filing gives only year-to-date values (most cash-flow statements do), the pipeline subtracts the earlier year-to-date value. Q4 = full year minus 9 months.
- **TTM** (trailing 12 months) = last fiscal year + current year-to-date − prior-year year-to-date.
- **Restatements:** for the same period, the latest filing wins.
- **Tag changes:** if a company changes tags (for example, a new revenue tag in 2026), the pipeline joins the old and new tags into one series.
- **Splits:** the pipeline finds splits in the SEC data itself. A later filing restates earlier share counts or EPS by a clean ratio (2, 3, 10 ...). Per-share values and share counts from filings made before the split are then adjusted.
- **Missing filings:** the SEC summary data ("company facts") leaves out some recent filings. This occurs for many utilities and REITs. The job compares it with each company's filing list and reads any missing 10-K or 10-Q directly from its XBRL document.
- **Scale errors:** some filers tag a value in thousands or millions by mistake. The pipeline corrects values that are 1,000 or 1,000,000 times too small.
- **Debt:** if a company uses none of the standard debt tags, the pipeline tries other tags (senior notes, unsecured debt, lines of credit). If it finds no debt tag, no debt maturities and almost no interest cost, the company is shown as debt-free. Otherwise debt is shown as unknown, not zero.
- **Rent:** REITs that tag rent as lease income and only fees as contract revenue (CPT) use the lease income line.
- **No revenue tag:** if a company uses its own tag for revenue (APA), revenue = total costs + pretax income. The company page marks it as an estimate.
- **Share classes:** if a filing also lists the total of its share classes (BlackRock), the total is not counted a second time.
- **Banks:** revenue = net interest income + noninterest income. EV, ROIC, current ratio and Altman Z are not calculated for the Financials sector.
- **ROIC** = after-tax EBIT / average (debt + equity). Gross margin is not shown for utilities and REITs, because their cost lines are partial.
- **Derived lines:** gross profit, EBIT, EBITDA, free cash flow, total debt and net debt.
- `pipeline/overrides.json` holds per-company fixes. Example: Berkshire Hathaway reports EPS per Class A share, so the pipeline divides by 1,500 for BRK.B.

Each company page shows the XBRL tag used for each line and links to the source filings. The app marks a company with an orange dot when the pipeline found a data problem.

### Metrics

| Group | Metrics |
|---|---|
| Valuation | P/E, P/E 5y average, P/E vs 5y average, PEG (5y and 3y), P/S, P/B, P/FCF, EV/EBITDA, EV/Sales, earnings yield, FCF yield |
| Growth | Revenue growth (TTM), revenue CAGR 3y and 5y, EPS growth (TTM), EPS CAGR 3y and 5y, FCF CAGR 5y, book value/share CAGR 5y, share count change 5y |
| Profitability | Gross, operating, net and FCF margins, ROE, ROA, ROIC, ROIC 5y average |
| Health | Current ratio, quick ratio, debt/equity, net debt/EBITDA, interest coverage, Altman Z-score, Piotroski F-score |
| Dividends | Dividend yield, forward yield, payout ratio, FCF payout, dividend growth 1y/3y/5y/10y, years of increases, shareholder yield |
| Returns | Total return 1y, 3y, 5y, distance from the 52-week high |

PEG uses the historical EPS growth rate from the filings. It does not use analyst estimates.

The price source sometimes leaves out dividends. The job puts back one or two missing quarterly dividends when the filings show that the company paid them. The company page then shows a note.

Dividend growth uses the annual dividend rate (latest regular dividend × payments per year). Special dividends are not included. "Years of increases" counts consecutive years in which the rate went up.

## Files

| File | Purpose |
|---|---|
| `index.html` | The app (one file, no build step) |
| `pipeline/build.py` | Runs the full build |
| `pipeline/config.py` | XBRL tag map (normalization) |
| `pipeline/normalize.py` | Annual, quarterly and TTM statements |
| `pipeline/metrics.py` | Metric definitions and calculations |
| `pipeline/sources.py` | SEC, Yahoo Finance and Wikipedia downloads |
| `.github/workflows/build.yml` | Scheduled job |
| `tests/` | Checks for the period logic, and a sample-data build |

## Setup (one time)

1. Settings › Secrets and variables › Actions › New repository secret. Name: `SEC_USER_AGENT`. Value: an app name and your email, for example `Sift Screener name@example.com`. SEC requires a contact email in every request.
2. Settings › Pages › Build and deployment › Source: **GitHub Actions**.
3. Actions › Build data and deploy › Run workflow. The first run takes about 10 minutes.

GitHub stops scheduled jobs in a repository that has no commits for 60 days. If that occurs, open Actions and enable the workflow again.

## Run on a computer

```
pip install -r pipeline/requirements.txt
export SEC_USER_AGENT="Sift Screener name@example.com"
python pipeline/build.py --out site/data --tickers AAPL,JPM,KO
cp index.html manifest.json sw.js site/ && cp -r icons site/
cd site && python -m http.server
```

For research. Not investment advice.
