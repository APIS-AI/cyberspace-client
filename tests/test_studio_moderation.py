from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest

from client_test_support import client_at
from sprawl_local_auth import HUMAN_COOKIE
from sprawl_light_client_api import create_app
from sprawl_light_client_runtime import SprawlLightClientRuntime


@pytest.fixture
def studio(tmp_path):
    config = tmp_path / "client.toml"
    config.write_text('profile_id = "studio-mod-test"\n')
    session = dict(identity_id="me", participant_id="seat")
    rights = dict(mute=True, freeze=True, kick=True, ban=True)
    viewer = dict(current_room_id="room", viewer_identity_id="me",
                  viewer_participant_id="seat", room_moderation=rights)
    calls = []
    runtime = SimpleNamespace(
        config_path=config, get_status=lambda: {"connected": False},
        room_moderation=lambda: viewer,
        delete_room_message=lambda room, message: calls.append((room, message)),
    )
    app = create_app(config, runtime=runtime)
    app.state.human_accounts.account_for_token = lambda token: (
        dict(canonical_name="Test", account_id="test") if token == "test-login" else None)
    return client_at(app), calls, session, rights


def test_moderation_browser_auth(studio):
    local, calls, _, rights = studio
    path = "/rooms/room/messages/msg/delete"
    assert local.post(path).status_code in (401, 403)
    assert local.get("/room-moderation").status_code in (401, 403)
    local.get("/v3")
    assert local.post(path).status_code == 401
    local.cookies.set(HUMAN_COOKIE, "test-login")
    assert local.get("/room-moderation").json()["item"]["room_moderation"] == rights
    assert local.post(path, headers={"Origin": "https://other.invalid"}).status_code == 403
    assert not calls
    assert local.post(path).json() == {"ok": True}
    assert calls == [("room", "msg")]


def test_delete_uses_local_session():
    calls = []
    runtime = SimpleNamespace(
        _require_session=lambda: dict(identity_id="viewer", participant_id="seat"),
        _auth_proof=lambda session: "proof",
        _request=lambda *args: calls.append(args) or {"ok": True},
    )
    SprawlLightClientRuntime.delete_room_message(runtime, "room", "msg")
    assert calls == [("POST", "/rooms/room/messages/msg/delete",
                      dict(identity_id="viewer", participant_id="seat", auth_proof="proof"))]


