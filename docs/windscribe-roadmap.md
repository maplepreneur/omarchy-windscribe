# Windscribe implementation roadmap

[Product decisions](./windscribe-redesign.md) · [Interactive layout with sample data](./windscribe-window.html)

Start by reproducing the hotel lockout without touching a real VPN. The first useful change lets someone stop retries and see what is still blocking access. Use that same control path for every later feature.

The steps below record the design and release checks. Links to the old panel and service use the 1.0.8 implementation. The manager runs in the [offscreen test](../tests/window-test) with simulated services. Run `tests/check` from the repository root to repeat all isolated checks.

**Desktop checks for 2.0.0** covered floating placement, the Windscribe titlebar icon, reopening the same window, shortcut registration, connected status and a search against the real Windscribe location list.

**Still to verify on an isolated network** are live engine changes, packet routing, systemd recovery across restarts and a real captive portal. The offscreen suite cannot establish these properties.

## Architecture

Keep the existing plugin ID and use [Omarchy’s plugin entry points](https://github.com/omacom/omarchy/blob/quattro/docs/omarchy-shell.md#plugin-manifest) for the W, a shared service and a window. Windscribe remains responsible for authentication, the tunnel, firewall and routing.

| Component | Responsibility |
| --- | --- |
| W, manager and keyboard commands | Send the same requests. Render the latest confirmed status, pending action and any error. Closing a view ends only its own work. |
| Shared [Omarchy service](../Service.qml) | Own the command queue, status polling, profile, pause and recovery decisions. Serve every monitor and register each shell command once. |
| [CLI parser](../Model.js) and [command adapter](../manager.py) | Validate arguments, serialize calls to [Windscribe’s CLI](https://github.com/Windscribe/Desktop-App/blob/v2.25.8/src/windscribe-cli/help.cpp#L28-L92), parse complete replies and reject old results. Keep the adapter replaceable in tests. |
| [Settings helper](../confedit.py) | Read fresh Linux preferences, edit only supported keys, preserve unrelated data and handle competing saves. |
| Local state | Save versioned profiles, favourites, recents, active destination, pause and pending recovery. Keep Windscribe credentials out of this store. |
| [Temporary Wi-Fi recovery service](../portal.py) | Restore the saved protections if the window or shell disappears during sign-in. Hand reconnection back to Omarchy. Exit after recovery. |

**Example request.** Selecting Work asks the service to activate a profile by ID. It resolves the settings, shows any required confirmation, applies and checks changes, then requests the exact destination.

**Cancellation.** A later Stop cancels outstanding retries. A late reply can prompt a fresh status check but cannot restart the cancelled operation.

## 1. Stop a failed connection

**Start here.** The [version 1 panel](https://github.com/maplepreneur/omarchy-windscribe/blob/309e101433b576e8df5f2410bb019e804da76133/Panel.qml#L1408-L1469) hides Protection until sign-in and disables both Always On switches during a command. A [blocking connect](https://github.com/maplepreneur/omarchy-windscribe/blob/309e101433b576e8df5f2410bb019e804da76133/Service.qml#L335-L381) can occupy the controls for five minutes. This is a plausible cause of the hotel lockout.

1. Reconcile the implementation base with the repository’s release history. The original checkout was 1.0.6. Implementation started from 1.0.8, two commits ahead. Retain its [settings recovery fixes](https://github.com/maplepreneur/omarchy-windscribe/blob/309e101433b576e8df5f2410bb019e804da76133/confedit.py#L468-L483) and tests.
2. Replace the four absolute `/tmp/ws-*.txt` inputs in the [parser tests](https://github.com/maplepreneur/omarchy-windscribe/blob/309e101433b576e8df5f2410bb019e804da76133/tests/model-test.mjs#L29-L100) with sanitized fixtures in the repository. Add a fake CLI, temporary state directory and controllable clock. Simulate a hotel network with no VPN, a stalled connect and a late reply.
3. Make Stop and auto-reconnect reachable in the current UI while offline, checking the account or reconnecting. Stop scheduling immediately. Save the pause before disconnecting. If saving fails, keep retries stopped for this session and explain the restart risk.
4. Use [Windscribe’s nonblocking connection commands](https://github.com/Windscribe/Desktop-App/blob/v2.25.8/src/windscribe-cli/help.cpp#L29-L65) where supported. A request being accepted only starts the operation. Read fresh status to confirm completion. Give Stop priority over pending connects, backups and routine polling.

**Pass when** a user can stop the attempted reconnect without waiting for the failed connection to finish. A late reply, a held key or a shell reload cannot restart a saved pause. A stopped local engine leaves local controls available and shows which operations still need Windscribe.

## 2. Share status and protection controls

**Requires phase 1.** Move the [per-panel service and command handlers](https://github.com/maplepreneur/omarchy-windscribe/blob/309e101433b576e8df5f2410bb019e804da76133/Panel.qml#L862-L900) into a single service declared in the [manifest](../manifest.json). Keep the W in its existing position. Load the service when the enabled plugin starts, even with the bar hidden.

- Replace the [single pending save](https://github.com/maplepreneur/omarchy-windscribe/blob/309e101433b576e8df5f2410bb019e804da76133/Service.qml#L181-L198) that [can be dropped](https://github.com/maplepreneur/omarchy-windscribe/blob/309e101433b576e8df5f2410bb019e804da76133/Service.qml#L1240-L1245) with ordered operations. Associate each change with its own result. Ignore status samples older than the last completed action. A failed firewall change must stay beside Firewall.
- Keep firewall mode and auto-reconnect editable without a tunnel or a completed account check. When a saved mode prevents a direct change, show why and offer the mode control in place. Pause retries first if the user wants to restore ordinary internet access.
- Separate the saved mode, the firewall status reported by Windscribe and the manager’s reconnect preference. [The CLI](https://github.com/Windscribe/Desktop-App/blob/v2.25.8/src/windscribe-cli/strings.cpp#L156-L167) can print Always On from the mode alone. [Changing to Auto after disconnection](https://github.com/Windscribe/Desktop-App/blob/v2.25.8/src/client/frontend/cli/mainservice.cpp#L241-L248) can leave the firewall on. Check the actual report after a [deliberate disconnect in Auto mode](https://github.com/Windscribe/Desktop-App/blob/v2.25.8/src/client/engine/engine/engine.cpp#L1707-L1733).
- Migrate a copy of the [existing state](https://github.com/maplepreneur/omarchy-windscribe/blob/309e101433b576e8df5f2410bb019e804da76133/Service.qml#L661-L711) into a versioned store. Preserve IDs, names, colours, exact destinations, recents, reconnect preference, notification settings and polling interval. Old profiles inherit global settings and start without a backup. Preserve a recoverable original. Leave malformed or newer state untouched and report the problem.
- Read Windscribe’s own Auto-connect preference before enabling manager automation. Follow the [setup choices](./windscribe-redesign.md#disconnecting-and-reconnecting). The saved value alone cannot prove the running client applied it. Detect outside changes and suspend competing retries.

**Pass when** two monitors, hidden bar, repeated window opens and shell reloads produce one sequence of commands. Test a stale poll, an external edit, two rapid changes, a failed save, missing preferences and an ambiguous 1.0.6 recovery journal. Preserve unresolved files and block dependent writes. Check migration twice with both previous versions.

## 3. Restore protection after Wi-Fi sign-in

**Requires phase 2.** Implement the [hotel flow](./windscribe-redesign.md#getting-online-at-a-hotel) using the same Stop, settings and status operations. The first test should work before the new window is ready.

1. Offer sign-in manually and when [NetworkManager](https://networkmanager.dev/docs/api/latest/nmcli.html) detects a portal. Detection alone cannot lower protection. After consent, save the previous mode, firewall state, connection intent, exact target, network identity and deadline.
2. Confirm a [temporary systemd user service](https://www.freedesktop.org/software/systemd/man/latest/systemd-run.html) is ready to restore this sign-in. If preparation fails, leave protection intact. Stop retries and settle the current attempt. [Windscribe’s firewall commands](https://github.com/Windscribe/Desktop-App/blob/v2.25.8/src/windscribe-cli/backendcommander.cpp#L143-L200) work locally, but the engine rejects turning the firewall off while Always On mode is set. Check each change.
3. Open the login page in a browser. [Omarchy’s sign-in helper](https://github.com/omacom/omarchy/blob/quattro/bin/omarchy-network-captive-portal) can pause a Tailscale exit node and accepts any working network. Avoid changing another VPN without consent. Use a fresh [connectivity report for the Wi-Fi device](https://networkmanager.dev/docs/api/latest/gdbus-org.freedesktop.NetworkManager.Device.html) and offer manual sign-in if detection is unavailable.
4. Start restoration once on the first applicable trigger. Include restored access, Restore now and the five-minute deadline. Also restore on leaving the network, a failed browser launch or a partial change. Reopening the browser cannot reset the deadline.
5. Count [time spent asleep](https://man.archlinux.org/man/clock_gettime.2.en) and check interrupted recovery on wake and startup. Serialize restoration with the same settings lock. Ignore callbacks for old sign-ins. Keep recovery pending and visible if the engine is unavailable. Verify protection before reconnecting and honour a newer Stop.

**Pass when** sign-in works with Auto and Manual, including with automatic retries enabled. Always On and Always On+ must block sign-in without changing settings, disconnecting or pausing retries. Repeat with another network online, missing portal detection, simultaneous triggers, a failed helper, shell restart, suspend, reboot and a missing engine at expiry. Verify the actual network path in an isolated test environment. The timeout starts recovery. It cannot guarantee the engine will respond.

## 4. Open the manager and find a location

**Requires phase 2.** This can proceed alongside phase 3. Use Omarchy’s [window example](https://github.com/omacom/omarchy/blob/quattro/shell/plugins/dev-gallery/GalleryPanel.qml#L278) as the starting point. First verify a single window floats and takes focus under Hyprland. If needed, scope a window rule to this manager. Check the global shortcut for conflicts and keep it configurable.

- **Window and W.** Both entry points focus the same search box. Keep connection and protection visible at narrow widths. Show connecting, connected, paused, sign-in, disconnected and unknown states with text or shapes as well as colour. Preserve quick actions and give Wi-Fi recovery a visible place in the main view.
- **Location list.** Combine profiles, favourites, recents, static IPs, countries, cities and datacentres. Match accents, nicknames and exact addresses. Identify a destination by type and provider identity, including its region or exact static address. Never substitute a similarly named server. Retain unavailable favourites with a reason.
- **Static IPs.** Replace the [city-only match](https://github.com/maplepreneur/omarchy-windscribe/blob/309e101433b576e8df5f2410bb019e804da76133/Panel.qml#L1397) with exact comparison against a fresh VPN address after connection checks finish. Show Checking, mismatch or unavailable as appropriate. Hide Rotate IP for a static address. Keep a local star separate from Windscribe’s [IP pinning command](https://github.com/Windscribe/Desktop-App/blob/v2.25.8/src/windscribe-cli/help.cpp#L145-L158).
- **Details.** Reuse the [offline map](../WorldMap.qml), [traffic chart](../Traffic.qml) and [icon](../WindIcon.qml). Map selection filters the list. Reuse shell colours, font, spacing, controls and focus styles. Stop chart sampling and expensive rendering while hidden.

**Pass when** a keyboard user can open the window, type “tor”, select and star the exact Toronto address, connect, reopen and find it again. A regular Toronto connection never marks it active. Repeat on two displays, at small and large scales, in light and dark themes, changing theme during search. Check focus, tab order, long labels, an empty list and a stationary pointer.

## 5. Apply profiles and recover connections

**Requires phases 2 and 4.** Extend [existing profiles](../README.md#profiles) with a primary, optional backup, protocol, port and individual protection overrides. The CLI [accepts a protocol and port per connection](https://github.com/Windscribe/Desktop-App/blob/v2.25.8/src/windscribe-cli/help.cpp#L29-L46). The other [Linux preferences](https://github.com/Windscribe/Desktop-App/blob/v2.25.8/skills/windscribe-cli/references/config.md) affect the whole client.

- **Editor.** Search for both destinations, reject invalid combinations and show the resulting settings with their source. Saving a draft must not connect. Show the protocol and port Windscribe actually used.
- **Switching.** Resolve overrides against current global defaults. Show reductions together and remember approval for the effective rules of that profile. Cancelling leaves the current connection untouched.
- **Restoration.** Record the original values of the settings the manager changes. Recheck them before restoring so external changes are never silently overwritten. On partial failure, stop the switch, restore prior protections where possible and identify anything still unconfirmed.
- **Recovery.** Keep the intended primary separate from the current connection. Windscribe [updates its last location before a connection succeeds](https://github.com/Windscribe/Desktop-App/blob/v2.25.8/src/client/frontend/cli/mainservice.cpp#L94-L127). Try the chosen backup only for a clear destination failure, such as when the CLI [reports Toronto missing or disabled](https://github.com/Windscribe/Desktop-App/blob/v2.25.8/src/windscribe-cli/strings.cpp#L80-L139) and fresh status shows online, signed in and disconnected. Wait while offline. Offer a manual choice for an ambiguous failure.
- **Disconnect.** Apply [Pause, End and backup behaviour](./windscribe-redesign.md#disconnecting-and-reconnecting) to buttons, shortcuts and shell commands. Keep pause separate from the saved preference to reconnect after a drop. Never infer a new primary from a backup or recent connection.

**Pass when** a Work profile stays on Montréal through refreshes and shell reloads, tries its Toronto static IP first on the next reconnect and honours Try primary. Test an absent backup, both destinations failing, an unexpected drop and Stop during fallback. Recheck the hotel flow with a static profile. Confirm an unchanged reduction prompts once and an inherited change prompts again.

## 6. Edit split tunneling rules

**Requires phases 2 and 5.** Add the [profile rule editor](./windscribe-redesign.md#profiles-and-static-ips) to the same protection workflow. Keep existing global split rules intact throughout earlier phases.

- Offer inheritance, Off, Include and Exclude. Windscribe uses [one mode for apps, hostnames, IP addresses and subnets](https://github.com/Windscribe/Desktop-App/blob/v2.25.8/src/client/frontend/frontend-common/backend/backend.cpp#L928-L954). Preview what will bypass the tunnel before switching modes. Block Include with no valid selection. Keep local network access independent.
- Extend the [app picker](../apps.py) with preserved executable paths and Flatpak identifiers. Flag ambiguous launchers and missing apps. Validate IPv4, IPv6, subnet lengths and hostnames using [Windscribe’s address checks](https://github.com/Windscribe/Desktop-App/blob/v2.25.8/src/client/client-common/utils/networkingvalidation.cpp). Explain pasted URLs and unsupported wildcards. Enforce [Windscribe 2.25.8 limits](https://github.com/Windscribe/Desktop-App/blob/v2.25.8/src/client/client-common/types/splittunneling.h#L308-L313) of 50 apps, 50 hostnames and 4,096 IP rules for that version.
- [Windscribe resolves each name](https://github.com/Windscribe/Desktop-App/blob/v2.25.8/src/helper/linux/split_tunneling/hostnames_manager/dns_resolver.cpp#L76-L89) and [routes the resulting addresses](https://github.com/Windscribe/Desktop-App/blob/v2.25.8/src/helper/linux/split_tunneling/hostnames_manager/hostnames_manager.cpp#L82-L119). Explain that subdomains need their own entries and shared addresses may affect other sites. Ordinary DNS changes should not invalidate consent for unchanged names.
- Check changes before saving. Windscribe [reloads the lists, mode and local network access in stages](https://github.com/Windscribe/Desktop-App/blob/v2.25.8/src/client/frontend/frontend-common/backend/preferences/preferences.cpp#L987-L1027). Use a protected reconnect when needed. Pause if the transition cannot be protected. [Existing connections](https://windscribe.com/knowledge-base/articles/what-is-split-tunneling-and-how-to-use-it) may require an app restart. Distinguish saved rules from verified routing.

**Pass when** opposite profiles never inherit one another’s exceptions. Test both modes, Off, inheritance, invalid and duplicate entries, limits, removed apps and interruption during a change. In an isolated environment check actual routes for included and excluded apps and destinations, new and existing connections, simultaneous LAN changes, fallback, Wi-Fi sign-in, pause and return to defaults.

## 7. Verify upgrade and release

**Requires all previous phases.** Complete the following checks on a staged build before following the [release process](../RELEASING.md). The repository distributes `main` directly to users.

### Version 2.0.0 verification

The isolated run used Omarchy 4.6.1-1, Quickshell 0.3.2.r7.g2b4501a-15 and Qt 6.12.1-1. The simulated command output follows Windscribe CLI 2.25.8. The desktop inspector rendered the W offscreen. Two simulated bar instances shared a single service. The window test used actual Qt keyboard events to search for Toronto, star the exact address, request one connection and dismiss a Wi-Fi prompt. With the fake client then reporting no internet and no VPN, the test cancelled a mode change, confirmed a second one, observed that the firewall stayed on and separately confirmed switching it off. Reconnect remained paused.

The test also opened the keyboard guide, browsed Toronto’s servers, starred The 6 and checked the exact simulated CLI request. A dynamically loaded panel opened an independent window connected to the bar service. The test harness uses temporary directories and substitutes for external commands. It cannot verify live packet filtering, portal redirection, desktop focus or a user service surviving logout.

| Check | Required evidence |
| --- | --- |
| Repeatable tests | From a clean checkout run `node tests/model-test.mjs`, `python3 tests/confedit-test.py`, the new simulated service and migration tests, and `omarchy plugin validate .`. All must pass without a personal VPN account. |
| Desktop | Inspect the W with `omarchy agent look plugin .` and exercise the full window on Omarchy. Verify keyboard access, theme changes, monitor changes, shell reload and no duplicate processes. |
| Compatibility | Check install, sign-in, sign-out, update, map, traffic, quick connect, existing mouse actions and [shell commands](https://github.com/maplepreneur/omarchy-windscribe/blob/309e101433b576e8df5f2410bb019e804da76133/Panel.qml#L875-L922). Route actions through the same confirmation rules. Document any changed responses. |
| Privacy | Keep login and two-factor prompts in Windscribe’s terminal. Pass validated arguments, keep maps and search local, and exclude real IPs, network names, routes, account data and app paths from diagnostics and screenshots. |
| Upgrade and rollback | Test both source versions, a clean install, disabled plugin, downgrade and removal during recovery. Retain W placement and original state. Restore temporary changes before retiring the helper. Never replace the whole Windscribe configuration during rollback. |
| Release notes | Update the [README](../README.md), [security notes](../SECURITY.md), version, shortcut guide and screenshots. Document stored data, background writes, temporary Wi-Fi access and recovery limits. Remove the inspiration wording from product copy. Preserve the [licence](../LICENSE) and unofficial status. |

**Hold the release** if a deliberate pause restarts, an unapproved destination connects, the manager misreports protection, settings disappear, or temporary access outlives recovery without warning. Record the tested Omarchy and Windscribe versions and any known limitations alongside the results.
