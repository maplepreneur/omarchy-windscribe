# Security and privacy

## Report a vulnerability

Use [private vulnerability reporting](https://github.com/maplepreneur/omarchy-windscribe/security/advisories/new). Describe the affected version, steps to reproduce, expected behaviour and impact. Keep credentials, raw state files, account details and sensitive network information out of public reports.

## Trust boundaries

This plugin runs inside the Omarchy shell without a sandbox. Review the plugin and its helpers before enabling or updating them. Other processes running under your account can access the shell’s local commands and files, including actions that change the VPN, and can call the CLI directly.

- Windscribe’s Linux CLI and engine own the account, session, firewall and network routes. The plugin passes arguments to local processes and sends requests to the Python manager through standard input. It does not need a separate API key.
- The login, installer instructions and update flow open an Omarchy terminal. The terminal accepts a validated and quoted username from the manager or prompts for it directly. Windscribe handles the password and two-factor challenge. Package installation requires administrator authorization in the terminal.
- The map and location search use local data and Windscribe CLI output. During Wi-Fi sign-in the manager asks NetworkManager to check connectivity and launches a browser. This generates network activity outside the VPN.
- The `debug` shell command reports status flags and counts. Normal status, CLI errors, screenshots and connection lists can contain sensitive addresses, locations or app information. Inspect them before sharing.

The manager window runs as a separate Quickshell client so the desktop can give it its own icon. It uses a per-window Unix socket in the user’s private runtime directory to send requests to the existing Omarchy service and receive the location list, current status and profile data. The bar and the window share one VPN command queue. If the separate client cannot start, the panel falls back to an in-shell window.

## Local data

| Location | Purpose |
| --- | --- |
| `$XDG_STATE_HOME/omarchy-windscribe/manager-v2.json` | Profiles, static addresses, destinations, favourites, recent connections, pause and retry state, remembered approvals, previous preferences and pending recovery. Rules can contain executable paths, Flatpak IDs and private network destinations. |
| `state.json` in the same directory | Original state retained for rollback from older installations. |
| `portal.json` in the same directory | While sign-in is active or restoration remains pending, stores previous firewall state, a deadline, boot and operation identifiers, and a hash of the Wi-Fi connection identity. |
| `$XDG_CONFIG_HOME/systemd/user/` | During sign-in, two `omarchy-windscribe-portal-*.service` files and links in `default.target.wants` and `graphical-session.target.wants`. These record the recovery command, paths and a random operation ID. |
| `$XDG_CONFIG_HOME/Windscribe/windscribe_cli.conf` | Windscribe’s Linux CLI preferences. Changes may also leave a recovery journal or staged files beside this file. |
| `$XDG_RUNTIME_DIR` | Coordination locks. The manager falls back to its state directory, and the preferences writer to the system temporary directory. |

Default state and config roots are `~/.local/state` and `~/.config`. The manager writes private files through temporary files and atomic replacement. These files are not encrypted. Secure your account and backups. The app picker scans local desktop entries. The traffic graph reads kernel interface counters.

## Preference changes

The manager can change settings when you edit protection, activate or end a profile, approve a change to Windscribe Auto-connect, change routes or request Wi-Fi sign-in. Restoring a previous configuration can also write settings in the background. Closing the window leaves the shared service running.

[protections.py](protections.py) checks supported settings and expected values. [confedit.py](confedit.py) reads fresh data, preserves unrelated bytes and file permissions, and commits a group of related keys together. It refuses missing settings. When another writer changes a relevant value, review the current settings before retrying.

The helper coordinates writers with a lock. On supporting Linux systems it swaps files atomically and uses file identities and a journal to recover overlapping Windscribe saves. If the filesystem lacks atomic exchange support, a small race remains between the final identity check and rename. Ambiguous older journals can block a change. Keep the journal and associated files for recovery.

**Saved preferences and live protection are different observations.** Windscribe can load several settings in stages. The CLI may display Always On based on the saved mode alone. A confirmed save or status message cannot prove how every packet is routed. Recheck sensitive traffic after a profile or rule change, especially for apps with existing connections.

When changing routes the manager requests the firewall, checks Always On mode before disconnecting and records the pending transition. A failed reconnect may keep the firewall on until you explicitly stop or recover. Review any conflicting external edits before continuing. Automated retries run only while the Omarchy service is available. Windscribe’s independent Auto-connect can reconnect outside this workflow if enabled.

## Temporary Wi-Fi access

**Wi-Fi sign-in never changes the saved firewall mode.** It requires Auto or Manual and a confirmed live firewall state. If the saved mode or live status indicates Always On or Always On+, sign-in is unavailable. The manager checks before pausing retries. The helper checks again before disconnecting and before turning off the firewall. The offline Protection controls remain a separate, explicit way to change the saved mode.

**The exception applies to the device.** With a disconnected tunnel and the firewall off, any app may send traffic outside the VPN. Pause sensitive activity before granting access. A network hint never authorizes lowering protection.

After confirmation, the manager saves recovery state and registers two temporary systemd user services. It checks both login targets and waits for the watcher to read the matching journal before disconnecting or lowering the firewall. If setup fails, sign-in stops with the original protection intact. It opens `http://ping.omacom.io/nm-check.txt` in the browser to trigger the portal redirect. Confirm that the login page belongs to the expected network before sharing information.

The watcher checks the original Wi-Fi connection. Recovery starts on full connectivity there, leaving the network, manual restoration or the five-minute deadline. Sleep counts toward this deadline. On logout or orderly shutdown, the watcher’s stop hook requests recovery before the Windscribe user service stops.

If recovery is interrupted, the next user session runs a preparation step before `windscribe.service` starts. The watcher then retries live confirmation independently of Omarchy. External mode changes may require review. Once recovery is confirmed, the plugin removes the temporary services, links and journal.

**Upgrades from 2.1.1 and earlier** can encounter a pending sign-in that already switched Always On or Always On+ to Auto. Recovery starts immediately for these records and can restore the original saved mode offline. User services cannot protect traffic before the user manager starts. New sign-ins never make that switch. The plugin does not install a system-wide firewall or change system boot order.

If restoration fails, use **Restore now**, check the local Windscribe service and confirm the firewall and connection status. Keep the plugin installed and preserve the recovery files until the manager confirms restoration. Do not assume that closing the window, logging out or waiting five minutes has restored the firewall.
