pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as Controls
import qs.Commons as Commons
import qs.Ui as Ui

// Apps and destinations always share one Windscribe mode. Never mutate the
// caller's lists while editing, including when invoked from a profile draft.
FocusScope {
  id: root
  required property var vpn
  property var initial: ({})
  property bool inProfile: false
  signal saved(var split)
  signal cancelled()

  property string mode: "Off"
  property var apps: []
  property var routes: []
  property bool advanced: false
  property bool selectedOnly: false
  property int editing: -1
  property string error: ""
  property bool ready: false
  readonly property string sourceKey: JSON.stringify(initial)
  readonly property bool compact: width < Commons.Style.space(580) || height < Commons.Style.space(420)
  readonly property int gap: compact ? Commons.Style.spacing.md : Commons.Style.spacing.xl
  readonly property color ink: Commons.Color.popups.text
  readonly property var installed: vpn.apps || []
  readonly property var missing: apps.filter(value => !installed.some(row => row.value === value))
  readonly property var matches: {
    const query = search.text.trim().toLowerCase()
    const rows = missing.map(value => ({ value, label: value, missing: true }))
    return rows.concat(installed).filter(app => (!selectedOnly || apps.includes(app.value))
      && (!query || [app.label, app.value, app.description].join(" ").toLowerCase().includes(query)))
  }
  readonly property string explanation: {
    if (mode === "Include") return "Only listed apps and destinations use the VPN. Other traffic bypasses it."
    if (mode === "Exclude") return "Listed apps and destinations bypass the VPN. Other traffic uses it."
    return "All apps use the connected VPN. Your list is saved but inactive."
  }

  function focusFirst() {
    if (advanced) entry.forceActiveFocus()
    else search.forceActiveFocus()
  }
  function readDraft() {
    mode = initial.mode || "Off"
    apps = (initial.apps || []).slice()
    routes = (initial.routes || []).slice()
    selectedOnly = false
    advanced = false
    search.text = ""
    clearEntry()
    vpn.loadApps()
  }
  Component.onCompleted: { ready = true; readDraft(); focusFirst() }
  // A status refresh may return the same rules as a new object.
  onSourceKeyChanged: if (ready) readDraft()

  function clearEntry() {
    editing = -1
    entry.text = ""
    error = ""
  }
  function editRoute(index) {
    if (index < 0 || index >= routes.length) return
    if (entry.text.trim() && entry.text !== routes[editing]) {
      error = "Add or cancel the draft destination first."
      entry.forceActiveFocus()
      return
    }
    editing = index
    entry.text = routes[index]
    error = ""
    entry.forceActiveFocus()
    entry.selectAll()
  }
  function removeRoute() {
    routes = routes.filter((r, index) => index !== editing)
    clearEntry()
    entry.forceActiveFocus()
  }
  function isName(value) {
    return !value.includes(":") && /[a-z]/i.test(value)
  }
  function addRoute() {
    const value = entry.text.trim().toLowerCase()
    if (value.includes("*")) {
      error = "Enter exact domains without wildcards."
      return
    }
    const url = /^https?:\/\/(?:\[([a-f0-9:.]+)\]|([^/?#:@]+))(?::\d+)?(?:[/?#]|$)/.exec(value)
    if (url) {
      entry.text = url[1] || url[2]
      error = "Use this hostname to match the whole site. Check it before adding."
      return
    }
    // The settings helper validates IP syntax and alignment before saving.
    const host = /^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,61}[a-z]$/
    const address = /^(?:(?:(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\.){3}(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)(?:\/(?:[12]?\d|3[0-2]))?|[a-f0-9.]*:[a-f0-9.:]+(?:\/(?:\d\d?|1[01]\d|12[0-8]))?)$/
    if (!value || value.length > 253 || !(isName(value) ? host : address).test(value)) {
      error = "Enter a domain, IPv4 or IPv6 address, or a subnet with a valid prefix."
      return
    }
    const others = routes.filter((r, index) => index !== editing)
    if (others.some(r => r.toLowerCase() === value)) {
      error = "That destination is already on the list."
      return
    }
    const limit = isName(value) ? 50 : 4096
    if (others.filter(r => isName(r) === isName(value)).length >= limit) {
      error = isName(value) ? "Windscribe allows 50 domains." : "Windscribe allows 4,096 IP rules."
      return
    }
    const next = routes.slice()
    const index = editing < 0 ? next.length : editing
    next[index] = value
    routes = next
    clearEntry()
    list.currentIndex = index
    list.positionViewAtIndex(index, ListView.Contain)
    entry.forceActiveFocus()
  }
  function toggleApp(index) {
    if (index < 0 || index >= matches.length) return
    const value = matches[index].value
    error = ""
    if (apps.includes(value)) apps = apps.filter(path => path !== value)
    else if (apps.length >= 50) error = "Windscribe allows 50 apps."
    else apps = apps.concat([value])
    list.currentIndex = Math.min(index, matches.length - 1)
    if (!matches.length) focusFirst()
  }
  function finish() {
    if (entry.text.trim() || editing >= 0) {
      advanced = true
      error = "Add or cancel the draft destination first."
      entry.forceActiveFocus()
      return
    }
    if (mode === "Include" && apps.length === missing.length && !routes.length) {
      error = "Choose an installed app or destination. Otherwise all traffic bypasses the VPN."
      return
    }
    saved({ mode, apps: apps.slice(), routes: routes.slice() })
  }
  function enterList() {
    if (!list.count) return
    list.currentIndex = 0
    list.forceActiveFocus()
  }
  Keys.onEscapePressed: event => {
    if (event.isAutoRepeat) return
    if (advanced && (editing >= 0 || entry.text)) clearEntry()
    else if (!advanced && search.text) search.clear()
    else cancelled()
  }
  Keys.onPressed: event => {
    if ((event.modifiers & Qt.ControlModifier) && event.key === Qt.Key_S) {
      event.accepted = true
      if (!event.isAutoRepeat) finish()
    }
  }

  ColumnLayout {
    anchors.fill: parent
    anchors.margins: root.compact ? Commons.Style.spacing.xl : Commons.Style.spacing.panelPadding
    spacing: root.gap

    EditorLabel {
      text: "Split tunneling"
      font.pixelSize: Commons.Style.font.heading
      font.bold: true
    }

    RowLayout {
      Layout.fillWidth: true
      spacing: root.gap
      Repeater {
        model: ["Off", "Include", "Exclude"]
        EditorButton {
          required property string modelData
          Layout.fillWidth: true
          Layout.preferredWidth: 1
          selected: root.mode === modelData
          text: modelData
          onClicked: { root.mode = modelData; root.error = "" }
        }
      }
    }
    EditorLabel {
      Layout.fillWidth: true
      wrapMode: Text.WordWrap
      text: root.explanation
      font.pixelSize: Commons.Style.font.bodySmall
      color: root.mode === "Include" ? Commons.Color.warning : root.ink
    }

    RowLayout {
      Layout.fillWidth: true
      spacing: root.gap
      EditorButton {
        text: "Apps (" + root.apps.length + ")"
        quiet: true
        selected: !root.advanced
        onClicked: { root.advanced = false; root.error = ""; root.focusFirst() }
      }
      EditorButton {
        text: "Advanced (" + root.routes.length + ")"
        quiet: true
        selected: root.advanced
        onClicked: { root.advanced = true; root.error = ""; root.focusFirst() }
      }
      Item { Layout.fillWidth: true }
      EditorLabel {
        visible: !root.compact
        secondary: true
        text: root.advanced ? "Enter to edit" : "Space to select"
      }
    }

    RowLayout {
      Layout.fillWidth: true
      spacing: root.gap
      visible: !root.advanced
      Ui.TextField {
        id: search
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        placeholderText: "Search apps, paths or Flatpak IDs"
        maximumLength: 200
        Keys.onDownPressed: root.enterList()
        onAccepted: if (list.count) root.toggleApp(0)
      }
      EditorButton {
        text: root.compact ? "Selected" : "Selected only"
        selected: root.selectedOnly
        onClicked: root.selectedOnly = !root.selectedOnly
      }
    }

    RowLayout {
      Layout.fillWidth: true
      visible: root.advanced
      spacing: root.gap
      Ui.TextField {
        id: entry
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        placeholderText: "Domain, IP or subnet"
        maximumLength: 2048
        onTextEdited: root.error = ""
        onAccepted: root.addRoute()
        Keys.onDownPressed: root.enterList()
      }
      EditorButton { text: root.editing < 0 ? "Add" : "Update"; onClicked: root.addRoute() }
      EditorButton { text: "Remove"; danger: true; visible: root.editing >= 0; onClicked: root.removeRoute() }
      EditorButton {
        text: "×"
        Accessible.name: "Cancel edit"
        visible: root.editing >= 0 || entry.text !== ""
        onClicked: { root.clearEntry(); entry.forceActiveFocus() }
      }
    }

    EditorLabel {
      Layout.fillWidth: true
      wrapMode: Text.WordWrap
      visible: root.advanced || !!root.missing.length
      secondary: true
      color: root.advanced ? root.ink : Commons.Color.warning
      text: root.advanced
            ? "Add subdomains separately. Sites sharing an IP can follow the same rule."
            : "Some saved apps are missing. Review the marked entries below."
    }

    ListView {
      id: list
      Layout.fillWidth: true
      Layout.fillHeight: true
      Layout.minimumHeight: 0
      model: root.advanced ? root.routes : root.matches
      clip: true
      boundsBehavior: Flickable.StopAtBounds
      activeFocusOnTab: count > 0 || activeFocus
      keyNavigationEnabled: true
      highlightMoveDuration: 0
      Controls.ScrollBar.vertical: Controls.ScrollBar {}
      onModelChanged: currentIndex = count > 0 ? 0 : -1
      onActiveFocusChanged: if (activeFocus && currentIndex < 0 && count) currentIndex = 0
      Keys.onUpPressed: event => {
        if (currentIndex <= 0) root.focusFirst()
        else event.accepted = false
      }
      function activate(index) {
        if (root.advanced) root.editRoute(index)
        else root.toggleApp(index)
      }
      Keys.onReturnPressed: event => { if (!event.isAutoRepeat) activate(currentIndex) }
      Keys.onEnterPressed: event => { if (!event.isAutoRepeat) activate(currentIndex) }
      Keys.onSpacePressed: event => { if (!event.isAutoRepeat) activate(currentIndex) }
      Keys.onPressed: event => {
        if (event.text === "j") incrementCurrentIndex()
        else if (event.text === "k") decrementCurrentIndex()
        else return
        event.accepted = true
      }

      EditorLabel {
        anchors.centerIn: parent
        width: parent.width
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.WordWrap
        visible: !list.count
        secondary: true
        text: root.advanced ? "Try example.com or 192.0.2.0/24"
              : root.selectedOnly && !root.apps.length ? "No apps selected" : "No matching apps"
      }

      delegate: Rectangle {
        id: row
        required property int index
        required property var modelData
        readonly property bool route: typeof modelData === "string"
        readonly property bool chosen: !route && root.apps.includes(modelData.value)
        readonly property bool current: list.activeFocus && ListView.isCurrentItem
        width: list.width
        height: Math.max(Commons.Style.spacing.controlHeight, content.implicitHeight + root.gap)
        color: current || hover.hovered ? Qt.alpha(root.ink, 0.09)
               : chosen ? Qt.alpha(Commons.Color.accent, 0.08) : "transparent"
        border.width: current ? 1 : 0
        border.color: Commons.Color.accent
        Accessible.role: route ? Accessible.Button : Accessible.CheckBox
        Accessible.checked: chosen
        Accessible.name: route ? modelData : modelData.label
        Accessible.onPressAction: list.activate(index)

        RowLayout {
          id: content
          anchors.verticalCenter: parent.verticalCenter
          anchors.left: parent.left
          anchors.right: parent.right
          anchors.leftMargin: root.gap
          anchors.rightMargin: Commons.Style.spacing.huge
          spacing: root.gap
          Rectangle {
            visible: !row.route
            implicitWidth: Commons.Style.font.title
            implicitHeight: implicitWidth
            border.color: row.chosen ? Commons.Color.accent : Qt.alpha(root.ink, 0.6)
            radius: Math.min(Commons.Style.cornerRadius, 3)
            color: row.chosen ? Commons.Color.accent : "transparent"
            EditorLabel {
              anchors.centerIn: parent
              text: "✓"
              visible: row.chosen
              font.bold: true
              color: Commons.Color.background
            }
          }
          ColumnLayout {
            spacing: Commons.Style.spacing.xxs
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            EditorLabel {
              text: row.route ? row.modelData : row.modelData.label
              Layout.fillWidth: true
              Layout.minimumWidth: 0
            }
            EditorLabel {
              Layout.fillWidth: true
              Layout.minimumWidth: 0
              visible: !row.route
              text: row.route ? "" : row.modelData.missing ? "Missing · Select to remove"
                    : row.modelData.description || row.modelData.value
              color: row.modelData.missing ? Commons.Color.warning : root.ink
              secondary: true
            }
          }
          EditorLabel { visible: row.route; text: "Edit"; color: Commons.Color.accent }
        }
        HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
        TapHandler {
          onTapped: {
            list.forceActiveFocus()
            list.currentIndex = row.index
            list.activate(row.index)
          }
        }
      }
    }

    EditorLabel {
      Layout.fillWidth: true
      Layout.minimumWidth: 0
      visible: root.error !== ""
      text: root.error
      color: Commons.Color.urgent
      wrapMode: Text.WordWrap
    }
    RowLayout {
      Layout.fillWidth: true
      spacing: root.gap
      EditorLabel {
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        secondary: true
        text: root.compact ? "" : "Changes may require an app restart."
      }
      EditorButton { text: "Cancel"; onClicked: root.cancelled() }
      EditorButton { text: root.inProfile ? "Use rules" : "Save rules"; primary: true; onClicked: root.finish() }
    }
  }
}
