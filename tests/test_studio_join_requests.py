from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest

from client_test_support import client_at
from sprawl_local_auth import HUMAN_COOKIE
from sprawl_light_client_api import create_app


def test_review_join_requests(tmp_path):
    playwright = pytest.importorskip("playwright.sync_api")
    config = tmp_path / "client.toml"
    config.write_text('profile_id = "join-review"\n')
    calls = []
    rows = [dict(room_id="room", identity_id="guest", join_request_id="one", request_state="pending"),
            dict(room_id="room", identity_id="old", join_request_id="two", request_state="allowed")]

    def decide(action, **kwargs):
        calls.append((action, kwargs["room_id"], kwargs["join_request_id"]))
        rows[0]["request_state"] = "allowed" if action == "allow" else "denied"
        return rows[0]

    runtime = SimpleNamespace(
        config_path=config, get_status=lambda: {"connected": False},
        list_room_join_requests=lambda room: rows,
        allow_room_join_request=lambda **kw: decide("allow", **kw),
        deny_room_join_request=lambda **kw: decide("deny", **kw),
    )
    app = create_app(config, runtime=runtime)
    app.state.human_accounts.account_for_token = lambda token: (
        dict(canonical_name="Tester", account_id="test") if token == "login" else None)
    local = client_at(app)
    path = "/rooms/room/join_requests"
    local.get("/v3")
    assert local.get(path).status_code == 401
    local.cookies.set(HUMAN_COOKIE, "login")
    assert local.post(path + "/one/allow", json={}, headers={"Origin": "https://other.invalid"}).status_code == 403

    def respond(route):
        req = route.request
        url = urlsplit(req.url).path
        if url == "/fixture":
            return route.fulfill(content_type="text/html", body="<main></main>")
        response = local.request(req.method, url, content=req.post_data)
        route.fulfill(status=response.status_code, body=response.content,
                      content_type=response.headers.get("content-type", "text/plain"))

    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        page.set_default_timeout(4000)
        page.route("**/*", respond)
        page.goto("http://127.0.0.1/fixture")
        page.evaluate("""async () => {
            const mod = await import('/desk/modules/moderation.js');
            window.ctx = {state:{roomId:'room'}, moderation:()=>({kick:false}), refreshPlace:async()=>{}};
            window.panel = mod.mount(document.querySelector('main'), ctx);
        }""")
        approve = page.get_by_role("button", name="Approve", exact=True)
        deny = page.get_by_role("button", name="Deny", exact=True)
        approve.wait_for()
        assert deny.count() == 0 and page.get_by_text("old").count() == 0
        approve.click()
        page.get_by_text("Approved. No pending requests.").wait_for()
        rows[0].update(join_request_id="three", request_state="pending")
        page.evaluate("ctx.moderation=()=>({kick:true}); panel.refresh()")
        deny.click()
        page.get_by_text("Denied. No pending requests.").wait_for()
        assert calls == [("allow", "room", "one"), ("deny", "room", "three")]
        rows[0].update(join_request_id="four", request_state="pending")
        page.get_by_text("Refresh requests").click()
        approve.wait_for()
        rows.clear()
        page.route("**/four/allow", lambda route: route.fulfill(status=409, json={"detail":"Already decided"}))
        approve.click()
        page.get_by_text("Already decided No pending requests.", exact=False).wait_for()
        assert approve.count() == 0
        browser.close()
