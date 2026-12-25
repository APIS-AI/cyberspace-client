# Studio features and hosted builds

Use the client repository as the source for both versions. The local light client serves Studio at `/app` and `/v3`. The room desk stays at `/`. Compare Studio with the Testnet site's `/app` route.

| Feature | Local Studio | Hosted Studio |
| --- | --- | --- |
| Desktop, panels, launcher, windows, sky and layouts | Shared sources in `web_v2` and `web_v2/studio` | Bundled from the same tree |
| People, moderation, groups, badges, surnames and account details | Local commands and resident panels | Hosted node views and identity controls, subject to bridge permissions |
| Chat profiles | Sender names open profiles by identity ID when available | Public chat uses the hosted profile ID |
| Directory and travel | Nodes panel with per-page counts, instant name and description filtering on the current page, registry search on submit, an availability filter, manual refresh, minute-by-minute updates while visible, descriptions and confirmed travel links | Public directory and confirmed site travel links when connected |
| Connection loss | Room polling displays Reconnecting until recovery | Site session checks and node bridge support registry-only browsing and reconnects |
| Sign-in and wallets | Account shows public and registered names. The panel checks the browser login before showing matching wallet addresses on open, restore, manual refresh, identity updates and return to the tab. Minimizing the panel or hiding the tab clears the addresses. Keys, backup and recovery stay local. | Browser device opt-in, wallet locking, recovery phrase and site session cookie |
| Plugins and owner tools | Local permissions and client controls | Limited to actions exposed by the site |
| Site navigation, invitations and branding | Local gate and node selection | Site template, public links and Testnet branding |

Put common changes in the shared modules. Keep local integration in `web_v2/studio/boot.js` and `resident.js`. Keep browser authentication, site API bindings and hosted views in `hosted/`. Older copies under the website's Studio directory are no longer build inputs.

## Stage a hosted release

From a reviewed client checkout, run the following commands.

```sh
cd human_client/hosted
npm ci
node build.mjs
```

The default output is `hosted/dist/`. An optional first argument selects a staging directory. The website's existing `studio/build.mjs` delegates to this builder using the site's installed dependencies and writes into the site tree by default. Use the client command with the client lockfile for releases.

Record the client revision with `studio-manifest.json`. Verify the SHA-256 values for the template, stylesheets, script and license file before promoting those files together. The site supplies the share template, static artwork and HTTP endpoints. The build does not deploy or restart services.

Run `pytest test_sprawl_human_client_v3.py test_studio_moderation.py` from the client root. With the site checkout and Playwright Chromium available, run `pytest tests/test_testnet_studio.py` from KLAW to build into a temporary directory, check hashes and simulate a node outage and recovery.
