"""WS2A test suite: input & plugin controls runtime + local manifest validation."""

import json
from pathlib import Path
from urllib.parse import urlsplit

import pytest

import sprawl_plugin_controls as plugin_controls
import sprawl_plugin_locales as plugin_locales

WEB = Path(__file__).resolve().parents[1] / "human_client" / "web_v2"


def test_python_manifest_validation_and_locale_pipeline(tmp_path, monkeypatch):
    monkeypatch.setattr(plugin_locales, "__file__", str(tmp_path / "src" / "module.py"))
    installed = tmp_path / "installed"
    locale_dir = installed / "vehicle" / "locales"
    locale_dir.mkdir(parents=True)
    (locale_dir / "en.json").write_text(
        json.dumps(
            {
                "vehicle.controls.accelerate": "Accelerate",
                "vehicle.controls.accelerate_desc": "Increase vehicle speed while held.",
                "vehicle.controls.horn": "Horn",
                "vehicle.controls.horn_desc": "Sound the horn.",
                "walk.forward.label": "Hijack attempt",
            }
        ),
        encoding="utf-8",
    )
    (locale_dir / "es.json").write_text(
        json.dumps({"vehicle.controls.accelerate": "Acelerar"}), encoding="utf-8"
    )

    manifest = {
        "human_view": {
            "default_locale": "en",
            "locales": ["en", "es"],
            "controls": [
                {
                    "action": "vehicle.accelerate",
                    "label": "vehicle.controls.accelerate",
                    "description": "vehicle.controls.accelerate_desc",
                    "context": "driving",
                    "input_type": "hold",
                    "default_key": "KeyW",
                },
                {
                    "action": "vehicle.horn",
                    "label": "vehicle.controls.horn",
                    "description": "vehicle.controls.horn_desc",
                    "context": "driving",
                    "input_type": "press",
                    "default_key": "Escape",  # reserved -> starts unbound with warning
                },
                {
                    "action": "walk.forward",  # reserved host prefix -> rejected
                    "label": "vehicle.controls.horn",
                    "description": "vehicle.controls.horn_desc",
                    "context": "walking",
                    "input_type": "press",
                },
                {
                    "action": "other.steal",  # foreign namespace -> rejected
                    "label": "vehicle.controls.horn",
                    "description": "vehicle.controls.horn_desc",
                    "context": "driving",
                    "input_type": "press",
                },
                {
                    "action": "vehicle.no_desc",  # missing English description -> rejected
                    "label": "vehicle.controls.horn",
                    "description": "vehicle.controls.missing_desc",
                    "context": "driving",
                    "input_type": "press",
                },
            ],
        }
    }

    res = plugin_controls.validate_plugin_control_manifest(
        "vehicle", manifest, source="installed", installed_dir=installed
    )
    assert res["ok"] is False
    assert [c["action"] for c in res["controls"]] == ["vehicle.accelerate", "vehicle.horn"]
    assert res["controls"][0]["defaultKey"] == {"code": "KeyW", "modifiers": []}
    assert res["controls"][1]["defaultKey"] is None
    assert len(res["warnings"]) == 1 and res["warnings"][0]["reason"] == "reserved_default_unbound"
    rejected_reasons = {(r["action"], r["reason"]) for r in res["rejected"]}
    assert ("walk.forward", "reserved_host_namespace") in rejected_reasons
    assert ("other.steal", "foreign_namespace") in rejected_reasons
    assert ("vehicle.no_desc", "missing_english_description") in rejected_reasons
    assert "walk.forward.label" not in res["catalogs"]["en"]
    assert res["catalogs"]["es"] == {"vehicle.controls.accelerate": "Acelerar"}

    # Node-declared manifests are rejected in v1 (no node protocol change)
    node_res = plugin_controls.validate_plugin_control_manifest(
        "vehicle", manifest, source="node", installed_dir=installed
    )
    assert node_res["ok"] is False
    assert node_res["controls"] == []
    assert node_res["rejected"][0]["reason"] == "unsupported_control_source"

    # Executable plugins receive no action capability until sandbox supports delivery/revocation
    exec_res = plugin_controls.validate_plugin_control_manifest(
        "vehicle", {**manifest, "executable": True}, source="installed", installed_dir=installed
    )
    assert exec_res["ok"] is False
    assert exec_res["controls"] == []
    assert exec_res["rejected"][0]["reason"] == "executable_plugin_actions_disabled"


