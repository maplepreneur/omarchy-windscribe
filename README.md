# Windscribe for Omarchy

Click the **W** in the bar or use a shortcut to search Windscribe locations, save favourites and switch profiles. The floating manager follows your Omarchy theme. It controls the official Windscribe CLI, which owns the VPN connection. Closing the window leaves the VPN running.

![Windscribe manager with a searchable location list and connection details](preview.png)

[Compact view](docs/panel.png) · [Search](docs/city-list.png) · [Servers](docs/servers.png) · [Shortcuts](docs/shortcuts.png) · [Profiles](docs/profile.png) · [Protection](docs/protection-tab.png) · [Wi-Fi sign-in](docs/wifi-sign-in.png) · [Split tunneling](docs/split-tunneling.png) · [Light theme](docs/light.png)

[Setup](#setup) · [Shortcuts](#shortcuts) · [Locations](#find-a-location) · [Profiles](#profiles) · [Protection](#protection) · [Hotel Wi-Fi](#hotel-wi-fi) · [Split tunneling](#split-tunneling) · [Updates](#updates-and-removal)

## Setup

You need Omarchy with its Quickshell bar, Python 3, a [Windscribe account](https://windscribe.com) and the **standalone Linux CLI**. A free account works within its location and usage limits. Static addresses require a matching allocation on your account. The manager uses the CLI edition’s local preferences. The Linux GUI edition manages its own settings.

1. Already have the W? [Update the installed plugin](#updates-and-removal). For a new installation, review the [source](https://github.com/maplepreneur/omarchy-windscribe) before enabling it. Plugins run inside your shell.

   ```bash
   omarchy plugin add https://github.com/maplepreneur/omarchy-windscribe --enable
   ```

2. Click **W**. If the CLI is missing, follow the installation instructions. Version 2 targets [Windscribe CLI 2.25.8](https://github.com/Windscribe/Desktop-App/releases/tag/v2.25.8). On Arch Linux x86_64 download the exact CLI package from the release and verify its published SHA-256 before installation.

   ```bash
   cd ~/Downloads &&
     echo 'c469f7cff7b747076beecc6fa811ae7de515282af39e34fcda282729ee2919b3  windscribe-cli_2.25.8_amd64.pkg.tar.zst' |
     sha256sum -c - &&
     sudo pacman -U windscribe-cli_2.25.8_amd64.pkg.tar.zst
   ```

   The installer runs only after the checksum matches. For a different release, use its exact filename and verified digest. The CLI package needs nftables, the `windscribe-helper` system service and the `windscribe` user service.

3. Choose **Sign in**. Enter your username, password and two-factor code when prompted in the terminal. Choose a location to connect. Wait for the connection report before relying on it.

### Window icon

To show the Windscribe W in the titlebar and dock, register the icon from the installed plugin. This creates a hidden desktop entry specific to the manager. Close and reopen the manager to see the change.

```bash
cd "$HOME/.config/omarchy/plugins/io.github.maplepreneur.omarchy-windscribe" &&
  python3 window.py install-icon
```

## Shortcuts

Click **W**, then press **F1** or click **Shortcuts** to see the keyboard guide. To open the manager from anywhere with **Super+Shift+V**, install the optional global shortcut.

```bash
cd "$HOME/.config/omarchy/plugins/io.github.maplepreneur.omarchy-windscribe" &&
  ./bin/windscribe-shortcut check &&
  ./bin/windscribe-shortcut install
```

The installer checks Hyprland for conflicts, adds one marked line to `~/.config/hypr/bindings.lua` and reloads Hyprland. It uses `xkbcli` and your first keyboard layout to check physical keycodes. If registration fails, it reverts its change.

To choose another shortcut, run `./bin/windscribe-shortcut install --key "SUPER+CTRL+F12"` in that directory. For a manual binding, use this command.

```bash
omarchy shell io.github.maplepreneur.omarchy-windscribe open
```

| Action | Keys |
| --- | --- |
| Show or hide the keyboard guide | F1 |
| Browse a city’s servers and return | → and ← |
| Focus search | Ctrl+F or / from the results |
| Move through locations | ↑ and ↓, or K and J in the results |
| Connect to the selected row | Enter |
| Add or remove a favourite | F on a location |
| Open Locations or Protection | Ctrl+1 or Ctrl+2 |
| Create a profile | Ctrl+N |
| Edit the selected profile | E |
| Save a profile or split tunneling rules | Ctrl+S |
| Move through controls | Tab or Shift+Tab |
| Go back or close the window | Escape |

Left-click **W** to open the manager. Right-click to connect, resume or disconnect. Middle-click to refresh. In the bar settings you can change desktop notifications and the normal status interval, which defaults to four seconds.

For scripts, replace `open` with `status`, `refresh`, `tab protection`, `connect`, `connectCity "Toronto"`, `disconnect`, `stop` or `resume`. For a static IP, use `connectStatic` followed by your assigned address. A reply of `queued` or `requested` means the manager received the command. Check the manager for confirmation prompts and the final state.

## Find a location

Type a country, region, city, datacentre, profile name or static address. For example, searching for *tor* can show Toronto, a named Toronto datacentre, your Toronto static IP and a Work profile that uses it. A star saves a destination locally without connecting to it or pinning your current public IP.

To pick a Toronto server, click the server count on the Toronto city row or highlight the city and press **→**. Highlight **The 6**. Searching for *The Six* or *The 6* also finds it. Press **F** to save that server, **Ctrl+N** to start a profile with it selected, or **Enter** to connect. The server name identifies a Windscribe datacentre. Its IP can change.

Look for the same icon in search, favourites, recent locations and profile menus. A house marks a static IP, a pin means any server in a city, and a flag means any server in a region. Named servers have individual icons, including a clawed basketball for Toronto’s **The 6** and a bear for Chicago’s **Cub**. The artwork is bundled with the plugin and follows your theme. New names use a server rack until they get their own drawing.

Choose the **static IP** row when a service expects that address. The manager compares the VPN address reported by Windscribe with the exact static IP. A city match alone cannot verify a static address. Rotation is for ordinary connections.

The map uses bundled coordinates. Click a city on the map to filter the list. On smaller screens, open **Details** for the map and traffic graph. The graph samples the first matching `utun` interface once a second while the window is open. It may be inaccurate with multiple tunnels.

## Profiles

Save a name, colour, primary destination, optional backup, protocol and port. Each profile can inherit or override firewall mode, auto-reconnect, LAN access and split tunneling. Saving a profile leaves the current connection alone. Select it to apply changes.

- **Backups.** Choose a backup only if you are happy to use that address. A regular backup may lose access to services that require your static IP. With auto-reconnect enabled, the manager can try a configured backup for a confirmed location failure. If the network is down it waits for connectivity. For ambiguous failures, retry or choose the backup manually.
- **Returning to the primary.** A working backup stays connected until the next reconnect. Trying the primary early can interrupt the current connection.
- **Reduced protection.** Review changes such as allowing local network access or letting an app bypass the VPN. A profile remembers approval for its effective settings. Changed rules can require new approval.
- **Pause and End.** Pausing keeps the profile’s protections and stops retries. Ending the profile restores global preferences and stops retries. If the profile uses Always On, pausing can leave internet access blocked. Review the disconnect choices before proceeding.

## Protection

| Control | What it changes |
| --- | --- |
| Firewall mode | Windscribe’s saved policy. Auto follows the connection. Always On continues blocking outside traffic while disconnected. Profiles also offer Manual, which leaves the switch to you. |
| Firewall now | The firewall state Windscribe reports. Change Always On mode before turning off the firewall. |
| Auto-reconnect | Whether the Omarchy service tries again after a drop. Turning this off leaves the firewall as it was. |
| Local network | Whether Windscribe allows LAN traffic under its firewall policy. |

**Stop** cancels the manager’s retries even when a VPN connection cannot be established. You can also use `omarchy shell io.github.maplepreneur.omarchy-windscribe stop`. If the local Windscribe service is unavailable, the manager cannot confirm disconnection or firewall changes. Check the warning and retry after the service returns.

To leave Always On permanently, open **Protection** and choose **Use Auto** beside **Firewall mode**. If a profile controls the setting, end the profile or edit and reapply it. After disconnecting, check **Firewall now**. It can remain on until you explicitly turn it off. Turning it off lets apps use the network outside the VPN. For a temporary sign-in, use the Wi-Fi flow below.

Windscribe’s own Auto-connect can choose a location independently. Profile automation needs that setting off. Agree to the change to let the plugin handle recovery, or keep Windscribe in control and use manual connections. The manager can retry while Omarchy’s shell runs with the plugin enabled. An active VPN and its firewall are managed by Windscribe.

## Hotel Wi-Fi

If a hotel or airport needs a login page before the VPN can connect, join its Wi-Fi and choose **Wi-Fi sign-in**. You can start this manually even when the portal was not detected.

**Always On and Always On+ block temporary sign-in.** The plugin keeps your boot protection intact. Choose **Open Protection** to review the firewall mode offline. If you deliberately change modes, that change persists across restarts. Sign-in will leave the new mode in place. Switch back yourself when you are ready.

With **Auto** or **Manual** mode selected, follow these steps.

1. If asked, disable Windscribe’s own Auto-connect and choose **Wi-Fi sign-in** again. Sign-in needs one active Wi-Fi connection, NetworkManager, a working local Windscribe service, a systemd user session and Omarchy’s web app launcher.
2. Review the warning and confirm this sign-in. **Other apps can use the network outside the VPN while the firewall is off.** The W shows a warning during the exception.
3. Sign in through the browser. Recovery starts when Wi-Fi gets internet access, you leave the network, you log out, or five minutes pass. Choose **Restore now** to finish sooner. The previous connection can resume after recovery unless you deliberately paused it.

Use **Don’t resume** to stay disconnected after sign-in. If the manager cannot identify a connection started elsewhere, it asks you to choose a destination. If NetworkManager has connectivity checks disabled, use **Restore now** as soon as you finish signing in.

Before turning off the firewall, the plugin registers recovery with systemd. If shutdown interrupts recovery, systemd tries again at login, even if the W is closed. Auto and Manual do not provide Always On’s boot protection. If protection remains unconfirmed, choose **Restore now** and check the firewall before using sensitive apps. See [recovery details](SECURITY.md#temporary-wi-fi-access).

## Split tunneling

Choose apps in the searchable list. Under **Advanced**, add exact hostnames, IPv4 or IPv6 addresses and aligned subnets such as `192.0.2.0/24`. One mode applies to all selected apps and destinations.

| Mode | Selected traffic | Other traffic |
| --- | --- | --- |
| Off | VPN | VPN |
| Include | VPN | Outside the VPN |
| Exclude | Outside the VPN | VPN |

This table assumes a connected VPN. Include needs at least one valid selection. Windscribe 2.25.8 supports 50 apps, 50 hostnames and 4,096 IP rules. The picker recognises executable paths and Flatpak app IDs and filters out shared launchers. Review missing apps before applying a list.

Enter `example.com` and `www.example.com` separately. Hostnames resolve to addresses, so other sites sharing an address may follow the same rule. Rules can require a protected reconnect. Restart affected apps to refresh existing connections. A saved rule alone cannot confirm where traffic goes.

## Updates and removal

**Upgrading from a checkout installed before 2.1.0?** The repository history was rewritten to remove private data. The normal updater cannot fast-forward those installations. Finish Wi-Fi sign-in, end any active profile, and save any local edits. Follow the removal instructions below, then [install a fresh copy](#setup). Keep your local state directory. Future updates use the normal command.

Omarchy installs and updates from the repository’s default branch (`main`). The [marketplace listing](https://plugins.omarchy.org/plugin.html?id=io.github.maplepreneur.omarchy-windscribe) verifies a specific commit, which can be older than the code you install. Review the proposed changes before accepting an update.

```bash
omarchy plugin update io.github.maplepreneur.omarchy-windscribe
```

If you have local edits, back them up before updating. Omarchy requires a Git fast-forward and reloads plugins after a successful update. If the old widget still appears, run `omarchy restart shell` to restart the desktop shell.

On its first run v2 imports supported profiles and recents into `manager-v2.json` and leaves `state.json` for rollback. Old Last used profiles and static profiles saved by city need an exact destination before connecting. Changes made in v2 do not sync back to v1. Review the older reconnect setting before starting an older build.

Finish Wi-Fi recovery, end active profiles and check the firewall before disabling, downgrading or removing the plugin. If you installed the optional shortcut, remove it first.

```bash
"$HOME/.config/omarchy/plugins/io.github.maplepreneur.omarchy-windscribe/bin/windscribe-shortcut" remove
```

If you registered the icon, remove the manager’s desktop entry from `~/.local/share/applications/io.github.maplepreneur.omarchy-windscribe.desktop` (or `$XDG_DATA_HOME/applications` if set). Then uninstall the plugin.

```bash
omarchy plugin remove io.github.maplepreneur.omarchy-windscribe
```

Removal does not sign you out of Windscribe or reset its settings. The state directory, normally `~/.local/state/omarchy-windscribe/`, may remain. Keep any outstanding recovery data until the firewall and preferences are confirmed.

## Troubleshooting

- Check the current report with `windscribe-cli status`. It may include your IP address and account usage.
- For a bug report, use `omarchy shell io.github.maplepreneur.omarchy-windscribe debug`. Review the output before sharing it. Report sensitive issues [privately](SECURITY.md).
- See the [product guide](docs/windscribe-redesign.md) and [test plan](docs/windscribe-roadmap.md) for more examples and release criteria.

## Local checks

Run `tests/check` from this checkout with Node.js, Python 3, Omarchy, Quickshell and QtTest installed. The tests use temporary state, a simulated CLI and an offscreen window. They leave your connection and desktop settings alone. Pass an existing directory to save the screenshots.

```bash
tests/check
```

The [release checklist](docs/windscribe-roadmap.md#7-verify-upgrade-and-release) also covers real desktop, network and recovery tests.

## Credits

Map data comes from [Natural Earth](https://www.naturalearthdata.com/). Windscribe and its W mark belong to Windscribe Limited. This unofficial community plugin is independent of Windscribe Limited and has no endorsement from it. See the [MIT licence and attribution](LICENSE).
