pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as Controls
import qs.Commons as Commons
import qs.Ui as Ui
import "Model.js" as Model

// Constrain the entire menu to the window. In the short layout even the
// last input in the scrolling form must be usable with a mouse.
EditorButton {
  id: control
  property var options: []
  property string value: ""
  property string placeholderText: ""
  readonly property bool searchable: !!placeholderText
  readonly property var choices: options.map(o => typeof o === "string" ? { label: o, value: o } : o)
  readonly property var matches: {
    const words = Model.fold(query.text).trim().split(/\s+/)
    if (!searchable || !words[0]) return choices
    return choices.filter(o => {
      const text = Model.locationSearchText(o.label)
      return words.every(word => text.includes(word))
    })
  }
  signal changed(string value)

  function open() { popup.open() }
  function choose(index) {
    if (index < 0 || index >= matches.length) return
    const next = matches[index].value
    popup.close()
    if (next === value && !searchable) return
    value = next
    changed(next)
  }
  readonly property var choice: choices.find(o => o.value === value)
  readonly property real iconSpace: Commons.Style.space(25)
  text: choice?.label || value || placeholderText
  leftPadding: horizontalPadding + (choice?.destination ? iconSpace : 0)
  rightPadding: Commons.Style.space(32)
  leftAligned: true
  onClicked: open()
  Keys.onDownPressed: open()

  LocationIcon {
    anchors.left: parent.left
    anchors.leftMargin: control.horizontalPadding
    anchors.verticalCenter: parent.verticalCenter
    iconSize: Commons.Style.space(18)
    destination: control.choice?.destination
  }

  EditorLabel {
    anchors.right: parent.right
    anchors.rightMargin: Commons.Style.spacing.controlPaddingX
    anchors.verticalCenter: parent.verticalCenter
    text: "󰅀"
    secondary: true
  }

  Controls.Popup {
    id: popup
    readonly property int rowHeight: Commons.Style.spacing.popupRowHeight
    y: control.height + Commons.Style.spacing.xxs
    width: control.width
    // A non-negative margin enables Qt's automatic repositioning.
    margins: Commons.Style.spacing.md
    implicitHeight: Math.min(7, Math.max(1, control.matches.length)) * rowHeight
                  + (control.searchable ? query.implicitHeight + Commons.Style.spacing.xl : 0) + 2 * padding
    padding: Commons.Style.spacing.xxs
    focus: true
    closePolicy: Controls.Popup.CloseOnPressOutside | Controls.Popup.CloseOnEscape
    background: Rectangle {
      color: Commons.Color.background
      radius: Commons.Style.cornerRadius
      border.color: Commons.Color.accent
    }
    onOpened: {
      query.text = ""
      list.currentIndex = control.searchable ? 0 : Math.max(0, control.choices.findIndex(o => o.value === control.value))
      if (control.searchable) query.forceActiveFocus()
      else list.forceActiveFocus()
    }

    contentItem: ColumnLayout {
      spacing: Commons.Style.spacing.xxs
      Ui.TextField {
        id: query
        Layout.fillWidth: true
        Layout.margins: Commons.Style.spacing.sm
        visible: control.searchable
        placeholderText: control.placeholderText
        maximumLength: 160
        onTextEdited: list.currentIndex = 0
        onAccepted: control.choose(0)
        Keys.onDownPressed: if (list.count) { list.currentIndex = 0; list.forceActiveFocus() }
      }
      ListView {
        id: list
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        model: control.matches
        highlightMoveDuration: 0
        Controls.ScrollBar.vertical: Controls.ScrollBar {}
        Keys.onUpPressed: event => {
          if (control.searchable && currentIndex <= 0) query.forceActiveFocus()
          else event.accepted = false
        }
        Keys.onReturnPressed: control.choose(currentIndex)
        Keys.onEnterPressed: control.choose(currentIndex)
        Keys.onSpacePressed: control.choose(currentIndex)
        Keys.onPressed: event => {
          if (event.text === "j") incrementCurrentIndex()
          else if (event.text === "k") decrementCurrentIndex()
          else return
          event.accepted = true
        }
        EditorLabel {
          anchors.centerIn: parent
          text: "No matching locations"
          visible: !list.count
          secondary: true
        }
        delegate: Rectangle {
          id: row
          required property int index
          required property var modelData
          width: list.width
          height: popup.rowHeight
          color: ListView.isCurrentItem ? Qt.alpha(Commons.Color.accent, 0.16)
                : hover.hovered ? Qt.alpha(control.ink, 0.08) : "transparent"
          LocationIcon {
            anchors.left: parent.left
            anchors.leftMargin: Commons.Style.spacing.controlPaddingX
            anchors.verticalCenter: parent.verticalCenter
            iconSize: Commons.Style.space(18)
            destination: row.modelData.destination
          }
          EditorLabel {
            anchors.fill: parent
            anchors.leftMargin: Commons.Style.spacing.controlPaddingX + (row.modelData.destination ? control.iconSpace : 0)
            anchors.rightMargin: Commons.Style.spacing.huge
            text: row.modelData.label
            font.bold: row.modelData.value === control.value
          }
          HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
          TapHandler { onTapped: control.choose(row.index) }
        }
      }
    }
  }
}