@pytest.fixture
def desk():
    def serve(route):
        path = urlsplit(route.request.url).path
        name = path.rsplit("/", 1)[-1]
        if path == "/":
            return route.fulfill(content_type="text/html", body="<html><body><input id='chat' type='text'><div id='stage' tabindex='0'></div></body></html>")
        if name in ("profile.js", "i18n.js", "catalogs.js", "controls.js"):
            return route.fulfill(path=WEB / name, content_type="text/javascript")
        route.abort()

    with pytest.importorskip("playwright.sync_api").sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(locale="en-US")
        page.route("**/*", serve)
        page.goto("http://desk.test/")
        yield page
        browser.close()


def test_ws2a_registry_reserved_keys_conflicts_and_keymap_precedence(desk):
    result = desk.evaluate("""async () => {
        const p = await import('/v2/profile.js');
        const c = await import('/v2/controls.js');
        p.useResident('ws2a-res-1');
        const rt = c.createControlsRuntime();

        // 1) Reserved keys/chords & reserved host prefixes rejected BEFORE setOverrides
        const travelId = p.saveAs('Travel');
        let rejectedCount = 0;
        const badCases = [
            [{ pluginId: null, action: 'walk.forward', primary: { code: 'Escape', modifiers: [] } }],
            [{ pluginId: null, action: 'walk.forward', primary: { code: 'Tab', modifiers: [] } }],
            [{ pluginId: null, action: 'walk.forward', primary: { code: 'F5', modifiers: [] } }],
            [{ pluginId: null, action: 'walk.forward', primary: { code: 'KeyC', modifiers: ['Control'] } }],
            [{ pluginId: null, action: 'walk.forward', primary: { code: 'KeyK', modifiers: ['Meta'] } }],
            [{ pluginId: null, action: 'walk.forward', primary: { code: 'F4', modifiers: ['Alt'] } }],
            [{ pluginId: null, action: 'walk.forward', primary: { code: 'KeyI', modifiers: ['Control', 'Shift'] } }],
            [{ pluginId: 'walk', action: 'walk.forward', primary: { code: 'KeyT', modifiers: [] } }],
            [{ pluginId: 'veh', action: 'other.go', primary: { code: 'KeyT', modifiers: [] } }],
        ];
        for (const rows of badCases) {
            try { rt.validateAndSaveOverrides(travelId, rows); } catch { rejectedCount++; }
        }
        // Save valid remap W -> T in Travel
        rt.validateAndSaveOverrides(travelId, [
            { pluginId: null, action: 'walk.forward', primary: { code: 'KeyT', modifiers: [] }, alternate: { code: 'ArrowUp', modifiers: [] } },
        ]);

        // 2) Switch back to Default, install two plugins sharing default KeyT (in walking) and KeyW (in driving)
        p.selectSet('default');
        const regA = rt.registerPluginControls({
            pluginId: 'plugA',
            source: 'installed',
            catalogs: { en: { 'plugA.ping': 'Ping', 'plugA.ping_d': 'Ping room.', 'plugA.drive': 'Drive', 'plugA.drive_d': 'Drive forward.' } },
            controls: [
                { action: 'plugA.ping', label: 'plugA.ping', description: 'plugA.ping_d', context: 'parcel', input_type: 'press', default_key: 'KeyT' },
                { action: 'plugA.drive', label: 'plugA.drive', description: 'plugA.drive_d', context: 'driving', input_type: 'hold', default_key: 'KeyW' },
                { action: 'plugA.bad', label: 'plugA.bad', description: 'plugA.missing', context: 'parcel', input_type: 'press', default_key: 'KeyY' },
            ],
        });
        const regB = rt.registerPluginControls({
            pluginId: 'plugB',
            source: 'bundled',
            catalogs: { en: { 'plugB.ping': 'Ping B', 'plugB.ping_d': 'Ping B room.' } },
            controls: [
                { action: 'plugB.ping', label: 'plugB.ping', description: 'plugB.ping_d', context: 'parcel', input_type: 'press', default_key: 'KeyT' },
            ],
        });
        const onDefault = rt.resolveBindings();
        const defaultPlugA = onDefault.find(x => x.action === 'plugA.ping').primary?.code || null;
        const defaultPlugADrive = onDefault.find(x => x.action === 'plugA.drive').primary?.code || null;
        const defaultPlugB = onDefault.find(x => x.action === 'plugB.ping').primary?.code || null;

        // 3) Switch back to Travel: user's saved KeyT for walk.forward MUST win over plugA's KeyT default!
        p.selectSet(travelId);
        const onTravel = rt.resolveBindings();
        const travelWalk = onTravel.find(x => x.action === 'walk.forward').primary?.code || null;
        const travelPlugA = onTravel.find(x => x.action === 'plugA.ping').primary?.code || null;

        // 4) Overlap matrix checks
        const overlaps = {
            walkPersp: c.contextsOverlap('walking', 'perspective'),
            walkDrive: c.contextsOverlap('walking', 'driving'),
            deskDrive: c.contextsOverlap('desk', 'driving'),
            parcelWalk: c.contextsOverlap('parcel', 'walking'),
            draftWalk: c.contextsOverlap('builder_draft', 'walking'),
            draftDesk: c.contextsOverlap('builder_draft', 'desk'),
            draftSelf: c.contextsOverlap('builder_draft', 'builder_draft'),
        };

        rt.destroy();
        return {
            rejectedCount,
            expectedBad: badCases.length,
            regARejected: regA.rejected.map(r => r.action),
            regBOk: regB.ok,
            defaultPlugA,
            defaultPlugADrive,
            defaultPlugB,
            travelWalk,
            travelPlugA,
            overlaps,
        };
    }""")
    assert result == {
        "rejectedCount": 9,
        "expectedBad": 9,
        "regARejected": ["plugA.bad"],
        "regBOk": True,
        "defaultPlugA": "KeyT",
        "defaultPlugADrive": "KeyW",  # driving vs walking mutually exclusive!
        "defaultPlugB": None,  # earlier-enabled plugA kept KeyT; plugB starts unbound!
        "travelWalk": "KeyT",  # user's saved Travel override wins!
        "travelPlugA": None,  # plugA default yields to user's saved Travel override!
        "overlaps": {
            "walkPersp": True,
            "walkDrive": False,
            "deskDrive": True,
            "parcelWalk": True,
            "draftWalk": False,
            "draftDesk": False,
            "draftSelf": True,
        },
    }


