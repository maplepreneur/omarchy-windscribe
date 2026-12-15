import QtQuick
import QtQuick.Controls as Controls
import qs.Commons as Commons

Controls.AbstractButton {
  id: control
  property bool primary: false
  property bool danger: false
  property bool quiet: false
  property bool selected: false
  property bool leftAligned: false
  readonly property color ink: Commons.Color.popups.text
  readonly property color tint: danger ? Commons.Color.urgent : Commons.Color.accent

  hoverEnabled: true
  activeFocusOnTab: true
  opacity: enabled ? 1 : 0.55
  horizontalPadding: Commons.Style.spacing.controlPaddingX
  verticalPadding: Commons.Style.spacing.controlPaddingY
  implicitWidth: implicitContentWidth + leftPadding + rightPadding
  implicitHeight: Math.max(Commons.Style.spacing.controlHeight, implicitContentHeight + topPadding + bottomPadding)
  Keys.onReturnPressed: event => { if (!event.isAutoRepeat) control.click() }
  Keys.onEnterPressed: event => { if (!event.isAutoRepeat) control.click() }
  HoverHandler { cursorShape: Qt.PointingHandCursor }
  contentItem: EditorLabel {
    text: control.text
    horizontalAlignment: control.leftAligned ? Text.AlignLeft : Text.AlignHCenter
    font.bold: control.primary || control.selected
    color: control.primary ? Commons.Color.background : (control.danger ? control.tint : control.ink)
  }
  background: Rectangle {
    radius: Commons.Style.cornerRadius
    color: control.primary ? control.tint
         : control.down ? Qt.alpha(control.tint, 0.25)
         : control.selected ? Qt.alpha(control.tint, 0.15)
         : control.hovered || control.activeFocus ? Qt.alpha(control.ink, 0.09)
         : "transparent"
    border.width: control.activeFocus ? 2 : 1
    border.color: control.activeFocus ? (control.primary ? control.ink : control.tint)
                : control.selected ? control.tint
                : control.quiet || control.primary ? "transparent"
                : Qt.alpha(control.ink, control.hovered ? 0.5 : 0.22)
  }
}
