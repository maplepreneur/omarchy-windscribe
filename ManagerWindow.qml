import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons as Commons

// Shared by the standalone Wayland window and the in-shell fallback.
Item {
  id: host
  property var service: null
  property bool closing: false
  property var destination: ({})
  function open(payload) {
    closing = false
    try { destination = JSON.parse(payload || "{}") } catch (_) { destination = {} }
    const preserveDraft = win.visible && content.item && content.item.isEditor &&
                          destination.page === "locations" && !destination.query
    if (win.visible && Quickshell.env("HYPRLAND_INSTANCE_SIGNATURE") && !floatWindow.running)
      positionWindow("focus")
    win.visible = true
    if (service) service.screenOpened()
    if (content.item && !preserveDraft) Qt.callLater(activate)
  }
  function positionWindow(action) {
    if (!service || placement.running) return
    placement.command = ["python3", "-B", service.script("window.py"),
                         String(Math.round(win.implicitWidth)), String(Math.round(win.implicitHeight)), action]
    placement.running = true
  }
  function activate() {
    if (content.item) content.item.navigate(destination.page || "locations", destination.query || "")
  }
  function close() {
    closing = true
    if (service) service.panelOpen = false
    win.visible = false
  }
  Component.onDestruction: if (service) service.panelOpen = false
  FloatingWindow {
    id: win
    title: "Windscribe for Omarchy"
    color: Commons.Color.popups.background
    visible: false
    implicitWidth: Commons.Style.space(890)
    implicitHeight: Commons.Style.space(624)
    minimumSize: Qt.size(390,390)
    onVisibleChanged: {
      if (!visible && !host.closing && host.service) host.service.close()
      if (visible && Quickshell.env("HYPRLAND_INSTANCE_SIGNATURE")) floatWindow.restart()
    }
    Timer {
      id: floatWindow
      interval: 100
      onTriggered: if (win.visible) host.positionWindow("place")
    }
    Process {
      id: placement
    }
    Loader {
      id: content
      anchors.fill: parent
      active: !!host.service
      focus: true
      sourceComponent: ManagerView { vpn: host.service }
      onLoaded: Qt.callLater(host.activate)
    }
  }
}
