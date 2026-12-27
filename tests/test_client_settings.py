import json
from pathlib import Path
from urllib.parse import urlsplit

import pytest

WEB = Path(__file__).resolve().parents[1] / "human_client" / "web_v2"


@pytest.fixture
def desk():
    def serve(route):
        path = urlsplit(route.request.url).path
        name = path.rsplit("/", 1)[-1]
        if path == "/":
            return route.fulfill(content_type="text/html", body="<html></html>")
        if name in ("profile.js", "i18n.js", "catalogs.js", "controls.js", "settings.js"):
            return route.fulfill(path=WEB / name, content_type="text/javascript")
        route.abort()

    with pytest.importorskip("playwright.sync_api").sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(locale="en-US")
        page.route("**/*", serve)
        page.goto("http://desk.test/")
        yield page
        browser.close()


def test_settings_rules(desk):
    assert desk.evaluate("""async () => {
        const s = await import('/v2/settings.js');
        const c = await import('/v2/controls.js');
        const p = await import('/v2/profile.js');
        p.useResident('settings-qa');
        const reserved = ['Escape','Tab','KeyW','KeyK','Tab','F4','KeyI','KeyT'].map((code, i) => {
            const modifiers = [[],[],['Control'],['Meta'],['Alt'],['Alt'],['Control','Shift'],[]][i];
            return c.isReservedBinding({code, modifiers});
        });
        const names = [
            s.validateName('  ', [{name:'Default'}]),
            s.validateName('x'.repeat(65), []),
            s.validateName(' Travel ', [{name:'travel'}]),
            s.validateName('Left hand', [{name:'Default'}]),
        ];
        const id = p.saveAs('Left hand');
        let entries = s.effectiveEntries(p.snapshot());
        const turn = s.findConflicts(entries, {action:'walk.forward', context:'walking', binding:{code:'KeyQ', modifiers:[]}});
        const drive = s.findConflicts(entries, {action:'vehicle.go', context:'driving', binding:{code:'KeyW', modifiers:[]}});
        const rows = s.replaceHostRow([], 'walk.forward', {code:'KeyT', modifiers:[]}, {code:'ArrowUp', modifiers:[]});
        p.setOverrides(id, rows);
        p.selectSet('default');
        const onDefault = p.snapshot();
        p.selectSet(id);
        const travel = p.snapshot().sets.find(set => set.id === id);
        const forward = travel.overrides.find(row => row.action === 'walk.forward');
        const host = document.createElement('div');
        document.body.append(host);
        const language = s.mountLanguage(host);
        const options = [...host.querySelectorAll('option')].map(option => option.value);
        language.destroy();
        host.replaceChildren();
        p.selectSet('default');
        const controls = s.mountControls(host);
        const primary = [...host.querySelectorAll('button')].find(button => button.textContent.startsWith('Primary'));
        const before = p.snapshot().sets.length;
        host.querySelector('button').click();
        controls.destroy();
        return {
            reserved, names,
            overlap: [s.contextsOverlap('walking','perspective'), s.contextsOverlap('walking','driving'), s.contextsOverlap('desk','walking')],
            turn: turn.map(item => item.action),
            drive: drive.length,
            row: rows[0],
            onDefault: [onDefault.activeId, onDefault.sets.find(set => set.id === 'default').overrides.length],
            kept: [forward.primary.code, Object.hasOwn(forward, 'alternate')],
            options, primaryDisabled: primary.disabled, sets: [before, p.snapshot().sets.length],
            blank: host.textContent.includes('Enter a name'),
        };
    }""") == {
        "reserved": ["reserved", "reserved", "reserved", "reserved", "reserved", "reserved", "reserved", ""],
        "names": ["blank", "long", "taken", ""],
        "overlap": [True, False, True],
        "turn": ["camera.turn_left"],
        "drive": 0,
        "row": {"pluginId": None, "action": "walk.forward", "primary": {"code": "KeyT", "modifiers": []}},
        "onDefault": ["default", 0],
        "kept": ["KeyT", False],
        "options": ["system", "en", "es"],
        "primaryDisabled": True,
        "sets": [2, 2],
        "blank": True,
    }


