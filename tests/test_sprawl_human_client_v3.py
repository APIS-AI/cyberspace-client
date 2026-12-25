from pathlib import Path
import re
from types import SimpleNamespace

from client_test_support import client_at
from sprawl_light_client_api import create_app
from sprawl_local_auth import HUMAN_ACCOUNT_COMMANDS, RESIDENT_COMMANDS, canonical


ROOT = Path(__file__).resolve().parents[1]
STUDIO = ROOT / 'human_client' / 'web_v2' / 'studio'


def test_studio_is_an_opt_in_browser_entry(tmp_path):
    config = tmp_path / 'client.toml'
    config.write_text('profile_id = "studio-test"\n')
    runtime = SimpleNamespace(config_path=config, get_status=lambda: {'connected': False})
    app = create_app(config, runtime=runtime)
    for route in ('/', '/v3', '/v3/', '/app', '/app/'):
        local = client_at(app)
        page = local.get(route)
        assert page.status_code == 200
        assert '/v2/studio/boot.js' in page.text
        assert 'sprawl_browser_session' not in page.cookies
    for asset in STUDIO.iterdir():
        if asset.suffix in {'.js', '.css', '.html'}:
            assert local.get('/v2/studio/' + asset.name).content == asset.read_bytes()
    assert '/desk/desk.js' in local.get('/v1').text
    assert '/v2/app.js' in local.get('/v2/').text
    remote = client_at(app, host='192.0.2.1')
    assert 'sprawl_browser_session' not in remote.get('/v3').cookies


def test_profile_portraits_are_served_from_this_client(tmp_path):
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    body = b'RIFFportraitWEBP'

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            return

        def do_GET(self):
            if self.path in {
                '/media/users/profile/portrait/resident.webp',
                '/media/users/profile/portrait/resident~thumb.webp',
                '/media/users/profile/portrait/resident~medium.webp',
            }:
                self.send_response(200)
                self.send_header('Content-Type', 'image/webp')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_error(404)

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    worker = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
    worker.start()
    try:
        config = tmp_path / 'client.toml'
        config.write_text('profile_id = "portrait-test"\n')
        runtime = SimpleNamespace(
            config_path=config,
            get_status=lambda: {'connected': False},
            config=SimpleNamespace(registry_endpoint=f'http://127.0.0.1:{server.server_port}'),
        )
        local = client_at(create_app(config, runtime=runtime))
        page = local.get('/media/users/profile/portrait/resident.webp')
        assert page.status_code == 200
        assert page.content == body
        assert page.headers['content-type'].startswith('image/webp')
        assert local.get('/media/users/profile/portrait/resident~thumb.webp').content == body
        assert local.get('/media/users/profile/portrait/resident~medium.webp').status_code == 200
        assert local.get('/media/users/profile/portrait/resident~other.webp').status_code in {401, 404}
        assert local.get('/media/users/profile/portrait/bad..webp').status_code == 404
        assert local.get('/media/users/profile/portrait/not-a-picture.png').status_code in {401, 404}
    finally:
        server.shutdown()
        worker.join(2)


def test_studio_catalog_covers_resident_checklist():
    catalog = (STUDIO / 'catalog.js').read_text()
    actions = set(re.findall(r"^    (\w+): '", catalog, re.M))
    report = ROOT.parent / 'reports' / 'RESIDENT_COMMAND_TEST_LIST_2026-12-11.md'
    if report.exists():
        names = {'set_local_groups_allowed', 'send_direct_message', 'direct_messages_card'}
        for line in report.read_text().splitlines():
            if line.startswith('| `'):
                names.update(re.findall(r'`(\w+)`', line.split('|')[1]))
            elif line.startswith('`create_network_group`'):
                names.update(re.findall(r'`(\w+)`', line))
        assert names <= actions
    assert len(actions) >= 153
    # Registration uses the wallet gate. Process and package controls need
    # explicit local grants. Private messages remain plugin functionality.
    special = {
        'register_local_identity', 'logout', 'list_rooms', 'room_messages',
        'send_direct_message', 'direct_messages_card', 'plugin_resident_status',
        'start_plugin_resident', 'stop_plugin_resident', 'install_plugin_package',
        'uninstall_plugin', 'recover_plugin',
    }
    assert {n for n in actions if canonical(n) not in RESIDENT_COMMANDS | HUMAN_ACCOUNT_COMMANDS} == special


