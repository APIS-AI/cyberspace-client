from __future__ import annotations

import os
from pathlib import Path
import re
import tomllib

import uvicorn

try:
    from .sprawl_light_client_api import create_app
    from .sprawl_server_startup import build_startup_context, emit_startup_banner, ensure_bind_available
except ImportError:  # pragma: no cover
    from sprawl_light_client_api import create_app
    from sprawl_server_startup import build_startup_context, emit_startup_banner, ensure_bind_available


def _profile_candidates(raw: str) -> list[str]:
    normalized = re.sub(r"[^a-z0-9]+", "_", str(raw or "").strip().lower()).strip("_") or "human"
    candidates = [normalized]
    return candidates


def _default_config_path() -> Path:
    profile = (os.environ.get("SPRAWL_LIGHT_CLIENT_PROFILE") or os.environ.get("SPRAWL_CLIENT_PROFILE") or "human").strip() or "human"
    for candidate in _profile_candidates(profile):
        path = Path.home() / ".config" / "cyberspace" / candidate / "config.toml"
        if path.exists():
            return path
    return Path.home() / ".config" / "cyberspace" / _profile_candidates(profile)[0] / "config.toml"


def _bind_address(config_path: Path) -> tuple[str, int]:
    raw = tomllib.loads(config_path.read_text(encoding="utf-8"))
    client = raw.get("client") or {}
    host = os.environ.get("SPRAWL_CLIENT_HOST") or str(client.get("host") or "127.0.0.1")
    port = int(os.environ.get("SPRAWL_CLIENT_PORT") or int(client.get("port") or 9011))
    return host, port


def main() -> None:
    config_path = Path(os.environ.get("SPRAWL_CLIENT_CONFIG") or _default_config_path()).expanduser().resolve()
    app = create_app(config_path)
    host, port = _bind_address(config_path)
    context = build_startup_context(
        surface_name="Sprawl Light Client",
        config_path=config_path,
        host=host,
        port=port,
    )
    emit_startup_banner(context)
    ensure_bind_available(context)
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
