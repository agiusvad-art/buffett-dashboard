# Long View — Buffett-style weekly stock dashboard

A static HTML dashboard plus a Python refresh pipeline. It screens a configurable US large-cap universe for durable economics, conservative financing and a margin of safety, then explains every signal.

## Recommendation: keep HTML, add a weekly data pipeline

HTML is the right presentation format: it is portable, fast and easy to publish with GitHub Pages, Azure Static Web Apps, Netlify or an internal web server. A single self-contained HTML file is **not** ideal for weekly updates, so this project separates presentation (`index.html`) from generated data (`data/recommendations.js`). GitHub Actions refreshes that data every Monday.

## What is included

- Responsive HTML/CSS dashboard with filters, scatter plot, evidence table and per-company rationale drawer.
- `update_data.py` to retrieve fundamentals and prices, calculate scores, detect weekly changes and generate JS/CSV outputs.
- `.github/workflows/weekly-refresh.yml` scheduled for Mondays at 06:30 UTC.
- `config.json` for the stock universe, valuation assumptions and signal thresholds.
- Synthetic preview data so the interface works before the first live refresh.

## Quick start

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python update_data.py --mode live
python -m http.server 8000
```

Open `http://localhost:8000`. The refresh writes:

- `data/recommendations.js` — browser-ready dataset (works from a web server or directly from disk)
- `data/recommendations.csv` — analysis/export file
- `data/run-report.json` — refresh success, failures and timestamp

To regenerate the safe preview without external data:

```bash
python update_data.py --mode demo
```

## Deploy with weekly updates (GitHub Pages)

1. Create a repository and copy this project into it.
2. In **Settings → Pages**, choose **Deploy from a branch**, branch `main`, folder `/ (root)`.
3. In **Actions**, run **Weekly Buffett-style screen** once using `workflow_dispatch`.
4. Keep Actions write permission enabled. The workflow commits only generated data files.

The schedule uses UTC. Change the cron expression in `.github/workflows/weekly-refresh.yml` if required. Scheduled workflows run only from the default branch and can be delayed during high-load periods.

## Methodology

This is a systematic approximation of Buffett-style principles, not a reproduction of Warren Buffett's decisions.

| Pillar | Weight | Inputs |
|---|---:|---|
| Business quality | 45% | ROE, free-cash-flow margin, free-cash-flow conversion |
| Durability | 20% | 3–5 year revenue and FCF trends, positive-FCF consistency |
| Balance sheet | 15% | Net debt / FCF and debt / equity |
| Valuation | 20% | Owner-earnings yield, trailing P/E and conservative DCF margin of safety |

`owner earnings` is approximated with reported free cash flow (operating cash flow less capital expenditure). True maintenance capital expenditure is not separately disclosed by most businesses, so this proxy must be reviewed manually.

The base DCF uses:

- 10% discount rate
- 2.5% terminal growth
- initial growth capped at 10%
- five explicit forecast years
- net debt deducted before dividing by shares outstanding

### Signal policy

- **Potential Buy:** score ≥ 75; margin of safety ≥ 15%; positive FCF; net debt / FCF ≤ 3×; no critical missing-data flag.
- **Watch:** score ≥ 60 and no critical red flag.
- **Hold:** score ≥ 50 and margin of safety is not below −15%.
- **Review / Avoid:** all other cases, including negative FCF, excessive leverage or material overvaluation.
- **Manual Review:** financial-sector accounting or insufficient data makes the generic FCF model inappropriate.

Change these rules in `config.json`; keep a documented approval process if the dashboard is used by a team.

## Data and licensing

The no-key adapter uses `yfinance` for research convenience. It is an open-source wrapper, not a licensed institutional feed; Yahoo Finance data is intended for personal use and availability/field definitions can change. For production, client-facing or regulated use, replace `fetch_live()` with FactSet, Bloomberg, LSEG, S&P Capital IQ or another licensed provider.

The script fails closed: a ticker with critical missing fields cannot become a Potential Buy. A run report lists failures rather than silently carrying stale values.

## Important limitations

- This is a **screen**, not personalised investment advice or a recommendation to transact.
- “Review / Avoid” is not a short or sell order. Tax, position size, mandate, liquidity and portfolio concentration are outside the model.
- Generic FCF ratios are unsuitable for banks, insurers and some REITs; these are routed to manual review where identified.
- The model cannot quantify management integrity, durable competitive advantage, regulatory risk or disruption. Read current filings and understand the business.
- DCF values are highly sensitive to growth, discount rate and capital intensity. Treat margin of safety as a range, not a precise target.

## Primary references

- Berkshire Hathaway, 1986 Chairman's Letter (owner earnings): https://www.berkshirehathaway.com/letters/1986.html
- Berkshire Hathaway, 1996 Chairman's Letter (outstanding businesses and intrinsic value): https://www.berkshirehathaway.com/letters/1996.html
- SEC EDGAR APIs: https://www.sec.gov/search-filings/edgar-application-programming-interfaces
- GitHub Actions schedule documentation: https://docs.github.com/en/actions/using-workflows/events-that-trigger-workflows#schedule
- yfinance documentation: https://ranaroussi.github.io/yfinance/

## Governance checklist

Before relying on a signal:

1. Confirm that the latest annual and quarterly filings are reflected.
2. Reconcile FCF, debt, shares and one-off items to the filing.
3. Read risk factors and assess competitive advantage and management incentives.
4. Run valuation sensitivity cases.
5. Record the investment thesis, disconfirming evidence, time horizon and exit conditions.
6. Obtain regulated financial advice where appropriate.
