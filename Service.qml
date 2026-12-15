import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import "Model.js" as Model

Item {
  id: root
  property var shell
  property var settings: ({})
  // Only the app window has a transport. It presents the shell's state and
  // sends it actions, without running a second worker or reconnect timer.
  property var transport
  property bool hostingWindow: false
  property string openShortcut: ""
  FileView {
    path: root.transport ? "" : (Quickshell.env("XDG_CONFIG_HOME") || Quickshell.env("HOME") + "/.config") + "/hypr/bindings.lua"
    watchChanges: !root.transport
    printErrors: false
    onFileChanged: reload()
    onLoaded: {
      const match = text().match(/^o\.bind\("([A-Z0-9 +]+)", "Windscribe manager", "omarchy shell io\.github\.maplepreneur\.omarchy-windscribe open"\).*-- managed by omarchy-windscribe shortcut/m)
      root.openShortcut = match ? match[1].split(" + ").map(k => k[0] + k.slice(1).toLowerCase()).join("+") : ""
    }
    onLoadFailed: if (!root.transport) root.openShortcut = ""
  }
  readonly property var viewFields: ["installed","data","prefs","actual","wifi","status","statusError",
    "prefsError","conflict","autoEnabled","ports","prompt","notice","lastError","failure","task",
    "portalHint","halted","initial","openShortcut"]
  readonly property string pluginId: "io.github.maplepreneur.omarchy-windscribe"
  readonly property string stateDir: (Quickshell.env("XDG_STATE_HOME") || Quickshell.env("HOME") + "/.local/state") + "/omarchy-windscribe"
  readonly property string cliLockPath: (Quickshell.env("XDG_RUNTIME_DIR") || stateDir) + "/omarchy-windscribe-cli.lock"
  function script(file) { return decodeURIComponent(Qt.resolvedUrl(file).toString().replace(/^file:\/\//, "")) }
  property bool panelOpen: false
  property bool installed: true
  property bool installing: false
  property var data: ({})
  property var prefs: ({})
  property var actual: ({})
  property var wifi: ({})
  property var status: Model.parseStatus("")
  property string statusError: ""
  property string prefsError: ""
  property bool conflict: false
  property bool autoEnabled: false
  property var places: []
  property var statics: []
  property var destinations: Model.destinations("", [])
  property var apps: []
  property var ports: ({})
  property var prompt: null
  property string notice: ""
  property string lastError: ""
  property var failure: null
  property var queue: []
  property var task: null
  property bool portalHint: false
  property bool offeredNative: false
  property bool halted: false
  property bool initial: true
  readonly property var active: data.active && data.active.id ? data.active : null
  readonly property var target: data.usingBackup && active ? active.backup : data.target
  readonly property string firewallLabel: statusError ? "Unknown" : status.firewall || "Unknown"
  readonly property string retryLabel: data.paused || halted ? "Paused" : !autoEnabled ? "Off" :
                                      actual.native === false ? "On" : "Check settings"
  readonly property bool busy: task !== null && ["poll","ports","catalog"].indexOf(task.action) === -1
  readonly property bool signedIn: status.signedIn === true
  readonly property bool connected: !!(status.connected && !status.checking && !status.interference && !statusError)
  readonly property bool working: !!(data.pending || status.connecting || status.checking || status.disconnecting)
  readonly property string currentCity: statusError ? "" : Model.splitPlace(status.where).city
  readonly property var currentPlace: places.find(p => p.city === currentCity) || null
  readonly property bool staticVerified: connected && (!target || target.args[0] !== "static" ||
                                         target.args[1] + " (VPN)" === status.ip) &&
                                         statics.some(s => s.ip + " (VPN)" === status.ip)
  readonly property bool retryWaiting: !connected && !working && !data.paused &&
                                      !!(data.wifiResume || (autoEnabled && data.target && !data.needsChoice))
  readonly property bool attention: !!(statusError || wifi.error || data.transition || conflict || status.interference || data.failure)
  readonly property string summary: {
    if (wifi.active) return wifi.error ? "Protection not confirmed" : "Wi-Fi sign-in"
    if (!installed) return "CLI missing"
    if (initial) return "Checking"
    if (statusError) return "Status unknown"
    if (status.interference) return "Network interference"
    if (status.disconnecting) return "Disconnecting"
    if (status.checking) return "Checking connection"
    if (working) return data.usingBackup ? "Connecting to backup" : "Connecting"
    if (connected) return data.usingBackup ? "Using backup" : "Connected"
    if (!signedIn) return status.loginError || status.statusText
    if (data.paused) return "Paused"
    if (retryWaiting && actual.native === false && !conflict) return "Waiting to reconnect"
    return "Disconnected"
  }
  signal completed(var request, var result)
  signal navigation(string page, string query)

  function open(page, query) {
    if (shell) shell.summon(pluginId, JSON.stringify({page:page || "locations", query:query || ""}))
  }
  function close() { if (shell) shell.hide(pluginId) }
  function quickAction() {
    if (wifi.active || !signedIn || statusError) open()
    else if (working || retryWaiting) send({action:"stop"})
    else if (connected) disconnect()
    else if (data.paused && data.target) send({action:"resume"})
    else send({action:"connect",row:destinations[0]})
  }
  function disconnect() {
    if (active && (Object.keys(data.original || {}).length || active.auto != null) && !data.routing) {
      open("disconnect")
    } else send({action:"stop"})
  }
  function refresh() {
    send({action:"poll"})
    if (signedIn && panelOpen) send({action:"catalog"})
  }
  function loadPorts(protocol) {
    if (protocol && protocol !== "Auto" && !ports[protocol]) send({action:"ports",protocol:protocol})
  }
  function loadApps() { if (!appProc.running) appProc.running = true }
  function screenOpened() {
    panelOpen = true
    if (!places.length && !cityProc.running) cityProc.running = true
    if (!transport) refresh()
  }
  function send(req) {
    if (transport) { transport.post({request:req}); return }
    const stop = req.action === "stop" || req.action === "end"
    if (req.action === "poll") req.halt = halted
    if (stop) {
      halted = true
      prompt = null
      queue = queue.filter(t => !["connect","primary","backup","resume","poll","wifi","rotate"].includes(t.action)
                           && !(t.patch && t.patch.auto === true))
    }
    if (req.action === "poll" && (task || queue.length)) return
    if ((task && JSON.stringify(req) === JSON.stringify(task)) ||
        queue.some(t => JSON.stringify(t) === JSON.stringify(req))) return
    queue = stop ? [req].concat(queue) : queue.concat([req])
    pump()
  }
  function pump() {
    if (task || worker.running || !queue.length || retryLock.running) return
    task = queue[0]
    queue = queue.slice(1)
    worker.stdinEnabled = true
    worker.running = true
  }
  function accept() {
    if (!prompt) return
    const req = Object.assign({}, prompt.request, {confirm:prompt.token})
    prompt = null
    send(req)
  }
  function finish(result) {
    const req = task
    task = null
    if (result.locked) {
      if (req.action !== "poll") {
        if (!halted || !["connect","primary","backup","resume","wifi","rotate"].includes(req.action))
          queue = [req].concat(queue)
        retryLock.restart()
      }
      if (++lockCount > 3) statusError = "Windscribe is busy. Waiting for a fresh status."
      Qt.callLater(pump)
      return
    }
    lockCount = 0
    if (result.state) {
      const wasSigned = signedIn, wasConnected = connected
      const enteringPortal = !wifi.active && !!result.wifi.active
      installed = result.installed
      if (installed) installing = false
      data = result.state
      prefs = result.prefs
      actual = result.actual
      if (actual.native === false) offeredNative = false
      wifi = result.wifi
      autoEnabled = result.auto
      conflict = result.conflict
      prefsError = result.prefsError || ""
      statusError = result.statusError || ""
      status = Model.parseStatus(result.raw)
      if (typeof result.portalHint === "boolean") portalHint = result.portalHint
      if (result.locations !== undefined) {
        statics = Model.parseStatics(result.statics)
        destinations = Model.destinations(result.locations, statics)
      }
      if (!signedIn) {
        statics = []
        destinations = Model.destinations("", [])
      } else if (!wasSigned && panelOpen && req.action !== "catalog") send({action:"catalog"})
      if (result.ports) {
        const next = Object.assign({}, ports)
        next[req.protocol] = result.ports
        ports = next
      }
      if (wasConnected !== connected) {
        trafficReset()
        if (!initial && !enteringPortal && installed && !panelOpen && settings.notifications !== "off")
          Quickshell.execDetached(["notify-send","-a","Windscribe","Windscribe",summary])
      }
      initial = false
    } else if (result.error) statusError = result.error
    if (req.action === "end" && (result.prompt || result.error) && !queue.some(t=>t.action==="stop"))
      halted = false
    if (result.error) {
      if (req.action !== "ports") {
        failure = req
        lastError = result.error
      }
    } else if (result.prompt) {
      prompt = Object.assign({},result.prompt,{request:req})
      if (!panelOpen) open()
    } else {
      if (req.action === "stop" || req.action === "end") halted = false
      if (["resume","connect","primary","backup"].indexOf(req.action) >= 0 && !queue.some(t=>t.action==="stop")) halted = false
      if (failure && ((failure.action === req.action && (req.action !== "poll" || !data.failure)) ||
          (["connect","primary","backup","resume","stop","end"].includes(failure.action) &&
            (["connect","primary","backup","resume","stop","end"].includes(req.action) || (connected && !data.failure))))) {
        lastError = ""
        failure = null
      }
      if (result.offerNative && !offeredNative && !prompt && !halted) {
        offeredNative = true
        prompt = Object.assign({},result.offerNative,{request:{action:"prefs",patch:{native:false}}})
        if (!panelOpen) open()
      }
      if (result.notice) notice = result.notice
    }
    completed(req,result)
    if (!result.prompt && !result.error && ["poll","catalog","ports","star","saveProfile","deleteProfile"].indexOf(req.action) < 0)
      followup.restart()
    Qt.callLater(pump)
  }
  property int lockCount: 0
  Process {
    id: worker
    command: ["python3", "-B", root.script("manager.py")]
    stdout: StdioCollector { id: response; waitForEnd: true }
    onStarted: { write(JSON.stringify(root.task) + "\n"); stdinEnabled = false }
    onExited: code => {
      let result
      try { result = JSON.parse(response.text) }
      catch (_) { result = {error: "Manager did not answer. Check the plugin installation."} }
      root.finish(result)
    }
  }
  Process {
    id: appProc
    command: ["python3", "-B", root.script("apps.py")]
    stdout: StdioCollector { id: appList; waitForEnd: true }
    onExited: code => { if (!code) root.apps = JSON.parse(appList.text) }
  }
  Process {
    id: cityProc
    command: ["python3", "-B", root.script("places.py"), "--cities"]
    stdout: StdioCollector { id: cityList; waitForEnd: true }
    onExited: code => { if (!code) root.places = JSON.parse(cityList.text) }
  }
  Timer { id: retryLock; interval: 350; onTriggered: root.pump() }
  Timer { id: followup; interval: 300; onTriggered: root.send({action:"poll",halt:root.halted}) }
  Timer {
    running: !root.transport; repeat: true; triggeredOnStart: true
    interval: root.working || root.wifi.active ? 1000 : 1000 * Math.max(2, Math.min(60, Number(root.settings.watchIntervalSec || 4)))
    onTriggered: root.send({action:"poll",halt:root.halted,hint:root.panelOpen && !root.connected && !root.wifi.active})
  }

  // ── Theme palette ───────────────────────────────────────────────────────
  // The shell's Color only carries accent, foreground, background, urgent and
  // muted. A profile wants the rest of the theme's names (Tokyo Night's pinks
  // and purples, Jade's greens), so colors.toml is read here too, with the
  // same line rule the shell uses. Profiles store the name, never the hex,
  // so a theme switch recolours every row on its own.
  property var themePalette: ({})

  function themeColor(name) {
    var n = String(name || "")
    if (n === "" || n === "accent") return Commons.Color.accent
    var v = themePalette[n]
    return v ? v : Commons.Color.accent
  }

  function loadPalette(raw) {
    var lines = String(raw || "").split("\n")
    var out = {}
    for (var i = 0; i < lines.length; i++) {
      var m = lines[i].match(/^\s*([A-Za-z0-9_-]+)\s*=\s*["']?(#[0-9A-Fa-f]{6})/)
      if (m) out[m[1]] = m[2]
    }
    themePalette = out
  }

  FileView {
    id: paletteFile
    path: Commons.Color.currentThemePath + "/colors.toml"
    watchChanges: false
    printErrors: false
    onLoaded: root.loadPalette(text())
    onLoadFailed: root.themePalette = {}
  }

  // A theme switch reaches the shell as a new accent or foreground; the
  // symlink under it has changed by then, so re-read the palette too.
  Connections {
    target: Commons.Color
    function onAccentChanged() { paletteFile.reload() }
    function onForegroundChanged() { paletteFile.reload() }
    function onBackgroundChanged() { paletteFile.reload() }
  }
  property string linkDevice: ""
  property var rxHistory: []
  property var txHistory: []
  property real rxRate: 0
  property real txRate: 0
  property real sessionRx: 0
  property real sessionTx: 0
  property int uptimeSec: 0
  property real _lastRx: -1
  property real _lastTx: -1
  property real _lastSampleMs: 0
  property real _linkUpMs: 0
  readonly property int trafficSamples: 60
  // Omarchy's own installer flow: a floating terminal owns the password
  // prompt, so the shell process never touches privileges. The CLI is a
  // local package (windscribe-cli isn't in the repos or AUR's normal
  // flow for Omarchy's helper), so the row hands the download+install
  // to the terminal rather than pretending it can click through.
  //
  // One exact file, and the publisher's own hash verified before — and
  // gating — the privileged command: the checksum must print OK or the
  // chain stops before pacman. A wildcard here would install whatever
  // else happens to match — a stale download, an unrelated package — so
  // the instructions name the one file and verify it. Bump these two
  // together when a new stable CLI release comes out.
  readonly property string cliPackageVersion: "2.25.8"
  readonly property string cliPackage: "windscribe-cli_" + cliPackageVersion + "_amd64.pkg.tar.zst"
  readonly property string cliPackageSha256: "c469f7cff7b747076beecc6fa811ae7de515282af39e34fcda282729ee2919b3"

  function installCli() {
    if (installed || installing) return
    installing = true
    lastError = ""
    Quickshell.execDetached(["omarchy-launch-floating-terminal-with-presentation",
      "echo 'Install the Windscribe CLI:\n\n" +
      "1. Download " + cliPackage + " — the standalone Arch x86_64 CLI package.\n" +
      "   The Linux section of windscribe.com/download links it, and Windscribe\n" +
      "   publishes the same file at github.com/Windscribe/Desktop-App (tag v" + cliPackageVersion + ").\n\n" +
      "2. Verify the download against the SHA-256 Windscribe publishes for\n" +
      "   this file (CLI Installer Hashes in the release notes). The install\n" +
      "   runs only if the checksum matches — one command, no wildcard:\n" +
      "   cd ~/Downloads && echo \"" + cliPackageSha256 + "  " + cliPackage + "\" | sha256sum -c - && sudo pacman -U " + cliPackage + "'"])
    installWatch.restart()
  }

  function signIn(username) {
    var u = String(username || "").trim()
    var lock = Model.shellQuote(cliLockPath)
    var cmd
    if (u === "") {
      cmd = "read -rp 'Windscribe username: ' u && flock " + lock + " windscribe-cli login \"$u\""
    } else if (Model.validUsername(u)) {
      cmd = "flock " + lock + " windscribe-cli login " + Model.shellQuote(u)
    } else {
      lastError = "Usernames can only contain letters, numbers and . _ + @ -"
      return false
    }
    lastError = ""
    Quickshell.execDetached(["omarchy-launch-floating-terminal-with-presentation", cmd])
    return true
  }

  function trafficReset() {
    rxHistory = []; txHistory = []
    rxRate = 0; txRate = 0
    sessionRx = 0; sessionTx = 0
    uptimeSec = 0
    _lastRx = -1; _lastTx = -1; _lastSampleMs = 0
    linkDevice = ""
    _linkUpMs = Date.now()
  }

  // The engine names its tunnel utun<NNN>, and there is no other way to
  // learn the number. `ls /sys/class/net` and pick the utun device; with
  // none there yet, the next sample tick tries again.
  function discoverDevice() {
    if (!connected || deviceProcess.running) return
    deviceProcess.command = ["ls", "-1", "/sys/class/net"]
    deviceProcess.running = true
  }

  function deviceApply(text) {
    var lines = String(text || "").split("\n")
    for (var i = 0; i < lines.length; i++) {
      var name = lines[i].trim()
      if (/^utun[0-9]+$/.test(name)) { linkDevice = name; return }
    }
  }

  // sysfs files report a size of 0, so FileView reads them as empty; `cat`
  // reads until EOF and costs about a millisecond once a second.
  function trafficSample() {
    if (trafficProcess.running) return
    if (linkDevice === "") { discoverDevice(); return }
    var base = "/sys/class/net/" + linkDevice + "/statistics/"
    trafficProcess.command = ["cat", base + "rx_bytes", base + "tx_bytes"]
    trafficProcess.running = true
  }

  function trafficApply(text) {
    var parts = String(text || "").trim().split(/\s+/)
    var rx = parseFloat(parts[0]), tx = parseFloat(parts[1])
    if (!isFinite(rx) || !isFinite(tx)) return
    var now = Date.now()
    if (_lastRx >= 0 && _lastSampleMs > 0) {
      var dt = Math.max(0.25, (now - _lastSampleMs) / 1000)
      var drx = Math.max(0, rx - _lastRx), dtx = Math.max(0, tx - _lastTx)
      rxRate = drx / dt; txRate = dtx / dt
      sessionRx += drx; sessionTx += dtx
      var h = rxHistory.slice(); h.push(rxRate); if (h.length > trafficSamples) h.shift(); rxHistory = h
      var g = txHistory.slice(); g.push(txRate); if (g.length > trafficSamples) g.shift(); txHistory = g
    }
    _lastRx = rx; _lastTx = tx; _lastSampleMs = now
    uptimeSec = _linkUpMs > 0 ? Math.floor((now - _linkUpMs) / 1000) : 0
  }

  Process {
    id: trafficProcess
    running: false
    command: []
    stdout: StdioCollector { id: trafficStdout; waitForEnd: true }
    onExited: function(exitCode) { if (exitCode === 0) root.trafficApply(String(trafficStdout.text || "")) }
  }

  Timer {
    id: trafficTimer
    interval: 1000
    repeat: true
    running: root.panelOpen && !root.hostingWindow && root.connected
    triggeredOnStart: true
    onTriggered: root.trafficSample()
  }
  Process {
    id: deviceProcess
    running: false
    command: []
    stdout: StdioCollector { id: deviceStdout; waitForEnd: true }
    onExited: function(exitCode) { if (exitCode === 0) root.deviceApply(String(deviceStdout.text || "")) }
  }
  Timer { id: installWatch; interval: 60000; onTriggered: root.installing = false }
  function change(key, value) {
    let patch = {}
    patch[key] = value
    send({action: "prefs", patch: patch})
  }
  function changeFirewall() {
    if (!["On", "Off"].includes(status.firewall)) { open("protection"); return }
    send({action:"firewall",enabled:status.firewall === "Off"})
  }
  function updateCli() {
    Quickshell.execDetached(["omarchy-launch-floating-terminal-with-presentation",
      "flock " + Model.shellQuote(cliLockPath) + " windscribe-cli update"])
  }
  IpcHandler {
    enabled: !root.transport
    target: root.pluginId
    function open(): void { root.open() }
    function close(): void { root.close() }
    function show(): void { root.open() }
    function hide(): void { root.close() }
    function toggle(): void { if (root.panelOpen) root.close(); else root.open() }
    function refresh(): string { root.refresh(); return "ok" }
    function connect(): string { root.send({action:"connect",row:root.destinations[0]}); return "queued" }
    function connectCity(name:string): string {
      root.send({action:"connect",row:{title:name,args:[name]}}); return "queued"
    }
    function connectStatic(ip:string): string {
      root.send({action:"connect",row:{title:"Static IP",args:["static",ip]}}); return "queued"
    }
    function disconnect(): string { root.disconnect(); return "queued" }
    function stop(): void { root.send({action:"stop"}) }
    function resume(): void { root.send({action:"resume"}) }
    function firewall(): string { root.changeFirewall(); return "requested" }
    function splitTunnel(): string {
      if (root.actual.split && root.actual.split.mode !== "Off")
        root.change("split", Object.assign({},root.actual.split,{mode:"Off"}))
      else root.open("rules")
      return "requested"
    }
    function status(): string { return root.summary + (root.currentCity ? " · " + root.currentCity : "") }
    function tab(key:string): string { root.open(key); return key }
    function drill(region:string): string { root.open("locations",region); return "ok" }
    function highlight(region:string,city:string): string { root.open("locations",city || region); return "ok" }
    function scroll(to:string): string { root.navigation("scroll",to); return "ok" }
    function debug(): string {
      return JSON.stringify({installed:root.installed,signedIn:root.signedIn,connected:root.connected,
        busy:root.busy,paused:!!root.data.paused, profiles:(root.data.profiles || []).length,
        error:!!root.lastError, statusUnknown:!!root.statusError, firewall:root.status.firewall,
        autoReconnect:root.autoEnabled,wifiSignIn:!!root.wifi.active})
    }
  }
}
