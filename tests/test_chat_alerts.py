from pathlib import Path

import pytest


def test_chat_alerts_browser():
    playwright = pytest.importorskip("playwright.sync_api")
    module = Path(__file__).resolve().parents[1] / "human_client/web/modules/chat-alerts.js"
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        page.route("https://studio.test/", lambda route: route.fulfill(
            content_type="text/html", body="<title>Studio</title><div id='feed' hidden></div>"))
        page.route("https://studio.test/alerts.js", lambda route: route.fulfill(
            content_type="text/javascript", path=module))
        page.goto("https://studio.test/")
        page.evaluate("""async () => {
          const {chatAlerts, pollChat} = await import('/alerts.js');
          window.rings = 0;
          window.AudioContext = class {
            state = 'running';
            createOscillator() {
              return {frequency:{}, connect:g=>g, start:()=>rings++, stop(){}};
            }
            createGain() {
              return {gain:{setValueAtTime(){}, exponentialRampToValueAtTime(){}}, connect(){}};
            }
          };
          document.body.append(chatAlerts(feed));
          window.post = (id, body='@Ada!', sender='other', room='here') =>
            pollChat([{message_id:id, body, profile_id:sender}], room, 'me', '👑 Ada Lovelace');
          post(1);
        }""")
        sound = page.get_by_label("Mention sound")
        assert not sound.is_checked()
        assert page.title() == "Studio"
        sound.check()
        page.evaluate("""() => {
          post(1); post(2, '@Ada!', 'me'); post(3, 'a@ada.com @Adam');
          post(4, 'Hi @ADA Lovelace!'); post(4);
        }""")
        assert page.title() == "(2 unread · 1 @) Studio"
        assert page.evaluate("rings") == 1
        page.evaluate("feed.hidden = false")
        page.wait_for_function("document.title === 'Studio'", timeout=2000)
        sound.uncheck()
        page.evaluate("feed.hidden = true; post(5)")
        assert page.title() == "(1 unread · 1 @) Studio"
        assert page.evaluate("rings") == 1
        page.evaluate("post(6, '@Ada', 'other', 'elsewhere')")
        assert page.title() == "Studio"
        browser.close()
