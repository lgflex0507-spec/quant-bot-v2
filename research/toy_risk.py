"""Conditional, synthetic risk illustration. No market data or trading API.

Gross loss is G; gross winner 1.5G; each trade costs cG. Position sizing
sets all-in modeled stop loss (1+c)G to risk_fraction * current equity.
Hence normalized net outcomes are (1.5-c)/(1+c) and -1, preventing the
cost from being omitted from loss sizing or charged twice.

This is an IID Bernoulli toy model; gaps, fat tails, serial dependence,
regime drift, lot rounding, spreads changing and execution failures are absent.
Monte Carlo summary is gross of fixed costs and taxes, net of modeled
per-trade costs. No daily or drawdown kill switch is modeled.
"""

import argparse
import json
import math
import random
import statistics
from pathlib import Path


def win_multiple(gross_winner, cost):
    return (gross_winner - cost) / (1 + cost)


def expectancy(p, gross_winner, cost):
    return p * win_multiple(gross_winner, cost) - (1 - p)


def wilson(wins, n, z=1.959963984540054):
    p = wins / n
    d = 1 + z * z / n
    center = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [center - half, center + half]


def quantile_sorted(values, p):
    i = (len(values) - 1) * p
    low = int(i)
    high = min(low + 1, len(values) - 1)
    return values[low] + (values[high] - values[low]) * (i - low)


def exact_monthly(p, b, risk, trades, initial_equity, fixed_cost):
    mean_before_fixed = initial_equity * ((1 + risk * (p * b - (1 - p))) ** trades - 1)
    probability_loss = 0.0
    for k in range(trades + 1):
        cash_change = initial_equity * ((1 + risk * b) ** k * (1 - risk) ** (trades - k) - 1) - fixed_cost
        if cash_change < 0:
            probability_loss += math.comb(trades, k) * p**k * (1 - p) ** (trades - k)
    return {
        "expected_pnl_before_fixed_jpy": mean_before_fixed,
        "expected_pnl_after_fixed_jpy": mean_before_fixed - fixed_cost,
        "expected_return_after_fixed": (mean_before_fixed - fixed_cost) / initial_equity,
        "probability_loss_after_fixed": probability_loss,
    }


def simulate(paths=50000, seed=20261211, p=0.45, b=1.4 / 1.1, trades=480):
    rng = random.Random(seed)
    risks = (0.0025, 0.005)
    ending = {r: [] for r in risks}
    drawdowns = {r: [] for r in risks}
    max_streaks = []
    for _ in range(paths):
        equity = [1.0, 1.0]
        peak = [1.0, 1.0]
        mdd = [0.0, 0.0]
        streak = max_streak = 0
        for _t in range(trades):
            win = rng.random() < p
            if win:
                streak = 0
            else:
                streak += 1
                max_streak = max(max_streak, streak)
            for i, r in enumerate(risks):
                equity[i] *= 1 + r * (b if win else -1)
                peak[i] = max(peak[i], equity[i])
                mdd[i] = max(mdd[i], 1 - equity[i] / peak[i])
        max_streaks.append(max_streak)
        for i, r in enumerate(risks):
            ending[r].append(equity[i] - 1)
            drawdowns[r].append(mdd[i])
    output = {}
    for r in risks:
        e = sorted(ending[r])
        d = sorted(drawdowns[r])
        output[str(r)] = {
            "mean_return": statistics.fmean(e),
            "return_p05_p50_p95": [quantile_sorted(e, x) for x in (0.05, 0.5, 0.95)],
            "probability_ending_loss": sum(x < 0 for x in e) / paths,
            "max_drawdown_p50_p95": [quantile_sorted(d, x) for x in (0.5, 0.95)],
            "probability_max_drawdown_at_least_5pct": sum(x >= 0.05 for x in d) / paths,
            "probability_max_drawdown_at_least_10pct": sum(x >= 0.10 for x in d) / paths,
        }
    s = sorted(max_streaks)
    return {
        "paths": paths,
        "seed": seed,
        "trades": trades,
        "p": p,
        "win_net_R": b,
        "loss_net_R": -1,
        "scope": "net modeled trade costs; before fixed costs and taxes; IID; no kill switch",
        "by_risk_fraction": output,
        "maximum_loss_streak_p50_p95": [quantile_sorted(s, x) for x in (0.5, 0.95)],
        "probability_at_least_10_loss_streak": sum(x >= 10 for x in s) / paths,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--paths", type=int, default=50000)
    parser.add_argument("--seed", type=int, default=20261211)
    parser.add_argument("--output", type=Path, help="Optional NEW output file; existing files are never overwritten")
    args = parser.parse_args()
    if args.paths < 1:
        parser.error("--paths must be positive")
    if args.output is not None and args.output.exists():
        parser.error("Output already exists; choose a new filename")
    scenarios = []
    for c in (0.05, 0.10, 0.15):
        for r in (0.0025, 0.005):
            row = {
                "gross_cost_fraction": c,
                "all_in_account_risk_fraction": r,
                "win_net_R": win_multiple(1.5, c),
                "expectancy_net_R": expectancy(0.45, 1.5, c),
                "breakeven_win_rate": (1 + c) / 2.5,
                "expected_monthly_return_before_fixed": (1 + r * expectancy(0.45, 1.5, c)) ** 40 - 1,
                "accounts": {},
            }
            for initial in (100000, 500000, 1000000):
                row["accounts"][str(initial)] = exact_monthly(0.45, row["win_net_R"], r, 40, initial, 3000)
            scenarios.append(row)
    result = {
        "assumptions": {
            "p_win": 0.45,
            "gross_winner": 1.5,
            "gross_loser": -1,
            "trades_per_month": 40,
            "fixed_monthly_jpy": 3000,
            "warning": "Synthetic conditional illustration, not estimated returns or real strategy results",
        },
        "scenarios": scenarios,
        "wilson_95pct": {str(n): wilson(round(0.45 * n), n) for n in (100, 200, 500, 1000)},
        "consecutive_loss_drawdown": {str(r): {str(k): 1 - (1 - r) ** k for k in (5, 10, 20)} for r in (0.0025, 0.005)},
        "monte_carlo": simulate(paths=args.paths, seed=args.seed),
    }
    if args.output is not None:
        with args.output.open("x", encoding="utf-8") as output:
            json.dump(result, output, indent=2)
        print(f"Synthetic results written to {args.output}; not a market backtest")
    else:
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
