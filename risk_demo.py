"""Run only a labeled synthetic JSON fixture through the offline policy."""

import argparse
import json
from dataclasses import asdict
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from risk_engine import AccountSnapshot, BrokerEstimate, Instrument, Quote, SafetyFlags, Signal, evaluate


AMOUNTS = {
    "account": ("equity", "used_margin", "free_margin", "remaining_open_risk", "remaining_pending_risk",
                "adjusted_daily_equity", "adjusted_weekly_equity", "adjusted_highwater_equity"),
    "quote": ("bid", "ask"),
    "instrument": ("tick_size", "minimum_stop_distance", "volume_min", "volume_max", "volume_step"),
    "signal": ("entry", "stop_loss", "take_profit"),
    "estimate": ("entry", "stop_loss", "loss_per_lot_to_stop", "commission_per_lot",
                 "slippage_reserve_per_lot", "margin_per_lot"),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", nargs="?", type=Path,
                        default=Path(__file__).parent / "examples" / "risk_example.json")
    args = parser.parse_args()
    data = json.loads(args.fixture.read_text(encoding="utf-8"), parse_float=Decimal)
    if data.get("synthetic") is not True or data.get("schema_version") != 1:
        raise ValueError("Only explicitly labeled synthetic schema_version=1 fixtures are supported")
    for section, names in AMOUNTS.items():
        for name in names:
            if name in data[section] and data[section][name] is not None:
                data[section][name] = Decimal(str(data[section][name]))
    for section in ("quote", "account", "signal", "estimate"):
        data[section]["timestamp"] = datetime.fromisoformat(data[section]["timestamp"])
    result = evaluate(mode=data["mode"], flags=SafetyFlags(**data["flags"]),
                      account=AccountSnapshot(**data["account"]), quote=Quote(**data["quote"]),
                      instrument=Instrument(**data["instrument"]), signal=Signal(**data["signal"]),
                      estimate=BrokerEstimate(**data["estimate"]), now=datetime.fromisoformat(data["now"]),
                      seen_signal_ids=set(data["seen_signal_ids"]))
    print(json.dumps({"synthetic": True, "decision": asdict(result)}, default=str, indent=2))


if __name__ == "__main__":
    main()