def test_studio_moderation_browser(studio):
    playwright = pytest.importorskip("playwright.sync_api")
    local, calls, session, rights = studio
    local.cookies.set(HUMAN_COOKIE, "test-login")
    other = dict(identity_id="other", participant_id="guest", display_name="Guest", portrait_url="/guest.webp")
    session["display_name"] = "Test Tester"
    peer = dict(identity_id="peer", participant_id="peer-seat", display_name="Kimmy APIS")
    snapshot = dict(participants=[other, peer, session], policies=[])
    chat = dict(message_id="msg", message_kind="chat", body="Example",
                sender_display_name="Guest", sender_identity_id="other")
    results = dict(status=dict(connected=True, session=session, current_room_id="room"),
                   room_snapshot=snapshot, audible=dict(items=[chat]))
    commands = []
    failures = [True]
    import base64
    from io import BytesIO
    from PIL import Image
    data = BytesIO()
    Image.new("RGB", (48, 24), "green").save(data, "WEBP")
    encoded = base64.b64encode(data.getvalue()).decode()
    full_data = BytesIO()
    Image.new("RGB", (1280, 960), "green").save(full_data, "WEBP")
    full_encoded = base64.b64encode(full_data.getvalue()).decode()
    uploads, sizes, settings = [], [], []

    def respond(route):
        req = route.request
        path = urlsplit(req.url).path
        base = "/media/users/profile/portrait/other"
        if path in ("/guest.webp", base + "~medium.webp", base + ".webp"):
            from io import BytesIO
            from PIL import Image

            data = BytesIO()
            size = (512, 512) if path == base + ".webp" else (64, 64)
            Image.new("RGB", size, "red").save(
                data, "WEBP", save_all=True, duration=250, loop=0,
                append_images=[Image.new("RGB", size, "blue")])
            return route.fulfill(content_type="image/webp", body=data.getvalue())
        if path == "/missing.webp":
            return route.fulfill(status=404)
        if path == "/agent/command":
            data = req.post_data_json
            name, payload = data["command"], data["payload"]
            if name == "scene" and payload.get("card") == "participants":
                return route.fulfill(json={"result": dict(card="participants", items=[
                    dict(peer, status="A long status that needs plenty of space " * 3)
                ])})
            if name == "audible" and payload.get("image_message_id") == "msg":
                sizes.append(payload["image_size"])
                return route.fulfill(json={"result": {"items": [dict(message_id="msg", image_base64=full_encoded if sizes[-1] == "full" else encoded)]}})
            if name == "report_chat_image":
                assert payload == {"image_message_id": "msg"}
                return route.fulfill(json={"result": {"reported": True}})
            if name in ("chat_policy", "set_chat_images"):
                if name == "set_chat_images":
                    settings.append(payload)
                return route.fulfill(json={"result": {"node": dict(
                    image_storage=dict(count=2, used_bytes=524288, quota_bytes=1048576,
                                       retention_days=7, reported_images=1),
                    can_set_images=True, images_enabled=payload.get("enabled", True))}})
            if name == "set_subscription":
                settings.append(payload)
            if name == "send_room_message":
                uploads.append(payload)
                return route.fulfill(json={"result": {"message_id": "out"}})
            if name == "registry_identity":
                asked = payload["identity_id"]
                if asked == "me":
                    return route.fulfill(json={"result": {"item": dict(
                        identity_id="me",
                        canonical_name_display="Test Tester",
                        authoritative_display_name="Test Tester",
                        public_display_name="Test Tester",
                        default_last_name="Tester",
                    )}})
                assert asked == "other"
                base = "/media/users/profile/portrait/other"
                image = dict(url=base + ".webp", variants={"medium": {"url": base + "~medium.webp"}})
                return route.fulfill(json={"result": {"item": dict(identity_id="other",
                    canonical_name_display="Guest Tester", profile={"image": image})}})
            if name == "set_room_policy_rule":
                commands.append(payload)
                snapshot["policies"] = [payload] if payload["access_mode"] == "deny" else []
            if name == "kick_room_participant":
                commands.append(payload)
            if name == "ban_room_identity":
                snapshot.update(participants=[session], policies=[dict(
                    target_kind="identity", target_ref=payload["target_identity_id"],
                    action_key="join", access_mode="deny")])
            return route.fulfill(json={"result": results.get(name, {})})
        if path.endswith("/delete") and failures:
            failures.pop()
            return route.fulfill(status=403, json={"detail": "Denied"})
        if path in ("/node/owner/settings", "/client/owner/settings"):
            return route.fulfill(status=403, json={"detail": "Not an owner"})
        if path == "/account/session":
            return route.fulfill(json={"logged_in": bool(local.cookies.get(HUMAN_COOKIE))})
        if path == "/account/wallet/saved":
            return route.fulfill(json={"items": [dict(canonical_name="Other Tester"),
                                                 dict(canonical_name="Test Tester", selected=True)]})
        if path == "/account/wallet/saved/login":
            assert req.post_data_json == dict(first_name="Test", surname="Tester", key_password="test-password")
            local.cookies.set(HUMAN_COOKIE, "test-login")
            return route.fulfill(json={"canonical_name": "Test Tester"})
        response = local.request(req.method, path)
        route.fulfill(status=response.status_code, body=response.content,
                      content_type=response.headers.get("content-type", "text/plain"))

    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1600, "height": 960})
        page.set_default_timeout(6000)
        page.route("**/*", respond)
        page.on("dialog", lambda dialog: dialog.accept())
        page.goto("http://127.0.0.1/v3")

        def click(label):
            page.get_by_role("button", name=label, exact=True).click()

        page.wait_for_function("document.querySelector('button.person img')?.naturalWidth === 64", timeout=6000)
        portrait = page.locator("button.person img").first
        first_frame = portrait.screenshot()
        for _ in range(12):
            page.wait_for_timeout(70)
            if portrait.screenshot() != first_frame:
                break
        else:
            raise AssertionError("WebP portrait did not animate")
        assert page.locator("button.person img").first.evaluate("img => img.width") == 32
        labels = page.locator(".room-row .person-name")
        playwright.expect(labels).to_have_text(["Test Tester", "Guest", "Kimmy APIS"])
        assert page.locator(".room-row").filter(has_text="Test Tester").locator(".resident-controls").count() == 0
        status = page.locator(".person-status").filter(has_text="A long status")
        status.wait_for()
        assert status.evaluate("""line => {
            const name = line.previousElementSibling;
            const range = document.createRange();
            range.selectNodeContents(name);
            line.closest('.room-row').style.width = '210px';
            return getComputedStyle(line.parentElement).overflowY === 'visible' &&
                line.scrollHeight <= line.clientHeight &&
                range.getClientRects().length === 1 &&
                line.getBoundingClientRect().top >= name.getBoundingClientRect().bottom &&
                line.clientHeight > name.clientHeight;
        }""")
        # A stale subscription header initially delivers just the caption.
        caption = page.locator(".chat-msg p").filter(has_text="Example")
        caption.wait_for()
        assert sizes == []
        chat["has_image"] = True
        zoom_image = page.get_by_role("button", name="View full-size image from Guest")
        zoom_image.wait_for(timeout=10000)
        assert caption.count() == 1
        assert zoom_image.locator("img").evaluate("async img => { await img.decode(); return img.naturalWidth }") == 48
        assert sizes == ["thumb"]
        zoom_image.click()
        page.wait_for_function("document.querySelector('dialog img')?.naturalWidth === 1280")
        assert page.locator("dialog img").evaluate("img => img.height") <= 720
        click("Actual size")
        assert page.locator("dialog img").evaluate("img => img.height") == 960
        click("Fit to window")
        page.keyboard.press("Escape")
        assert sizes == ["thumb", "full"]
        page.get_by_text("2 images · 0.50 / 1 MiB · 7 days · 1 flagged").wait_for()
        click("Report image")
        page.get_by_text("Image reported").wait_for()
        images = page.get_by_role("checkbox", name="Show chat images")
        assert images.is_checked()
        images.uncheck()
        zoom_image.wait_for(state="detached")
        assert settings[-1] == dict(feature_channel="chat_images", enabled=False)
        images.check()
        zoom_image.wait_for()
        manage = page.get_by_role("checkbox", name="Allow images on this node")
        manage.uncheck()
        zoom_image.wait_for(state="detached")
        assert settings[-1] == dict(enabled=False)
        assert page.get_by_role("button", name="Attach image").is_disabled()
        manage.check()
        zoom_image.wait_for()
        composer = page.locator(".chat-composer textarea")
        for event in ("paste", "drop"):
            composer.evaluate("""(el, [kind, data]) => {
              const files = new DataTransfer();
              files.items.add(new File([Uint8Array.from(atob(data), c => c.charCodeAt(0))],
                  'test.webp', {type:'image/webp'}));
              el.dispatchEvent(kind === 'paste'
                ? new ClipboardEvent(kind, {clipboardData:files, bubbles:true})
                : new DragEvent(kind, {dataTransfer:files, bubbles:true}));
            }""", [event, encoded])
            page.locator(".chat-composer img").wait_for()
            if event == "paste":
                click("Remove image")
        composer.press("Enter")
        page.locator(".chat-composer img").wait_for(state="detached")
        assert uploads[0]["image_base64"] == encoded and uploads[0]["body"] == ""
        click("Freeze Guest")
        click("Unfreeze Guest")
        click("Mute Guest")
        click("Unmute Guest")
        assert [(p["action_key"], p["access_mode"]) for p in commands] == [
            ("move", "deny"), ("move", "inherit"), ("speak", "deny"), ("speak", "inherit")]
        click("Kick Guest")
        click("Ban Guest")
        assert commands[-1]["target_participant_id"] == "guest"
        click("Unban other")
        assert commands[-1]["action_key"] == "join"
        click("Delete message from Guest")
        page.get_by_text("Denied", exact=True).wait_for()
        click("Delete message from Guest")
        page.locator(".chat-msg").wait_for(state="detached")
        assert calls == [("room", "msg")]
        rights.clear()
        other["portrait_url"] = "/missing.webp"
        snapshot["participants"] = [other]
        page.reload()
        page.locator(".chat-msg").wait_for()
        playwright.expect(labels).to_have_text(["Test Tester", "Guest"])
        page.locator("button.person").first.wait_for()
        page.locator("button.person img").wait_for(state="detached")
        assert page.locator(".resident-controls, .delete-message").count() == 0
        page.locator(".chat-msg").get_by_role("button", name="Open the profile for Guest").click()
        page.get_by_text("Guest Tester", exact=False).first.wait_for()
        page.wait_for_function("""document.querySelector('img.portrait[src$="other~medium.webp"]')?.naturalWidth === 64""")
        zoom = page.get_by_role("button", name="View full-size portrait", exact=False)
        zoom.click(timeout=4000)
        full = page.locator('dialog img[src$="/media/users/profile/portrait/other.webp"]')
        full.wait_for(timeout=4000)
        assert full.evaluate("async img => { await img.decode(); return img.naturalWidth }") == 512
        frame = full.screenshot()
        for _ in range(12):
            page.wait_for_timeout(70)
            if full.screenshot() != frame:
                break
        else:
            raise AssertionError("Full-size WebP did not animate")
        page.keyboard.press("Escape")
        full.wait_for(state="detached")
        assert zoom.evaluate("el => el === document.activeElement")
        local.cookies.clear()
        page.reload()
        page.get_by_text("The browser session expired. Reload to reconnect.").wait_for()
        assert page.locator(".resident-controls, .delete-message").count() == 0

        # Returning after sign-out must authenticate the saved wallet before connecting.
        results["connect"] = dict(results["status"], session=dict(session, display_name="Test Tester"))
        results["status"] = dict(ok=True, connected=False, config_path="client.toml")
        rights["freeze"] = True
        page.reload()
        playwright.expect(page.locator("#returning-name")).to_have_text("Test Tester")
        page.locator("#returning-password").fill("test-password")
        click("Enter Cyberspace")
        page.get_by_text("Connected as Test Tester", exact=True).wait_for()
        page.get_by_role("button", name="Freeze Guest").wait_for()
        browser.close()


