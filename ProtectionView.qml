import QtQuick
import QtQuick.Controls as Controls
import QtQuick.Layouts
import qs.Commons as Commons

FocusScope {
  id: root
  required property var vpn
  signal editRules()
  signal editProfile(var profile)
  signal logout()
  readonly property var active: vpn.active || {}
  readonly property bool compact: width < Commons.Style.space(540)
  readonly property bool locked: !!(vpn.wifi.active || vpn.data.routing || vpn.data.transition)
  readonly property string mode: vpn.actual.mode || "Unknown"
  readonly property bool always: mode.startsWith("Always On")
  readonly property var split: vpn.actual.split || {}
  function focusFirst() { refresh.forceActiveFocus() }
  function inherited(key) { return active[key] != null }
  function controlError(key) {
    const task = vpn.failure
    return task && (task.action === key || (task.patch && task.patch[key] !== undefined)) ? vpn.lastError : ""
  }
  function applying(key) {
    const task = vpn.task
    return task && (task.action === key || (task.patch && task.patch[key] !== undefined))
  }

  component Setting: GridLayout {
    id: row
    property string field
    property string name
    property string details
    property string action
    property bool available: true
    property bool selected: false
    readonly property bool overridden: root.inherited(field)
    signal activate()
    columns:root.compact ? 1 : 2
    rowSpacing:6; columnSpacing:18
    Layout.fillWidth:true
    ColumnLayout {
      Layout.fillWidth:true
      spacing:4
      EditorLabel {
        Layout.fillWidth:true; font.bold:true
        text:row.name + (row.overridden ? "  ·  " + root.active.name : "")
      }
      EditorLabel {
        Layout.fillWidth:true; secondary:true
        wrapMode:Text.Wrap
        text:root.controlError(row.field) || row.details
        color:root.controlError(row.field) ? Commons.Color.urgent : Commons.Color.popups.text
      }
    }
    EditorButton {
      Layout.minimumWidth:Commons.Style.space(136)
      enabled:!root.locked && (row.available || row.overridden) && !root.applying(row.field)
      selected:row.selected
      text:root.applying(row.field) ? "Applying…" : row.overridden ? "Edit profile" : row.action
      Accessible.name: row.name + " " + text
      onClicked:if (row.overridden) root.editProfile(root.active); else row.activate()
      onActiveFocusChanged: if (activeFocus) {
        const y = mapToItem(content,0,0).y
        if (y < view.contentItem.contentY) view.contentItem.contentY = row.y
        if (y + height > view.contentItem.contentY + view.availableHeight)
          view.contentItem.contentY = y + height - view.availableHeight
      }
    }
  }
  Controls.ScrollView {
    id:view
    anchors.fill:parent; clip:true; contentWidth:availableWidth
    ColumnLayout {
      id:content
      width:view.availableWidth
      spacing:Commons.Style.space(16)
      RowLayout {
        Layout.fillWidth:true
        EditorLabel {
          Layout.fillWidth:true
          text:root.vpn.active ? "Using " + root.active.name : "Global settings"
          font.pixelSize: Commons.Style.font.heading; font.bold:true
        }
        EditorButton {
          visible:!!root.vpn.active
          enabled:!root.locked
          text:"End profile"
          onClicked: root.vpn.send({action:"end"})
        }
        EditorButton { id:refresh; text:root.compact ? "Refresh" : "Refresh status"; quiet:true; onClicked:root.vpn.refresh() }
      }
      Setting {
        field:"mode"
        name:"Firewall mode  ·  " + root.mode
        details:root.always ? "Saved. Internet stays blocked outside the VPN. Switch to Auto to unlock manual control." :
                root.mode === "Unknown" ? "Waiting for Windscribe preferences." :
                "Always On blocks ordinary internet access even after you disconnect."
        action:root.always ? "Use Auto" : "Use Always On"
        available: root.mode !== "Unknown"
        onActivate:root.vpn.change("mode",root.always ? "Auto" : "Always On")
      }
      Setting {
        field:"firewall"
        name:"Firewall now  ·  " + (root.vpn.firewallLabel === "Always On" ? "Always On mode" : root.vpn.firewallLabel)
        details:root.always ? "Windscribe only reports the mode. Change Firewall mode above to turn it off." :
          root.vpn.firewallLabel === "On" ? "Blocks ordinary internet traffic outside the VPN." :
          root.vpn.firewallLabel === "Off" ? "Traffic can leave this device outside the VPN." : "Can’t confirm. Refresh status to check again."
        available:!root.always && ["On","Off"].includes(root.vpn.firewallLabel)
        action:root.always ? "Locked by mode" : root.vpn.status.firewall === "On" ? "Turn off" : "Turn on"
        onActivate:root.vpn.changeFirewall()
      }
      Setting {
        field:"auto"
        name:"Auto-reconnect  ·  " + root.vpn.retryLabel
        details:root.vpn.data.paused ? "Paused by you. Resume to reconnect." : "Retry a dropped connection while the Omarchy shell is running."
        action:root.vpn.autoEnabled ? "Turn off" : "Turn on"
        onActivate:root.vpn.change("auto",!root.vpn.autoEnabled)
      }
      Setting {
        visible:root.vpn.actual.native !== false
        field:"native"; name:"Windscribe Auto-connect"
        details:root.vpn.actual.native ? "Windscribe may choose its own destination. Turn this off to use profile retries or Wi-Fi sign-in." :
          "Cannot confirm startup settings. Profile retries are suspended."
        available:!!root.vpn.actual.native; action:available?"Use Omarchy":"Unavailable"
        onActivate:root.vpn.change("native",false)
      }
      Rectangle { Layout.fillWidth:true; implicitHeight:1; color:Qt.alpha(Commons.Color.popups.text,0.16) }
      Setting {
        field:"lan"; name:"Local network  ·  " + (root.vpn.actual.lan === true ? "Allowed" : root.vpn.actual.lan === false ? "Blocked" : "Unknown")
        details:root.vpn.actual.lan === undefined ? "Waiting for Windscribe preferences." :
          "Saved preference for local devices such as printers. Changing this may reconnect the VPN."
        action:root.vpn.actual.lan ? "Block access" : "Allow access"
        available:root.vpn.actual.lan !== undefined
        onActivate:root.vpn.change("lan",!root.vpn.actual.lan)
      }
      Setting {
        field:"split"; name:"Split tunneling  ·  " + (root.split.mode || "Unknown")
        details:!root.split.mode ? "Windscribe has not supplied its split settings." :
          root.split.mode === "Off" ? "Saved for all apps to use the VPN. Edit apps, domains and network rules." :
          ("Saved · " + root.split.apps.length + " apps and " + root.split.routes.length + " destinations " +
          (root.split.mode === "Exclude" ? "bypass the VPN." : "use the VPN. Other traffic bypasses it.") +
          " Restart affected apps and check their routes.")
        action:"Edit rules"; available:!!root.split.mode
        onActivate:root.editRules()
      }
      Rectangle { Layout.fillWidth:true; implicitHeight:1; color:Qt.alpha(Commons.Color.popups.text,0.16) }
      RowLayout {
        Layout.fillWidth:true
        EditorLabel {
          Layout.fillWidth:true
          text:root.vpn.statusError ? "Status unknown" :
            (root.vpn.status.internet ? "Internet " + root.vpn.status.internet.toLowerCase() + "  ·  " : "") +
            (root.vpn.status.dataUsage || root.vpn.summary)
        }
        EditorButton { visible:!!root.vpn.status.update; text:"Update CLI"; onClicked:root.vpn.updateCli() }
        EditorButton {
          enabled:!root.locked
          text:root.vpn.signedIn ? "Sign out" : "Sign in"
          onClicked:if (root.vpn.signedIn) root.logout(); else root.vpn.signIn("")
        }
      }
    }
  }
}
