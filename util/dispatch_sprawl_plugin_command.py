from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sprawl_light_client_runtime import SprawlLightClientRuntime


def _json_arg(raw: str | None, *, default: dict[str, object] | None = None) -> dict[str, object]:
    if not raw:
        return dict(default or {})
    payload = json.loads(raw)
    if not isinstance(payload, dict):
        raise ValueError("json_object_required")
    return dict(payload)


def main() -> int:
    parser = argparse.ArgumentParser(description="Dispatch a generic command to an enabled executable Sprawl plugin.")
    parser.add_argument("--config", default=str(Path(__file__).with_name("sprawl_client_config.toml")))
    parser.add_argument("--plugin-id", required=True, help="Plugin id, e.g. sprawl_direct_messenger.")
    parser.add_argument("--command", required=True, help="Plugin command name, e.g. request_stream.")
    parser.add_argument(
        "--params-json",
        default="{}",
        help="JSON object for command params.",
    )
    parser.add_argument(
        "--activation-scope-json",
        default="{}",
        help="JSON object for activation scope.",
    )
    args = parser.parse_args()

    runtime = SprawlLightClientRuntime.from_config(args.config)
    result = runtime.dispatch_plugin_command(
        plugin_id=args.plugin_id,
        command=args.command,
        params=_json_arg(args.params_json),
        activation_scope=_json_arg(args.activation_scope_json),
    )
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