def test_group_permissions_stack(studio):
    playwright = pytest.importorskip("playwright.sync_api")
    local = studio[0]

    def respond(route):
        response = local.get(urlsplit(route.request.url).path)
        route.fulfill(status=response.status_code, body=response.content,
                      content_type=response.headers.get("content-type", "text/plain"))

    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        page.route("**/*", respond)
        page.route("**/groups-test", lambda route: route.fulfill(
            content_type="text/html",
            body='<link rel="stylesheet" href="/v2/v2.css">'
                 '<link rel="stylesheet" href="/v2/studio/studio.css"><main></main>',
        ))
        page.goto("http://127.0.0.1/groups-test")
        page.evaluate("""async () => {
            const groups = await import('/desk/modules/groups.js');
            const ctx = {
                state: {session: {identity_id: 'me'}},
                command: async () => ({count: 1, groups: [
                    {group_id: 'g', display_name: 'Garden', owner_identity_id: 'me'}
                ]})
            };
            await groups.sync(ctx);
            groups.mount(document.querySelector('main'), ctx);
        }""")
        for width in (260, 800):
            page.locator("main").evaluate("(el, w) => el.style.width = w + 'px'", width)
            rows = page.locator(".permits > label").evaluate_all(
                "labels => labels.map(label => label.getBoundingClientRect().toJSON())")
            assert len(rows) > 1
            assert all(a["bottom"] <= b["top"] for a, b in zip(rows, rows[1:]))
            assert all(row["width"] <= width for row in rows)
        browser.close()
