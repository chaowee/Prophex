"""行情库覆盖台账对账命令行入口（脱离服务包的命令行层）。"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path

from prophex_gateway.services.market_store.reconcile import (
    CoverageReconcileResult,
    reconcile_market_coverage,
)


def _format_result(result: CoverageReconcileResult) -> str:
    marker = "APPLY" if result.applied else ("DIFF" if result.changed else "ok")
    return (
        f"{marker:5} {result.symbol:10} {result.timeframe:4}"
        f" before=({result.before_from},{result.before_to},{result.before_holes} holes)"
        f" after=({result.after_from},{result.after_to},{result.after_holes} holes)"
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Reconcile market-store coverage cache against actual candles."
    )
    parser.add_argument(
        "--state-dir",
        type=Path,
        default=Path(".runtime/local-state"),
        help="Prophex local state directory (default: .runtime/local-state)",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="write the reconciled coverage spans; default is a read-only dry run",
    )
    args = parser.parse_args(argv)
    state_dir = args.state_dir.resolve()
    lock_path = state_dir / "gateway.lock"
    if lock_path.exists():
        print(f"Gateway is running ({lock_path}); quit Prophex or stop the gateway first.")
        return 2
    if args.apply:
        print(
            "Writing coverage spans. Ensure you copied .runtime/local-state to an external backup."
        )
    results = reconcile_market_coverage(state_dir, apply=args.apply)
    for result in results:
        print(_format_result(result))
    changed = sum(1 for result in results if result.changed)
    applied = sum(1 for result in results if result.applied)
    print(f"checked={len(results)} changed={changed} applied={applied}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