def test_ws2a_dispatch_holds_cadence_ime_escape_switch_and_builder_isolation(desk):
    result = desk.evaluate("""async () => {
        const p = await import('/v2/profile.js');
        const c = await import('/v2/controls.js');
        p.useResident('ws2a-res-2');
        const rt = c.createControlsRuntime({ repeatDelayMs: 30, repeatIntervalMs: 20 });

        const events = [];
        const rawKeyLeaks = [];
        rt.registerConsumer('walk.forward', ev => {
            events.push(`${ev.action}:${ev.phase}${ev.cancelled ? ':cancel' : ''}`);
            if ('code' in ev || 'key' in ev || 'originalEvent' in ev) rawKeyLeaks.push(ev);
        });
        rt.registerConsumer('camera.turn_left', ev => {
            events.push(`${ev.action}:${ev.phase}`);
        });

        const stage = document.getElementById('stage');
        const chat = document.getElementById('chat');
        rt.setFocusedSurface({ surfaceId: 'parcel-1', contexts: ['walking', 'perspective', 'parcel', 'desk'], liveArmed: true });

        // 1) IME & editable targets must NEVER dispatch movement
        rt.handleKeyDown({ code: 'KeyW', target: stage, isComposing: true });
        rt.handleKeyDown({ code: 'KeyW', target: stage, keyCode: 229 });
        rt.handleKeyDown({ code: 'KeyW', target: stage, key: 'Process' });
        rt.handleKeyDown({ code: 'KeyW', target: chat });
        const afterBlocked = [...events];

        // 2) Tap + native e.repeat ignored + dual binding W + ArrowUp = ONE logical activation
        rt.handleKeyDown({ code: 'KeyW', target: stage, repeat: false });
        rt.handleKeyDown({ code: 'KeyW', target: stage, repeat: true }); // native repeat ignored
        rt.handleKeyDown({ code: 'ArrowUp', target: stage, repeat: false }); // second binding -> NO second start
        const afterDualDown = [...events];
        // Wait for host repeat cadence (~60ms -> at least 1 repeat)
        await new Promise(r => setTimeout(r, 75));
        const repeatCount = events.filter(e => e === 'walk.forward:repeat').length;

        // Lift KeyW while ArrowUp is still held -> action stays active (NO end yet)
        rt.handleKeyUp({ code: 'KeyW', shiftKey: true }); // modifier changed mid-hold!
        const activeAfterWUp = rt.getState().activeActions;
        // Lift ArrowUp -> ONE logical end!
        rt.handleKeyUp({ code: 'ArrowUp' });
        const activeAfterBothUp = rt.getState().activeActions;
        const endsAfterBothUp = events.filter(e => e === 'walk.forward:end').length;

        // 3) Keymap switch during hold cancels hold AND suppresses held physical code until keyup
        events.length = 0;
        const travelId = p.saveAs('Travel');
        rt.validateAndSaveOverrides(travelId, [
            { pluginId: null, action: 'walk.forward', primary: { code: 'KeyT', modifiers: [] }, alternate: null },
        ]);
        p.selectSet('default');
        rt.handleKeyDown({ code: 'KeyW', target: stage, repeat: false });
        p.selectSet(travelId); // switch while KeyW is held!
        const afterSwitchEvents = [...events];
        // Pressing/holding KeyW before releasing must stay suppressed
        rt.handleKeyDown({ code: 'KeyW', target: stage, repeat: false });
        const suppressedBeforeRelease = [...rt.getState().suppressedCodes];
        rt.handleKeyUp({ code: 'KeyW' }); // physical release clears suppression
        const suppressedAfterRelease = [...rt.getState().suppressedCodes];
        // Fresh press of KeyT moves in Travel!
        rt.handleKeyDown({ code: 'KeyT', target: stage, repeat: false });
        rt.handleKeyUp({ code: 'KeyT' });
        const afterFreshT = [...events];

        // 4) Priority: walking beats perspective when both share a key
        const tieSet = p.saveAs('Tie');
        rt.validateAndSaveOverrides(tieSet, [
            { pluginId: null, action: 'walk.forward', primary: { code: 'KeyQ', modifiers: [] }, alternate: null },
        ]);
        events.length = 0;
        rt.handleKeyDown({ code: 'KeyQ', target: stage, repeat: false });
        rt.handleKeyUp({ code: 'KeyQ' });
        const tieWinner = [...events];

        // 5) Escape precedence chain: capture -> disarm walking -> release focus
        const escLog = [];
        rt.setEscapeHandlers({
            cancelCapture: () => escLog.push('capture'),
            disarmWalking: () => escLog.push('disarm'),
            releaseFocus: () => escLog.push('release'),
        });
        rt.setCaptureActive(true);
        rt.handleKeyDown({ code: 'Escape', target: stage });
        rt.handleKeyDown({ code: 'Escape', target: stage });
        rt.handleKeyDown({ code: 'Escape', target: stage });

        // 6) Lifecycle cancellation: onRoomChange cancels active hold
        events.length = 0;
        p.selectSet('default');
        rt.setFocusedSurface({ surfaceId: 'parcel-1', contexts: ['walking', 'perspective', 'parcel', 'desk'], liveArmed: true });
        rt.handleKeyDown({ code: 'KeyW', target: stage, repeat: false });
        rt.onRoomChange();
        const roomCancelEvents = [...events];

        // 7) Builder iframe scoped payload: ONLY builder_draft bindings + builder.draft.* strings
        const builderPayload = rt.buildBuilderDraftPayload({
            stringKeys: ['builder.draft.forward', 'walk.forward.label', 'settings.title'],
        });

        rt.destroy();
        return {
            rawKeyLeaks: rawKeyLeaks.length,
            afterBlocked,
            afterDualDown,
            repeatCountAtLeastOne: repeatCount >= 1,
            activeAfterWUp,
            activeAfterBothUp,
            endsAfterBothUp,
            afterSwitchEvents,
            suppressedBeforeRelease,
            suppressedAfterRelease,
            afterFreshT,
            tieWinner,
            escLog,
            roomCancelEvents,
            builderPayloadType: builderPayload.type,
            builderBindingKeys: Object.keys(builderPayload.bindings).every(k => k.startsWith('builder.draft.')),
            builderHasWalk: 'walk.forward' in builderPayload.bindings,
            builderStringKeys: Object.keys(builderPayload.strings),
        };
    }""")
    assert result == {
        "rawKeyLeaks": 0,
        "afterBlocked": [],
        "afterDualDown": ["walk.forward:start"],
        "repeatCountAtLeastOne": True,
        "activeAfterWUp": ["walk.forward"],
        "activeAfterBothUp": [],
        "endsAfterBothUp": 1,
        "afterSwitchEvents": ["walk.forward:start", "walk.forward:end:cancel"],
        "suppressedBeforeRelease": ["KeyW"],
        "suppressedAfterRelease": [],
        "afterFreshT": [
            "walk.forward:start",
            "walk.forward:end:cancel",
            "walk.forward:start",
            "walk.forward:end",
        ],
        "tieWinner": ["walk.forward:start", "walk.forward:end"],
        "escLog": ["capture", "disarm", "release"],
        "roomCancelEvents": ["walk.forward:start", "walk.forward:end:cancel"],
        "builderPayloadType": "cyberspace.builder_draft.sync",
        "builderBindingKeys": True,
        "builderHasWalk": False,
        "builderStringKeys": ["builder.draft.forward"],
    }