def test_confirm_keeps_its_target(desk):
    assert desk.evaluate("""async () => {
        const s = await import('/v2/settings.js');
        const p = await import('/v2/profile.js');
        p.useResident('confirm-qa');
        const alpha = p.saveAs('Alpha');
        const beta = p.saveAs('Beta');
        p.selectSet(alpha);
        const host = document.createElement('div');
        document.body.append(host);
        const controls = s.mountControls(host);
        const click = (label) => [...host.querySelectorAll('button')].find((button) => button.textContent === label).click();
        click('Delete');
        const pickerLocked = host.querySelector('select').disabled;
        p.selectSet(beta);
        click('Confirm');
        const afterDelete = p.snapshot();
        const left = p.saveAs('Left hand');
        const rename = [...host.querySelectorAll('input')].find((input) => input.value === 'Left hand');
        rename.value = 'Left: hand';
        click('Rename');
        click('Confirm');
        const renamed = p.snapshot().sets.find((set) => set.id === left);
        click('Delete');
        controls.destroy();
        host.replaceChildren();
        s.mountControls(host);
        return {
            pickerLocked,
            names: afterDelete.sets.map((set) => set.name),
            keptBeta: afterDelete.activeId === beta && afterDelete.sets.some((set) => set.id === beta),
            renamed: renamed && renamed.name,
            stale: [...host.querySelectorAll('button')].some((button) => button.textContent === 'Confirm'),
        };
    }""") == {
        "pickerLocked": True,
        "names": ["Default", "Beta"],
        "keptBeta": True,
        "renamed": "Left: hand",
        "stale": False,
    }


def test_settings_uses_the_shared_reserved_check():
    text = (WEB / "settings.js").read_text(encoding="utf-8")
    assert "import { isReservedBinding } from '/v2/controls.js';" in text
    assert "function reservedBinding" not in text
    assert "const BARE" not in text
    assert "const CTRL" not in text
    assert "const CTRL_SHIFT" not in text


def test_capture_rejects_tab_with_any_modifier(desk):
    assert desk.evaluate("""async () => {
        const s = await import('/v2/settings.js');
        const c = await import('/v2/controls.js');
        const p = await import('/v2/profile.js');
        p.useResident('capture-parity');
        const id = p.saveAs('Left hand');
        p.selectSet(id);
        const host = document.createElement('div');
        document.body.append(host);
        const controls = s.mountControls(host);
        const primary = [...host.querySelectorAll('button')].find((button) => button.textContent.startsWith('Primary'));
        primary.click();
        const chords = [[], ['Shift'], ['Control'], ['Meta'], ['Alt'], ['Control', 'Shift'], ['Alt', 'Shift'], ['Meta', 'Alt']];
        const press = (code, mods) => {
            window.dispatchEvent(new KeyboardEvent('keydown', {
                code, key: code, bubbles: true, cancelable: true,
                shiftKey: mods.includes('Shift'),
                ctrlKey: mods.includes('Control'),
                metaKey: mods.includes('Meta'),
                altKey: mods.includes('Alt'),
            }));
        };
        const notes = [];
        for (const mods of chords) {
            press('Tab', mods);
            notes.push(host.textContent.includes('That key is reserved.'));
        }
        const flags = chords.map((modifiers) => c.isReservedBinding({ code: 'Tab', modifiers }));
        const afterReserved = p.snapshot().sets.find((set) => set.id === id).overrides.length;
        const stillOpen = host.textContent.includes('Press a key');
        press('KeyT', []);
        const row = p.snapshot().sets.find((set) => set.id === id).overrides.find((item) => item.action === 'walk.forward');
        controls.destroy();
        return {
            notes,
            flags,
            afterReserved,
            stillOpen,
            stored: row && row.primary && row.primary.code,
            captureGone: !host.textContent.includes('Press a key'),
        };
    }""") == {
        "notes": [True, True, True, True, True, True, True, True],
        "flags": ["reserved", "reserved", "reserved", "reserved", "reserved", "reserved", "reserved", "reserved"],
        "afterReserved": 0,
        "stillOpen": True,
        "stored": "KeyT",
        "captureGone": True,
    }
