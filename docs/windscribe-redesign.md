# Windscribe for Omarchy

Open the Windscribe manager from the W or a shortcut, find a location and see which protections are active. If the VPN cannot connect, stop retries and sign in to hotel Wi-Fi from the same window.

[Implementation roadmap](./windscribe-roadmap.md) · [Interactive window design](./windscribe-window.html)

The manager is a front end for [Windscribe’s Linux CLI](https://github.com/Windscribe/Desktop-App/blob/v2.25.8/src/windscribe-cli/help.cpp#L28-L92). Omarchy manages navigation, favourites, profiles and retries. Windscribe owns the connection and firewall. Some protections require changes to Windscribe’s saved preferences through the [existing helper](../confedit.py).

## In scope

- Keep the W in the top bar as the connection indicator. Clicking it opens the full manager.
- Open the same manager with a global shortcut, ready to search. Make every control reachable by keyboard.
- Use a split view by default. Switch to a compact layout automatically when space is limited.
- Search VPN locations and save favourites for quick access.
- Save a location, optional backup, protocol and port in each connection profile.
- Keep a working backup connected until the next reconnect or a manual request to try the primary.
- Have one service in the Omarchy shell manage automatic connections, pauses and profile recovery while Windscribe runs the VPN.
- Let each profile independently inherit or override firewall mode, auto-reconnect, local network access and split tunneling.
- Let each profile specify which apps, domains, IP addresses and subnets use or bypass the VPN.
- Ask once before applying a configuration that reduces protection. Ask again if the resulting rules change.
- Keep static IPs easy to find and distinguish from regular locations in the same city.
- Make the firewall and Always On controls reliable and show what Windscribe has confirmed.
- Keep the controls for stopping retries and changing Always On available offline and during a failed connection attempt.
- Add Wi-Fi sign-in with automatic restoration as soon as internet access returns, a five-minute timeout and a Restore now button.
- Let people choose between pausing a profile and ending it when those actions have different effects on protection.
- Follow the active Omarchy theme when it changes.
- Use Windscribe for Omarchy as the product name. Preserve the attribution in the [licence](../LICENSE).

## Opening the manager

**Keep search and connection status visible together.** The W and the keyboard shortcut open one floating window. On a wide screen, search, favourites, static IPs and profiles sit on the left. The right side shows the connection, firewall mode, automatic reconnect, offline map and traffic graph.

**Adapt to the available width.** When two columns no longer fit, keep the current location and protection summary above search. Move the map and graph into Details. The user can still search and switch locations without scrolling through the map.

**Find the exact destination.** Open the manager and type “tor”. A Toronto static IP, a regular Toronto server and a Work profile that uses Toronto should be separate results. A star saves that specific destination without changing the connection. Mark the static IP active only after a fresh VPN address matches it exactly.

**Keyboard controls.** The [optional shortcut](../README.md#shortcuts) opens or focuses the manager. Its installer checks for conflicts before assigning it. Press F1 inside the manager to see the guide.

| Task | Keys |
| --- | --- |
| Open or focus the manager | Super+Shift+V when installed |
| Focus search and move through results | Ctrl+F, then ↑ or ↓. Use /, J and K in the results. |
| Browse a city’s servers and return | → and ← |
| Open Locations or Protection | Ctrl+1 or Ctrl+2 |
| Create or save a profile | Ctrl+N or Ctrl+S |
| Connect to the selected destination | Enter |
| Save or remove a favourite | F on the selected row |
| Edit a profile | E on the selected profile |
| Move between controls, including Wi-Fi sign-in | Tab and Shift+Tab |
| Dismiss a dialog, clear search or close the manager | Escape, one level at a time |

Typing in a field only enters text. Moving the selection, starring a result or exploring the map must never start a connection.

The [interactive design](./windscribe-window.html) uses simulated data and never contacts Windscribe. Try searching for “tor”, starring a row and choosing Disconnect. It illustrates the opening layout and disconnect choices. See the [working manager and editor screenshots](../README.md) for the implemented controls.

## Getting online at a hotel

**Make recovery available from the main window.** The user joined hotel Wi-Fi that required signing in before Windscribe could connect. They could not turn off Always On to reach the sign-in page. Neither a working tunnel nor internet access should be needed to stop automatic retries or change the firewall locally.

**Offer Wi-Fi sign-in in Auto or Manual mode.** Keep Always On and Always On+ intact and offer to open Protection for offline review. When sign-in is available, ask for confirmation each time before temporarily pausing retries and lowering the firewall. Explain that other apps can also use the network outside the VPN during sign-in. Open the hotel’s login page and keep a warning on the W while protection is suspended.

**Restore protection automatically.** Start restoration as soon as that Wi-Fi gains internet access or five minutes elapse, whichever comes first. Show the countdown and **Restore now** throughout sign-in. Opening the page again must never extend the deadline.

**Restore first, then reconnect.** Return to the previous protections before resuming the active profile with its saved primary. Honour an earlier pause or a newer Stop request. If Windscribe is unavailable, show “Protection not confirmed” with a retry action until the manager can confirm the result.

**Keep permanent changes separate from a temporary pause.** The user must be able to turn off auto-reconnect or change firewall mode directly. Explain if the firewall is still blocking traffic after either change. Keep these actions reachable by keyboard, even while the manager is checking the account.

## Protection controls

**Test all four reported problems.** Switches can revert or ignore clicks. A displayed change may never reach Windscribe. Disconnecting can lead to another connection or blocked internet. It can also be hard to tell which protections are active.

**Separate the settings that are easy to confuse.** The proposed labels are **Firewall mode** for the saved policy, **Firewall now** for what Windscribe reports and **Auto-reconnect** for the manager’s retry setting. If changing one leaves internet access blocked, explain why and show the relevant control.

| What happens | What the user sees beside the affected control |
| --- | --- |
| A change is in progress | The last confirmed value and “Applying…” |
| Writing the preference fails | “Couldn’t save” with the reason and “Retry save” |
| The preference was saved but the client has yet to confirm it | “Saved · Waiting for Windscribe” |
| A fresh report is unavailable | “Can’t confirm” and “Refresh status” |

Keep a failure visible until it is resolved or dismissed. If the CLI can only report a saved setting, label it “Saved” and explain how to check its effect. Pause any switch that depends on a protection the manager cannot confirm.

## Profiles and static IPs

**Keep global defaults and override only what changes.** Each of the four protections has its own “Use global” option. A profile can change one setting without copying or changing the other three. The connection protocol and port are separate from these protections.

For example, these settings would let someone use stricter protection at work and keep other profiles in sync with their defaults. The values are illustrative.

| Setting | Global preference | Work profile | Result while using Work |
| --- | --- | --- | --- |
| Firewall mode | Auto | Always On | Always On |
| Auto-reconnect | On | Use global | On |
| Local network access | Allow | Block | Block |
| Split tunneling | Spotify bypasses the VPN | Off | All apps use the VPN |

**Save split tunneling rules per profile.** Start with a searchable app list. Under Advanced, let users add, edit and remove domains, IP addresses and subnets. Keep local network access separate.

**Use one mode for the whole list.** A profile can inherit the global rules, turn split tunneling off or choose one of the two modes below. Show the effect on both apps and destinations before applying a change. Switching profiles must not carry the previous profile’s exceptions into the next one.

| Mode | Traffic that matches an app or destination | Other traffic |
| --- | --- | --- |
| Include | Uses the VPN | Bypasses the VPN |
| Exclude | Bypasses the VPN | Uses the VPN |

**Confirm a reduction in protection once per configuration.** Before applying a profile that reduces protection, show the changes together and ask for confirmation. Remember that approval for the profile’s effective rules, including inherited settings. Reusing those rules needs no further prompts. If a change creates a different set of reduced protections, ask again before applying it.

For example, the first switch from Work to Home could let Spotify bypass the VPN and restore local network access. A later switch with the same rules goes straight through. Adding Firefox to Home’s exceptions requires fresh confirmation, even if it came from a change to global settings.

**Choose a backup per profile.** When automatic reconnect cannot reach a profile’s static IP, it may try the backup the user chose for that profile. Without a configured backup, it must not pick another destination on its own.

For example, a Work profile could use a Toronto static IP with a regular Montréal server as its backup. The following labels illustrate how the manager could distinguish the saved profile from the actual connection.

| What Windscribe confirms | Proposed display |
| --- | --- |
| The exact Toronto address is active | Work · Toronto · Static IP verified |
| Toronto is unavailable and the backup is connecting | Work · Connecting to Montréal backup |
| The Montréal connection succeeds | Work · Montréal · Using backup |
| Neither connection succeeds | Work · Disconnected · Couldn’t connect to either location |

## Disconnecting and reconnecting

**Let Omarchy manage automatic connections.** A single background service in the Omarchy shell coordinates the W on every monitor, the manager window and keyboard commands. Closing the window leaves the connection and profile recovery running. Profile automation requires the shell to be running with the plugin enabled. Windscribe continues to operate the tunnel and firewall.

**Offer a one-time setup for profile automation.** Check that the service is ready and read Windscribe’s [saved Auto-connect setting](https://github.com/Windscribe/Desktop-App/blob/v2.25.8/skills/windscribe-cli/references/config.md#L15-L22). If enabled, explain the startup tradeoff and offer to turn it off. Change that setting only with the user’s agreement and leave other preferences intact.

| Setup outcome | What happens after a network change |
| --- | --- |
| Windscribe Auto-connect is off and profile recovery is enabled | The manager follows the profile’s primary, backup and pause settings while the Omarchy shell runs. |
| The user keeps Windscribe Auto-connect | [Windscribe may choose its last or best location](https://github.com/Windscribe/Desktop-App/blob/v2.25.8/src/client/frontend/frontend-common/backend/backend.cpp#L878-L906) without the shell. Keep automatic profile retries off and allow manual connections. |
| The setting is unreadable or changes outside the manager | Explain the conflict and pause competing retries until the user resolves it. |

**Respect a deliberate disconnect.** When pausing and ending the profile have different consequences, offer both actions and explain what will happen to internet access before acting. When the outcomes are the same, one Disconnect action is enough. Both actions suspend automatic reconnect and cancel pending backup attempts.

For example, Work sets the firewall to Always On while the global setting is Auto.

| Action | Result |
| --- | --- |
| Pause Work | Disconnect and keep the firewall on. Internet access stays blocked until the VPN resumes or the user changes protection. |
| End Work | Restore global protection settings and disconnect. Allow internet access outside the VPN in this example. Automatic reconnect remains paused. |

**Recover from an unexpected drop.** When automatic reconnect is enabled, a dropped connection triggers recovery. Keep the active profile’s protections during recovery and while connected to its backup.

**Keep a working backup connected.** Show “Using backup” and offer “Try primary” with the saved location’s name. While the backup is working, skip periodic connection attempts. Start with the saved primary on the next reconnect, including when the user resumes a paused profile.

For example, Windscribe’s [static IP list](https://github.com/Windscribe/Desktop-App/blob/v2.25.8/src/client/frontend/frontend-common/localipcserver/localipcserver.cpp#L114-L122) cannot confirm when Toronto is reachable again. Trying it can [interrupt a working Montréal connection](https://github.com/Windscribe/Desktop-App/blob/v2.25.8/src/client/frontend/frontend-common/localipcserver/localipcserver.cpp#L159-L206). Explain that risk beside “Try Toronto”.

## Delivery plan

The [detailed roadmap](./windscribe-roadmap.md) covers the architecture, existing code, dependencies, migration, tests and release criteria. Each phase has a result the user can verify.

| Phase | What should work by the end |
| --- | --- |
| [1. Stop a failed connection](./windscribe-roadmap.md#1-stop-a-failed-connection) | Stop retries immediately even when the network cannot reach Windscribe. |
| [2. Share status and protection controls](./windscribe-roadmap.md#2-share-status-and-protection-controls) | Every monitor shows the same confirmed state. Existing settings survive the upgrade. |
| [3. Restore protection after Wi-Fi sign-in](./windscribe-roadmap.md#3-restore-protection-after-wi-fi-sign-in) | Complete the hotel login, restore protection and resume the intended connection. |
| [4. Open the manager and find a location](./windscribe-roadmap.md#4-open-the-manager-and-find-a-location) | Use the W or a shortcut to find, star and connect to an exact destination. |
| [5. Apply profiles and recover connections](./windscribe-roadmap.md#5-apply-profiles-and-recover-connections) | Switch profiles, honour pauses and recover using only the chosen backup. |
| [6. Edit split tunneling rules](./windscribe-roadmap.md#6-edit-split-tunneling-rules) | Control which apps and destinations use the VPN, with clear previews. |
| [7. Verify upgrade and release](./windscribe-roadmap.md#7-verify-upgrade-and-release) | Demonstrate safe upgrades, recovery and rollback on Omarchy. |

## Open questions

No product decisions remain open. The proposed implementation still needs testing on Omarchy. In particular, verify window focus, firewall restoration during an interruption and actual split tunneling routes. A saved preference alone cannot prove that traffic follows it.
