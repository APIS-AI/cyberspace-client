from __future__ import annotations

from sprawl_human_accounts import AccountError, canonical_name as account_name
from sprawl_local_auth import BROWSER_COOKIE, HUMAN_COOKIE, install_http_auth

from datetime import datetime, timezone
from pathlib import Path
import re
import threading
import tomllib
import urllib.request
from typing import Any
from urllib.parse import urlparse

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field

try:
    from .sprawl_agent_command_executor import ResidentPathError, SprawlAgentCommandExecutor
except ImportError:  # pragma: no cover
    from sprawl_agent_command_executor import ResidentPathError, SprawlAgentCommandExecutor

try:
    from .sprawl_light_client_runtime import SprawlLightClientRuntime, NodeTrustError
except ImportError:  # pragma: no cover
    from sprawl_light_client_runtime import SprawlLightClientRuntime, NodeTrustError


class ConnectRequest(BaseModel):
    config_path: str | None = None
    node_endpoint: str | None = None
    display_name: str | None = None
    identity_kind: str | None = None
    passphrase: str | None = None
    recovery_phrase: str | None = None


class AccountRegisterRequest(BaseModel):
    first_name: str
    surname: str
    password: str


class AccountLoginRequest(BaseModel):
    canonical_name: str = ""
    first_name: str = ""
    surname: str = ""
    password: str


class WalletNameRequest(BaseModel):
    claim_token: str = ""
    first_name: str = Field(max_length=64)
    surname: str = Field(max_length=64)
    node_endpoint: str = ""
    key_password: str = ""


class WalletLoginRequest(WalletNameRequest):
    secret: str = Field(max_length=2000)


class WalletBrowserStartRequest(WalletNameRequest):
    public_key: str = Field(max_length=128)


class WalletBrowserFinishRequest(WalletNameRequest):
    public_key: str = Field(max_length=128)
    signature: str = Field(max_length=512)
    bind_id: str = ""
    login_id: str = ""


class WalletExportRequest(BaseModel):
    password: str = Field(max_length=1024)


class WalletImportRequest(BaseModel):
    claim_token: str = ""
    password: str = Field(max_length=1024)
    document: str = Field(max_length=20000)


class WalletProtectRequest(BaseModel):
    password: str = Field(max_length=1024)


class RegistryRegisterRequest(BaseModel):
    canonical_name_display: str
    public_key: str
    key_type: str
    identity_kind: str | None = None
    anonymity_mode: str = "pseudonymous"
    profile: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)


class RegistryNetworkGroupRegisterRequest(BaseModel):
    display_name: str
    description: str = ""
    image_url: str = ""
    visibility: str = "private"
    profile: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)


class RegistryNodeRegisterRequest(BaseModel):
    node_id: str
    display_name: str
    endpoint: str
    public_access_mode: str = "direct"
    relay_mode: str = "none"
    profile: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)


class RegistryNodeProfileUpdateRequest(BaseModel):
    display_name: str | None = None
    profile: dict[str, Any] = Field(default_factory=dict)


class RegistryNetworkGroupDeleteRequest(BaseModel):
    pass


class RegistryNetworkGroupProfileUpdateRequest(BaseModel):
    profile: dict[str, Any] = Field(default_factory=dict)


class RegistryNetworkGroupSurnameOverlayUpdateRequest(BaseModel):
    surname_overlay: str | None = None


class RegistryIdentityActiveNetworkGroupRequest(BaseModel):
    active_network_group_id: str | None = None


class RegistryNetworkGroupInviteRequest(BaseModel):
    member_identity_id: str
    invite_ttl_seconds: int | None = None


class RegistryNetworkGroupRoleCreateRequest(BaseModel):
    display_name: str
    title: str = ""
    permissions: list[str] = Field(default_factory=list)


class RegistryNetworkGroupRoleAssignRequest(BaseModel):
    member_identity_id: str
    role_id: str


class RegistryNetworkGroupRoleUnassignRequest(BaseModel):
    member_identity_id: str
    role_id: str


class RegistryRegisterLocalRequest(BaseModel):
    canonical_name_display: str
    key_type: str = "ed25519"
    identity_kind: str | None = None
    anonymity_mode: str = "pseudonymous"
    profile: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)
    passphrase: str | None = None
    recovery_phrase: str | None = None


class LocalIdentityRegisterRequest(BaseModel):
    first_name: str
    surname: str
    node_endpoint: str | None = None
    profile: dict[str, Any] = Field(default_factory=dict)
    recovery_phrase: str | None = None
    identity_kind: str | None = "human"


class RegistryRotateLocalKeyRequest(BaseModel):
    canonical_name_display: str
    key_type: str = "ed25519"
    passphrase: str | None = None


class RegistryBadgeCreateRequest(BaseModel):
    badge_key: str
    display_name: str
    glyph: str
    description: str = ""
    created_by_identity_id: str
    status: str = "active"
    metadata: dict[str, Any] = Field(default_factory=dict)


class RegistryBadgeGrantRequest(BaseModel):
    badge_id: str
    granted_by_identity_id: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class RegistryBadgeRevokeRequest(BaseModel):
    revoked_by_identity_id: str


class RegistryActiveBadgeRequest(BaseModel):
    acting_identity_id: str
    badge_id: str | None = None


class LocalDisplayBadgeRequest(BaseModel):
    local_badge_key: str | None = None


class AgentCommandRequest(BaseModel):
    command: str
    payload: dict[str, Any] = Field(default_factory=dict)


class StaffRemovalRequest(BaseModel):
    grant_id: str
    action: str
    parcel_id: str = ""
    room_id: str = ""
    report_id: str | None = None


class RelaySessionRequest(BaseModel):
    destination_node_url: str | None = None
    destination_node_id: str | None = None
    lease_seconds: int | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class OutboxRequest(BaseModel):
    action: str
    payload: dict[str, Any] = Field(default_factory=dict)


class InboxCollectRequest(BaseModel):
    limit: int | None = Field(default=20, ge=1)
    room_id: str | None = None
    event_kinds: list[str] = Field(default_factory=list)


class NodeTrustRequest(BaseModel):
    trusted: bool
    reason: str | None = None

class PluginActionRequest(BaseModel):
    plugin_id: str
    status: str


class PluginInstallRequest(BaseModel):
    plugin_id: str
    archive_path: str | None = None
    source_dir: str | None = None


class PluginUninstallRequest(BaseModel):
    plugin_id: str
    retain_data: bool = False


class PluginEmergencyRequest(BaseModel):
    plugin_id: str
    reason: str = ""


class PluginRecoverRequest(BaseModel):
    plugin_id: str


class PluginPermissionRequest(BaseModel):
    plugin_id: str
    permission_id: str
    state: str


class PluginResidentStartRequest(BaseModel):
    plugin_id: str
    lifetime_seconds: int
    signals: list[str]
    room_id: str | None = None
    backoff_seconds: list[int] | None = None


class PluginResidentStopRequest(BaseModel):
    plugin_id: str


class NodeGovernanceGroupRequest(BaseModel):
    group_id: str | None = None
    group_scope: str = "local"


class NodePluginRolePolicyRequest(BaseModel):
    role_id: str
    access_mode: str


class CreateGroupRequest(BaseModel):
    display_name: str
    group_scope: str = "local"
    description: str = ""
    image_url: str = ""
    visibility: str = "private"
    relay_id: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)


class GroupRelayRequest(BaseModel):
    relay_id: str


class AddGroupMemberRequest(BaseModel):
    member_identity_id: str
    membership_state: str = "invited"
    invite_ttl_seconds: int | None = None


class CreateGroupRoleRequest(BaseModel):
    display_name: str
    title: str = ""
    permissions: list[str] = Field(default_factory=list)


class AssignGroupRoleRequest(BaseModel):
    member_identity_id: str
    role_id: str


class UnassignGroupRoleRequest(BaseModel):
    member_identity_id: str
    role_id: str


class GroupInvitationDecisionRequest(BaseModel):
    group_id: str | None = None


class QueryConsentRequestsRequest(BaseModel):
    request_kind: str | None = None
    request_state: str = "pending"


class ConsentRequestDecisionRequest(BaseModel):
    request_id: str | None = None


class FriendRequestCreateRequest(BaseModel):
    target_identity_id: str
    request_ttl_seconds: int | None = None


class UserDatastreamRequestCreateRequest(BaseModel):
    target_identity_id: str
    stream_kind: str = "global.messaging"
    relay_mode: str = "auto"
    plugin_id: str = ""
    request_ttl_seconds: int | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class GlobalMessageSendRequest(BaseModel):
    stream_id: str
    body_encrypted: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class SetRoomPolicyRuleRequest(BaseModel):
    action_key: str
    target_kind: str
    target_ref: str
    access_mode: str
    reason: str = ""
    expires_at: str | None = None

class KickRoomParticipantRequest(BaseModel):
    target_participant_id: str
    reason: str = ""

class BanRoomIdentityRequest(BaseModel):
    target_identity_id: str
    target_participant_id: str | None = None
    reason: str = ""

class DecideRoomJoinRequest(BaseModel):
    reason: str = ""


class DispatchPluginJoinRequest(BaseModel):
    room_id: str
    join_request_id: str


class DispatchPluginCommandRequest(BaseModel):
    command: str
    params: dict[str, Any] = Field(default_factory=dict)
    activation_scope: dict[str, Any] = Field(default_factory=dict)


class RoomPluginAssignmentRequest(BaseModel):
    signal_name: str
    plugin_id: str | None = None


class SubscriptionRequest(BaseModel):
    feature_channel: str
    enabled: bool
    mode: str = "default"


class ObjectChannelSyncRequest(BaseModel):
    object_id: str
    channel: str
    room_id: str | None = None


class CreateObjectRequest(BaseModel):
    object_kind: str
    display_name: str
    room_id: str | None = None
    state: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)


class DeleteObjectRequest(BaseModel):
    object_id: str


class ReturnObjectToOwnerRequest(BaseModel):
    object_id: str


class SetObjectActionAvailabilityRequest(BaseModel):
    action_id: str
    mode: str
    owner_override: bool = True


class ExecuteObjectActionRequest(BaseModel):
    action_id: str
    parameters: dict[str, Any] = Field(default_factory=dict)


class SetObjectPositionRequest(BaseModel):
    x: float
    y: float
    z: float
    vx: float | None = None
    vy: float | None = None
    vz: float | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class SetParticipantPositionRequest(BaseModel):
    room_id: str
    x: float
    y: float
    z: float
    vx: float | None = None
    vy: float | None = None
    vz: float | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class GoHomeRequest(BaseModel):
    reason: str = "manual"


class ObjectChannelPublishRequest(BaseModel):
    object_id: str
    channel: str
    event_kind: str
    sequence_id: int
    prior_sequence_id: int | None = None
    base_state_ref: str | None = None
    authoritative: bool = False
    confidence: float | None = None
    stale_after: str | None = None
    fault_after: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)
    sync_after: bool = True


class ObjectChannelReconcileRequest(BaseModel):
    object_id: str
    channel: str
    sequence_id: int
    prior_sequence_id: int | None = None
    divergence_kind: str
    predicted_sequence_id: int | None = None
    authoritative_sequence_id: int | None = None
    summary: str = ""
    payload: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)
    sync_after: bool = True

