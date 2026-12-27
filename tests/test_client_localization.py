import json
from pathlib import Path
from urllib.parse import urlsplit

import pytest

import sprawl_plugin_locales as loader


WEB = Path(__file__).resolve().parents[1] / "human_client" / "web_v2"


def test_registered_catalog_source(tmp_path, monkeypatch):
    monkeypatch.setattr(loader, "__file__", str(tmp_path / "src" / "module.py"))
    installed = tmp_path / "installed"
    bundled = tmp_path / "human_client" / "plugins" / "locales" / "vehicle"
    profile = installed / "vehicle" / "locales"
    for folder, label in [(bundled, "Built in"), (profile, "Installed")]:
        folder.mkdir(parents=True)
        (folder / "en.json").write_text(json.dumps({
            "vehicle.go": label, "desk.go": "foreign", "vehicle.blank": " "
        }))
    (bundled / "es.json").write_text('{"vehicle.go":"Ir"}')
    (profile / "es.json").symlink_to(bundled / "es.json")
    (profile / "fr.json").write_text("bad json")

    def read(source):
        return loader.load_plugin_locales(
            "vehicle", ["en", "es", "fr"], source=source, installed_dir=installed
        )

    assert read("installed") == {"en": {"vehicle.go": "Installed"}}
    assert read("bundled") == {"en": {"vehicle.go": "Built in"}, "es": {"vehicle.go": "Ir"}}
    assert read("node") == {}


@pytest.fixture
def desk():
    def serve(route):
        path = urlsplit(route.request.url).path
        if path == "/":
            return route.fulfill(content_type="text/html", body="<html></html>")
        if path in ("/profile.js", "/i18n.js", "/catalogs.js"):
            return route.fulfill(path=WEB / path[1:], content_type="text/javascript")
        route.abort()

    with pytest.importorskip("playwright.sync_api").sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(locale="en-US")
        page.route("**/*", serve)
        page.goto("http://desk.test/")
        yield page
        browser.close()


def test_catalogs(desk):
    assert desk.evaluate("""async () => {
        const i = await import('/i18n.js');
        const { catalogs } = await import('/catalogs.js');
        for (const key of Object.keys(catalogs.en)) {
            if (!catalogs.es[key] || i.t(key, {}, 'es-MX') !== catalogs.es[key]) throw Error(key);
        }
        const r = i.resolver({
            en: {'car.label':'Drive', 'car.desc':'Go {speed}', 'desk.fake':'Bad'},
            es: {'car.label':'Conducir', 'car.desc':'Ir {other}'},
            'zh-Hant': {'car.label':'繁體'}, zh: {'car.label':'中文'}
        }, 'car');
        r.requireControl({label:'car.label', description:'car.desc'});
        let rejected = 0;
        for (const value of ['', ' ', 33, undefined]) {
            try {
                i.resolver({en:{a:'A', b:value}}).requireControl({label:'a', description:'b'});
            } catch { rejected++; }
        }
        return [r.t('car.label', {}, 'zh-Hant-TW'), r.t('car.desc',{speed:'<b>'},'es-MX'),
            r.t('desk.fake'), i.direction('ar'), i.direction('es'), rejected,
            i.plural(1), i.number(12), i.date(new Date(2020,0,1),{year:'numeric'})];
    }""") == ["繁體", "Go <b>", "desk.fake", "rtl", "ltr", 4, "one", "12", "2020"]


def test_saved_keymaps(desk):
    assert desk.evaluate("""async () => {
        const p = await import('/profile.js');
        await import('/i18n.js');
        p.useResident('one');
        const changes = [];
        const off = p.subscribe((_, reason) => changes.push(reason));
        let blocked = 0;
        try { p.saveAs(' Default '); } catch { blocked++; }
        try { p.setOverrides('default', []); } catch { blocked++; }
        const id = p.saveAs(' Travel ');
        const finish = p.beginCapture(id);
        try { p.selectSet('default'); } catch { blocked++; }
        p.setOverrides(id, [
            {pluginId:null,action:'walk.forward',primary:{code:'KeyT'},alternate:null},
            {pluginId:'car',action:'car.go',primary:{code:'KeyG', modifiers:['Shift']}}
        ]);
        finish();
        const other = p.saveAs('Other');
        p.renameSet(other, 'Copy');
        p.setOverrides(other, []);
        p.deleteSet(other);
        const fallback = p.snapshot().activeId;
        p.selectSet(id);
        p.setLanguage('es-MX');
        off();
        p.useResident('two');
        return [blocked, changes, fallback, p.snapshot().sets.length, document.documentElement.lang];
    }""") == [3, ["switch", "bindings", "switch", "rename", "bindings", "switch",
                  "switch", "language"], "default", 1, "en-US"]
    desk.reload()
    assert desk.evaluate("""async () => {
        const p = await import('/profile.js');
        const i = await import('/i18n.js');
        p.useResident('one');
        const s = p.snapshot();
        const active = s.sets.find(x => x.id === s.activeId);
        const result = [active.name, active.overrides[0].primary.code,
            active.overrides[0].alternate, 'alternate' in active.overrides[1],
            i.t('walk.forward.label'), document.documentElement.lang];
        localStorage.setItem('cyberspace.settings.v1.two', JSON.stringify({...s,activeId:'missing'}));
        p.useResident('two');
        return [...result, p.snapshot().activeId];
    }""") == ["Travel", "KeyT", None, False, "Avanzar", "es-MX", "default"]