def test_ws2a_plugin_hold_cancellation_blur_grant_loss_and_dormant_reactivation(desk):
    result = desk.evaluate("""async () => {
        const p = await import('/v2/profile.js');
        const c = await import('/v2/controls.js');
        p.useResident('ws2a-res-3');
        const rt = c.createControlsRuntime();
        rt.attach(window);

        rt.registerPluginControls({
            pluginId: 'veh',
            source: 'installed',
            catalogs: { en: { 'veh.go': 'Accelerate', 'veh.go_d': 'Hold to accelerate.' } },
            controls: [
                { action: 'veh.go', label: 'veh.go', description: 'veh.go_d', context: 'driving', input_type: 'hold', default_key: 'KeyW' },
            ],
        });
        const log = [];
        rt.registerConsumer('veh.go', ev => log.push(`${ev.action}:${ev.phase}:${ev.reason || ''}`), { pluginId: 'veh' });

        const stage = document.getElementById('stage');
        rt.setFocusedSurface({ surfaceId: 'drive-1', contexts: ['driving', 'desk'] });

        // 1) Window blur cancels active plugin hold
        rt.handleKeyDown({ code: 'KeyW', target: stage, repeat: false });
        window.dispatchEvent(new Event('blur'));
        rt.handleKeyUp({ code: 'KeyW' });

        // 2) Grant loss cancels active plugin hold
        rt.handleKeyDown({ code: 'KeyW', target: stage, repeat: false });
        rt.onGrantLoss('veh');
        rt.handleKeyUp({ code: 'KeyW' });

        // 3) Disabling plugin mid-hold cancels hold, keeps overrides dormant, rechecks conflicts on reactivation
        rt.handleKeyDown({ code: 'KeyW', target: stage, repeat: false });
        rt.setPluginEnabled('veh', false);
        rt.handleKeyUp({ code: 'KeyW' });
        const whileDisabled = rt.resolveBindings().some(x => x.action === 'veh.go');

        // Another plugin claims KeyW in driving while veh is disabled
        rt.registerPluginControls({
            pluginId: 'boat',
            source: 'installed',
            catalogs: { en: { 'boat.go': 'Throttle', 'boat.go_d': 'Hold to throttle.' } },
            controls: [
                { action: 'boat.go', label: 'boat.go', description: 'boat.go_d', context: 'driving', input_type: 'hold', default_key: 'KeyW' },
            ],
        });
        rt.setPluginEnabled('veh', true);
        const afterReactivate = rt.resolveBindings();
        const boatKey = afterReactivate.find(x => x.action === 'boat.go')?.primary?.code || null;
        const vehKey = afterReactivate.find(x => x.action === 'veh.go')?.primary?.code || null;

        // 4) Disconnect cancels active hold
        rt.registerConsumer('boat.go', ev => log.push(`${ev.action}:${ev.phase}:${ev.reason || ''}`), { pluginId: 'boat' });
        rt.handleKeyDown({ code: 'KeyW', target: stage, repeat: false });
        rt.onDisconnect();
        rt.handleKeyUp({ code: 'KeyW' });

        rt.destroy();
        return { log, whileDisabled, boatKey, vehKey };
    }""")
    assert result == {
        "log": [
            "veh.go:start:",
            "veh.go:end:window_blur",
            "veh.go:start:",
            "veh.go:end:grant_loss",
            "veh.go:start:",
            "veh.go:end:plugin_disabled",
            "boat.go:start:",
            "boat.go:end:disconnect",
        ],
        "whileDisabled": False,
        "boatKey": "KeyW",
        "vehKey": None,
    }


