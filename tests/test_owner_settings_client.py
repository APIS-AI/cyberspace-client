import pytest
from test_sprawl_wallet_login import _app, _allow_surname, generate_wallet
from sprawl_local_auth import HUMAN_COOKIE


def test_bound_cookie(tmp_path, monkeypatch):
    import sprawl_client_update as updates
    from client_test_support import client_at
    monkeypatch.setattr(updates, "ROOT", tmp_path)
    (tmp_path / ".git").mkdir()
    app, runtime = _app(tmp_path)
    _allow_surname(runtime)
    address = generate_wallet()["address"]
    runtime.complete_wallet_login.return_value = dict(phase="done", canonical_name="Ada Lovelace", address=address)
    session = dict(display_name="Ada Lovelace", identity_kind="human", local_session_id="one",
                   node_url="https://node.test", login_id="login-1", session_token="secret")
    runtime._local_active_session.return_value = session
    runtime._relay_transport_enabled.return_value = False
    runtime._request.return_value = {"item":{"mode":"manual","pending":False}}
    url = "/node/owner/settings"
    with client_at(app, base_url="http://localhost") as client:
        assert client.get(url).status_code in (401,403)
        result = client.post("/account/wallet/browser/finish",json=dict(
            first_name="Ada", surname="Lovelace", public_key=address,
            signature="login-signature", login_id="login-1"))
        assert HUMAN_COOKIE in result.cookies
        assert client.get(url).json() == {"mode":"manual","pending":False}
        assert client.post(url,json={"action":"update"}).status_code == 403
        assert client.post(url,json={"action":"update"},headers={"Origin":"http://localhost"}).status_code == 200
        local = "/client/owner/settings"
        assert client.get(local).status_code == 403
        with updates.locked_policy() as state:
            state["owner"] = "wrong"
        assert client.get(local).status_code == 403
        with updates.locked_policy() as state:
            state["owner"] = client.get("/account/session").json()["account_id"]
        assert client.get(local).json() == {"mode": "manual", "pending": False}
        assert client.post(local, json={"action": "update"}).status_code == 403
        headers = {"Origin": "http://localhost"}
        assert client.post(local, headers=headers, json={"action": "maintenance"}).status_code == 400
        assert client.post(local, headers=headers, json={"action": "update"}).json()["pending"]
        assert updates.settings()["pending"]
        session["local_session_id"] = "other"
        assert client.get(url).status_code == 403
        assert runtime._request.call_count == 2


@pytest.mark.parametrize("route,entry", [("/v1", "/desk/desk.js"), ("/v2/", "/v2/app.js")])
def test_owner_controls(tmp_path, route, entry):
    from pathlib import Path
    import subprocess
    import shutil
    from client_test_support import client_at

    playwright = pytest.importorskip("playwright.sync_api")
    app, _ = _app(tmp_path)
    client = client_at(app)
    module = "/desk/modules/owner_settings.js"
    script = client.get(entry).text
    assert module in script
    source = client.get(module)
    assert source.status_code == 200
    if shutil.which("node"):
        subprocess.run(["node", "--input-type=module", "--check"], input=script.encode(), check=True)
    with playwright.sync_playwright() as pw:
        if not Path(pw.chromium.executable_path).exists():
            pytest.skip("Chromium unavailable")
        browser = pw.chromium.launch()
        page = browser.new_page()
        page.set_default_timeout(3000)
        page.evaluate("""html => {
            const desk = new DOMParser().parseFromString(html, 'text/html').getElementById('desk');
            desk.classList.remove('hidden');
            document.body.replaceChildren(desk);
        }""", client.get(route).text)
        page.add_script_tag(content="""
        let allowed = false;
        window.fetch = async (url, opts) => {
          window.lastUrl = url;
          const action = opts.body && JSON.parse(opts.body).action;
          return {ok: allowed, json: async () => ({
            mode: action === 'automatic' ? 'automatic' : 'manual', pending: action === 'update'
          })};
        };
        """)
        page.evaluate("""async source => {
            const url = URL.createObjectURL(new Blob([source], {type: 'text/javascript'}));
            Object.assign(window, await import(url));
            URL.revokeObjectURL(url);
        }""", source.text)
        page.evaluate("refreshOwnerSettings()")
        assert not page.locator("[data-owner-settings]").count()
        page.evaluate("allowed=true; refreshOwnerSettings()")
        page.get_by_text("Node owner settings").click()
        page.get_by_text("Update", exact=True).click()
        playwright.expect(page.get_by_role("status")).to_contain_text("queued")
        page.locator("select").select_option("automatic")
        playwright.expect(page.get_by_text("Update", exact=True)).to_be_disabled()
        page.evaluate("allowed=false; refreshOwnerSettings()")
        assert not page.locator("[data-owner-settings]").count()
        page.evaluate("allowed=true; refreshOwnerSettings()")
        page.get_by_text("Node owner settings").click()
        page.get_by_text("Close", exact=True).click()
        page.get_by_text("Client owner settings").click()
        page.get_by_text("Update", exact=True).click()
        playwright.expect(page.get_by_role("status")).to_contain_text("queued")
        assert page.evaluate("lastUrl") == "/client/owner/settings"
        page.locator("select").select_option("automatic")
        playwright.expect(page.get_by_text("Update", exact=True)).to_be_disabled()
        page.evaluate("clearOwnerSettings()")
        assert not page.locator("[data-owner-settings]").count()
        browser.close()
