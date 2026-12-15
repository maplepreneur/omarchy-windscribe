import QtQuick
import QtQuick.Controls as Controls
import QtQuick.Layouts
import qs.Commons as Commons

FocusScope {
  id: root
  required property var vpn
  readonly property color ink: Commons.Color.popups.text
  readonly property color accent: Commons.Color.accent
  readonly property color line: Qt.alpha(ink,0.17)
  readonly property int pad: Commons.Style.space(width < 540 ? 12 : 20)
  readonly property bool compact: width - 2 * pad < Commons.Style.space(688)
  property string page: "locations"
  property string origin: "locations"
  property var draft: ({})
  property var question: null
  property Item previousFocus
  property Item previousHelpFocus
  property bool helpOpen: false
  readonly property bool wifiAlwaysOn: String(vpn.actual.mode).startsWith("Always On") ||
                                      vpn.firewallLabel === "Always On"
  readonly property bool wifiAvailable: !wifiAlwaysOn && ["Auto","Manual"].includes(vpn.actual.mode) &&
                                        ["On","Off"].includes(vpn.firewallLabel)
  readonly property var dialog: vpn.prompt || (question?.request?.action === "wifi" && !wifiAvailable ?
                                              wifiUnavailableDialog() : question)
  readonly property bool navigationEnabled: !dialog && !helpOpen && !isEditor
  readonly property bool stopping: vpn.working || vpn.connected || vpn.retryWaiting || !!vpn.data.routing
  readonly property bool isEditor: page === "profile" || page === "rules"
  readonly property string issue: vpn.lastError || vpn.data.failure || vpn.statusError || vpn.prefsError || ""
  readonly property bool paused: !!vpn.data.paused

  function navigate(name, query) {
    if (helpOpen) closeHelp()
    if (name === "scroll") { browser.scrollTo(query); return }
    if (name === "disconnect") { askDisconnect(); return }
    if (name === "rules") { editRules(); return }
    if (name === "wifi") { wifiLogin(); return }
    page = name === "protection" ? name : "locations"
    if (page === "locations") browser.searchFor(query || "")
    else protection.focusFirst()
  }
  function back() {
    if (helpOpen) { closeHelp(); return }
    if (dialog) { dismiss(); return }
    if (isEditor) { page = origin; if (page === "protection") protection.focusFirst(); else browser.focusSearch(); return }
    if (page !== "locations") { page = "locations"; browser.focusSearch(); return }
    if (!browser.back()) vpn.close()
  }
  function editProfile(p) {
    origin = page === "protection" ? page : "locations"
    if (!p && page === "locations" && browser.selected?.kind === "server" && !browser.selected.reason)
      p = browser.selected.row
    draft = (p && (vpn.data.profiles || []).find(row => row.id === p.id)) || p || {}
    page = "profile"
  }
  function editRules() { origin = "protection"; draft = vpn.prefs.split || {}; page = "rules" }
  function openHelp() {
    previousHelpFocus = root.Window.window ? root.Window.window.activeFocusItem : null
    helpOpen = true
    help.focusFirst()
  }
  function closeHelp() {
    helpOpen = false
    if (previousHelpFocus && previousHelpFocus.visible && previousHelpFocus.enabled)
      previousHelpFocus.forceActiveFocus()
    else if (page === "locations") browser.focusSearch()
    previousHelpFocus = null
  }
  function askDisconnect() {
    const title = vpn.active ? vpn.active.name : "VPN"
    question = {title:"Disconnect " + title + "?",disconnect:true,
      reason:"Pause keeps the current protections. " + explain(vpn.actual.mode) +
        "\n\nEnd restores global settings. " + explain(vpn.prefs.mode) + "\n\nBoth stop automatic retries."}
  }
  function explain(mode) {
    if (String(mode).startsWith("Always On")) return "The firewall will block internet access."
    if (mode === "Auto") return "Ordinary internet access can resume outside the VPN."
    return "Check the manual firewall before using the internet."
  }
  function wifiLogin() {
    if (!wifiAvailable) {
      question = wifiUnavailableDialog()
      return
    }
    if (vpn.actual.native === true) {
      vpn.change("native",false)
      return
    }
    question = {title:"Sign in to Wi-Fi?", button:"Start sign-in",
      reason:"This turns off the firewall and pauses retries. Other apps can use Wi-Fi outside the VPN.\n\n" +
        "Recovery starts when Wi-Fi goes online, you leave the network, you log out, or five minutes pass. Choose Restore now to end it sooner.\n\n" +
        "Sign-in leaves your saved firewall mode unchanged.",
      request:{action:"wifi",approved:true}}
  }
  function wifiUnavailableDialog() {
    return {
      title:wifiAlwaysOn ? "Always On blocks Wi-Fi sign-in" : "Check firewall status",
      button:"Open Protection", protection:true,
      reason:wifiAlwaysOn ?
        "Pausing Always On could leave you unprotected after a restart. Your settings are unchanged.\n\n" +
        "You can review Firewall mode offline in Protection. If you change it, the new mode stays in effect until you change it back." :
        "Windscribe hasn’t confirmed the firewall mode. Refresh the status in Protection before starting Wi-Fi sign-in."
    }
  }
  function restoreWifi() {
    const change = vpn.wifi.conflict
    if (!change) { vpn.send({action:"restore"}); return }
    question = {title:"Firewall mode changed", button:"Keep current mode",
      reason:"The mode changed from " + change.before + " to " + change.current + " outside Windscribe for Omarchy. Keeping this change may reduce protection on startup. Automatic retries will pause.",
      request:{action:"restore",keep:change}}
  }
  function dismiss() {
    vpn.prompt = null
    question = null
    if (previousFocus && previousFocus.visible) previousFocus.forceActiveFocus()
    else if (page === "locations") browser.focusSearch()
  }
  function approve(req) {
    if (vpn.prompt) {
      vpn.accept()
      if (previousFocus && previousFocus.visible) previousFocus.forceActiveFocus()
      return
    }
    if (dialog.protection) {
      dismiss()
      navigate("protection")
      return
    }
    const action = req || dialog.request
    dismiss()
    vpn.send(action)
  }
  onDialogChanged: if (dialog) {
    if (helpOpen) closeHelp()
    previousFocus = root.Window.window ? root.Window.window.activeFocusItem : null
    Qt.callLater(function() { if (dialog) cancelButton.forceActiveFocus() })
  }
  Keys.onEscapePressed: e => { if (!e.isAutoRepeat) back() }
  Connections {
    target: root.vpn
    function onNavigation(name,query) { root.navigate(name,query) }
    function onCompleted(req,result) {
      if (result.prompt || !root.isEditor || !editor.item) return
      if (["saveProfile","deleteProfile","prefs"].indexOf(req.action) < 0) return
      if (result.error) editor.item.error = result.error
      else root.back()
    }
  }
  Shortcut { sequence: "F1"; autoRepeat:false; enabled: !root.dialog; onActivated: root.helpOpen ? root.closeHelp() : root.openHelp() }
  Shortcut { sequence: "Ctrl+1"; enabled: root.navigationEnabled; onActivated: root.navigate("locations","") }
  Shortcut { sequence: "Ctrl+2"; enabled: root.navigationEnabled; onActivated: root.navigate("protection","") }
  Shortcut { sequence: "Ctrl+F"; enabled: root.navigationEnabled; onActivated: { root.page = "locations"; browser.focusSearch() } }
  Shortcut { sequence: "Ctrl+N"; enabled: root.navigationEnabled; onActivated: root.editProfile(null) }

  component HintButton: EditorButton {
    property string hint
    rightPadding: horizontalPadding + (key.visible ? key.implicitWidth + Commons.Style.space(10) : 0)
    EditorLabel {
      id:key
      visible:!root.compact
      anchors.right:parent.right; anchors.rightMargin:parent.horizontalPadding
      anchors.verticalCenter:parent.verticalCenter
      text:parent.hint; secondary:true
    }
  }

  ColumnLayout {
    anchors.fill: parent
    spacing: 0
    enabled: !root.dialog && !root.helpOpen
    RowLayout {
      Layout.fillWidth: true
      Layout.margins: root.pad
      spacing: Commons.Style.space(12)
      WindIcon { iconSize: Commons.Style.space(root.compact ? 24 : 32); color: root.ink }
      ColumnLayout {
        Layout.fillWidth: true
        spacing: 2
        EditorLabel {
          text: "Windscribe"
          font.pixelSize: Commons.Style.font.heading
          font.bold: true
        }
        EditorLabel {
          Layout.fillWidth: true
          color: root.vpn.attention ? Commons.Color.urgent : root.ink
          text: root.vpn.summary + (root.vpn.currentCity ? " · " + root.vpn.currentCity : "")
          font.pixelSize: Commons.Style.font.bodySmall
        }
      }
      HintButton {
        visible:!root.compact || root.isEditor
        text:root.compact ? "F1" : "Shortcuts"; hint:"F1"
        quiet:true; Accessible.name:"Keyboard shortcuts, F1"
        onClicked:root.openHelp()
      }
      EditorButton {
        visible: !root.compact && !root.vpn.wifi.active && !root.isEditor
        text: "Wi-Fi sign-in"
        selected: root.vpn.portalHint
        onClicked: root.wifiLogin()
      }
      EditorButton {
        enabled: !root.vpn.wifi.active || !!root.vpn.data.wifiResume
        text: root.vpn.wifi.active ? (root.vpn.data.wifiResume ? "Don’t resume" : "Paused") :
              root.vpn.working || root.vpn.data.routing || root.vpn.retryWaiting ? "Stop" : root.vpn.connected ? "Disconnect" :
              !root.vpn.installed ? "Install CLI" : root.vpn.statusError ? "Refresh" :
              !root.vpn.signedIn ? "Sign in" : root.paused && root.vpn.data.target ? "Resume" : "Quick connect"
        primary: !root.stopping
        onClicked: {
          if (root.vpn.wifi.active || root.vpn.working || root.vpn.data.routing || root.vpn.retryWaiting) root.vpn.send({action:"stop"})
          else if (root.vpn.connected) root.vpn.disconnect()
          else if (!root.vpn.installed) root.vpn.installCli()
          else if (root.vpn.statusError) root.vpn.refresh()
          else if (!root.vpn.signedIn) root.vpn.signIn("")
          else root.vpn.quickAction()
        }
      }
      EditorButton { text:"×"; quiet:true; Accessible.name: "Close"; onClicked:root.vpn.close() }
    }
    EditorLabel {
      visible: root.compact && !root.isEditor
      Layout.fillWidth:true; Layout.leftMargin:root.pad; Layout.rightMargin:root.pad; Layout.bottomMargin:8
      secondary:true
      text:"Firewall " + root.vpn.firewallLabel + "   ·   Auto-reconnect " + root.vpn.retryLabel
      wrapMode:Text.Wrap
    }
    Rectangle { Layout.fillWidth:true; implicitHeight:1; color:root.line }
    RowLayout {
      visible: !root.isEditor
      Layout.fillWidth:true
      Layout.leftMargin:root.pad; Layout.rightMargin:root.pad
      Layout.topMargin:8; Layout.bottomMargin:8
      spacing:4
      HintButton { text:"Locations"; hint:"Ctrl+1"; selected: root.page === "locations"; quiet:true; onClicked:root.navigate("locations","") }
      HintButton { text:"Protection"; hint:"Ctrl+2"; selected:root.page === "protection"; quiet:true; onClicked:root.navigate("protection","") }
      Item { Layout.fillWidth:true }
      EditorButton {
        visible:root.compact; text:"F1"; quiet:true; Accessible.name:"Keyboard shortcuts, F1"
        horizontalPadding:Commons.Style.space(5)
        onClicked:root.openHelp()
      }
      EditorButton { visible:root.compact && !root.vpn.wifi.active; text:"Wi-Fi sign-in"; onClicked:root.wifiLogin() }
      HintButton { visible:browser.wide && root.page === "locations"; text:"+  New profile"; hint:"Ctrl+N"; quiet:true; onClicked:root.editProfile(null) }
    }
    Rectangle {
      Layout.fillWidth:true
      visible: !!(root.vpn.wifi.active || root.vpn.data.transition || root.vpn.conflict || root.issue ||
                  root.vpn.notice || (root.vpn.data.usingBackup && root.vpn.connected) || root.vpn.data.routing || root.vpn.data.wifiChoose)
      color: Qt.alpha(message.color,0.09)
      implicitHeight: banner.implicitHeight+16
      RowLayout {
        id: banner
        anchors { left:parent.left; right:parent.right; leftMargin:root.pad; rightMargin:root.pad; verticalCenter:parent.verticalCenter }
        EditorLabel {
          id: message
          Layout.fillWidth:true
          wrapMode: Text.Wrap
          maximumLineCount: 3
          color: root.vpn.wifi.active || root.issue || root.vpn.conflict || root.vpn.data.transition ? Commons.Color.urgent : root.ink
          text: {
            const v = root.vpn
            if (v.wifi.active) return v.wifi.error || (v.wifi.restoring ? "Restoring protection…" :
              "Outside VPN · Wi-Fi sign-in · " + Math.floor(v.wifi.remaining/60) + ":" + String(v.wifi.remaining%60).padStart(2,"0") + " left")
            if (v.data.transition) return "A protection change was interrupted. Restore the previous settings."
            if (v.conflict) return "Windscribe settings changed outside this profile."
            if (root.issue) return root.issue
            if (v.data.wifiChoose) return "Previous VPN destination unknown. Choose where to reconnect."
            if (v.notice) return v.notice
            if (v.data.routing) return "Firewall held on until reconnect. Choose Stop to cancel."
            return "Using backup. Trying " + (v.active ? v.active.title : "the primary") + " interrupts this connection."
          }
        }
        EditorButton {
          text: root.vpn.wifi.active ? (root.vpn.wifi.conflict ? "Review" : "Restore now") :
                root.vpn.data.transition ? "Restore" : root.vpn.conflict ? "Review" :
                root.vpn.lastError && root.vpn.failure ? "Retry" : root.vpn.data.failure ? "Retry" :
                root.issue ? "Refresh" : root.vpn.data.wifiChoose ? "Choose" : root.vpn.notice ? "Dismiss" :
                root.vpn.data.usingBackup ? "Try primary" : "Stop"
          onClicked: {
            const v = root.vpn
            if (v.wifi.active) root.restoreWifi()
            else if (v.data.transition) v.send({action:"recover"})
            else if (v.conflict) root.question = {title:"Keep external settings?",reason:"Stop profile automation and keep Windscribe’s current preferences as your defaults. The tunnel will stay as it is.",button:"Keep settings",request:{action:"recover"}}
            else if (v.lastError && v.failure) {
              if (v.failure.action === "wifi") root.wifiLogin()
              else if (v.failure.action === "poll" && v.data.failure) v.send({action:"resume"})
              else v.send(Object.assign({},v.failure,{confirm:""}))
            }
            else if (v.data.failure) v.send({action:"resume"})
            else if (root.issue) v.refresh()
            else if (v.data.wifiChoose) root.navigate("locations","")
            else if (v.notice) v.notice = ""
            else if (v.data.usingBackup) v.send({action:"primary"})
            else v.send({action:"stop"})
          }
        }
        EditorButton {
          visible: !!(root.vpn.data.failure && root.vpn.active && root.vpn.active.backup && !root.vpn.data.usingBackup && !root.vpn.wifi.active)
          text:"Backup"
          onClicked:root.vpn.send({action:"backup"})
        }
        EditorButton {
          visible: !!root.vpn.lastError && !root.vpn.wifi.active
          quiet:true; text:"×"; Accessible.name:"Dismiss error"
          onClicked: { root.vpn.lastError = ""; root.vpn.failure = null }
        }
      }
    }
    Item {
      Layout.fillWidth:true; Layout.fillHeight:true
      Layout.margins:root.pad; Layout.topMargin: root.isEditor ? root.pad : 6
      LocationBrowser {
        id: browser
        anchors.fill:parent; vpn:root.vpn
        visible:root.page === "locations"
        onEdit: p => root.editProfile(p)
        onProtection: root.navigate("protection","")
      }
      ProtectionView {
        id: protection
        anchors.fill:parent; vpn:root.vpn
        visible:root.page === "protection"
        onEditRules:root.editRules()
        onEditProfile: p => root.editProfile(p)
        onLogout: root.question = {title:"Sign out?",reason:"Disconnect and sign out of Windscribe. An active firewall will stay on.",button:"Sign out",request:{action:"logout"}}
      }
      Loader {
        id:editor; anchors.fill:parent; active:root.isEditor; focus:active
        sourceComponent:root.page === "profile" ? profileForm : rulesForm
      }
      Component {
        id: profileForm
        ProfileEditor {
          vpn:root.vpn; initial:root.draft
          onSaved: profile => root.vpn.send({action:"saveProfile",profile:profile})
          onCancelled:root.back()
          onRemoved: pid => root.question = {title:"Delete profile?", reason:"Remove this saved profile and its settings.",button:"Delete",request:{action:"deleteProfile",id:pid}}
        }
      }
      Component {
        id: rulesForm
        RulesEditor {
          vpn:root.vpn; initial:root.draft
          onSaved: split => root.vpn.change("split",split)
          onCancelled:root.back()
        }
      }
    }
  }
  ShortcutHelp {
    id:help
    anchors.fill:parent
    visible:root.helpOpen
    launcher:root.vpn.openShortcut || ""
    onDismissed:root.closeHelp()
  }
  Rectangle {
    visible: !!root.dialog
    anchors.fill:parent; color:Qt.alpha(Commons.Color.background,0.78)
    MouseArea { anchors.fill:parent; onClicked:root.dismiss() }
    Rectangle {
      width:Math.min(parent.width-30, Commons.Style.space(470))
      height:Math.min(parent.height-30, actions.implicitHeight+44)
      anchors.centerIn:parent
      border.color:root.accent; color:Commons.Color.background
      radius:Commons.Style.cornerRadius
      MouseArea { anchors.fill:parent }
      ColumnLayout {
        id:actions; anchors.fill:parent; anchors.margins:20; spacing:14
        EditorLabel { Layout.fillWidth:true; font.bold:true; font.pixelSize:Commons.Style.font.heading; text:root.dialog ? root.dialog.title : "" }
        Controls.ScrollView {
          Layout.fillWidth:true; Layout.fillHeight:true; Layout.preferredHeight: reason.implicitHeight
          clip:true; contentWidth:availableWidth
          EditorLabel { id:reason; width:parent.width; wrapMode:Text.Wrap; text:root.dialog ? root.dialog.reason : "" }
        }
        RowLayout {
          Layout.fillWidth:true
          EditorButton { id:cancelButton; text:"Cancel"; onClicked:root.dismiss() }
          Item { Layout.fillWidth:true }
          EditorButton { visible: !!(root.dialog && root.dialog.disconnect); text:"End profile"; onClicked:root.approve({action:"end"}) }
          EditorButton {
            primary:true
            text:root.dialog && root.dialog.disconnect ? "Pause" : (root.dialog && root.dialog.button || "Apply")
            onClicked:root.approve(root.dialog.disconnect ? {action:"stop"} : null)
          }
        }
      }
    }
  }
}
