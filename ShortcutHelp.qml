import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as Controls
import qs.Commons as Commons

FocusScope {
  id: root
  property string launcher
  signal dismissed()
  readonly property int gap: Commons.Style.space(16)
  function focusFirst() {
    guide.contentY = 0
    closeButton.forceActiveFocus()
  }
  Keys.onPressed: event => {
    const end = Math.max(0, guide.contentHeight - guide.height)
    const step = Commons.Style.space(32)
    if (event.key === Qt.Key_Down) guide.contentY = Math.min(end, guide.contentY + step)
    else if (event.key === Qt.Key_Up) guide.contentY = Math.max(0, guide.contentY - step)
    else if (event.key === Qt.Key_PageDown) guide.contentY = Math.min(end, guide.contentY + guide.height)
    else if (event.key === Qt.Key_PageUp) guide.contentY = Math.max(0, guide.contentY - guide.height)
    else if (event.key === Qt.Key_Home) guide.contentY = 0
    else if (event.key === Qt.Key_End) guide.contentY = end
    else return
    event.accepted = true
  }

  component Section: EditorLabel {
    color: Commons.Color.accent
    font.pixelSize: Commons.Style.font.bodySmall
    font.letterSpacing: 1
    Layout.topMargin: Commons.Style.space(6)
  }
  component Entry: RowLayout {
    property string action
    property string keys
    Layout.fillWidth:true
    spacing: Commons.Style.space(12)
    EditorLabel {
      Layout.fillWidth:true
      Layout.minimumWidth:0
      wrapMode: Text.Wrap
      text: parent.action
    }
    EditorLabel {
      text: parent.keys
      font.bold:true
    }
  }

  Rectangle {
    anchors.fill:parent
    color:Qt.alpha(Commons.Color.background,0.78)
    MouseArea { anchors.fill:parent; onClicked:root.dismissed() }
  }
  Rectangle {
    anchors.centerIn:parent
    width:Math.min(parent.width - 2 * root.gap, Commons.Style.space(480))
    height:Math.min(parent.height - 2 * root.gap, title.implicitHeight + entries.implicitHeight + 3 * root.gap)
    color:Commons.Color.background
    border.color:Commons.Color.accent
    radius:Commons.Style.cornerRadius
    MouseArea { anchors.fill:parent }
    ColumnLayout {
      anchors.fill:parent; anchors.margins:root.gap
      spacing:root.gap
      RowLayout {
        id:title
        Layout.fillWidth:true
        EditorLabel {
          Layout.fillWidth:true
          text:"Keyboard shortcuts"
          font.pixelSize:Commons.Style.font.heading; font.bold:true
        }
        EditorButton {
          id:closeButton
          text:"Close  Esc"
          onClicked:root.dismissed()
        }
      }
      Flickable {
        id:guide
        Layout.fillWidth:true; Layout.fillHeight:true; Layout.minimumHeight:0
        clip:true; contentWidth:width; contentHeight:entries.implicitHeight
        boundsBehavior:Flickable.StopAtBounds
        Controls.ScrollBar.vertical: Controls.ScrollBar {}
        ColumnLayout {
          id:entries
          width:guide.width - Commons.Style.space(10)
          spacing:Commons.Style.space(7)
          Section { text:"NAVIGATION" }
          Entry { visible:!!root.launcher; action:"Open Windscribe"; keys:root.launcher }
          Entry { action:"Locations / Protection"; keys:"Ctrl+1 / Ctrl+2" }
          Entry { action:"Focus search"; keys:"Ctrl+F" }
          Entry { action:"Next / previous control"; keys:"Tab / Shift+Tab" }
          Entry { action:"Back or close"; keys:"Esc" }
          Entry { action:"Show or hide this guide"; keys:"F1" }
          Section { text:"LOCATION RESULTS" }
          Entry { action:"Move selection"; keys:"↑ ↓  or  K J" }
          Entry { action:"Browse city servers / back"; keys:"→ / ←" }
          Entry { action:"Connect"; keys:"Enter" }
          Entry { action:"Toggle favourite"; keys:"F" }
          Entry { action:"Return to search"; keys:"/" }
          Section { text:"PROFILES AND RULES" }
          Entry { action:"New profile"; keys:"Ctrl+N" }
          Entry { action:"Edit highlighted profile"; keys:"E" }
          Entry { action:"Save profile or rules"; keys:"Ctrl+S" }
        }
      }
    }
  }
}