def test_ws2a_host_beats_plugin_across_contexts_cadence_globals_live_armed_and_editable_escape(
    desk,
):
    result = desk.evaluate("""async () => {
        const p = await import('/v2/profile.js');
        const c = await import('/v2/controls.js');
        p.useResident('ws2a-res-4');

        // Item 2: contract global names (no leading underscores) control repeat cadence
        globalThis.KLAW_CONTROLS_REPEAT_DELAY_MS = 25;
        globalThis.KLAW_CONTROLS_REPEAT_INTERVAL_MS = 15;
        const rt = c.createControlsRuntime();
        const log = [];
        rt.registerConsumer('walk.forward', ev => log.push(`${ev.action}:${ev.phase}`));
        rt.registerConsumer('camera.turn_left', ev => log.push(`${ev.action}:${ev.phase}`));

        const stage = document.getElementById('stage');
        const chat = document.getElementById('chat');

        // Item 1: host ALWAYS beats plugin even when plugin is in higher-priority 'parcel' context
        rt.registerPluginControls({
            pluginId: 'plug',
            source: 'installed',
            catalogs: {
                en: {
                    'plug.w': 'Parcel W', 'plug.w_d': 'Parcel W action.',
                    'plug.q': 'Parcel Q', 'plug.q_d': 'Parcel Q action.',
                },
            },
            controls: [
                { action: 'plug.w', label: 'plug.w', description: 'plug.w_d', context: 'parcel', input_type: 'press' },
                { action: 'plug.q', label: 'plug.q', description: 'plug.q_d', context: 'parcel', input_type: 'press' },
            ],
        });
        rt.registerConsumer('plug.w', ev => log.push(`${ev.action}:${ev.phase}`), { pluginId: 'plug' });
        rt.registerConsumer('plug.q', ev => log.push(`${ev.action}:${ev.phase}`), { pluginId: 'plug' });
        const customId = p.saveAs('HostPriority');
        rt.validateAndSaveOverrides(customId, [
            { pluginId: 'plug', action: 'plug.w', primary: { code: 'KeyW', modifiers: [] } },
            { pluginId: 'plug', action: 'plug.q', primary: { code: 'KeyQ', modifiers: [] } },
        ]);
        rt.setFocusedSurface({ surfaceId: 'parcel-1', contexts: ['walking', 'perspective', 'parcel'], liveArmed: true });
        rt.handleKeyDown({ code: 'KeyW', target: stage, repeat: false });
        rt.handleKeyUp({ code: 'KeyW' });
        rt.handleKeyDown({ code: 'KeyQ', target: stage, repeat: false });
        const hostOverPluginLog = [...log];

        // Item 2 check: hold KeyW with contract global cadence names -> repeats fire
        log.length = 0;
        rt.handleKeyDown({ code: 'KeyW', target: stage, repeat: false });
        await new Promise(r => setTimeout(r, 65));
        rt.handleKeyUp({ code: 'KeyW' });
        const globalCadenceRepeats = log.filter(x => x === 'walk.forward:repeat').length;

        // Item 3: liveArmed=false suppresses 'walking'-context actions; liveArmed=true delivers them
        p.selectSet('default');
        log.length = 0;
        rt.setFocusedSurface({ surfaceId: 'play-1', contexts: ['walking'], liveArmed: false });
        rt.handleKeyDown({ code: 'KeyW', target: stage, repeat: false });
        rt.handleKeyUp({ code: 'KeyW' });
        const disarmedLog = [...log];
        rt.setFocusedSurface({ surfaceId: 'play-1', contexts: ['walking'], liveArmed: true });
        rt.handleKeyDown({ code: 'KeyW', target: stage, repeat: false });
        rt.handleKeyUp({ code: 'KeyW' });
        const armedLog = [...log];

        // Item 4: Escape in editable target does NOT call releaseFocus/disarm when capture is inactive;
        // Escape on body/stage still runs capture -> disarm -> release chain.
        const escLog = [];
        rt.setEscapeHandlers({
            cancelCapture: () => escLog.push('capture'),
            disarmWalking: () => escLog.push('disarm'),
            releaseFocus: () => escLog.push('release'),
        });
        rt.setFocusedSurface({ surfaceId: 'play-1', contexts: ['walking'], liveArmed: false });
        rt.handleKeyDown({ code: 'Escape', target: chat }); // editable input owns Escape
        const escOnChat = [...escLog];
        rt.setCaptureActive(true);
        rt.handleKeyDown({ code: 'Escape', target: chat }); // capture active -> Escape cancels capture
        rt.setFocusedSurface({ surfaceId: 'play-1', contexts: ['walking'], liveArmed: true });
        rt.handleKeyDown({ code: 'Escape', target: document.body }); // disarms
        rt.handleKeyDown({ code: 'Escape', target: document.body }); // releases focus

        delete globalThis.KLAW_CONTROLS_REPEAT_DELAY_MS;
        delete globalThis.KLAW_CONTROLS_REPEAT_INTERVAL_MS;
        rt.destroy();
        return {
            hostOverPluginLog,
            globalCadenceRepeatsAtLeastOne: globalCadenceRepeats >= 1,
            disarmedLog,
            armedLog,
            escOnChat,
            escLog,
        };
    }""")
    assert result == {
        "hostOverPluginLog": ["walk.forward:start", "walk.forward:end", "camera.turn_left:press"],
        "globalCadenceRepeatsAtLeastOne": True,
        "disarmedLog": [],
        "armedLog": ["walk.forward:start", "walk.forward:end"],
        "escOnChat": [],
        "escLog": ["capture", "disarm", "release"],
    }


