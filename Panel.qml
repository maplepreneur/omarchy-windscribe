import QtQuick
import Quickshell
import qs.Commons
import qs.Commons as Commons
import qs.Ui

// The bar may instantiate this on multiple screens. Only the service talks to Windscribe.
BarWidget {
  id: root
  moduleName: "io.github.maplepreneur.omarchy-windscribe"
  readonly property var vpn: bar && bar.shell && typeof bar.shell.serviceFor === "function"
                             ? bar.shell.serviceFor(moduleName) : null
  function configure() { if (vpn) vpn.settings = settings }
  onVpnChanged: configure()
  onSettingsChanged: configure()
  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  BarIconButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    tooltipText: "Windscribe · " + (root.vpn ? root.vpn.summary : "Service unavailable")
    iconComponent: Component {
      Item {
        readonly property bool warning: !!(root.vpn && (root.vpn.wifi.active || root.vpn.attention))
        WindIcon {
          anchors.centerIn: parent
          iconSize: Style.space(14)
          color: parent.warning ? Commons.Color.urgent : button.foreground
          opacity: root.vpn && (root.vpn.connected || parent.warning) ? 1 : 0.55
        }
      }
    }
    // The bar scales the icon to its painted bounds. Draw the connection
    // indicator outside that canvas so it can't run into the W or move it.
    Rectangle {
      readonly property real spaceBelow: (button.height - button.visualIconSize) / 2
      visible: !!root.vpn && (root.vpn.connected || root.vpn.wifi.active || root.vpn.attention)
               && spaceBelow >= height + 1
      anchors.horizontalCenter: parent.horizontalCenter
      y: Math.round(button.height - spaceBelow + Math.min(Style.space(2), spaceBelow - height))
      width: Math.round(button.visualIconSize * 0.8)
      height: Math.max(1, Style.space(2))
      radius: height / 2
      color: root.vpn && (root.vpn.wifi.active || root.vpn.attention) ? Commons.Color.urgent : Commons.Color.accent
    }
    onPressed: buttonCode => {
      if (!root.vpn) {
        Quickshell.execDetached(["omarchy-shell", root.moduleName, "open"])
      } else if (buttonCode === Qt.MiddleButton) root.vpn.refresh()
      else if (buttonCode === Qt.RightButton) root.vpn.quickAction()
      else root.vpn.open()
    }
  }
}
