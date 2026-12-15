//@ pragma AppId io.github.maplepreneur.omarchy-windscribe
import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons as Commons
import "plugin" as Plugin

ShellRoot {
  id: app
  property bool updating: false
  property bool ready: false
  Plugin.ManagerWindow { id: manager; service: vpn }
  Plugin.Service {
    id: vpn
    transport: bridge
    shell: QtObject {
      function summon(id, payload) { manager.open(payload) }
      function hide(id) { bridge.post({close:true}); Qt.quit() }
    }
    onPromptChanged: if (!app.updating && !prompt) bridge.post({dismiss:"prompt"})
    onNoticeChanged: if (!app.updating && !notice) bridge.post({dismiss:"notice"})
    onLastErrorChanged: if (!app.updating && !lastError) bridge.post({dismiss:"error"})
  }
  Socket {
    id: bridge
    path: Quickshell.env("OMARCHY_WINDSCRIBE_SOCKET")
    connected: true
    function post(message) {
      if (!connected) return
      write(JSON.stringify(message) + "\n")
      flush()
    }
    onConnectionStateChanged: {
      if (connected) post({ready:true})
      else Qt.quit()
    }
    onError: Qt.quit()
    parser: SplitParser {
      onRead: line => {
        const msg = JSON.parse(line)
        if (msg.close) { Qt.quit(); return }
        if (msg.state) {
          const connected = vpn.connected
          app.updating = true
          for (const key of vpn.viewFields) {
            if (key === "prompt" && JSON.stringify(vpn.prompt) === JSON.stringify(msg.state.prompt)) continue
            vpn[key] = msg.state[key]
          }
          app.updating = false
          if (vpn.connected !== connected) vpn.trafficReset()
        }
        if (msg.destinations) { vpn.statics = msg.statics; vpn.destinations = msg.destinations }
        if (msg.open) { app.ready = true; manager.open(msg.open) }
        if (msg.completed) vpn.completed(msg.completed,msg.result)
        if (msg.navigate) vpn.navigation(msg.navigate[0],msg.navigate[1])
        if (msg.theme) { colors.reload(); themeShell.reload(); Commons.Style.scheduleRefresh() }
      }
    }
  }
  // Omarchy pushes theme changes to its shell, relay them to this window.
  FileView {
    id: colors; path: Commons.Color.currentThemePath + "/colors.toml"; printErrors:false
    onLoaded: Commons.Color.loadColors(text())
  }
  FileView {
    id: themeShell; path: Commons.Color.currentThemePath + "/shell.toml"; printErrors:false
    onLoaded: Commons.Color.loadShell(text())
  }
  Timer { running: !app.ready; interval: 5000; onTriggered: Qt.quit() }
}
