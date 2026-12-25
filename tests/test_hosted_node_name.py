from pathlib import Path

import pytest


WALLET_STUB = """
export const returnToLogin=()=>{}, approve=async()=>({}),
  nodeRequest=async()=>new Promise(()=>{}), unlocked=()=>false, remembered=()=>false,
  unlockSession=()=>{}, lockWallet=()=>{};
"""


def _open_desk(page, human):
    page.route("https://studio.test/desk/modules/*", lambda route: route.fulfill(
        content_type="text/javascript", path=human / "web/modules" / route.request.url.split("/")[-1]))
    page.route("https://studio.test/node.js", lambda route: route.fulfill(
        content_type="text/javascript", path=human / "hosted/node.js"))
    page.route("https://studio.test/wallet.js", lambda route: route.fulfill(
        content_type="text/javascript", body=WALLET_STUB))
    page.goto("https://studio.test/")


@pytest.mark.parametrize(
    "body_attr,expected",
    [
        ("", "Node"),
        (' data-node-name="Atlas"', "Atlas"),
    ],
)
def test_hosted_node_name_defaults_and_reads_body_attribute(body_attr, expected):
    pw = pytest.importorskip("playwright.sync_api")
    human = Path(__file__).resolve().parents[1] / "human_client"
    with pw.sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        page.set_default_timeout(3500)
        page.route("https://studio.test/", lambda route: route.fulfill(
            content_type="text/html",
            body=f"<body{body_attr}><main></main><div id='topbar-place'></div>"
                 f"<button id='btn-leave'></button></body>"))
        _open_desk(page, human)
        titles = page.evaluate("""async () => {
            const {mountNode} = await import('/node.js');
            const panels = {};
            mountNode({register: p => panels[p.id] = p}, {identity_id: 'owner'}, () => {});
            return {people: panels.people.title, chat: panels.chat.title};
        }""")
        assert titles == {
            "people": f"People on {expected}",
            "chat": f"Public · {expected}",
        }
        browser.close()


def test_hosted_desk_uses_neutral_group_labels():
    pw = pytest.importorskip("playwright.sync_api")
    human = Path(__file__).resolve().parents[1] / "human_client"
    with pw.sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        page.set_default_timeout(3500)
        page.route("https://studio.test/", lambda route: route.fulfill(
            content_type="text/html",
            body="<body data-node-name='Atlas'><main></main><div id='topbar-place'></div>"
                 "<button id='btn-leave'></button></body>"))
        _open_desk(page, human)
        labels = page.evaluate("""async () => {
            const {mountNode} = await import('/node.js');
            const panels = {};
            const host = document.querySelector('main');
            const wm = {register: p => panels[p.id] = p, openPanel: id => panels[id].mount(host)};
            mountNode(wm, {identity_id: 'owner'}, () => {});
            const btn = document.getElementById('btn-leave').previousElementSibling;
            const label = btn ? btn.textContent : null;
            btn.click();
            return {
                label,
                small: host.querySelector('small').textContent,
                heading: host.querySelector('h2').textContent,
                html: host.innerHTML,
            };
        }""")
        assert labels["label"] == "Groups"
        assert labels["small"] == "Network group"
        assert labels["heading"] == "Atlas"
        assert "TESTNET" not in labels["html"]
        assert ">APIS<" not in labels["html"]
        browser.close()
