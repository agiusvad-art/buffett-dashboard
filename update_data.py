#!/usr/bin/env python3
"""Generate browser-ready data for the Long View dashboard.

Live mode uses yfinance for a no-key research implementation. Replace fetch_live()
with a licensed data-provider adapter before production or client-facing use.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
JS_PATH = DATA_DIR / "recommendations.js"
CSV_PATH = DATA_DIR / "recommendations.csv"
REPORT_PATH = DATA_DIR / "run-report.json"
CONFIG_PATH = ROOT / "config.json"


def finite(value: Any) -> bool:
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def value_or_none(value: Any) -> float | None:
    return round(float(value), 6) if finite(value) else None


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def high_score(value: float | None, poor: float, excellent: float) -> float | None:
    if not finite(value):
        return None
    return round(100 * clamp((float(value) - poor) / (excellent - poor), 0, 1), 1)


def low_score(value: float | None, excellent: float, poor: float) -> float | None:
    if not finite(value):
        return None
    return round(100 * clamp((poor - float(value)) / (poor - excellent), 0, 1), 1)


def average(values: Iterable[float | None], fallback: float = 0.0) -> float:
    good = [float(v) for v in values if finite(v)]
    return round(sum(good) / len(good), 1) if good else fallback


def statement_row(frame: pd.DataFrame, candidates: list[str]) -> pd.Series:
    if frame is None or frame.empty:
        return pd.Series(dtype=float)
    normalized = {re.sub(r"[^a-z0-9]", "", str(i).lower()): i for i in frame.index}
    for candidate in candidates:
        key = re.sub(r"[^a-z0-9]", "", candidate.lower())
        if key in normalized:
            row = pd.to_numeric(frame.loc[normalized[key]], errors="coerce").dropna()
            return row.sort_index(ascending=False)
    return pd.Series(dtype=float)


def latest(series: pd.Series) -> float | None:
    return float(series.iloc[0]) if series is not None and not series.empty and finite(series.iloc[0]) else None


def safe_div(a: float | None, b: float | None) -> float | None:
    if not finite(a) or not finite(b) or abs(float(b)) < 1e-12:
        return None
    return float(a) / float(b)


def cagr(series: pd.Series) -> float | None:
    clean = pd.to_numeric(series, errors="coerce").dropna()
    if len(clean) < 3:
        return None
    newer, older = float(clean.iloc[0]), float(clean.iloc[-1])
    if newer <= 0 or older <= 0:
        return None
    try:
        years = max(1.0, abs((pd.Timestamp(clean.index[0]) - pd.Timestamp(clean.index[-1])).days) / 365.25)
    except Exception:
        years = float(len(clean) - 1)
    return (newer / older) ** (1 / years) - 1


def intrinsic_value(fcf: float | None, net_debt: float | None, shares: float | None,
                    growth: float | None, discount: float, terminal: float, max_growth: float) -> float | None:
    if not finite(fcf) or float(fcf) <= 0 or not finite(shares) or float(shares) <= 0 or discount <= terminal:
        return None
    g = clamp(float(growth) if finite(growth) else 0.03, -0.02, max_growth)
    pv = 0.0
    cash = float(fcf)
    for year in range(1, 6):
        cash *= 1 + g
        pv += cash / ((1 + discount) ** year)
    terminal_value = cash * (1 + terminal) / (discount - terminal)
    pv += terminal_value / ((1 + discount) ** 5)
    equity_value = pv - (float(net_debt) if finite(net_debt) else 0.0)
    return max(0.0, equity_value / float(shares))


def parse_previous() -> dict[str, dict[str, Any]]:
    if not JS_PATH.exists():
        return {}
    text = JS_PATH.read_text(encoding="utf-8")
    match = re.search(r"window\.BUFFETT_DASHBOARD_DATA\s*=\s*(\{.*\})\s*;\s*$", text, re.S)
    if not match:
        return {}
    try:
        payload = json.loads(match.group(1))
        return {x["ticker"]: x for x in payload.get("stocks", [])}
    except (json.JSONDecodeError, KeyError):
        return {}


def reasons(metrics: dict[str, Any], scores: dict[str, float], recommendation: str) -> tuple[list[str], list[str], str]:
    positives: list[str] = []
    risks: list[str] = []
    roe, fcf_margin = metrics.get("roe"), metrics.get("fcf_margin")
    conv, rev_cagr = metrics.get("fcf_conversion"), metrics.get("revenue_cagr")
    leverage, oe_yield = metrics.get("net_debt_to_fcf"), metrics.get("owner_earnings_yield")
    mos, pe = metrics.get("margin_of_safety"), metrics.get("trailing_pe")

    if finite(roe) and roe >= .18: positives.append(f"Strong {roe:.1%} return on equity")
    elif finite(roe) and roe < .08: risks.append(f"Low {roe:.1%} return on equity")
    if finite(fcf_margin) and fcf_margin >= .12: positives.append(f"Healthy {fcf_margin:.1%} free-cash-flow margin")
    elif finite(fcf_margin) and fcf_margin < .04: risks.append(f"Thin {fcf_margin:.1%} free-cash-flow margin")
    if finite(conv) and conv >= .9: positives.append(f"Cash conversion is {conv:.1f}× net income")
    elif finite(conv) and conv < .6: risks.append(f"Weak {conv:.1f}× cash conversion")
    if finite(rev_cagr) and rev_cagr >= .06: positives.append(f"Revenue compounded at {rev_cagr:.1%}")
    elif finite(rev_cagr) and rev_cagr < 0: risks.append(f"Revenue contracted at {rev_cagr:.1%}")
    if finite(leverage) and leverage <= 1.5: positives.append(f"Conservative {leverage:.1f}× net debt / FCF")
    elif finite(leverage) and leverage > 3: risks.append(f"Elevated {leverage:.1f}× net debt / FCF")
    if finite(oe_yield) and oe_yield >= .05: positives.append(f"Owner-earnings proxy yields {oe_yield:.1%}")
    elif finite(oe_yield) and oe_yield < .025: risks.append(f"Low {oe_yield:.1%} owner-earnings yield")
    if finite(mos) and mos >= .15: positives.append(f"Modelled margin of safety is {mos:.1%}")
    elif finite(mos) and mos < -.15: risks.append(f"Price is {-mos:.1%} above modelled value")
    if finite(pe) and pe > 35: risks.append(f"High {pe:.1f}× trailing earnings multiple")
    for flag in metrics.get("data_flags", []): risks.append(flag)

    positives, risks = positives[:4], risks[:4]
    if recommendation == "Potential Buy":
        summary = "Quality and valuation clear every model guardrail; prioritise full business and filing due diligence."
    elif recommendation == "Watch":
        summary = "The business shows investable traits, but valuation or one quality dimension needs improvement."
    elif recommendation == "Hold":
        summary = "The screen is balanced rather than compelling; portfolio context should drive any action."
    elif recommendation == "Manual Review":
        summary = "The generic free-cash-flow model is not reliable enough for an automated signal."
    else:
        summary = "Current economics, leverage, valuation or data quality do not meet the screen's hurdle."
    return positives, risks, summary


def analyze(symbol: str, ticker: Any, config: dict[str, Any]) -> dict[str, Any]:
    info = ticker.info or {}
    income = ticker.income_stmt
    cash = ticker.cashflow
    balance = ticker.balance_sheet
    history = ticker.history(period="5y", interval="1d", auto_adjust=False)

    revenue_s = statement_row(income, ["Total Revenue", "Operating Revenue"])
    net_income_s = statement_row(income, ["Net Income", "Net Income Common Stockholders"])
    equity_s = statement_row(balance, ["Stockholders Equity", "Total Stockholder Equity", "Common Stock Equity"])
    debt_s = statement_row(balance, ["Total Debt"])
    cash_s = statement_row(balance, ["Cash Cash Equivalents And Short Term Investments", "Cash And Cash Equivalents"])
    ocf_s = statement_row(cash, ["Operating Cash Flow", "Total Cash From Operating Activities"])
    capex_s = statement_row(cash, ["Capital Expenditure", "Capital Expenditures"])
    fcf_s = statement_row(cash, ["Free Cash Flow"])
    if fcf_s.empty and not ocf_s.empty and not capex_s.empty:
        common = ocf_s.index.intersection(capex_s.index)
        fcf_s = (ocf_s.loc[common] + capex_s.loc[common]).sort_index(ascending=False)

    revenue, net_income, equity = latest(revenue_s), latest(net_income_s), latest(equity_s)
    fcf, debt, cash_value = latest(fcf_s), latest(debt_s), latest(cash_s)
    net_debt = (debt or 0.0) - (cash_value or 0.0)
    price = None
    data_date = None
    if history is not None and not history.empty:
        close = pd.to_numeric(history["Close"], errors="coerce").dropna()
        if not close.empty:
            price = float(close.iloc[-1])
            data_date = pd.Timestamp(close.index[-1]).date().isoformat()
    price = price or info.get("currentPrice") or info.get("regularMarketPrice")
    market_cap = info.get("marketCap")
    shares = info.get("sharesOutstanding")
    if not finite(shares) and finite(market_cap) and finite(price): shares = float(market_cap) / float(price)
    if not finite(market_cap) and finite(shares) and finite(price): market_cap = float(shares) * float(price)

    roe = safe_div(net_income, equity)
    fcf_margin = safe_div(fcf, revenue)
    fcf_conversion = safe_div(fcf, net_income)
    revenue_cagr = cagr(revenue_s)
    fcf_cagr = cagr(fcf_s)
    debt_to_equity = safe_div(debt, equity)
    net_debt_to_fcf = safe_div(net_debt, fcf) if finite(fcf) and float(fcf) > 0 else None
    owner_earnings_yield = safe_div(fcf, market_cap)
    positive_fcf_ratio = float((pd.to_numeric(fcf_s, errors="coerce") > 0).mean()) if not fcf_s.empty else None
    trailing_pe = info.get("trailingPE") or safe_div(market_cap, net_income)

    t = config["thresholds"]
    iv = intrinsic_value(fcf, net_debt, shares, revenue_cagr, t["discount_rate"], t["terminal_growth"], t["max_initial_growth"])
    mos = safe_div((iv - float(price)) if finite(iv) and finite(price) else None, price)

    quality = average([high_score(roe, .08, .25), high_score(fcf_margin, .04, .20), high_score(fcf_conversion, .50, 1.20)])
    durability = average([high_score(revenue_cagr, -.02, .12), high_score(fcf_cagr, -.05, .18), high_score(positive_fcf_ratio, .50, 1.0)])
    balance_score = average([low_score(net_debt_to_fcf, 0, 4), low_score(debt_to_equity, .25, 2.0)])
    valuation = average([high_score(owner_earnings_yield, .02, .08), low_score(trailing_pe, 12, 35), high_score(mos, -.25, .35)])
    scores = {"quality": quality, "durability": durability, "balance_sheet": balance_score, "valuation": valuation}
    overall = round(.45*quality + .20*durability + .15*balance_score + .20*valuation, 1)

    critical = {"price": price, "revenue": revenue, "net income": net_income, "free cash flow": fcf, "equity": equity, "shares": shares}
    missing = [name for name, val in critical.items() if not finite(val)]
    data_flags = [f"Missing {name}" for name in missing]
    completeness = round(100 * (len(critical) - len(missing)) / len(critical))
    sector = info.get("sector") or "Unclassified"
    manual = sector in config.get("manual_review_sectors", []) or completeness < 84
    positive_fcf = finite(fcf) and float(fcf) > 0
    leverage_ok = finite(net_debt_to_fcf) and float(net_debt_to_fcf) <= t["max_net_debt_to_fcf"]

    if manual:
        recommendation = "Manual Review"
    elif overall >= t["buy_score"] and finite(mos) and mos >= t["buy_margin_of_safety"] and positive_fcf and leverage_ok:
        recommendation = "Potential Buy"
    elif overall >= t["watch_score"] and positive_fcf:
        recommendation = "Watch"
    elif overall >= t["hold_score"] and (not finite(mos) or mos >= -.15) and positive_fcf:
        recommendation = "Hold"
    else:
        recommendation = "Review / Avoid"

    metrics = {
        "price": value_or_none(price), "intrinsic_value": value_or_none(iv), "roe": value_or_none(roe),
        "fcf_margin": value_or_none(fcf_margin), "fcf_conversion": value_or_none(fcf_conversion),
        "revenue_cagr": value_or_none(revenue_cagr), "fcf_cagr": value_or_none(fcf_cagr),
        "positive_fcf_ratio": value_or_none(positive_fcf_ratio), "net_debt_to_fcf": value_or_none(net_debt_to_fcf),
        "debt_to_equity": value_or_none(debt_to_equity), "owner_earnings_yield": value_or_none(owner_earnings_yield),
        "trailing_pe": value_or_none(trailing_pe), "margin_of_safety": value_or_none(mos), "data_flags": data_flags
    }
    positives, risks, summary = reasons(metrics, scores, recommendation)
    return {
        "ticker": symbol, "name": info.get("shortName") or info.get("longName") or symbol,
        "sector": sector, "recommendation": recommendation, "overall_score": overall,
        "margin_of_safety": value_or_none(mos), "scores": scores, "metrics": metrics,
        "positives": positives, "risks": risks, "summary": summary,
        "data_completeness": completeness, "data_date": data_date,
        "source_url": f"https://www.sec.gov/edgar/search/#/q={symbol}"
    }


def demo_stocks() -> list[dict[str, Any]]:
    specs = [
        ("DEMO-C", "Example Consumer Compounder", "Consumer Defensive", "Potential Buy", 84, 82, 76, 88, 86, .24, .18, 1.12, .08, .8, .064, 18, .27),
        ("DEMO-S", "Example Software Platform", "Technology", "Watch", 72, 91, 86, 96, 25, .31, .27, 1.25, .13, -.4, .021, 44, -.08),
        ("DEMO-I", "Example Industrial Leader", "Industrials", "Potential Buy", 79, 78, 73, 72, 91, .21, .14, .96, .07, 1.3, .071, 15, .32),
        ("DEMO-H", "Example Healthcare Franchise", "Healthcare", "Watch", 69, 74, 66, 84, 48, .19, .16, .88, .05, .6, .038, 28, .04),
        ("DEMO-U", "Example Regulated Utility", "Utilities", "Hold", 55, 57, 70, 39, 52, .11, .08, .72, .04, 3.2, .046, 22, -.04),
        ("DEMO-R", "Example Cyclical Retailer", "Consumer Cyclical", "Review / Avoid", 43, 48, 35, 54, 31, .09, .03, .41, -.03, 3.8, .018, 37, -.29),
        ("DEMO-M", "Example Data-Limited Bank", "Financial Services", "Manual Review", 61, 70, 68, 65, 35, .14, None, None, .06, None, None, 12, None),
        ("DEMO-P", "Example Payments Network", "Financial Services", "Manual Review", 77, 88, 83, 90, 42, .29, .25, 1.18, .10, -.8, .028, 38, -.12),
    ]
    stocks=[]
    for i,s in enumerate(specs):
        ticker,name,sector,rec,overall,q,d,b,v,roe,margin,conv,growth,lev,yld,pe,mos=s
        metrics={"price":50+i*17.5,"intrinsic_value":None if mos is None else (50+i*17.5)*(1+mos),"roe":roe,"fcf_margin":margin,"fcf_conversion":conv,"revenue_cagr":growth,"fcf_cagr":growth+.01,"positive_fcf_ratio":1 if margin else None,"net_debt_to_fcf":lev,"debt_to_equity":None if lev is None else max(0,lev/3),"owner_earnings_yield":yld,"trailing_pe":pe,"margin_of_safety":mos,"data_flags":(["Financial-sector model requires specialist metrics"] if rec=="Manual Review" else [])}
        scores={"quality":q,"durability":d,"balance_sheet":b,"valuation":v}
        pos,risk,summary=reasons(metrics,scores,rec)
        stocks.append({"ticker":ticker,"name":name,"sector":sector,"recommendation":rec,"overall_score":overall,"margin_of_safety":mos,"scores":scores,"metrics":metrics,"positives":pos,"risks":risk,"summary":summary,"data_completeness":70 if rec=="Manual Review" else 100,"data_date":datetime.now(timezone.utc).date().isoformat(),"source_url":"","score_change": [2.1,-1.4,3.2,.7,-.5,-4.1,None,1.1][i],"previous_recommendation":rec})
    return stocks


def write_outputs(stocks: list[dict[str, Any]], mode: str, failures: list[dict[str, str]], config: dict[str, Any]) -> None:
    previous = parse_previous()
    for row in stocks:
        prior = previous.get(row["ticker"])
        if mode == "live":
            row["score_change"] = round(row["overall_score"] - prior["overall_score"], 1) if prior and finite(prior.get("overall_score")) else None
            row["previous_recommendation"] = prior.get("recommendation") if prior else None
    stocks.sort(key=lambda x: x["overall_score"], reverse=True)
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    payload = {"meta":{"as_of":now,"mode":mode,"currency":config.get("currency","USD"),"universe_size":len(config["universe"]),"success_count":len(stocks),"failure_count":len(failures),"methodology_version":"1.0"},"stocks":stocks}
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    JS_PATH.write_text("window.BUFFETT_DASHBOARD_DATA = " + json.dumps(payload, indent=2, allow_nan=False) + ";\n", encoding="utf-8")
    fields=["ticker","name","sector","recommendation","overall_score","quality_score","durability_score","balance_sheet_score","valuation_score","price","intrinsic_value","margin_of_safety","owner_earnings_yield","roe","fcf_margin","fcf_conversion","revenue_cagr","net_debt_to_fcf","trailing_pe","data_completeness","data_date","summary"]
    with CSV_PATH.open("w",newline="",encoding="utf-8") as f:
        writer=csv.DictWriter(f,fieldnames=fields); writer.writeheader()
        for x in stocks:
            m=x["metrics"]; sc=x["scores"]
            writer.writerow({"ticker":x["ticker"],"name":x["name"],"sector":x["sector"],"recommendation":x["recommendation"],"overall_score":x["overall_score"],"quality_score":sc["quality"],"durability_score":sc["durability"],"balance_sheet_score":sc["balance_sheet"],"valuation_score":sc["valuation"],"price":m["price"],"intrinsic_value":m["intrinsic_value"],"margin_of_safety":x["margin_of_safety"],"owner_earnings_yield":m["owner_earnings_yield"],"roe":m["roe"],"fcf_margin":m["fcf_margin"],"fcf_conversion":m["fcf_conversion"],"revenue_cagr":m["revenue_cagr"],"net_debt_to_fcf":m["net_debt_to_fcf"],"trailing_pe":m["trailing_pe"],"data_completeness":x["data_completeness"],"data_date":x["data_date"],"summary":x["summary"]})
    REPORT_PATH.write_text(json.dumps({"as_of":now,"mode":mode,"success_count":len(stocks),"failure_count":len(failures),"failures":failures},indent=2),encoding="utf-8")


def main() -> int:
    parser=argparse.ArgumentParser(); parser.add_argument("--mode",choices=["live","demo"],default="live"); parser.add_argument("--limit",type=int,default=None)
    args=parser.parse_args(); config=json.loads(CONFIG_PATH.read_text(encoding="utf-8")); failures=[]
    if args.mode=="demo":
        stocks=demo_stocks()
    else:
        try:
            import yfinance as yf
        except ImportError as exc:
            raise SystemExit("Install dependencies with: pip install -r requirements.txt") from exc
        symbols=config["universe"][:args.limit] if args.limit else config["universe"]
        stocks=[]
        for idx,symbol in enumerate(symbols,1):
            print(f"[{idx}/{len(symbols)}] {symbol}",flush=True)
            try:
                stocks.append(analyze(symbol,yf.Ticker(symbol),config))
            except Exception as exc:
                failures.append({"ticker":symbol,"error":str(exc)[:300]}); print(f"  failed: {exc}",flush=True)
            time.sleep(.25)
        if not stocks:
            REPORT_PATH.write_text(json.dumps({"mode":"live","failure_count":len(failures),"failures":failures},indent=2),encoding="utf-8")
            raise SystemExit("Live refresh returned no usable companies; existing dashboard data was preserved.")
    write_outputs(stocks,args.mode,failures,config)
    print(f"Wrote {len(stocks)} rows to {JS_PATH.relative_to(ROOT)}; {len(failures)} failures.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
