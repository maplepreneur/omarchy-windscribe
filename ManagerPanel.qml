import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons as Commons

// A separate Wayland client gives just this window the Windscribe app ID.
// The Omarchy service remains the sole owner of VPN operations and retries.
Item {
  id: host
  property var shell
  property var service: null
  property string payload: "{}"
  property bool closing: false
  property bool started: false
  property var peer: null
  readonly property string runtime: Quickshell.env("XDG_RUNTIME_DIR") || ""
  readonly property string endpoint: runtime + "/omarchy-windscribe-" + Qt.md5(Date.now() + "-" + Math.random()).slice(0,16) + ".sock"

  function open(message) {
    closing = false
    payload = message || "{}"
    if (fallback.item) { fallback.item.open(payload); return }
    if (peer) { post({open:payload}); service.refresh(); return }
    if (child.running || timeout.running || !service) return
    if (!runtime || endpoint.length > 100) { useFallback(); return }
    service.panelOpen = true
    timeout.start()
    listener.active = true
    // Omarchy's asynchronous panel loader finishes initialising the socket
    // after onLoaded returns. Wait for that event loop turn before checking.
    Qt.callLater(launch)
  }
  function launch() {
    if (closing || fallback.active || !service) return
    if (!listener.active) { useFallback(); return }
    service.hostingWindow = true
    child.command = ["python3", "-B", service.script("window.py"), "launch", endpoint]
    child.running = true
  }
  function close() {
    closing = true
    timeout.stop()
    if (fallback.item) fallback.item.close()
    if (peer) post({close:true})
    peer = null
    started = false
    listener.active = false
    if (service) { service.panelOpen = false; service.hostingWindow = false }
  }
  Component.onDestruction: close()
  function useFallback() {
    if (closing || !service || fallback.active) return
    timeout.stop()
    listener.active = false
    if (child.running) child.running = false
    service.hostingWindow = false
    fallback.active = true
  }
  Loader {
    id: fallback
    active: false
    sourceComponent: ManagerWindow { service: host.service }
    onLoaded: item.open(host.payload)
  }
  Timer { id: timeout; interval: 4500; onTriggered: host.useFallback() }
  Process {
    id: child
    onExited: {
      if (host.closing || fallback.active) return
      if (!host.started) host.useFallback()
      else if (host.service) host.service.close()
    }
  }

  function post(message) {
    if (!peer || !peer.connected) return
    peer.write(JSON.stringify(message) + "\n")
    peer.flush()
  }
  function sync() {
    if (!peer || !service) return
    const state = {}
    for (const key of service.viewFields) state[key] = service[key]
    post({state:state})
  }
  function catalogue() {
    if (peer && service) post({destinations:service.destinations, statics:service.statics})
  }
  function receive(socket, line) {
    let msg
    try { msg = JSON.parse(line) } catch (_) { return }
    if (!msg || closing || !service || fallback.active) return
    if (!peer && msg.ready === true) {
      peer = socket
      started = true
      timeout.stop()
      sync()
      catalogue()
      post({open:payload})
      service.refresh()
    } else if (socket === peer) {
      if (msg.close) service.close()
      else if (msg.dismiss === "prompt") service.prompt = null
      else if (msg.dismiss === "notice") service.notice = ""
      else if (msg.dismiss === "error") { service.lastError = ""; service.failure = null }
      else if (msg.request && typeof msg.request.action === "string") service.send(msg.request)
    }
  }
  SocketServer {
    id: listener
    path: host.endpoint
    active: false
    handler: Socket {
      id: connection
      parser: SplitParser { onRead: line => host.receive(connection,line) }
    }
  }
  Connections {
    target: host.service || null
    function onCompleted(request,result) {
      if (!host.peer) return
      host.sync()
      // Editors need completion of their own save, never a background poll.
      if (["prefs","saveProfile","deleteProfile"].includes(request.action))
        host.post({completed:request, result:{error:result.error, prompt:!!result.prompt}})
    }
    function onTaskChanged() { Qt.callLater(host.sync) }
    function onStatusErrorChanged() { Qt.callLater(host.sync) }
    function onDestinationsChanged() { host.catalogue() }
    function onNavigation(page,query) { host.post({navigate:[page,query]}) }
  }
  Connections {
    target: Commons.Color
    function onShellValuesChanged() { host.post({theme:true}) }
    function onAccentChanged() { host.post({theme:true}) }
    function onBackgroundChanged() { host.post({theme:true}) }
  }
}
