# Validation record

Date: 2026-12-11 JST. This record covers the offline source bootstrap.

## Executed locally

Environment: Linux, Python 3.12.16, standard library only.

| Check | Result |
|---|---|
| `python3 -B -m unittest discover -s tests -v` | **64 tests PASS** |
| `python3 -B -m unittest discover` | **64 tests PASS**, default discovery works |
| Risk tests | 30 PASS |
| Closed-bar strategy tests | 20 PASS |
| Local inventory tests | 14 PASS; HTTP mocked |
| `python3 -B risk_demo.py` | Synthetic policy example succeeds; order permission false |
| Public-file review | Explicit source allowlist; no real account/credential/inventory output included |

Synthetic sizing output:

```json
{
  "status": "APPROVED_SIMULATION",
  "volume": "0.05",
  "all_in_risk": "1050.00",
  "margin_required": "30000.00",
  "remaining_cash_budget": "1250.0000",
  "can_send_orders": false
}
```

## Regression fixed during bootstrap

Timezone-aware timestamps previously used direct datetime arithmetic. During
a repeated local hour at a daylight-saving transition, timestamps sharing the
same tzinfo could have a zero wall-clock age despite being one hour apart.
The risk engine now compares UTC instants for quote, snapshot, signal and
estimate freshness. Tests cover stale/future repeated-hour values, exact-age
limits, different UTC offsets and dates that cannot be represented in UTC.
The fixtures require no external timezone database on Windows.

Adding `tests/__init__.py` also makes default unittest discovery find the
suite. The CI workflow still explicitly uses `-s tests`.

## Checks not performed here

| Area | State |
|---|---|
| GitHub-hosted Linux/Windows matrix | See the matching commit's Actions result; local tests do not prove CI passed |
| Native MQL5 compilation | **NOT_COMPILED** |
| MT5 terminal attachment/runtime | **NOT_RUN** |
| Real broker-data strategy backtest | **NOT_RUN** |
| Operational paper/demo execution | **NOT_RUN** |
| Trained statistical AI filter | **NOT_TRAINED** |
| Ollama inference | **NOT_RUN**; no inference implementation |
| User PC/Ollama runtime validation | **NOT_RUN** |
| LIVE orders | **0** |

The existing synthetic Monte Carlo output is retained without recalculation;
its inputs and results are illustrative, not market performance. Python test
success does not establish native compilation, trading edge or safe live
execution. Authentication/news/data/reconciliation flags remain caller-supplied
assertions, and the in-memory duplicate set is not a durable execution ledger.
