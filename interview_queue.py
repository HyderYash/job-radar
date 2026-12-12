#!/usr/bin/env python3
import argparse
import sqlite3
from pathlib import Path
from radar.interview_queue import run


def main():
    parser = argparse.ArgumentParser(description="Prepare a local interview action queue; never sends applications.")
    parser.add_argument("--limit", type=int, default=5, help="Maximum roles per lane (1–20)")
    args = parser.parse_args()
    if not 1 <= args.limit <= 20:
        parser.error("--limit must be between 1 and 20")
    try:
        path, queue = run(Path(__file__).resolve().parent, args.limit)
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.exit(1, f"Queue unavailable: {exc}\n")
    print(" · ".join(f"{name}: {len(items)}" for name, items in queue["lanes"].items()))
    print(f"Follow-up reviews: {len(queue['followups'])}")
    print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