def _client_dir() -> Path:
    return Path(__file__).resolve().parents[1]


def safe_desk_asset(root: Path, asset_path: str) -> Path | None:
    """A desk file under root. Names that leave the folder, or are not page files, are refused."""
    raw = str(asset_path or "").replace("\\", "/").strip()
    if not raw or raw.startswith("/") or any(part in {"", ".", ".."} for part in raw.split("/")):
        return None
    if not raw.endswith((".js", ".css", ".html")):
        return None
    base = root.resolve()
    target = (base / raw).resolve()
    if base not in target.parents or not target.is_file():
        return None
    return target


def create_app(
    config_path: str | Path,
    *,
    runtime: SprawlLightClientRuntime | None = None,
) -> FastAPI:
    runtime = runtime or SprawlLightClientRuntime.from_config(config_path)
    command_executor = SprawlAgentCommandExecutor(runtime)
    app = FastAPI(title="Sprawl Light Client", version="0.1.0")
    install_http_auth(app, config_path, browser=True)

    # This heartbeat keeps the current login. The node lease stays 90 seconds.
    # Closing the browser tab does not stop it. It does not open a login.
    _PRESENCE_RENEW_INTERVAL = 30
    heartbeat_stop = threading.Event()
    app.state.presence_heartbeat_stop = heartbeat_stop

    def _session_connected() -> bool:
        local_session = getattr(runtime, "_local_active_session", None)
        if callable(local_session):
            return bool(local_session() or {})
        active_session = getattr(runtime, "_active_session", None)
        if callable(active_session):
            return bool(active_session() or {})
        getter = getattr(runtime, "get_compact_status", None)
        if not callable(getter):
            getter = getattr(runtime, "get_status", None)
        if not callable(getter):
            return False
        try:
            status = dict(getter() or {})
        except Exception:
            return False
        if "connected" in status:
            return bool(status.get("connected"))
        return bool(status.get("session"))

    def _disconnect_holds() -> bool:
        checker = getattr(runtime, "disconnect_intent_active", None)
        if not callable(checker):
            return False
        try:
            return bool(checker())
        except Exception:
            return False

    def _presence_heartbeat_loop() -> None:
        while not heartbeat_stop.is_set():
            try:
                if _session_connected() and not _disconnect_holds():
                    renewer = getattr(runtime, "renew_presence", None)
                    if callable(renewer):
                        renewer()
                    syncer = getattr(runtime, "_sync_registry_presence", None)
                    if callable(syncer):
                        syncer()
            except Exception:
                pass
            if heartbeat_stop.wait(_PRESENCE_RENEW_INTERVAL):
                break

    @app.on_event("startup")
    def start_presence_heartbeat() -> None:
        thread = threading.Thread(
            target=_presence_heartbeat_loop,
            daemon=True,
            name="human-presence-heartbeat",
        )
        app.state.presence_heartbeat = thread
        thread.start()

    @app.on_event("shutdown")
    def close_client_runtime() -> None:
        heartbeat_stop.set()
        thread = getattr(app.state, "presence_heartbeat", None)
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=5)
        closer = getattr(runtime, "close", None)
        if callable(closer):
            closer()

    client_dir = _client_dir()
    def _sanitize_connect_error_detail(detail: str | None) -> str:
        raw = str(detail or "").strip()
        lowered = raw.lower()
        if "surname_not_in_catalog" in lowered:
            return "surname_not_in_catalog:use_surname_catalog_search"
        if "surname_not_public" in lowered:
            return "surname_not_public:use_surname_catalog_search"
        if any(
            token in lowered
            for token in (
                "reserved_first_name",
                "reserved_last_name",
                "signature_verification_not_supported",
                "invalid_challenge_signature",
                "missing_public_key",
                "missing_challenge_signature",
                "unknown_login_id",
                "login_not_usable",
                "login_expired",
            )
        ):
            return "connect_auth_failed"
        return raw or "connect_failed"

    def _translate(exc: Exception, *, sanitize_connect: bool = False) -> HTTPException:
        if isinstance(exc, NodeTrustError):
            raise exc
        if isinstance(exc, ResidentPathError):
            return HTTPException(status_code=400, detail=exc.envelope())
        detail = _sanitize_connect_error_detail(str(exc)) if sanitize_connect else str(exc)
        return HTTPException(status_code=400, detail=detail)

    def _identities_root() -> Path:
        return Path.home() / ".cyberspace" / "identities"

    def _display_path(path: str | Path | None) -> str | None:
        if path is None:
            return None
        candidate = Path(path).expanduser().absolute()
        home = Path.home().absolute()
        if candidate == home:
            return "~"
        if candidate.is_relative_to(home):
            return f"~/{candidate.relative_to(home).as_posix()}"
        return str(candidate)

    def _current_config_path() -> Path | None:
        return runtime.config_path.resolve() if runtime.config_path else None

    def _validate_identity_config_path(raw_path: str | Path) -> Path:
        candidate = Path(raw_path).expanduser()
        if candidate.name != "config.toml" or not candidate.is_file():
            raise RuntimeError("identity_config_not_found")
        lexical_candidate = candidate.absolute()
        lexical_root = _identities_root().expanduser().absolute()
        resolved_candidate = candidate.resolve()
        resolved_root = _identities_root().expanduser().resolve()
        if not (
            lexical_candidate.is_relative_to(lexical_root)
            or resolved_candidate.is_relative_to(resolved_root)
        ):
            raise RuntimeError("identity_config_outside_identities_root")
        return resolved_candidate

    def _list_local_identities() -> list[dict[str, Any]]:
        root = _identities_root()
        if not root.is_dir():
            return []
        items: list[dict[str, Any]] = []
        current = _current_config_path()
        for config_file in sorted(root.glob("*/config.toml")):
            lexical_config_file = config_file.absolute()
            resolved_config_file = config_file.resolve()
            display_name = config_file.parent.name
            identity_kind = "human"
            node_endpoint = ""
            try:
                raw = tomllib.loads(resolved_config_file.read_text(encoding="utf-8"))
                client = raw.get("client") or {}
                node = raw.get("node") or {}
                display_name = str(client.get("display_name") or display_name).strip() or display_name
                identity_kind = str(client.get("identity_kind") or identity_kind).strip() or identity_kind
                node_endpoint = str(node.get("endpoint") or "").strip()
            except Exception:
                pass
            items.append(
                {
                    "display_name": display_name,
                    "config_path": _display_path(lexical_config_file),
                    "identity_kind": identity_kind,
                    "node_endpoint": node_endpoint,
                    "selected": bool(current and resolved_config_file == current),
                }
            )
        return items

    def _switch_runtime(new_config_path: str | Path) -> Path:
        nonlocal runtime, command_executor
        resolved = _validate_identity_config_path(new_config_path)
        if resolved != Path(config_path).expanduser().resolve():
            raise RuntimeError("local_profile_switch_denied")
        runtime = SprawlLightClientRuntime.from_config(resolved)
        command_executor = SprawlAgentCommandExecutor(runtime)
        return resolved

    def _current_client_bind() -> tuple[str, int]:
        current = _current_config_path()
        if current and current.is_file():
            try:
                raw = tomllib.loads(current.read_text(encoding="utf-8"))
                client = raw.get("client") or {}
                return str(client.get("host") or "127.0.0.1"), int(client.get("port") or 9112)
            except Exception:
                pass
        return "127.0.0.1", 9112

    def _write_local_identity_config(*, canonical_name_display: str, node_endpoint: str | None = None) -> Path:
        full_name = " ".join(str(canonical_name_display or "").split()).strip()
        if not full_name:
            raise RuntimeError("canonical_name_required")
        config_file = (_identities_root() / full_name / "config.toml").resolve()
        if config_file.exists():
            raise RuntimeError("identity_config_already_exists")
        config_file.parent.mkdir(parents=True, exist_ok=True)
        host, port = _current_client_bind()
        effective_node_endpoint = str(node_endpoint or runtime.config.node_endpoint).strip() or runtime.config.node_endpoint
        relay_endpoint = str(runtime.config.relay_endpoint or "").strip()
        config_text = "\n".join(
            [
                "[client]",
                f'display_name = "{full_name}"',
                'identity_kind = "human"',
                f'required_plugin_policy = "{runtime.config.required_plugin_policy}"',
                f"poll_seconds = {int(runtime.config.poll_seconds)}",
                f"contextgate_focus_ttl_participants_seconds = {int(runtime.config.contextgate_focus_ttl_participants_seconds)}",
                f"contextgate_focus_ttl_room_objects_seconds = {int(runtime.config.contextgate_focus_ttl_room_objects_seconds)}",
                f"contextgate_focus_ttl_inventory_paths_seconds = {int(runtime.config.contextgate_focus_ttl_inventory_paths_seconds)}",
                f"contextgate_focus_ttl_requests_seconds = {int(runtime.config.contextgate_focus_ttl_requests_seconds)}",
                f"inbox_retention_days = {int(runtime.config.inbox_retention_days)}",
                f"outbox_retention_days = {int(runtime.config.outbox_retention_days)}",
                f"session_retention_days = {int(runtime.config.session_retention_days)}",
                f"manifest_retention_days = {int(runtime.config.manifest_retention_days)}",
                f"room_cache_retention_days = {int(runtime.config.room_cache_retention_days)}",
                f"membership_retention_days = {int(runtime.config.membership_retention_days)}",
                f"event_rate_limit_per_minute = {int(runtime.config.event_rate_limit_per_minute)}",
                f'host = "{host}"',
                f"port = {port}",
                "",
                "[node]",
                f'endpoint = "{effective_node_endpoint}"',
                "",
                "[registry]",
                f'endpoint = "{runtime.config.registry_endpoint}"',
                "",
                "[relay]",
                f'endpoint = "{relay_endpoint}"',
                f'mode = "{runtime.config.relay_mode}"',
                f'client_mode = "{runtime.config.relay_client_mode}"',
                "",
                "[storage]",
                'client_home = "."',
                'state_db = "state/client.sqlite"',
                'cache_dir = "cache"',
                'keys_dir = "keys"',
                'logs_dir = "logs"',
                "",
            ]
        )
        config_file.write_text(config_text, encoding="utf-8")
        return config_file

    @app.exception_handler(NodeTrustError)
    def node_trust_exception(_request: Request, exc: NodeTrustError) -> JSONResponse:
        return JSONResponse(status_code=403, content={"detail": str(exc)})

    desk_headers = {
        "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
        "Pragma": "no-cache",
        "Expires": "0",
    }
    desk_root = client_dir / "human_client" / "web"
    v2_root = client_dir / "human_client" / "web_v2"

    @app.get("/")
    @app.get("/app")
    @app.get("/app/")
    @app.get("/v3")
    @app.get("/v3/")
    def studio_index() -> FileResponse:
        return FileResponse(v2_root / "studio" / "index.html", headers=desk_headers)

    @app.get("/v1")
    @app.get("/v1/")
    def room_desk_index() -> FileResponse:
        return FileResponse(desk_root / "index.html", headers=desk_headers)

    @app.get("/v2")
    @app.get("/v2/")
    def v2_index() -> FileResponse:
        return FileResponse(v2_root / "index.html", headers=desk_headers)

    @app.get("/v2/{asset_path:path}")
    def v2_asset(asset_path: str) -> FileResponse:
        target = safe_desk_asset(v2_root, asset_path)
        if target is None:
            raise HTTPException(status_code=404, detail="v2_asset_not_found")
        media = {
            ".js": "application/javascript",
            ".css": "text/css",
            ".html": "text/html",
        }[target.suffix]
        return FileResponse(target, media_type=media, headers=desk_headers)

    _portrait_file = re.compile(
        r"^[A-Za-z0-9][A-Za-z0-9._-]{0,160}(?:~(thumb|medium|large))?\.webp$"
    )

    @app.get("/media/users/profile/portrait/{filename}")
    def profile_portrait(filename: str) -> Response:
        if not _portrait_file.fullmatch(filename) or ".." in filename:
            raise HTTPException(status_code=404, detail="profile_image_not_found")
        config = getattr(runtime, "config", None)
        endpoint = str(getattr(config, "registry_endpoint", "") or "").rstrip("/")
        parsed = urlparse(endpoint)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise HTTPException(status_code=404, detail="profile_image_not_found")
        target = f"{endpoint}/media/users/profile/portrait/{filename}"
        try:
            request = urllib.request.Request(target, headers={"Accept": "image/webp"})
            with urllib.request.urlopen(request, timeout=10) as resp:
                final = urlparse(resp.geturl())
                expected = f"/media/users/profile/portrait/{filename}"
                if (
                    final.scheme != parsed.scheme
                    or final.hostname != parsed.hostname
                    or final.port != parsed.port
                    or final.path != expected
                ):
                    raise HTTPException(status_code=404, detail="profile_image_not_found")
                body = resp.read(2_000_001)
                kind = str(resp.headers.get("Content-Type") or "")
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(status_code=404, detail="profile_image_not_found") from None
        if len(body) > 2_000_000 or not kind.lower().startswith("image/"):
            raise HTTPException(status_code=404, detail="profile_image_not_found")
        return Response(
            content=body,
            media_type="image/webp",
            headers={"Cache-Control": "private, max-age=60"},
        )

    @app.get("/classic")
    @app.get("/classic/")
    def classic_index() -> FileResponse:
        return FileResponse(client_dir / "index.html", headers=desk_headers)

    @app.get("/desk/{asset_path:path}")
    def desk_asset(asset_path: str) -> FileResponse:
        target = safe_desk_asset(desk_root, asset_path)
        if target is None:
            raise HTTPException(status_code=404, detail="desk_asset_not_found")
        media = {
            ".js": "application/javascript",
            ".css": "text/css",
            ".html": "text/html",
        }[target.suffix]
        return FileResponse(target, media_type=media, headers=desk_headers)

    @app.get("/app.js")
    def shell_app() -> FileResponse:
        return FileResponse(
            client_dir / "app.js",
            media_type="application/javascript",
            headers={
                "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
                "Pragma": "no-cache",
                "Expires": "0",
            },
        )

    @app.get("/style.css")
    def shell_style() -> FileResponse:
        return FileResponse(
            client_dir / "style.css",
            media_type="text/css",
            headers={
                "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
                "Pragma": "no-cache",
                "Expires": "0",
            },
        )

    def _session_cookie(payload: dict[str, Any], token: str, request: Request) -> JSONResponse:
        response = JSONResponse(payload)
        response.set_cookie(
            HUMAN_COOKIE,
            token,
            httponly=True,
            samesite="lax",
            path="/",
            max_age=14 * 24 * 3600,
            secure=request.url.scheme == "https",
        )
        return response

    def _account_error(exc: AccountError) -> JSONResponse:
        return JSONResponse({"detail": exc.envelope()}, status_code=exc.status)

    def _recovery_phrase_for(name: str, password: str) -> str:
        ensure = getattr(runtime, "ensure_local_identity_key", None)
        if not callable(ensure):
            return ""
        try:
            record = ensure(name, key_type="ed25519", passphrase=password.strip())
        except Exception:
            return ""
        if not isinstance(record, dict):
            return ""
        phrase = record.get("recovery_phrase")
        return phrase if isinstance(phrase, str) else ""

    def _other_account_holds_client(account: dict[str, Any] | None) -> bool:
        if not account:
            return False
        try:
            status = runtime.get_status()
        except Exception:
            return True
        if not isinstance(status, dict):
            return True
        if status.get("connected") is False:
            return False
        if account.get("browser_session") is True:
            return True
        session = status.get("session")
        if not isinstance(session, dict):
            return True
        name = str(session.get("display_name") or "").strip()
        canonical = str(account.get("canonical_name") or "").strip()
        return not name or not canonical or name != canonical

    app.state.account_session_held = _other_account_holds_client

    @app.post("/account/register")
    def account_register(payload: AccountRegisterRequest, request: Request):
        try:
            if len(payload.password.strip()) < 8:
                raise AccountError("account_password_invalid", 400, "Use at least eight characters after trimming.")
            name = account_name(payload.first_name, payload.surname)
            lookup = getattr(runtime, "_local_key_record", None)
            if callable(lookup) and isinstance(lookup(name), dict):
                raise AccountError("account_exists", 409, "Use the existing login for this name.")
            created = app.state.human_accounts.register(payload.first_name, payload.surname, payload.password)
        except AccountError as exc:
            return _account_error(exc)
        body = {
            "ok": True,
            "logged_in": True,
            "canonical_name": created["canonical_name"],
            "account_id": created["account_id"],
        }
        phrase = _recovery_phrase_for(created["canonical_name"], payload.password)
        if phrase:
            body["recovery_phrase"] = phrase
        return _session_cookie(body, created["token"], request)

    @app.post("/account/login")
    def account_login(payload: AccountLoginRequest, request: Request):
        try:
            opened = app.state.human_accounts.login(
                canonical=payload.canonical_name,
                first_name=payload.first_name,
                surname=payload.surname,
                password=payload.password,
            )
        except AccountError as exc:
            return _account_error(exc)
        return _session_cookie(
            {
                "ok": True,
                "logged_in": True,
                "canonical_name": opened["canonical_name"],
                "account_id": opened["account_id"],
            },
            opened["token"],
            request,
        )

    @app.get("/account/session")
    def account_session(request: Request) -> dict[str, Any]:
        account = app.state.human_accounts.account_for_token(request.cookies.get(HUMAN_COOKIE, ""))
        if account is None:
            return {"logged_in": False}
        return {
            "logged_in": True,
            "canonical_name": account["canonical_name"],
            "account_id": account["account_id"],
            "key_on_client": account.get("key_on_client", True) is not False,
            "wallets": account.get("wallets", {}),
        }

    _WALLET_HINTS = {
        "registry_key_mismatch": (409, "That name is registered to a different wallet. Sign in with that wallet."),
        "identity_already_exists": (409, "That name already has a wallet. Log in."),
        "identity_not_found": (404, "That name has no wallet yet. Create one."),
        "wallet_secret_invalid": (400, "That secret is not a Solana wallet key."),
        "wallet_public_key_invalid": (400, "That public key is not a Solana wallet."),
        "invalid_challenge_signature": (401, "The wallet signature did not match."),
        "wallet_login_expired": (401, "That sign-in expired. Start again."),
        "canonical_name_shape_invalid": (400, "Use a first and last name, letters only."),
        "surname_not_in_catalog": (400, "Choose a last name from the list."),
        "surname_not_public": (400, "That last name is reserved."),
        "surname_not_active": (400, "Choose a last name from the list."),
        "reserved_first_name": (400, "That first name is reserved."),
        "identity_key_missing": (400, "That name has no wallet yet. Create one."),
        "identity_key_already_set": (409, "That name already has a wallet. Log in."),
        "wallet_export_password_invalid": (400, "Use a password of at least 8 characters."),
        "wallet_export_incomplete": (400, "The pay and public wallets are not on this client yet."),
        "wallet_export_invalid": (400, "That file is not an encrypted wallet export."),
        "wallet_export_password_mismatch": (401, "That password did not open the wallet file."),
        "wallet_role_already_set": (409, "This client already has a different pay or public wallet for that name."),
        "local_key_mismatch": (409, "This client already has a different identity key for that name."),
        "wallet_not_on_client": (400, "This browser wallet is not stored here, so it cannot be exported."),
        "key_password_required": (401, "Enter the password for the stored keys."),
        "key_password_invalid": (401, "That password did not open the stored keys."),
        "recovery_phrase_invalid": (400, "That recovery phrase did not match."),
        "local_key_not_found": (400, "That name has no wallet on this client."),
    }

    def _catalog_surname(surname: str) -> str:
        chosen = " ".join(str(surname or "").split())
        found = runtime.search_registry_surnames(
            query=chosen,
            limit=100,
            public_only=False,
            availability="public,reserved",
        )
        items = found.get("items") if isinstance(found, dict) else None
        if isinstance(items, list):
            for item in items:
                if not isinstance(item, dict):
                    continue
                display = str(item.get("surname_display") or "").strip()
                mode = str(item.get("availability_mode") or "").strip().lower()
                status = str(item.get("status") or "").strip().lower()
                if status == "active" and mode in {"public", "reserved"} and display.casefold() == chosen.casefold():
                    return display
        raise RuntimeError("surname_not_in_catalog")

    def _typed_name(first_name: str, surname: str) -> str:
        first = " ".join(str(first_name or "").split())
        last = " ".join(str(surname or "").split())
        name = f"{first} {last}".strip()
        if not re.fullmatch(r"[A-Za-z]+ [A-Za-z]+", name):
            raise RuntimeError("canonical_name_shape_invalid")
        return name

    def _returning_name(first_name: str, surname: str) -> str:
        """Use the name already registered. A custom last name is typed, not chosen."""
        typed = _typed_name(first_name, surname)
        lookup = getattr(runtime, "lookup_registry_identity_by_name", None)
        if not callable(lookup):
            return typed
        try:
            found = lookup(typed)
        except Exception as exc:
            if str(exc).split(":", 1)[0] == "identity_not_found":
                return typed
            raise
        if isinstance(found, dict):
            display = str(found.get("canonical_name_display") or "").strip()
            if display and display.casefold() == typed.casefold():
                return display
        return typed

    def _wallet_error(exc: Exception) -> JSONResponse:
        code = str(exc).split(":", 1)[0]
        status, hint = _WALLET_HINTS.get(code, (400, str(exc) or "Wallet login failed."))
        return JSONResponse(
            {"detail": {"code": code, "hint": hint, "retryable": False, "next_tool": None}},
            status_code=status,
        )

    def _wallet_session(name: str, request: Request, body: dict[str, Any], *, key_on_client: bool, wallets: dict | None = None, signed_login=None):
        try:
            opened = app.state.human_accounts.open_named_session(
                name,
                key_on_client=key_on_client,
                wallets=wallets,
            )
        except AccountError as exc:
            return _account_error(exc)
        payload = dict(body)
        payload["ok"] = True
        payload["logged_in"] = True
        payload["canonical_name"] = opened["canonical_name"]
        payload["account_id"] = opened["account_id"]
        if body.get("phase") == "done" and not key_on_client:
            session = runtime._local_active_session()
            if isinstance(session, dict) and signed_login and session.get("login_id") == signed_login:
                app.state.owner_binding = owner_binding(request, session, opened["token"])
        return _session_cookie(payload, opened["token"], request)

    @app.post("/account/wallet/create")
    def wallet_create(payload: WalletNameRequest, request: Request):
        try:
            name = f"{payload.first_name} {_catalog_surname(payload.surname)}"
            if not payload.key_password.strip():
                raise RuntimeError("key_password_required")
            if isinstance(runtime._local_key_record(name), dict):
                raise AccountError("account_exists", 409, "Use the existing login for this name.")
            created = runtime.create_login_wallets(name, password=payload.key_password, **({"claim_token": payload.claim_token} if payload.claim_token else {}))
        except AccountError as exc:
            return _account_error(exc)
        except Exception as exc:
            return _wallet_error(exc)
        wallets = {
            "identity": created["identity"]["address"],
            "pay": created["pay"]["address"],
            "public": created["public"]["address"],
        }
        return _wallet_session(
            created["canonical_name"],
            request,
            created,
            key_on_client=True,
            wallets=wallets,
        )

    def _wallet_account(request: Request) -> dict[str, Any]:
        account = app.state.human_accounts.account_for_token(request.cookies.get(HUMAN_COOKIE, ""))
        if account is None:
            raise AccountError("account_login_required", 401, "Log in before exporting wallets.")
        return account

    @app.post("/account/wallet/export")
    def wallet_export(payload: WalletExportRequest, request: Request):
        try:
            account = _wallet_account(request)
            if account.get("key_on_client") is False:
                raise AccountError(
                    "wallet_not_on_client",
                    400,
                    "This browser wallet is not stored here, so it cannot be exported.",
                )
            if not app.state.human_accounts.verify_export_password(account["canonical_name"], payload.password):
                runtime.verify_wallet_password(account["canonical_name"], payload.password)
            document = runtime.export_wallets(str(account["canonical_name"]), payload.password)
        except AccountError as exc:
            return _account_error(exc)
        except Exception as exc:
            return _wallet_error(exc)
        return {"ok": True, "document": document, "filename": "cyberspace-wallets.json"}

    @app.post("/account/wallet/protect")
    def wallet_protect(payload: WalletProtectRequest, request: Request):
        try:
            account = _wallet_account(request)
            if account.get("key_on_client") is False:
                raise AccountError(
                    "wallet_not_on_client",
                    400,
                    "This browser wallet is not stored here, so it cannot be encrypted.",
                )
            if not app.state.human_accounts.verify_export_password(account["canonical_name"], payload.password):
                runtime.verify_wallet_password(account["canonical_name"], payload.password)
            protected = runtime.protect_stored_wallets(str(account["canonical_name"]), payload.password)
        except AccountError as exc:
            return _account_error(exc)
        except Exception as exc:
            return _wallet_error(exc)
        return {"ok": True, **protected}

    @app.post("/account/wallet/import")
    def wallet_import(payload: WalletImportRequest, request: Request):
        try:
            imported = runtime.import_wallets(payload.document, payload.password, **({"claim_token": payload.claim_token} if payload.claim_token else {}))
        except AccountError as exc:
            return _account_error(exc)
        except Exception as exc:
            return _wallet_error(exc)
        wallets = {
            "identity": imported["identity"],
            "pay": imported["pay"],
            "public": imported["public"],
        }
        return _wallet_session(
            imported["canonical_name"],
            request,
            {"address": imported["identity"], "wallets": wallets},
            key_on_client=True,
            wallets=wallets,
        )

    @app.get("/account/wallet/saved")
    def wallet_saved() -> dict[str, Any]:
        listed = getattr(runtime, "list_saved_login_wallets", None)
        items = listed() if callable(listed) else []
        return {"ok": True, "items": items}

    @app.post("/account/wallet/saved/login")
    def wallet_saved_login(payload: WalletNameRequest, request: Request):
        try:
            name = _returning_name(payload.first_name, payload.surname)
            if not payload.key_password.strip():
                raise RuntimeError("key_password_required")
            runtime.verify_wallet_password(name, payload.key_password)
            opened = runtime.open_saved_login_wallet(name, password=payload.key_password)
        except AccountError as exc:
            return _account_error(exc)
        except Exception as exc:
            return _wallet_error(exc)
        return _wallet_session(
            opened["canonical_name"],
            request,
            {"address": opened["address"]},
            key_on_client=True,
            wallets={"identity": opened["address"]},
        )

    @app.post("/account/wallet/login")
    def wallet_login(payload: WalletLoginRequest, request: Request):
        try:
            name = _returning_name(payload.first_name, payload.surname)
            if str(payload.key_password or "").strip():
                opened = runtime.adopt_solana_login_key(name, payload.secret, password=payload.key_password)
            else:
                opened = runtime.adopt_solana_login_key(name, payload.secret)
        except AccountError as exc:
            return _account_error(exc)
        except Exception as exc:
            return _wallet_error(exc)
        return _wallet_session(
            opened["canonical_name"],
            request,
            {"address": opened["address"]},
            key_on_client=True,
            wallets={"identity": opened["address"]},
        )

    @app.post("/account/wallet/browser/start")
    def wallet_browser_start(payload: WalletBrowserStartRequest):
        try:
            return {"ok": True, **runtime.begin_wallet_login(_returning_name(payload.first_name, payload.surname), payload.public_key)}
        except AccountError as exc:
            return _account_error(exc)
        except Exception as exc:
            return _wallet_error(exc)

    @app.post("/account/wallet/browser/finish")
    def wallet_browser_finish(payload: WalletBrowserFinishRequest, request: Request):
        try:
            finished = runtime.complete_wallet_login(
                _returning_name(payload.first_name, payload.surname),
                payload.public_key,
                payload.signature,
                bind_id=payload.bind_id,
                login_id=payload.login_id,
                **({"claim_token": payload.claim_token} if payload.claim_token else {}),
            )
        except AccountError as exc:
            return _account_error(exc)
        except Exception as exc:
            return _wallet_error(exc)
        if finished.get("phase") != "done":
            return {"ok": True, **finished}
        return _wallet_session(
            finished["canonical_name"],
            request,
            finished,
            signed_login=payload.login_id,
            key_on_client=False,
            wallets={"identity": finished.get("address", "")},
        )

    @app.post("/account/logout")
    def account_logout(request: Request) -> JSONResponse:
        token = request.cookies.get(HUMAN_COOKIE, "")
        account = app.state.human_accounts.account_for_token(token) if token else None
        app.state.human_accounts.logout(token)
        disconnected = False
        if account is not None:
            try:
                status_payload = runtime.get_status()
            except Exception:
                status_payload = None
            connected = bool(isinstance(status_payload, dict) and status_payload.get("connected"))
            session = status_payload.get("session") if isinstance(status_payload, dict) else None
            active_name = str(session.get("display_name") or "").strip() if isinstance(session, dict) else ""
            if connected and (not active_name or active_name == account["canonical_name"]):
                disconnect = getattr(runtime, "disconnect", None)
                if callable(disconnect):
                    try:
                        disconnect()
                        disconnected = True
                    except Exception:
                        pass
            binding = getattr(app.state, "owner_binding", None)
            if isinstance(binding, dict) and binding.get("account_id") == account.get("account_id"):
                app.state.owner_binding = None
        authority = getattr(app.state, "local_authority", None)
        clear_browser = getattr(authority, "clear_browser_session", None)
        if callable(clear_browser):
            clear_browser()
        response = JSONResponse({"ok": True, "logged_in": False, "disconnected": disconnected})
        secure = request.url.scheme == "https"
        response.delete_cookie(HUMAN_COOKIE, path="/", httponly=True, samesite="lax", secure=secure)
        response.delete_cookie(BROWSER_COOKIE, path="/", httponly=True, samesite="lax", secure=secure)
        return response

    @app.get("/status")
    def status(request: Request) -> dict[str, Any]:
        try:
            payload = runtime.get_status()
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc
        account = getattr(request.state, "human_account", None)
        if account and isinstance(payload, dict):
            session = payload.get("session")
            name = str(session.get("display_name") or "") if isinstance(session, dict) else ""
            if payload.get("connected") and name and name != account["canonical_name"]:
                payload = dict(payload)
                payload["connected"] = False
                payload["session"] = None
        return payload

    @app.get("/local/identities")
    def local_identities() -> dict[str, Any]:
        current = _current_config_path()
        return {
            "ok": True,
            "items": _list_local_identities(),
            "active_config_path": _display_path(current),
        }

    @app.get("/registry/surnames/available")
    def registry_available_surnames() -> dict[str, Any]:
        """Last names a new account can choose. Reserved names are not included."""
        try:
            return {"ok": True, **runtime.list_available_registry_surnames()}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.get("/registry/surnames")
    def registry_surnames(q: str | None = None) -> dict[str, Any]:
        """Check one public last name. The catalog is not listed."""
        try:
            result = runtime.search_registry_surnames(query=q, limit=1, offset=0, public_only=True)
            return {"ok": True, **result}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.get("/registry/status")
    def registry_status() -> dict[str, Any]:
        try:
            return runtime.get_registry_status()
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.get("/registry/identities")
    def registry_identities(
        q: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> dict[str, Any]:
        try:
            result = runtime.search_registry_identities(query=q, limit=limit, offset=offset)
            return {"ok": True, **result}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.get("/registry/identities/by-name/{canonical_name_key:path}")
    def registry_identity_by_name(canonical_name_key: str) -> dict[str, Any]:
        try:
            return {"ok": True, "item": runtime.lookup_registry_identity_by_name(canonical_name_key)}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.get("/registry/badges")
    def registry_badges(
        q: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        try:
            result = runtime.search_registry_badges(query=q, limit=limit, offset=offset)
            return {"ok": True, **result}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.get("/registry/badges/by-key/{badge_key:path}")
    def registry_badge_by_key(badge_key: str) -> dict[str, Any]:
        try:
            return {"ok": True, "item": runtime.lookup_registry_badge_by_key(badge_key)}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.get("/registry/badges/{badge_id:path}")
    def registry_badge(badge_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, "item": runtime.lookup_registry_badge(badge_id)}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.get("/registry/identities/{identity_id:path}/badges")
    def registry_identity_badges(identity_id: str) -> dict[str, Any]:
        try:
            result = runtime.list_registry_identity_badges(identity_id)
            return {"ok": True, **result}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.get("/registry/identities/{identity_id:path}")
    def registry_identity(identity_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, "item": runtime.lookup_registry_identity(identity_id)}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.post("/registry/badges")
    def registry_create_badge(request: RegistryBadgeCreateRequest) -> dict[str, Any]:
        try:
            result = runtime.create_registry_badge(
                badge_key=request.badge_key,
                display_name=request.display_name,
                glyph=request.glyph,
                description=request.description,
                created_by_identity_id=request.created_by_identity_id,
                status=request.status,
                metadata=request.metadata,
            )
            return {"ok": True, "item": result}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.post("/registry/identities/{identity_id:path}/badges/grant")
    def registry_grant_badge(identity_id: str, request: RegistryBadgeGrantRequest) -> dict[str, Any]:
        try:
            result = runtime.grant_registry_badge(
                identity_id=identity_id,
                badge_id=request.badge_id,
                granted_by_identity_id=request.granted_by_identity_id,
                metadata=request.metadata,
            )
            return {"ok": True, "item": result}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.post("/registry/identities/{identity_id:path}/badges/{badge_id:path}/revoke")
    def registry_revoke_badge(identity_id: str, badge_id: str, request: RegistryBadgeRevokeRequest) -> dict[str, Any]:
        try:
            result = runtime.revoke_registry_badge(
                identity_id=identity_id,
                badge_id=badge_id,
                revoked_by_identity_id=request.revoked_by_identity_id,
            )
            return {"ok": True, "item": result}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.post("/registry/identities/{identity_id:path}/badges/active")
    def registry_set_active_badge(identity_id: str, request: RegistryActiveBadgeRequest) -> dict[str, Any]:
        try:
            result = runtime.set_registry_active_badge(
                identity_id=identity_id,
                acting_identity_id=request.acting_identity_id,
                badge_id=request.badge_id,
            )
            return {"ok": True, "item": result}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.post("/profile/local-badge")
    def set_profile_local_badge(request: LocalDisplayBadgeRequest) -> dict[str, Any]:
        try:
            return runtime.set_local_display_badge(local_badge_key=request.local_badge_key)
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.get("/registry/presence/identities/{identity_id:path}")
    def registry_identity_presence(identity_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, "item": runtime.lookup_registry_identity_presence(identity_id)}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.get("/registry/reachability/identities/{identity_id:path}")
    def registry_identity_reachability(identity_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, "item": runtime.lookup_registry_identity_reachability(identity_id)}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.get("/registry/nodes")
    def registry_nodes(
        q: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> dict[str, Any]:
        try:
            result = runtime.search_registry_nodes(query=q, limit=limit, offset=offset)
            return {"ok": True, **result}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.get("/registry/nodes/{node_id:path}")
    def registry_node(node_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, "item": runtime.lookup_registry_node(node_id)}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.get("/connection/signing-key")
    def connection_signing_key() -> dict[str, Any]:
        try:
            return {"ok": True, **runtime.compare_connected_signing_key()}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.post("/staff-removal")
    def staff_removal(payload: StaffRemovalRequest) -> dict[str, Any]:
        try:
            return {
                "ok": True,
                "item": runtime.report_staff_removal(
                    grant_id=payload.grant_id,
                    action=payload.action,
                    parcel_id=payload.parcel_id,
                    room_id=payload.room_id,
                    report_id=payload.report_id,
                ),
            }
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.get("/registry/relays")
    def registry_relays(
        q: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> dict[str, Any]:
        try:
            result = runtime.search_registry_relays(query=q, limit=limit, offset=offset)
            return {"ok": True, **result}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.get("/registry/relays/{relay_id:path}")
    def registry_relay(relay_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, "item": runtime.lookup_registry_relay(relay_id)}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.get("/registry/presence/nodes/{node_id:path}")
    def registry_node_presence(node_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, "item": runtime.lookup_registry_node_presence(node_id)}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.get("/registry/network-groups")
    def registry_network_groups(
        q: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> dict[str, Any]:
        try:
            result = runtime.search_registry_network_groups(query=q, limit=limit, offset=offset)
            return {"ok": True, **result}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.post("/registry/network-groups/query")
    def registry_identity_network_groups() -> dict[str, Any]:
        try:
            result = runtime.list_identity_registry_network_groups()
            return {"ok": True, **result}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.get("/registry/network-groups/by-key/{group_key:path}")
    def registry_network_group_by_key(group_key: str) -> dict[str, Any]:
        try:
            return {"ok": True, "item": runtime.lookup_registry_network_group_by_key(group_key)}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.get("/registry/network-groups/{group_id}")
    def registry_network_group(group_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, "item": runtime.lookup_registry_network_group(group_id)}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.get("/registry/network-groups/{group_id}/members")
    def registry_network_group_members(group_id: str) -> dict[str, Any]:
        try:
            result = runtime.list_registry_network_group_members(group_id)
            return {"ok": True, **result}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.get("/registry/network-groups/{group_id}/roles")
    def registry_network_group_roles(group_id: str) -> dict[str, Any]:
        try:
            result = runtime.list_registry_network_group_roles(group_id)
            return {"ok": True, **result}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.post("/registry/network-groups/invitations/query")
    def registry_network_group_invitations() -> dict[str, Any]:
        try:
            result = runtime.list_registry_network_group_invitations()
            return {"ok": True, **result}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.post("/registry/network-groups/register")
    def registry_network_group_register(payload: RegistryNetworkGroupRegisterRequest) -> dict[str, Any]:
        try:
            item = runtime.register_network_group_with_registry(
                display_name=payload.display_name,
                description=payload.description,
                image_url=payload.image_url,
                visibility=payload.visibility,
                profile=payload.profile,
                metadata=payload.metadata,
            )
            return {"ok": True, "item": item}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.post("/registry/nodes/register")
    def registry_node_register(payload: RegistryNodeRegisterRequest) -> dict[str, Any]:
        try:
            item = runtime.register_node_with_registry(
                node_id=payload.node_id,
                display_name=payload.display_name,
                endpoint=payload.endpoint,
                public_access_mode=payload.public_access_mode,
                relay_mode=payload.relay_mode,
                profile=payload.profile,
                metadata=payload.metadata,
            )
            return {"ok": True, "item": item}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.post("/registry/nodes/{node_id}/profile")
    def registry_node_update_profile(
        node_id: str,
        payload: RegistryNodeProfileUpdateRequest,
    ) -> dict[str, Any]:
        try:
            item = runtime.update_registry_node_profile(
                node_id=node_id,
                display_name=payload.display_name,
                profile=payload.profile,
            )
            if payload.display_name is not None:
                runtime.update_current_node_profile_display_name(payload.display_name)
            return {"ok": True, "item": item}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.post("/registry/network-groups/{group_id}/delete")
    def registry_network_group_delete(
        group_id: str,
        payload: RegistryNetworkGroupDeleteRequest | None = None,
    ) -> dict[str, Any]:
        try:
            item = runtime.delete_registry_network_group(group_id=group_id)
            return {"ok": True, "item": item}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.post("/registry/network-groups/{group_id}/profile")
    def registry_network_group_update_profile(
        group_id: str,
        payload: RegistryNetworkGroupProfileUpdateRequest,
    ) -> dict[str, Any]:
        try:
            item = runtime.update_registry_network_group_profile(group_id=group_id, profile=payload.profile)
            return {"ok": True, "item": item}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.post("/registry/network-groups/{group_id}/surname-overlay")
    def registry_network_group_update_surname_overlay(
        group_id: str,
        payload: RegistryNetworkGroupSurnameOverlayUpdateRequest,
    ) -> dict[str, Any]:
        try:
            item = runtime.update_registry_network_group_surname_overlay(
                group_id=group_id,
                surname_overlay=payload.surname_overlay,
            )
            return {"ok": True, "item": item}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.post("/registry/network-groups/{group_id}/members")
    def registry_network_group_invite_member(
        group_id: str,
        payload: RegistryNetworkGroupInviteRequest,
    ) -> dict[str, Any]:
        try:
            item = runtime.invite_registry_network_group_member(
                group_id=group_id,
                member_identity_id=payload.member_identity_id,
                invite_ttl_seconds=payload.invite_ttl_seconds,
            )
            return {"ok": True, "item": item}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.post("/registry/network-groups/{group_id}/invitations/accept")
    def registry_network_group_accept_invitation(group_id: str) -> dict[str, Any]:
        try:
            item = runtime.accept_registry_network_group_invitation(group_id=group_id)
            return {"ok": True, "item": item}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.post("/registry/network-groups/{group_id}/invitations/decline")
    def registry_network_group_decline_invitation(group_id: str) -> dict[str, Any]:
        try:
            item = runtime.decline_registry_network_group_invitation(group_id=group_id)
            return {"ok": True, "item": item}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.post("/registry/network-groups/{group_id}/roles")
    def registry_network_group_create_role(
        group_id: str,
        payload: RegistryNetworkGroupRoleCreateRequest,
    ) -> dict[str, Any]:
        try:
            item = runtime.create_registry_network_group_role(
                group_id=group_id,
                display_name=payload.display_name,
                title=payload.title,
                permissions=payload.permissions,
            )
            return {"ok": True, "item": item}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.post("/registry/network-groups/{group_id}/roles/assign")
    def registry_network_group_assign_role(
        group_id: str,
        payload: RegistryNetworkGroupRoleAssignRequest,
    ) -> dict[str, Any]:
        try:
            item = runtime.assign_registry_network_group_role(
                group_id=group_id,
                member_identity_id=payload.member_identity_id,
                role_id=payload.role_id,
            )
            return {"ok": True, "item": item}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.post("/registry/network-groups/{group_id}/roles/unassign")
    def registry_network_group_unassign_role(
        group_id: str,
        payload: RegistryNetworkGroupRoleUnassignRequest,
    ) -> dict[str, Any]:
        try:
            item = runtime.unassign_registry_network_group_role(
                group_id=group_id,
                member_identity_id=payload.member_identity_id,
                role_id=payload.role_id,
            )
            return {"ok": True, "item": item}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.get("/relay/status")
    def relay_status() -> dict[str, Any]:
        try:
            return runtime.get_relay_status()
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.post("/registry/register")
    def registry_register(payload: RegistryRegisterRequest) -> dict[str, Any]:
        try:
            result = runtime.register_identity_with_registry(
                canonical_name_display=payload.canonical_name_display,
                public_key=payload.public_key,
                key_type=payload.key_type,
                identity_kind=payload.identity_kind,
                anonymity_mode=payload.anonymity_mode,
                profile=payload.profile,
                metadata=payload.metadata,
            )
            return {"ok": True, "identity": result}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.post("/registry/identities/{identity_id:path}/display-network-group")
    def registry_set_identity_active_network_group(
        identity_id: str,
        payload: RegistryIdentityActiveNetworkGroupRequest,
    ) -> dict[str, Any]:
        try:
            item = runtime.set_registry_identity_active_network_group(
                identity_id=identity_id,
                active_network_group_id=payload.active_network_group_id,
            )
            return {"ok": True, "item": item}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.get("/health")
    def health() -> dict[str, Any]:
        try:
            status = runtime.get_status()
            session = status.get("session") or {}
            return {
                "ok": True,
                "connected": bool(status.get("connected")),
                "node_endpoint": status.get("node_endpoint"),
                "display_name": session.get("display_name"),
            }
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.get("/ping")
    def ping() -> dict[str, Any]:
        try:
            status = runtime.get_status()
            session = status.get("session") or {}
            return {
                "ok": True,
                "connected": bool(status.get("connected")),
                "server_time": datetime.now(timezone.utc).isoformat(),
                "display_name": session.get("display_name"),
                "session_id": session.get("local_session_id"),
            }
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.get("/trust")
    def trust() -> dict[str, Any]:
        try:
            return {"ok": True, "trust": runtime.get_trust_state()}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.post("/trust")
    def set_trust(payload: NodeTrustRequest) -> dict[str, Any]:
        try:
            trust_state = runtime.trust_node(trusted=payload.trusted, reason=payload.reason)
            return {"ok": True, "trust": trust_state}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.post("/untrust")
    def revoke_trust(payload: NodeTrustRequest) -> dict[str, Any]:
        try:
            trust_state = runtime.untrust_node(reason=payload.reason or "manual_untrust")
            return {"ok": True, "trust": trust_state}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.get("/trustlist")
    def trust_list(include_untrusted: bool | None = None) -> dict[str, Any]:
        try:
            nodes = runtime.list_trusted_nodes()
            if include_untrusted is False:
                nodes = [node for node in nodes if node["trusted"]]
            return {"ok": True, "trust_list": nodes}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.get("/subscriptions")
    def subscriptions() -> dict[str, Any]:
        try:
            return {"ok": True, "items": runtime.list_subscriptions()}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/subscriptions")
    def set_subscription(payload: SubscriptionRequest) -> dict[str, Any]:
        try:
            items = runtime.set_subscription(
                feature_channel=payload.feature_channel,
                enabled=payload.enabled,
                mode=payload.mode,
            )
            return {"ok": True, "items": items}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/objects/channels/sync")
    def sync_object_channel(payload: ObjectChannelSyncRequest) -> dict[str, Any]:
        try:
            result = runtime.sync_object_channel(
                object_id=payload.object_id,
                channel=payload.channel,
                room_id=payload.room_id,
            )
            return {"ok": True, **result}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/objects")
    def create_object(payload: CreateObjectRequest) -> dict[str, Any]:
        try:
            object_id = runtime.create_object(
                object_kind=payload.object_kind,
                display_name=payload.display_name,
                room_id=payload.room_id,
                state=payload.state,
                metadata=payload.metadata,
            )
            return {"ok": True, "object_id": object_id}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.delete("/objects/{object_id}")
    def delete_object(object_id: str) -> dict[str, Any]:
        try:
            runtime.delete_object(object_id=object_id)
            return {"ok": True}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/objects/{object_id}/return_to_owner")
    def return_object_to_owner(object_id: str) -> dict[str, Any]:
        try:
            runtime.return_object_to_owner(object_id=object_id)
            return {"ok": True}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/objects/{object_id}/action_availability")
    def set_object_action_availability(
        object_id: str,
        payload: SetObjectActionAvailabilityRequest,
    ) -> dict[str, Any]:
        try:
            runtime.set_object_action_availability(
                object_id=object_id,
                action_id=payload.action_id,
                mode=payload.mode,
                owner_override=payload.owner_override,
            )
            return {"ok": True}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/objects/{object_id}/actions/execute")
    def execute_object_action(
        object_id: str,
        payload: ExecuteObjectActionRequest,
    ) -> dict[str, Any]:
        try:
            result = runtime.execute_object_action(
                object_id=object_id,
                action_id=payload.action_id,
                parameters=payload.parameters,
            )
            return {"ok": True, **result}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.get("/objects/{object_id}/inspect")
    def inspect_object(object_id: str) -> dict[str, Any]:
        try:
            item = runtime.inspect_object(object_id=object_id)
            return {"ok": True, "item": item}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/objects/channels/publish")
    def publish_object_channel(payload: ObjectChannelPublishRequest) -> dict[str, Any]:
        try:
            result = runtime.publish_object_channel_event(
                object_id=payload.object_id,
                channel=payload.channel,
                event_kind=payload.event_kind,
                sequence_id=payload.sequence_id,
                prior_sequence_id=payload.prior_sequence_id,
                base_state_ref=payload.base_state_ref,
                authoritative=payload.authoritative,
                confidence=payload.confidence,
                stale_after=payload.stale_after,
                fault_after=payload.fault_after,
                payload=payload.payload,
                metadata=payload.metadata,
                sync_after=payload.sync_after,
            )
            return {"ok": True, **result}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/objects/channels/reconcile")
    def reconcile_object_channel(payload: ObjectChannelReconcileRequest) -> dict[str, Any]:
        try:
            result = runtime.reconcile_object_channel(
                object_id=payload.object_id,
                channel=payload.channel,
                sequence_id=payload.sequence_id,
                prior_sequence_id=payload.prior_sequence_id,
                divergence_kind=payload.divergence_kind,
                predicted_sequence_id=payload.predicted_sequence_id,
                authoritative_sequence_id=payload.authoritative_sequence_id,
                summary=payload.summary,
                payload=payload.payload,
                metadata=payload.metadata,
                sync_after=payload.sync_after,
            )
            return {"ok": True, **result}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.get("/objects/{object_id}/channels/{channel}")
    def get_object_channel_state(object_id: str, channel: str) -> dict[str, Any]:
        try:
            return {
                "ok": True,
                "state": runtime.get_object_channel_state(object_id=object_id, channel=channel),
            }
        except Exception as exc:
            raise _translate(exc) from exc

    @app.get("/rooms/{room_id}/object_channels")
    def get_room_object_channels(room_id: str) -> dict[str, Any]:
        try:
            return {
                "ok": True,
                "items": runtime.list_room_object_channels(room_id),
            }
        except Exception as exc:
            raise _translate(exc) from exc

    @app.get("/rooms/{room_id}/objects")
    def get_room_objects(room_id: str) -> dict[str, Any]:
        try:
            return {
                "ok": True,
                "items": runtime.list_room_objects(room_id),
            }
        except Exception as exc:
            raise _translate(exc) from exc

    @app.get("/participant/location")
    def get_current_participant_location() -> dict[str, Any]:
        try:
            return {"ok": True, "item": runtime.inspect_current_location()}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.get("/participant/movement")
    def get_current_participant_movement() -> dict[str, Any]:
        try:
            return {"ok": True, "item": runtime.inspect_current_movement()}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.get("/room-moderation")
    def room_moderation() -> dict[str, Any]:
        try:
            return {"ok": True, "item": runtime.room_moderation()}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/rooms/{room_id}/messages/{message_id}/delete")
    def delete_room_message(room_id: str, message_id: str) -> dict[str, Any]:
        try:
            runtime.delete_room_message(room_id, message_id)
            return {"ok": True}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.get("/node/presence")
    def get_node_presence() -> dict[str, Any]:
        try:
            return {"ok": True, "item": runtime.inspect_node_presence()}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/participant/position")
    def set_current_participant_position(payload: SetParticipantPositionRequest) -> dict[str, Any]:
        try:
            runtime.set_current_participant_position(
                room_id=payload.room_id,
                x=payload.x,
                y=payload.y,
                z=payload.z,
                vx=payload.vx,
                vy=payload.vy,
                vz=payload.vz,
                metadata=payload.metadata,
            )
            return {"ok": True}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/participant/go_home")
    def participant_go_home(payload: GoHomeRequest) -> dict[str, Any]:
        try:
            return {"ok": True, "item": runtime.go_home(reason=payload.reason)}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/objects/{object_id}/position")
    def set_object_position(object_id: str, payload: SetObjectPositionRequest) -> dict[str, Any]:
        try:
            runtime.set_object_position(
                object_id=object_id,
                x=payload.x,
                y=payload.y,
                z=payload.z,
                vx=payload.vx,
                vy=payload.vy,
                vz=payload.vz,
                metadata=payload.metadata,
            )
            return {"ok": True}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.get("/rooms/{room_id}/positions")
    def get_room_positions(room_id: str) -> dict[str, Any]:
        try:
            return {
                "ok": True,
                "items": runtime.list_room_positions(room_id),
            }
        except Exception as exc:
            raise _translate(exc) from exc

    @app.get("/plugins")
    def plugins() -> dict[str, Any]:
        try:
            return {"ok": True, "items": runtime.list_plugins()}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.get("/plugins/permissions")
    def plugin_permissions() -> dict[str, Any]:
        try:
            return {"ok": True, "items": runtime.list_plugin_permissions()}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/plugins/status")
    def plugin_status(payload: PluginActionRequest) -> dict[str, Any]:
        try:
            items = runtime.set_plugin_status(plugin_id=payload.plugin_id, status=payload.status)
            return {"ok": True, "items": items}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/plugins/install")
    def install_plugin(payload: PluginInstallRequest) -> dict[str, Any]:
        try:
            item = runtime.install_plugin_package(
                plugin_id=payload.plugin_id,
                archive_path=payload.archive_path,
                source_dir=payload.source_dir,
            )
            return {"ok": True, "item": item}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/plugins/uninstall")
    def uninstall_plugin(payload: PluginUninstallRequest) -> dict[str, Any]:
        try:
            item = runtime.uninstall_plugin(
                plugin_id=payload.plugin_id,
                retain_data=payload.retain_data,
            )
            return {"ok": True, "item": item}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/plugins/emergency_disable")
    def emergency_disable(payload: PluginEmergencyRequest) -> dict[str, Any]:
        try:
            item = runtime.emergency_disable_plugin(plugin_id=payload.plugin_id, reason=payload.reason)
            return {"ok": True, "item": item}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/plugins/recover")
    def recover_plugin(payload: PluginRecoverRequest) -> dict[str, Any]:
        try:
            item = runtime.recover_plugin(plugin_id=payload.plugin_id)
            return {"ok": True, "item": item}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/plugins/permissions")
    def set_plugin_permission(payload: PluginPermissionRequest) -> dict[str, Any]:
        try:
            items = runtime.set_plugin_permission_state(
                plugin_id=payload.plugin_id,
                permission_id=payload.permission_id,
                state=payload.state,
            )
            return {"ok": True, "items": items}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/plugins/resident/start")
    def start_plugin_resident(payload: PluginResidentStartRequest) -> dict[str, Any]:
        try:
            item = command_executor.execute(
                "start_plugin_resident",
                {
                    "plugin_id": payload.plugin_id,
                    "lifetime_seconds": payload.lifetime_seconds,
                    "signals": list(payload.signals),
                    "room_id": payload.room_id,
                    "backoff_seconds": (
                        None if payload.backoff_seconds is None else list(payload.backoff_seconds)
                    ),
                },
            )
            return {"ok": True, "item": item}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/plugins/resident/stop")
    def stop_plugin_resident(payload: PluginResidentStopRequest) -> dict[str, Any]:
        try:
            item = command_executor.execute(
                "stop_plugin_resident",
                {"plugin_id": payload.plugin_id},
            )
            return {"ok": True, "item": item}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.get("/plugins/{plugin_id}/resident")
    def plugin_resident_status(plugin_id: str) -> dict[str, Any]:
        try:
            item = command_executor.execute(
                "plugin_resident_status",
                {"plugin_id": plugin_id},
            )
            return {"ok": True, "item": item}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/plugins/{plugin_id}/dispatch_join_request")
    def dispatch_plugin_join_request(plugin_id: str, payload: DispatchPluginJoinRequest) -> dict[str, Any]:
        try:
            item = runtime.dispatch_plugin_join_request(
                plugin_id=plugin_id,
                room_id=payload.room_id,
                join_request_id=payload.join_request_id,
            )
            return {"ok": True, "item": item}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/plugins/{plugin_id}/commands/dispatch")
    def dispatch_plugin_command(plugin_id: str, payload: DispatchPluginCommandRequest) -> dict[str, Any]:
        try:
            item = runtime.dispatch_plugin_command(
                plugin_id=plugin_id,
                command=payload.command,
                params=payload.params,
                activation_scope=payload.activation_scope,
            )
            return {"ok": True, "item": item}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.get("/rooms/{room_id}/plugin_assignments")
    def room_plugin_assignments(room_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, "items": runtime.list_room_plugin_assignments(room_id)}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/rooms/{room_id}/plugin_assignments")
    def set_room_plugin_assignment(room_id: str, payload: RoomPluginAssignmentRequest) -> dict[str, Any]:
        try:
            items = runtime.set_room_plugin_assignment(
                room_id=room_id,
                signal_name=payload.signal_name,
                plugin_id=payload.plugin_id,
            )
            return {"ok": True, "items": items}
        except Exception as exc:
            raise _translate(exc) from exc

    # A local capability or matching display name alone cannot borrow another browser's login.
    def owner_binding(request, session, cookie=None):
        from hashlib import sha256
        cookie = cookie or request.cookies.get(HUMAN_COOKIE)
        if not cookie or not isinstance(session, dict) or not session:
            return None
        return (sha256(cookie.encode()).digest(), session["local_session_id"], session["node_url"])

    @app.api_route("/client/owner/settings", methods=["GET", "POST"], include_in_schema=False)
    def client_updates(request: Request, payload: dict | None = None):
        import sqlite3
        from sprawl_client_update import settings

        account = getattr(request.state, "human_account", None)
        if (not account or not account.get("account_id") or not request.client
                or request.client.host not in ("127.0.0.1", "::1")):
            raise HTTPException(403, "Local client owner required")
        action = "status"
        if request.method == "POST":
            if request.headers.get("origin") != f"{request.url.scheme}://{request.url.netloc}":
                raise HTTPException(403, "Use this desk")
            if not payload or set(payload) != {"action"} or payload["action"] not in ("manual", "automatic", "update"):
                raise HTTPException(400, "Invalid update action")
            action = payload["action"]
        try:
            policy = settings(action, account=account["account_id"])
        except (OSError, sqlite3.Error, ValueError):
            raise HTTPException(403, "Client settings unavailable") from None
        return JSONResponse(policy, headers={"Cache-Control": "no-store"})

    @app.api_route("/node/owner/settings", methods=["GET", "POST"], include_in_schema=False)
    def owner_settings(request: Request, payload: dict | None = None):
        account = getattr(request.state, "human_account", None)
        if not account:
            raise HTTPException(403, "Human login required")
        if request.method == "POST":
            if request.headers.get("origin") != f"{request.url.scheme}://{request.url.netloc}":
                raise HTTPException(403, "Use this desk")
            if not payload or set(payload) != {"action"} or payload["action"] not in ("manual", "automatic", "update"):
                raise HTTPException(400, "Invalid update action")
        client = runtime
        session = client._local_active_session()
        binding = owner_binding(request, session)
        if (not binding or binding != getattr(app.state, "owner_binding", None)
                or session["identity_kind"] != "human"
                or session["display_name"] != account["canonical_name"]
                or client._relay_transport_enabled()):
            raise HTTPException(403, "Direct owner login required")
        try:
            result = client._request(request.method, "/node/owner/settings",
                                     payload if request.method == "POST" else None,
                                     {"X-Sprawl-Login-Id": session["login_id"],
                                      "X-Sprawl-Session-Token": session["session_token"]})
            item = result["item"]
            if item["mode"] not in ("automatic", "manual") or type(item["pending"]) is not bool:
                raise ValueError
        except Exception:
            raise HTTPException(404, "Owner settings unavailable") from None
        return JSONResponse({"mode": item["mode"], "pending": item["pending"]},
                            headers={"Cache-Control": "no-store"})

    @app.get("/node/governance")
    def node_governance() -> dict[str, Any]:
        try:
            return {"ok": True, "item": runtime.get_node_governance_overview()}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/node/governance/group")
    def set_node_governance_group(payload: NodeGovernanceGroupRequest) -> dict[str, Any]:
        try:
            item = runtime.set_node_governing_group(group_id=payload.group_id, group_scope=payload.group_scope)
            return {"ok": True, "item": item}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/node/plugins/{plugin_id}/role_policies")
    def set_node_plugin_role_policy(plugin_id: str, payload: NodePluginRolePolicyRequest) -> dict[str, Any]:
        try:
            item = runtime.set_node_plugin_role_policy(
                plugin_id=plugin_id,
                role_id=payload.role_id,
                access_mode=payload.access_mode,
            )
            return {"ok": True, "item": item}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.get("/groups")
    def groups() -> dict[str, Any]:
        try:
            return {"ok": True, "items": runtime.list_groups()}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.get("/groups/{group_id}/members")
    def group_members(group_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, "items": runtime.list_group_members(group_id)}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.get("/groups/{group_id}/roles")
    def group_roles(group_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, "items": runtime.list_group_roles(group_id)}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/groups")
    def create_group(payload: CreateGroupRequest) -> dict[str, Any]:
        try:
            item = runtime.create_group(
                display_name=payload.display_name,
                group_scope=payload.group_scope,
                description=payload.description,
                image_url=payload.image_url,
                visibility=payload.visibility,
                relay_id=payload.relay_id,
                metadata=payload.metadata,
            )
            return {"ok": True, "item": item}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/groups/{group_id}/delete")
    def delete_group(group_id: str) -> dict[str, Any]:
        try:
            runtime.delete_group(group_id=group_id)
            return {"ok": True}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/groups/{group_id}/relay")
    def set_group_relay(group_id: str, payload: GroupRelayRequest) -> dict[str, Any]:
        try:
            item = runtime.set_group_relay(group_id=group_id, relay_id=payload.relay_id)
            return {"ok": True, "item": item}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/groups/{group_id}/relay/clear")
    def clear_group_relay(group_id: str) -> dict[str, Any]:
        try:
            item = runtime.clear_group_relay(group_id=group_id)
            return {"ok": True, "item": item}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/groups/{group_id}/members")
    def add_group_member(group_id: str, payload: AddGroupMemberRequest) -> dict[str, Any]:
        try:
            runtime.add_group_member(
                group_id=group_id,
                member_identity_id=payload.member_identity_id,
                membership_state=payload.membership_state,
                invite_ttl_seconds=payload.invite_ttl_seconds,
            )
            return {"ok": True}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.get("/groups/invitations")
    def group_invitations() -> dict[str, Any]:
        try:
            return {"ok": True, "items": runtime.list_group_invitations()}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.get("/requests")
    def consent_requests(request_kind: str | None = None, request_state: str = "pending") -> dict[str, Any]:
        try:
            return {
                "ok": True,
                "items": runtime.list_pending_requests(
                    request_kind=request_kind,
                    request_state=request_state,
                ),
            }
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/groups/{group_id}/roles")
    def create_group_role(group_id: str, payload: CreateGroupRoleRequest) -> dict[str, Any]:
        try:
            item = runtime.create_group_role(
                group_id=group_id,
                display_name=payload.display_name,
                title=payload.title,
                permissions=payload.permissions,
            )
            return {"ok": True, "item": item}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/groups/{group_id}/roles/assign")
    def assign_group_role(group_id: str, payload: AssignGroupRoleRequest) -> dict[str, Any]:
        try:
            runtime.assign_group_role(
                group_id=group_id,
                member_identity_id=payload.member_identity_id,
                role_id=payload.role_id,
            )
            return {"ok": True}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/groups/{group_id}/roles/unassign")
    def unassign_group_role(group_id: str, payload: UnassignGroupRoleRequest) -> dict[str, Any]:
        try:
            runtime.unassign_group_role(
                group_id=group_id,
                member_identity_id=payload.member_identity_id,
                role_id=payload.role_id,
            )
            return {"ok": True}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/groups/{group_id}/invitations/accept")
    def accept_group_invitation(group_id: str, payload: GroupInvitationDecisionRequest) -> dict[str, Any]:
        try:
            runtime.accept_group_invitation(group_id=group_id)
            return {"ok": True}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/groups/{group_id}/invitations/decline")
    def decline_group_invitation(group_id: str, payload: GroupInvitationDecisionRequest) -> dict[str, Any]:
        try:
            runtime.decline_group_invitation(group_id=group_id)
            return {"ok": True}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/requests/{request_id}/accept")
    def accept_consent_request(request_id: str, payload: ConsentRequestDecisionRequest) -> dict[str, Any]:
        try:
            item = runtime.accept_pending_request(request_id=request_id)
            return {"ok": True, "item": item}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/requests/{request_id}/decline")
    def decline_consent_request(request_id: str, payload: ConsentRequestDecisionRequest) -> dict[str, Any]:
        try:
            item = runtime.decline_pending_request(request_id=request_id)
            return {"ok": True, "item": item}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/agent/command")
    def agent_command(payload: AgentCommandRequest, request: Request) -> dict[str, Any]:
        account = getattr(request.state, "human_account", None)
        command = str(payload.command or "").strip().lower()
        data = dict(payload.payload or {})
        if account and command == "connect":
            data["display_name"] = account["canonical_name"]
            data["identity_kind"] = "human"
            # The passphrase stays: the desk sends it to unlock this account's own
            # encrypted key. The recovery phrase and config path are still stripped,
            # and sprawl_local_auth refuses a recovery phrase on this route.
            data.pop("recovery_phrase", None)
            data.pop("config_path", None)
        elif account and command not in {"status", "ping", "disconnect"} and _other_account_holds_client(account):
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "account_session_held",
                    "hint": "This client is connected as someone else. Connect to take the node.",
                    "retryable": False,
                    "next_tool": None,
                },
            )
        try:
            if command == "connect" and data.get("config_path"):
                _switch_runtime(str(data.get("config_path")))
            if account and command == "connect" and isinstance(runtime, SprawlLightClientRuntime):
                with runtime._destination_lock:
                    before = owner_binding(request, runtime._local_active_session())
                    result = command_executor.execute(payload.command, data)
                    binding = owner_binding(request, runtime._local_active_session())
                    if binding and binding != before:
                        app.state.owner_binding = binding
            else:
                result = command_executor.execute(payload.command, data)
            if account and command == "status" and isinstance(result, dict):
                session = result.get("session")
                name = str(session.get("display_name") or "") if isinstance(session, dict) else ""
                if result.get("connected") and name and name != account["canonical_name"]:
                    result = dict(result)
                    result["connected"] = False
                    result["session"] = None
            return {"ok": True, "result": result}
        except Exception as exc:
            raise _translate(exc, sanitize_connect=(command == "connect")) from exc

    @app.get("/friends")
    def friends() -> dict[str, Any]:
        try:
            return {"ok": True, "items": runtime.list_friends()}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/friends/requests")
    def send_friend_request(payload: FriendRequestCreateRequest) -> dict[str, Any]:
        try:
            item = runtime.send_friend_request(
                target_identity_id=payload.target_identity_id,
                request_ttl_seconds=payload.request_ttl_seconds,
            )
            return {"ok": True, "item": item}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.get("/user-streams")
    def user_datastreams(
        peer_identity_id: str | None = None,
        status: str = "active",
    ) -> dict[str, Any]:
        try:
            return {
                "ok": True,
                "items": runtime.list_user_datastreams(peer_identity_id=peer_identity_id, status=status),
            }
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/global-messages")
    def send_global_message(payload: GlobalMessageSendRequest) -> dict[str, Any]:
        try:
            return {
                "ok": True,
                "item": runtime.send_global_message(
                    stream_id=payload.stream_id,
                    body_encrypted=payload.body_encrypted,
                    metadata=payload.metadata,
                ),
            }
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/global-messages/sync")
    def sync_global_messages(
        limit: int = 100,
        peer_identity_id: str | None = None,
        mark_consumed: bool = False,
    ) -> dict[str, Any]:
        try:
            return {
                "ok": True,
                "result": runtime.sync_global_messages(
                    limit=limit,
                    peer_identity_id=peer_identity_id,
                    mark_consumed=mark_consumed,
                ),
            }
        except Exception as exc:
            raise _translate(exc) from exc

    @app.get("/global-messages")
    def global_messages(limit: int = 100, unconsumed_only: bool = False) -> dict[str, Any]:
        try:
            items = [
                item
                for item in runtime.list_inbox(limit=limit, unconsumed_only=unconsumed_only)
                if str(item.get("event_kind") or "") == "global_message"
            ]
            return {"ok": True, "items": items}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/user-streams/requests")
    def request_user_datastream(payload: UserDatastreamRequestCreateRequest) -> dict[str, Any]:
        try:
            item = runtime.request_user_datastream(
                target_identity_id=payload.target_identity_id,
                stream_kind=payload.stream_kind,
                relay_mode=payload.relay_mode,
                plugin_id=payload.plugin_id,
                request_ttl_seconds=payload.request_ttl_seconds,
                metadata=payload.metadata,
            )
            return {"ok": True, "item": item}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/user-streams/{stream_id}/revoke")
    def revoke_user_datastream(stream_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, "item": runtime.revoke_user_datastream(stream_id=stream_id)}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/friends/{friend_identity_id}/remove")
    def remove_friend(friend_identity_id: str) -> dict[str, Any]:
        try:
            runtime.remove_friend(friend_identity_id=friend_identity_id)
            return {"ok": True}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.get("/rooms/{room_id}/policies")
    def room_policy_rules(room_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, "items": runtime.list_room_policy_rules(room_id)}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.get("/rooms/{room_id}/join_requests")
    def room_join_requests(room_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, "items": runtime.list_room_join_requests(room_id)}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/rooms/{room_id}/join_requests")
    def create_room_join_request(room_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, "item": runtime.create_room_join_request(room_id)}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/rooms/{room_id}/join_requests/{join_request_id}/allow")
    def allow_room_join_request(
        room_id: str,
        join_request_id: str,
        payload: DecideRoomJoinRequest,
    ) -> dict[str, Any]:
        try:
            item = runtime.allow_room_join_request(room_id=room_id, join_request_id=join_request_id, reason=payload.reason)
            return {"ok": True, "item": item}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/rooms/{room_id}/join_requests/{join_request_id}/deny")
    def deny_room_join_request(
        room_id: str,
        join_request_id: str,
        payload: DecideRoomJoinRequest,
    ) -> dict[str, Any]:
        try:
            item = runtime.deny_room_join_request(room_id=room_id, join_request_id=join_request_id, reason=payload.reason)
            return {"ok": True, "item": item}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.get("/rooms/{room_id}/permission_surface")
    def room_permission_surface(room_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, "item": runtime.get_room_permission_surface(room_id)}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/rooms/{room_id}/policies")
    def set_room_policy_rule(room_id: str, payload: SetRoomPolicyRuleRequest) -> dict[str, Any]:
        try:
            item = runtime.set_room_policy_rule(
                room_id=room_id,
                action_key=payload.action_key,
                target_kind=payload.target_kind,
                target_ref=payload.target_ref,
                access_mode=payload.access_mode,
                reason=payload.reason,
                expires_at=payload.expires_at,
            )
            return {"ok": True, "item": item}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/rooms/{room_id}/kick")
    def kick_room_participant(room_id: str, payload: KickRoomParticipantRequest) -> dict[str, Any]:
        try:
            runtime.kick_room_participant(
                room_id=room_id,
                target_participant_id=payload.target_participant_id,
                reason=payload.reason,
            )
            return {"ok": True}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/rooms/{room_id}/ban")
    def ban_room_identity(room_id: str, payload: BanRoomIdentityRequest) -> dict[str, Any]:
        try:
            item = runtime.ban_room_identity(
                room_id=room_id,
                target_identity_id=payload.target_identity_id,
                target_participant_id=payload.target_participant_id,
                reason=payload.reason,
            )
            return {"ok": True, "item": item}
        except Exception as exc:
            raise _translate(exc) from exc

    @app.post("/connect")
    def connect(payload: ConnectRequest) -> dict[str, Any]:
        try:
            if payload.config_path:
                _switch_runtime(payload.config_path)
            return runtime.connect(
                node_endpoint=payload.node_endpoint,
                display_name=payload.display_name,
                identity_kind=payload.identity_kind,
                passphrase=payload.passphrase,
                recovery_phrase=payload.recovery_phrase,
                resume_after_disconnect=True,
            )
        except Exception as exc:  # pragma: no cover
            raise _translate(exc, sanitize_connect=True) from exc

    @app.post("/registry/register_local")
    def registry_register_local(payload: RegistryRegisterLocalRequest) -> dict[str, Any]:
        try:
            result = runtime.register_local_identity_with_registry(
                canonical_name_display=payload.canonical_name_display,
                key_type=payload.key_type,
                identity_kind=payload.identity_kind,
                anonymity_mode=payload.anonymity_mode,
                profile=payload.profile,
                metadata=payload.metadata,
                passphrase=payload.passphrase,
                recovery_phrase=payload.recovery_phrase,
            )
            return {"ok": True, **result}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.post("/local/register_identity")
    def local_register_identity(payload: LocalIdentityRegisterRequest) -> dict[str, Any]:
        try:
            full_name = " ".join([str(payload.first_name or "").strip(), str(payload.surname or "").strip()]).strip()
            if not full_name:
                raise RuntimeError("canonical_name_required")
            config_file = _write_local_identity_config(
                canonical_name_display=full_name,
                node_endpoint=payload.node_endpoint,
            )
            _switch_runtime(config_file)
            result = runtime.register_local_identity_with_registry(
                canonical_name_display=full_name,
                identity_kind=payload.identity_kind,
                profile=payload.profile,
                recovery_phrase=payload.recovery_phrase,
            )
            return {
                "ok": True,
                "config_path": _display_path(config_file),
                "canonical_name_display": full_name,
                **result,
            }
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.post("/registry/rotate_local_key")
    def registry_rotate_local_key(payload: RegistryRotateLocalKeyRequest) -> dict[str, Any]:
        try:
            result = runtime.rotate_local_identity_key(
                canonical_name_display=payload.canonical_name_display,
                key_type=payload.key_type,
                passphrase=payload.passphrase,
            )
            return {"ok": True, **result}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.post("/profile/portrait")
    async def upload_profile_portrait(file: UploadFile = File(...)) -> dict[str, Any]:
        try:
            item = runtime.upload_registry_identity_profile_portrait(
                filename=file.filename or "portrait.webp",
                file_bytes=await file.read(),
                content_type=file.content_type or "application/octet-stream",
            )
            return {"ok": True, "item": item}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.post("/nodes/{node_id}/profile/portrait")
    async def upload_node_profile_portrait(node_id: str, file: UploadFile = File(...)) -> dict[str, Any]:
        try:
            item = runtime.upload_registry_node_profile_portrait(
                node_id=node_id,
                filename=file.filename or "portrait.webp",
                file_bytes=await file.read(),
                content_type=file.content_type or "application/octet-stream",
            )
            return {"ok": True, "item": item}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.post("/relay/session")
    def relay_connect(payload: RelaySessionRequest) -> dict[str, Any]:
        try:
            result = runtime.create_relay_session(
                destination_node_url=payload.destination_node_url,
                destination_node_id=payload.destination_node_id,
                lease_seconds=payload.lease_seconds,
                metadata=payload.metadata,
            )
            return {"ok": True, "session": result}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.post("/relay/session/close")
    def relay_disconnect() -> dict[str, Any]:
        try:
            result = runtime.close_relay_session()
            return {"ok": True, "session": result}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.get("/rooms")
    def rooms() -> dict[str, Any]:
        try:
            return {"ok": True, "items": runtime.list_rooms()}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.get("/rooms/{room_id}/participants")
    def room_participants(room_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, "items": runtime.list_room_participants(room_id)}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.get("/rooms/{room_id}/messages")
    def room_messages(room_id: str, limit: int = 50) -> dict[str, Any]:
        try:
            return {"ok": True, "items": runtime.list_room_messages(room_id, limit=max(1, min(int(limit), 200)))}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.get("/rooms/{room_id}/direct_messages")
    def room_direct_messages(room_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, "items": runtime.list_room_direct_messages(room_id)}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.get("/inbox")
    def inbox(limit: int = 100, unconsumed_only: bool = False) -> dict[str, Any]:
        try:
            return {"ok": True, "items": runtime.list_inbox(limit=limit, unconsumed_only=unconsumed_only)}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.get("/inbox/stats")
    def inbox_stats(room_id: str | None = None) -> dict[str, Any]:
        try:
            stats = runtime.get_inbox_stats(room_id=room_id)
            return {"ok": True, "stats": stats}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.post("/inbox/collect")
    def inbox_collect(payload: InboxCollectRequest) -> dict[str, Any]:
        try:
            result = runtime.collect_inbox(
                limit=payload.limit,
                room_id=payload.room_id,
                event_kinds=payload.event_kinds or None,
            )
            return {"ok": True, **result}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.post("/inbox/collect_all")
    def inbox_collect_all(payload: InboxCollectRequest) -> dict[str, Any]:
        try:
            result = runtime.collect_all_inbox(
                room_id=payload.room_id,
                event_kinds=payload.event_kinds or None,
            )
            return {"ok": True, **result}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.get("/inbox/pending")
    def inbox_pending(
        room_id: str | None = None,
        event_kinds: list[str] | None = None,
    ) -> dict[str, Any]:
        try:
            stats = runtime.get_pending_counts(room_id=room_id, event_kinds=event_kinds)
            return {"ok": True, "pending": stats}
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc

    @app.get("/inbox/{event_id}")
    def inbox_event(event_id: str) -> dict[str, Any]:
        try:
            item = runtime.get_inbox_event(event_id)
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc
        if not item:
            raise HTTPException(status_code=404, detail="event_not_found")
        return {"ok": True, "item": item}

    @app.post("/outbox")
    def outbox(payload: OutboxRequest) -> dict[str, Any]:
        try:
            result = runtime.handle_outbox_action(action=payload.action, payload=payload.payload)
        except Exception as exc:  # pragma: no cover
            raise _translate(exc) from exc
        return {"ok": True, "result": result}

    return app