def test_js_python_reserved_binding_parity_including_tab_modifiers(desk):
    probes = []
    # All bare reserved codes
    for code in sorted(plugin_controls.RESERVED_BARE_CODES):
        probes.append({"code": code, "modifiers": []})
    # Tab with every modifier combination (Item 5)
    for mods in ([], ["Shift"], ["Control"], ["Meta"], ["Alt"], ["Control", "Shift"]):
        probes.append({"code": "Tab", "modifiers": mods})
    # Escape with modifiers
    probes.append({"code": "Escape", "modifiers": ["Shift"]})
    # All Ctrl / Meta reserved codes
    for code in sorted(plugin_controls.RESERVED_CTRL_CODES):
        probes.append({"code": code, "modifiers": ["Control"]})
        probes.append({"code": code, "modifiers": ["Meta"]})
    # All Ctrl+Shift / Meta+Shift reserved codes
    for code in sorted(plugin_controls.RESERVED_CTRL_SHIFT_CODES):
        probes.append({"code": code, "modifiers": ["Control", "Shift"]})
        probes.append({"code": code, "modifiers": ["Meta", "Shift"]})
    # Alt+F4
    probes.append({"code": "F4", "modifiers": ["Alt"]})
    # Free keys
    for free in (
        {"code": "KeyW", "modifiers": []},
        {"code": "ArrowUp", "modifiers": []},
        {"code": "Space", "modifiers": []},
        {"code": "KeyT", "modifiers": []},
        {"code": "KeyQ", "modifiers": []},
        {"code": "KeyQ", "modifiers": ["Alt"]},
        {"code": "KeyS", "modifiers": ["Shift"]},
    ):
        probes.append(free)

    py_results = [bool(plugin_controls.reserved_binding_reason(b)) for b in probes]
    js_results = desk.evaluate(
        """async (probes) => {
            const c = await import('/v2/controls.js');
            return probes.map(b => Boolean(c.isReservedBinding(b)));
        }""",
        probes,
    )
    assert js_results == py_results
    # Verify Tab with every modifier is rejected and the 7 free keys are allowed
    tab_flags = [
        bool(plugin_controls.reserved_binding_reason({"code": "Tab", "modifiers": m}))
        for m in ([], ["Shift"], ["Control"], ["Meta"], ["Alt"])
    ]
    assert tab_flags == [True, True, True, True, True]
    assert py_results[-7:] == [False] * 7


