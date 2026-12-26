"""
Writes a made-up log for an online shop, for the example and the speed test.

    python tools/make_log.py --lines 3000 > logs/web-shop.log

The same seed always gives the same log. One hour is given an outage, so there's
something to find.
"""

import argparse
import random
import sys
from datetime import datetime, timedelta

NAMES = ["ana", "ben", "chloe", "dev", "ella", "finn", "grace", "hemi"]
OUTAGE_HOUR = 14


def info(rng):
    return rng.choice([
        f"GET /products/{rng.randint(1, 900)} 200 {rng.randint(8, 90)}ms",
        f"User '{rng.choice(NAMES)}' logged in",
        f"Order {rng.randint(10000, 99999)} placed, {rng.randint(1, 6)} items",
        f"Email sent for order {rng.randint(10000, 99999)}",
        "Health check passed, 0 errors",
    ])


def warn(rng):
    return rng.choice([
        f"Slow query took {rng.randint(900, 4000)}ms",
        f"Memory use at {rng.randint(80, 95)}%",
        f"Stock low for product {rng.randint(1, 900)}",
    ])


def error(rng):
    return rng.choices([
        f"Payment {rng.randint(1000, 9999)} declined for '{rng.choice(NAMES)}'",
        f"Image for product {rng.randint(1, 900)} not found",
        f"Email server refused order {rng.randint(10000, 99999)}",
        "Null pointer in module 'checkout'",
    ], weights=[5, 3, 2, 1])[0]


def outage(rng):
    return f"Database timed out after {rng.randint(3000, 3100)}ms, request {rng.getrandbits(40):010x}"


def lines(count, seed):
    rng = random.Random(seed)
    start = datetime(2026, 3, 9, 8, 0, 0)
    step = timedelta(hours=12) / count
    for i in range(count):
        when = start + step * i
        broken = when.hour == OUTAGE_HOUR and 10 <= when.minute < 40
        roll = rng.random()
        if broken and roll < 0.45:
            level, text = "ERROR", outage(rng)
        elif roll < 0.02:
            level, text = "ERROR", error(rng)
        elif roll < 0.07:
            level, text = "WARN", warn(rng)
        else:
            level, text = "INFO", info(rng)
        yield f"{when:%Y-%m-%d %H:%M:%S} {level} {text}\n"
        if broken and i % 60 == 0:
            yield f"{when:%Y-%m-%d %H:%M:%S} FATAL Checkout stopped: no database connections left\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lines", type=int, default=3000)
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()
    sys.stdout.writelines(lines(args.lines, args.seed))
