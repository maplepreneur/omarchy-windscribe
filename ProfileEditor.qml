pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as Controls
import qs.Commons as Commons
import qs.Ui as Ui
import "Model.js" as Model

// Keep all inputs local until Save. Opening the rule editor makes a second
// draft, so cancelling there keeps the rest of the profile intact.
FocusScope {
  id: root
  required property var vpn
  property var initial: ({})
  signal saved(var profile)
  signal removed(string profileId)
  signal cancelled()

  readonly property var globals: vpn.prefs || {}
  readonly property var destinations: vpn.destinations || []
  readonly property var catalog: Model.destinationIndex(destinations)
  readonly property var colours: ["accent", "red", "yellow", "green", "cyan", "blue", "magenta"]
  readonly property var protocols: ["Auto", "WireGuard", "UDP", "TCP", "Stealth", "WStunnel"]
  readonly property bool wide: width >= Commons.Style.space(620)
  readonly property int gap: Commons.Style.spacing.xxl
  readonly property int pad: Commons.Style.spacing.panelPadding
  readonly property bool editing: !!initial.id
  property string colourName: "accent"
  property var primary: null
  property var backup: null
  property var split: null
  property var draftRules: null
  property bool ready: false
  property string error: ""

  readonly property var portList: (vpn.ports || {})[protocol.value] || []
  readonly property var portOptions: {
    const choices = [{ value: "", label: "Default" }]
    for (const p of portList) choices.push({ value: String(p), label: String(p) })
    return choices
  }
  readonly property bool badPort: !!port.text && (!/^[1-9][0-9]{0,4}$/.test(port.text)
    || Number(port.text) > 65535 || (portList.length > 0 && !portList.some(p => Number(p) === Number(port.text))))

  function focusFirst() {
    if (rules.item) rules.item.focusFirst()
    else nameField.forceActiveFocus()
  }

  function readDraft() {
    error = ""
    rules.active = false
    nameField.text = initial.name || ""
    colourName = initial.color || "accent"
    primary = initial.kind === "unresolved" || initial.args?.length
              ? Model.savedDestination(catalog, initial) : { title: "Best location", kind: "best", args: ["best"] }
    backup = Model.savedDestination(catalog, initial.backup)
    protocol.value = initial.protocol || "Auto"
    port.text = initial.port ? String(initial.port) : ""
    if (protocol.value !== "Auto") vpn.loadPorts(protocol.value)
    firewall.value = initial.mode || "global"
    autoConnect.value = initial.auto == null ? "global" : (initial.auto ? "on" : "off")
    lan.value = initial.lan == null ? "global" : (initial.lan ? "on" : "off")
    split = initial.split || null
    draftRules = split
    scroll.contentY = 0
  }
  // Polls can return a new object for the same profile. Only reset the
  // editor if the user actually opened a different one.
  property string editingId: initial.id || ""
  onEditingIdChanged: if (ready) readDraft()
  Component.onCompleted: { ready = true; readDraft(); focusFirst() }

  function selectionKey(item) {
    return item ? Model.destinationKey(Model.resolveDestination(catalog, item).row) : ""
  }
  function locationOptions(current, optional) {
    const options = optional ? [{ label: "No backup", value: "" }] : []
    for (const dest of destinations) {
      if (dest.disabled || dest.ambiguous) continue
      const isStatic = dest.args[0] === "static"
      const detail = isStatic ? "Static IP · " + dest.args[1] : dest.subtitle
      options.push({ value: Model.destinationKey(dest), destination: dest,
                     label: dest.title + (detail ? " · " + detail : "") })
    }
    // Offline edits must preserve the exact destination, even if Windscribe
    // hasn't returned the account's static addresses or location list yet.
    const selected = current && Model.resolveDestination(catalog, current)
    if (selected && selected.reason) {
      const detail = current.args[0] === "static" ? current.args[1] : current.region
      options.push({ value: Model.destinationKey(selected.row), destination: selected.row, label: current.title
                     + (detail && detail !== current.title ? " · " + detail : "") + " (" + selected.reason + ")" })
    }
    return options
  }
  function lookup(key, previous) {
    if (!key) return null
    const match = destinations.find(item => !item.disabled && !item.ambiguous && Model.destinationKey(item) === key)
    return match ? Model.savedDestination(catalog, match) : previous
  }
  function choices(globalValue, yes, no) {
    const detail = globalValue == null ? "" : (globalValue ? yes : no)
    return [{ value: "global", label: globalLabel(detail) }, { value: "on", label: yes }, { value: "off", label: no }]
  }
  function globalLabel(value) {
    return value ? "Use global · " + value : "Use global"
  }
  function finish() {
    if (!nameField.text.trim()) {
      error = "Give this profile a name."
      nameField.forceActiveFocus()
      return
    }
    if (primary.kind === "unresolved" || backup?.kind === "unresolved") {
      error = "Choose an exact location to replace the old shortcut."
      if (primary.kind === "unresolved") first.forceActiveFocus()
      else second.forceActiveFocus()
      return
    }
    if (backup && JSON.stringify(primary.args) === JSON.stringify(backup.args)) {
      error = "Choose a different backup or select No backup."
      return
    }
    if (badPort) {
      error = "Choose a valid port for " + protocol.value + "."
      return
    }
    const target = Model.savedDestination(catalog, primary)
    saved({ id: initial.id || "", name: nameField.text.trim(), color: colourName,
            args: target.args, title: target.title, subtitle: target.subtitle,
            kind: target.kind, region: target.region,
            backup: Model.savedDestination(catalog, backup), protocol: protocol.value, port: Number(port.text),
            mode: firewall.value === "global" ? null : firewall.value,
            auto: autoConnect.value === "global" ? null : autoConnect.value === "on",
            lan: lan.value === "global" ? null : lan.value === "on", split: split })
  }

  Keys.onEscapePressed: event => { if (!event.isAutoRepeat) cancelled() }
  Keys.onPressed: event => {
    if ((event.modifiers & Qt.ControlModifier) && event.key === Qt.Key_S && !rules.active) {
      event.accepted = true
      if (!event.isAutoRepeat) finish()
    }
  }

  component Field: ColumnLayout {
    property string caption
    spacing: Commons.Style.spacing.labelGap
    Layout.fillWidth: true
    Layout.minimumWidth: 0
    EditorLabel { text: parent.caption; secondary: true; Layout.fillWidth: true }
  }

  component Section: EditorLabel {
    Layout.fillWidth: true
    font.pixelSize: Commons.Style.font.bodySmall
    font.bold: true
    font.letterSpacing: 1
    color: Commons.Color.accent
  }

  ColumnLayout {
    anchors.fill: parent
    anchors.margins: root.pad
    visible: !rules.active
    spacing: root.gap

    EditorLabel {
      Layout.fillWidth: true
      text: root.editing ? "Edit profile" : "New profile"
      font.pixelSize: Commons.Style.font.heading
      font.bold: true
    }

    Flickable {
      id: scroll
      Layout.fillHeight: true
      Layout.fillWidth: true
      clip: true
      boundsBehavior: Flickable.StopAtBounds
      contentWidth: width
      contentHeight: grid.implicitHeight
      Controls.ScrollBar.vertical: Controls.ScrollBar {}

      // A compact window may not show the entire form. Tab must reveal the
      // focused control without stealing focus from dropdown popups.
      Connections {
        target: root.Window.window
        function onActiveFocusItemChanged() {
          const item = root.Window.window.activeFocusItem
          if (!item || !item.visible || !scroll.visible) return
          let ancestor = item.parent
          while (ancestor && ancestor !== grid) ancestor = ancestor.parent
          if (!ancestor) return
          const top = item.mapToItem(grid, 0, 0).y
          const end = top + item.height
          if (top < scroll.contentY) scroll.contentY = Math.max(0, top - Commons.Style.space(22))
          else if (end > scroll.contentY + scroll.height) scroll.contentY = end - scroll.height
        }
      }

      GridLayout {
        id: grid
        columns: root.wide ? 2 : 1
        width: scroll.width - (scroll.contentHeight > scroll.height ? root.gap : 0)
        columnSpacing: 2 * root.gap
        rowSpacing: root.gap
        uniformCellWidths: true

        Field {
          caption: "Name"
          Ui.TextField {
            id: nameField
            Layout.fillWidth: true
            maximumLength: 32
            placeholderText: "e.g. Work"
            onTextEdited: root.error = ""
            onAccepted: first.open()
          }
        }
        Field {
          caption: "Colour · " + root.colourName
          RowLayout {
            spacing: Commons.Style.spacing.sm
            Repeater {
              model: root.colours
              Controls.AbstractButton {
                id: swatch
                required property string modelData
                required property int index
                readonly property bool chosen: root.colourName === modelData
                activeFocusOnTab: chosen || activeFocus
                Accessible.name: modelData
                Accessible.checked: chosen
                implicitWidth: Commons.Style.spacing.controlHeight
                implicitHeight: implicitWidth
                onClicked: { root.colourName = modelData; forceActiveFocus() }
                Keys.onLeftPressed: siblings(-1)
                Keys.onRightPressed: siblings(1)
                function siblings(delta) {
                  const next = (index + delta + root.colours.length) % root.colours.length
                  root.colourName = root.colours[next]
                  parent.children[next].forceActiveFocus()
                }
                HoverHandler { cursorShape: Qt.PointingHandCursor }
                background: Rectangle {
                  color: "transparent"
                  radius: width / 2
                  border.color: swatch.chosen || swatch.hovered ? Commons.Color.popups.text : "transparent"
                  border.width: swatch.activeFocus ? 2 : 1
                  Rectangle {
                    anchors.fill: parent
                    anchors.margins: Commons.Style.space(5)
                    color: root.vpn.themeColor(swatch.modelData)
                    radius: width / 2
                  }
                }
              }
            }
          }
        }

        ColumnLayout {
          Layout.alignment: Qt.AlignTop
          Layout.fillWidth: true
          Layout.minimumWidth: 0
          spacing: root.gap
          Section { text: "CONNECTION" }
          Field {
            caption: "Primary location"
            EditorSelect {
              id: first
              Layout.fillWidth: true
              Layout.minimumWidth: 0
              placeholderText: "Search cities, servers and static IPs"
              options: root.locationOptions(root.primary, false)
              onChanged: value => { root.primary = root.lookup(value, root.primary); root.error = "" }
              Binding { target: first; property: "value"; value: root.selectionKey(root.primary) }
            }
          }
          Field {
            caption: "Backup location"
            EditorSelect {
              id: second
              Layout.fillWidth: true
              Layout.minimumWidth: 0
              placeholderText: "Search backup cities, servers and IPs"
              options: root.locationOptions(root.backup, true)
              onChanged: value => { root.backup = root.lookup(value, root.backup); root.error = "" }
              Binding { target: second; property: "value"; value: root.selectionKey(root.backup) }
            }
          }
          RowLayout {
            spacing: root.gap
            Field {
              caption: "Protocol"
              EditorSelect {
                id: protocol
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                options: root.protocols
                onChanged: value => {
                  port.text = ""
                  root.error = ""
                  if (value !== "Auto") root.vpn.loadPorts(value)
                }
              }
            }
            Field {
              caption: "Port"
              Ui.TextField {
                id: port
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                visible: !root.portList.length || root.badPort
                enabled: protocol.value !== "Auto"
                opacity: enabled ? 1 : 0.6
                maximumLength: 5
                inputMethodHints: Qt.ImhDigitsOnly
                placeholderText: "Default"
                onTextEdited: root.error = ""
              }
              EditorSelect {
                id: ports
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                visible: !port.visible && protocol.value !== "Auto"
                options: root.portOptions
                onChanged: value => { port.text = value; root.error = "" }
                Binding { target: ports; property: "value"; value: port.text }
              }
            }
          }
          EditorLabel {
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            wrapMode: Text.WordWrap
            secondary: true
            text: root.badPort ? "This port is unavailable. Clear it to use the default."
                  : root.backup ? "A working backup stays connected until the next reconnect."
                  : "Without a backup, the manager only tries your primary location."
            color: root.badPort ? Commons.Color.urgent : Commons.Color.popups.text
          }
        }

        ColumnLayout {
          Layout.alignment: Qt.AlignTop
          Layout.fillWidth: true
          Layout.minimumWidth: 0
          spacing: root.gap
          Section { text: "PROTECTION" }
          Field {
            caption: "Firewall mode"
            EditorSelect {
              id: firewall
              Layout.fillWidth: true
              Layout.minimumWidth: 0
              options: [{ value: "global", label: root.globalLabel(root.globals.mode) }, "Auto", "Always On", "Manual"]
            }
          }
          Field {
            caption: "Auto-reconnect"
            EditorSelect {
              id: autoConnect
              Layout.fillWidth: true
              Layout.minimumWidth: 0
              options: root.choices(root.globals.auto, "On", "Off")
            }
          }
          Field {
            caption: "Local network access"
            EditorSelect {
              id: lan
              Layout.fillWidth: true
              Layout.minimumWidth: 0
              options: root.choices(root.globals.lan, "Allow", "Block")
            }
          }
          Field {
            caption: "Split tunneling"
            RowLayout {
              spacing: root.gap
              EditorSelect {
                id: splitMode
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                options: [{ value: "global", label: root.globalLabel(root.globals.split && root.globals.split.mode) },
                          { value: "Off", label: "Off" }, { value: "custom", label: "Custom rules" }]
                onChanged: value => {
                  if (value === "custom") rules.active = true
                  else if (value === "global") root.split = null
                  else root.split = { mode: "Off", apps: root.draftRules?.apps || [], routes: root.draftRules?.routes || [] }
                }
                Binding {
                  target: splitMode
                  property: "value"
                  value: rules.active ? "custom" : !root.split ? "global" : root.split.mode === "Off" ? "Off" : "custom"
                }
              }
              EditorButton {
                id: editRules
                text: "Edit rules"
                onClicked: rules.active = true
              }
            }
          }
          EditorLabel {
            readonly property var effective: root.split || root.globals.split
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            secondary: true
            wrapMode: Text.WordWrap
            text: !effective ? "Global split settings unavailable"
                : effective.mode === "Off" ? "All apps use the VPN when connected."
                : effective.mode === "Include" ? "Only the listed apps and destinations use the VPN."
                : "The listed apps and destinations bypass the VPN."
          }
        }
      }
    }

    EditorLabel {
      Layout.fillWidth: true
      visible: text !== ""
      text: root.error
      color: Commons.Color.urgent
      wrapMode: Text.WordWrap
    }
    RowLayout {
      Layout.fillWidth: true
      spacing: root.gap
      EditorButton {
        text: "Delete"
        danger: true
        quiet: true
        visible: root.editing
        onClicked: root.removed(root.initial.id)
      }
      Item { Layout.fillWidth: true }
      EditorButton { text: "Cancel"; onClicked: root.cancelled() }
      EditorButton { text: "Save profile"; primary: true; onClicked: root.finish() }
    }
  }

  Loader {
    id: rules
    anchors.fill: parent
    active: false
    sourceComponent: RulesEditor {
      vpn: root.vpn
      inProfile: true
      initial: root.split || root.draftRules || root.globals.split || {}
      onSaved: value => {
        root.split = value
        root.draftRules = value
        rules.active = false
        editRules.forceActiveFocus()
      }
      onCancelled: {
        rules.active = false
        editRules.forceActiveFocus()
      }
    }
  }
}