def test_local_resident_panels(tmp_path):
    from urllib.parse import urlsplit

    import pytest

    playwright = pytest.importorskip("playwright.sync_api")
    config = tmp_path / "client.toml"
    config.write_text('profile_id = "studio-resident-test"\n')
    runtime = SimpleNamespace(config_path=config, get_status=lambda: {"connected": False})
    local = client_at(create_app(config, runtime=runtime))
    session = dict(identity_id="resident", display_name="Tester", participant_id="seat")
    session.update(canonical_name_display_cached="Hester Tester", public_display_name_cached="Hester Example")
    account = dict(logged_in=True, canonical_name="Other Tester", wallets={"pay": "PayAddress"})
    results = dict(
        status=dict(connected=True, session=session, current_room_id="room"),
        search_registry_directory=dict(nodes=[
            dict(node_id="private", public_access_mode="private", display_name="Private"),
            dict(node_id="down", public_access_mode="direct", display_name="Down", online=False),
            dict(node_id="open", public_access_mode="public", display_name="Open",
                 presence=dict(online=True, presence_status="online", metadata=dict(
                     implementation=dict(kind="custom", name="Orchid", version="2.1-rc1"))), profile=dict(description="Live node")),
        ]),
        teleport=dict(room_id="destination"),
        name_control=dict(
            logos=[dict(badge_id="badge", display_name="Crown", group_id="team",
                        members=[dict(identity_id="other", name="Other", granted=0)])],
            last_names=[dict(name_id="name", last_name="Tester")],
            groups=[dict(group_id="team", display_name="Team")],
        ),
    )
    changes = []
    entry_calls = []

    def respond(route):
        request = route.request
        path = urlsplit(request.url).path
        if path == "/agent/command":
            data = request.post_data_json
            if data["command"] == "search_registry_directory" and results.get("registry_down"):
                return route.fulfill(status=503, json={"detail": "Unavailable"})
            if data["command"] == "room_snapshot" and results.get("offline"):
                return route.fulfill(status=503, json={"detail": "Unavailable"})
            name, payload = data["command"], data["payload"]
            if name == "opening_room":
                entry_calls.append(name)
                return route.fulfill(json={"result": {"room_id": "landing", "joined": True}})
            if name == "room_snapshot" and results.get("stale"):
                entry_calls.append(payload["room_id"])
                if payload["room_id"] == "room":
                    return route.fulfill(status=400, json={"detail": "participant_not_connected"})
            if name == "teleport" or (name == "name_control" and payload["operation"] != "list"):
                changes.append(payload)
            return route.fulfill(json={"result": results.get(name, {})})
        if path == "/account/session":
            if results.get("account_down"):
                return route.fulfill(status=503, json={"detail": "Account service unavailable"})
            return route.fulfill(json=account)
        if path == "/room-moderation":
            return route.fulfill(json={"item": {}})
        response = local.request(request.method, path)
        route.fulfill(status=response.status_code, body=response.content,
                      content_type=response.headers.get("content-type", "text/plain"))

    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.set_default_timeout(5000)
        page.route("**/*", respond)
        page.on("dialog", lambda dialog: dialog.accept())
        page.goto("http://127.0.0.1/v3")
        page.evaluate("""() => {
            const schedule = window.setInterval;
            window.setInterval = (fn, ms, ...args) => {
                if (ms === 60000) window.refreshDirectory = fn;
                return schedule(fn, ms, ...args);
            };
        }""")
        page.locator(".topbar-right").get_by_text("Nodes", exact=True).click()
        travel = page.get_by_role("button", name="Travel", exact=True)
        assert travel.first.is_disabled()
        assert travel.nth(1).is_disabled()
        page.get_by_text("Live node", exact=True).wait_for()
        page.get_by_text("Self-reported · Custom · Orchid 2.1-rc1", exact=True).wait_for()
        assert page.get_by_text("Software not reported", exact=True).count() == 2
        summary = page.locator(".resident-directory-summary")
        playwright.expect(summary).to_contain_text("3 listed · 1 online")
        search = page.get_by_role("searchbox", name="Find a node")
        search.fill("LIVE NODE")
        playwright.expect(travel).to_have_count(1)
        assert travel.first.is_enabled()
        search.fill("priv")
        playwright.expect(travel).to_have_count(1)
        assert travel.first.is_disabled()
        search.fill("")
        playwright.expect(travel).to_have_count(3)
        nodes = results["search_registry_directory"]["nodes"]
        nodes[1]["online"] = True
        page.evaluate("window.refreshDirectory()")
        playwright.expect(summary).to_contain_text("3 listed · 2 online")
        results["registry_down"] = True
        page.evaluate("window.refreshDirectory()")
        playwright.expect(summary).to_contain_text("Registry unavailable")
        playwright.expect(travel).to_have_count(0)
        results["registry_down"] = False
        nodes[1]["online"] = False
        page.locator(".resident-directory").get_by_role("button", name="Refresh").click()
        playwright.expect(summary).to_contain_text("3 listed · 1 online")
        page.get_by_role("button", name="Online only").click()
        playwright.expect(travel).to_have_count(1)
        travel.last.click()
        page.get_by_text("Arrived.", exact=False).wait_for()
        page.locator(".topbar-right").get_by_text("Account", exact=True).click()
        panel = page.locator('[data-panel="account"] .resident-list')
        panel.get_by_text("The local login differs from the connected identity.").wait_for()
        playwright.expect(panel).not_to_contain_text("PayAddress")
        panel.get_by_text("Hester Example", exact=True).wait_for()
        panel.get_by_text("Sign in as Hester Tester", exact=True).wait_for()
        account["canonical_name"] = "Hester Tester"
        panel.get_by_role("button", name="Refresh account").click()
        panel.get_by_text("PayAddress").wait_for()
        # Another tab can switch the browser login while Studio is in the background.
        account["canonical_name"] = "Other Tester"
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        panel.get_by_text("The local login differs from the connected identity.").wait_for()
        playwright.expect(panel).not_to_contain_text("PayAddress")
        account["canonical_name"] = "Hester Tester"
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        panel.get_by_text("PayAddress").wait_for()
        page.get_by_role("button", name="Minimize My identity", exact=True).click()
        playwright.expect(panel).to_be_hidden()
        playwright.expect(panel).not_to_contain_text("PayAddress")
        account["canonical_name"] = "Other Tester"
        page.locator(".topbar-right").get_by_text("Account", exact=True).click()
        panel.get_by_text("The local login differs from the connected identity.").wait_for()
        playwright.expect(panel).not_to_contain_text("PayAddress")
        account["canonical_name"] = "Hester Tester"
        results["account_down"] = True
        panel.get_by_role("button", name="Refresh account").click()
        page.get_by_text("Account service unavailable", exact=True).wait_for()
        playwright.expect(panel).not_to_contain_text("PayAddress")
        results["account_down"] = False
        account["logged_in"] = False
        panel.get_by_role("button", name="Refresh account").click()
        panel.get_by_text("No active browser login.").wait_for()
        playwright.expect(panel).not_to_contain_text("PayAddress")
        account["logged_in"] = True
        panel.get_by_role("button", name="Refresh account").click()
        panel.get_by_text("PayAddress").wait_for()
        page.get_by_role("button", name="Logos & surnames", exact=True).click()
        for label in ("Manage members", "Grant", "Attach"):
            page.get_by_role("button", name=label, exact=True).click()
        page.get_by_role("button", name="Manage members", exact=True).wait_for()
        assert changes == [
            {"node_id": "open"},
            {"operation": "grant", "badge_id": "badge", "member_id": "other"},
            {"operation": "attach", "name_id": "name", "group_id": "team"},
        ]
        results["offline"] = True
        place = page.locator("#topbar-place")
        playwright.expect(place).to_have_text("Reconnecting…", timeout=9500)
        results["offline"] = False
        playwright.expect(place).not_to_have_text("Reconnecting…", timeout=9500)
        page.goto("http://127.0.0.1/app#teleport=open")
        page.wait_for_function("!location.hash")
        page.locator(".topbar-right").get_by_text("Nodes", exact=True).wait_for()
        page.wait_for_load_state("networkidle")
        assert changes[3:] == [{"node_id": "open"}]
        assert entry_calls == []  # A temporary outage must not trigger a join.

        # A saved room can outlive the participant after signing back in.
        results["stale"] = True
        results["rooms_overview"] = {"items": [{"room_id": "landing", "title": "Landing"}]}
        page.goto("http://127.0.0.1/v3")
        page.wait_for_load_state("networkidle")
        playwright.expect(place).to_have_text("Landing")
        assert entry_calls[:3] == ["room", "opening_room", "landing"]
        assert entry_calls.count("opening_room") == 1
        browser.close()
