"""面向外部 SOTA Agent 的战略事实导出与外部研报导入 CLI（源码与便携版通用）。"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import sys
from pathlib import Path
from typing import Any

import httpx

from prophex_gateway.config import AppSettings, default_state_dir
from prophex_gateway.contracts.generated import (
    AnalogPresetId,
)
from prophex_gateway.local_runtime_core import (
    GatewayLockError,
    acquire_gateway_lock,
    release_gateway_lock,
)
from prophex_gateway.models.research_bridge import ResearchImportRequest
from prophex_gateway.runtime import GatewayRuntime


def _discover_live_gateway(state_dir: Path) -> tuple[str, str] | None:
    discovery_path = state_dir / "discovery.json"
    token_path = state_dir / ".token"
    if not discovery_path.is_file() or not token_path.is_file():
        return None
    try:
        info = json.loads(discovery_path.read_text(encoding="utf-8"))
        token = token_path.read_text(encoding="utf-8").strip()
        host = str(info.get("host") or "127.0.0.1")
        port = int(info.get("port") or 18432)
    except (OSError, ValueError, TypeError):
        return None
    if len(token) < 12:
        return None
    base_url = f"http://{host}:{port}"
    try:
        with httpx.Client(timeout=2.0, trust_env=False) as client:
            resp = client.get(f"{base_url}/health")
            if resp.status_code == 200:
                return base_url, token
    except httpx.HTTPError:
        return None
    return None


def _run_offline_export(
    *,
    state_dir: Path,
    symbol: str | None,
    analog_preset: AnalogPresetId,
    language: str,
) -> dict[str, Any]:
    os.environ["PROPHEX_STATE_DIR"] = str(state_dir)
    settings = AppSettings.load()
    runtime = GatewayRuntime(settings)
    try:
        runtime.storage.initialize()
        runtime.research.initialize()
        benchmark = (symbol or "").strip().upper() or "BTCUSDT"
        cockpit = runtime.research.cockpit_service.build_cockpit(
            symbol=benchmark,
            analog_preset=analog_preset,
            language=language,
        )
        bundle = runtime.research.context_bridge.build_and_dump_bundle(
            cockpit,
            scope=(symbol or "").strip().upper() or "global",
            language=language,
        )
        return bundle.model_dump(mode="json")
    finally:
        runtime.research.shutdown()
        runtime.market_data_store.close()
        runtime.storage.close()


def _run_offline_import(*, state_dir: Path, payload: ResearchImportRequest) -> dict[str, Any]:
    lock_path = acquire_gateway_lock(state_dir)
    try:
        os.environ["PROPHEX_STATE_DIR"] = str(state_dir)
        settings = AppSettings.load()
        runtime = GatewayRuntime(settings)
        try:
            runtime.storage.initialize()
            runtime.research.initialize()
            doc = runtime.research.context_bridge.import_external_document(payload)
            return doc.model_dump(mode="json")
        finally:
            runtime.research.shutdown()
            runtime.market_data_store.close()
            runtime.storage.close()
    finally:
        release_gateway_lock(lock_path)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="prophex-research-cli",
        description="Export zero-secret strategic research context or import external SOTA memos.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    exp = sub.add_parser("export", help="Refresh and print path to deterministic research snapshot")
    exp.add_argument("--state-dir", type=Path, default=None)
    exp.add_argument("--symbol", default=None)
    exp.add_argument("--preset", default="extreme_oversold_volume")
    exp.add_argument("--language", default="zh-CN", choices=["zh-CN", "en-US"])
    exp.add_argument("--print-markdown", action="store_true")

    imp = sub.add_parser("import", help="Import an external SOTA JSON memo + strategic anchor")
    imp.add_argument("--state-dir", type=Path, default=None)
    imp.add_argument("--file", type=Path, required=True)
    imp.add_argument("--activate", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    state_dir = (args.state_dir or default_state_dir()).resolve()

    if args.command == "export":
        live = _discover_live_gateway(state_dir)
        if live is not None:
            base_url, token = live
            params: dict[str, str] = {"analog_preset": str(args.preset)}
            if args.symbol:
                params["symbol"] = str(args.symbol).upper()
            with httpx.Client(timeout=20.0, trust_env=False) as client:
                resp = client.get(
                    f"{base_url}/api/v1/research/context-bundle",
                    params=params,
                    headers={"X-Prophex-Token": token, "Accept-Language": str(args.language)},
                )
                resp.raise_for_status()
                bundle = resp.json()["data"]
        else:
            bundle = _run_offline_export(
                state_dir=state_dir,
                symbol=args.symbol,
                analog_preset=args.preset,
                language=str(args.language),
            )
        if args.print_markdown:
            print(bundle["markdown"])
        else:
            print(
                json.dumps(
                    {
                        "snapshot_dir": bundle["snapshot_dir"],
                        "scope": bundle["scope"],
                        "benchmark_symbol": bundle["benchmark_symbol"],
                        "generated_at": bundle["generated_at"],
                    },
                    ensure_ascii=False,
                )
            )
        return 0

    raw_text = args.file.read_text(encoding="utf-8")
    raw_obj = json.loads(raw_text)
    if args.activate and isinstance(raw_obj, dict):
        raw_obj["activate_anchor"] = True
    req = ResearchImportRequest.model_validate(raw_obj)
    live = _discover_live_gateway(state_dir)
    if live is not None:
        base_url, token = live
        with httpx.Client(timeout=20.0, trust_env=False) as client:
            resp = client.post(
                f"{base_url}/api/v1/research/import",
                json=req.model_dump(mode="json"),
                headers={"X-Prophex-Token": token},
            )
            resp.raise_for_status()
            doc = resp.json()["data"]
    else:
        try:
            doc = _run_offline_import(state_dir=state_dir, payload=req)
        except GatewayLockError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2
    print(
        json.dumps(
            {
                "research_id": doc["research_id"],
                "title": doc["title"],
                "symbol": doc.get("symbol"),
                "anchor_active": bool((doc.get("anchor") or {}).get("is_active")),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    with contextlib.suppress(BrokenPipeError):
        raise SystemExit(main())
