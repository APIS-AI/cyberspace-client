from pathlib import Path

import pytest


def test_group_role_members():
    pw = pytest.importorskip("playwright.sync_api")
    modules = Path(__file__).resolve().parents[1] / "human_client/web/modules"
    with pw.sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        page.set_default_timeout(3500)
        page.route("https://studio.test/", lambda route: route.fulfill(
            content_type="text/html", body="<main></main>"))
        page.route("https://studio.test/desk/modules/*", lambda route: route.fulfill(
            content_type="text/javascript", path=modules / route.request.url.split("/")[-1]))
        page.goto("https://studio.test/")
        page.evaluate("""async () => {
          const groups = await import('/desk/modules/groups.js');
          const roles = [{role_id:'review',display_name:'Reviewer'},
                         {role_id:'fixed',display_name:'Owner',protected:true}];
          const members = () => [
            {identity_id:'me',display_name:'Ada',membership_state:'active',roles:[roles[1]]},
            {identity_id:'b',display_name:'Ben',membership_state:'active',roles:[roles[0]]},
            {identity_id:'c',display_name:'Cam',membership_state:'active',roles:[]},
            {identity_id:'d',display_name:'Dan',membership_state:'invited',roles:[]}
          ];
          const data = {
            groups:[{group_id:'a',display_name:'Local',owner_identity_id:'me'}],
            network_groups:[{group_id:'z',display_name:'Network',owner_identity_id:'me'}],
            group_members_by_group_id:{a:members()},network_members_by_group_id:{z:members()},
            group_roles_by_group_id:{a:roles},network_roles_by_group_id:{z:roles}
          };
          window.calls = [];
          const view = groups.mount(document.querySelector('main'), {
            state:{session:{identity_id:'me'}}, repaintGroups:()=>view.refresh(),
            async command(name, args) {
              if (name==='search_groups') return data;
              calls.push([name,args]);
              const rows = (name.includes('network') ? data.network_members_by_group_id :
                data.group_members_by_group_id)[args.group_id];
              rows.find(m=>m.identity_id===args.member_identity_id).roles =
                name.startsWith('unassign') ? [] : [roles[0]];
            }
          });
        }""")
        picker = page.get_by_label("Member for Reviewer", exact=True)
        assign = page.get_by_role("button", name="Assign role", exact=True)
        for scope, gid in [("local", "a"), ("network", "z")]:
            page.get_by_label("Groups", exact=True).select_option(f"{scope}:{gid}")
            pw.expect(picker.locator("option")).to_have_text(["Choose a member", "Ada", "Cam"])
            pw.expect(assign).to_be_disabled()
            picker.select_option("c")
            assign.click()
            pw.expect(picker.locator("option")).to_have_text(["Choose a member", "Ada"])
            page.get_by_role("button", name="Remove Reviewer from Cam").click()
            pw.expect(picker.locator("option")).to_have_text(["Choose a member", "Ada", "Cam"])
            pw.expect(page.get_by_role("button", name="Remove Reviewer from Ben")).to_be_visible()
            suffix = "network_group_role" if scope == "network" else "group_role"
            assert page.evaluate("calls.splice(0)") == [
                [action + "_" + suffix, dict(group_id=gid, member_identity_id="c", role_id="review")]
                for action in ("assign", "unassign")]
            page.get_by_label("Roles", exact=True).select_option("fixed")
            pw.expect(assign).to_have_count(0)
            pw.expect(page.get_by_text("Assigned members (1)")).to_be_visible()
            pw.expect(page.get_by_role("button", name="Remove Owner from Ada")).to_have_count(0)
        browser.close()


def test_hosted_groups_wallet():
    pw = pytest.importorskip("playwright.sync_api")
    human = Path(__file__).resolve().parents[1] / "human_client"
    with pw.sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        page.set_default_timeout(3500)
        page.route("https://studio.test/", lambda route: route.fulfill(
            content_type="text/html", body="<main></main><div id='topbar-place'></div><button id='btn-leave'></button>"))
        page.route("https://studio.test/desk/modules/*", lambda route: route.fulfill(
            content_type="text/javascript", path=human / "web/modules" / route.request.url.split("/")[-1]))
        page.route("https://studio.test/node.js", lambda route: route.fulfill(
            content_type="text/javascript", path=human / "hosted/node.js"))
        page.route("https://studio.test/wallet.js", lambda route: route.fulfill(
            content_type="text/javascript", body="""
            export const returnToLogin=()=>{}, remembered=()=>false, unlockSession=()=>{},
              lockWallet=()=>{}, unlocked=()=>window.ready;
            const member={identity_id:'m', display_name:'Cam', membership_state:'active', roles:[]};
            const role={role_id:'r',display_name:'Reviewer',permissions:['room.join_request_inspect']};
            window.ops=[];
            export async function nodeRequest(op,args){
              if(op==='status' && args.include_roles)
                return {group:'g',owner:true,members:[member],roles:[role]};
              return new Promise(()=>{});
            }
            export async function approve(op,args,uid){
              if(op.endsWith('.controlled'))return {items:[],held:[]};
              ops.push([op,args,uid]);
              member.roles=op.endsWith('.assign')?[role]:[];
            }
            """))
        page.goto("https://studio.test/")
        panels = page.evaluate("""async () => {
            const {mountNode}=await import('/node.js');
            const panels={};
            mountNode({register:p=>panels[p.id]=p}, {identity_id:'owner'}, ()=>{});
            panels.groups.mount(document.querySelector('main'));
            return Object.keys(panels);
        }""")
        assert "roles" not in panels
        picker = page.get_by_label("Member for Reviewer")
        pw.expect(picker).to_be_disabled()
        page.evaluate("window.ready=true; document.dispatchEvent(new Event('wallet-unlocked'))")
        picker.select_option("m")
        page.get_by_role("button", name="Assign role", exact=True).click()
        page.get_by_role("button", name="Remove Reviewer from Cam").click()
        pw.expect(picker).to_be_enabled()
        assert page.evaluate("ops") == [
            ["network_group.role." + action, dict(member_identity_id="m", role_id="r"), "owner"]
            for action in ("assign", "unassign")]
        browser.close()
