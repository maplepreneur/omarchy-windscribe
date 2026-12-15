import QtQuick
import QtQuick.Shapes
import qs.Commons as Commons
import "LocationIcons.js" as Icons

// One grid and pen for every destination, including the smaller profile menus.
Item {
  id: root
  required property var destination
  property color color: Commons.Color.popups.text
  property real iconSize: Commons.Style.space(21)
  implicitWidth: iconSize
  implicitHeight: iconSize
  visible: !!destination
  Accessible.ignored: true
  // The software renderer can paint a Shape beyond its ListView's clip.
  layer.enabled: visible && GraphicsInfo.api === GraphicsInfo.Software

  Shape {
    anchors.centerIn: parent
    anchors.alignWhenCentered: false
    width: 24
    height: 24
    scale: Math.min(root.width, root.height) / 24
    antialiasing: true
    preferredRendererType: Shape.CurveRenderer
    ShapePath {
      fillColor: "transparent"
      strokeColor: root.color
      strokeWidth: 1.9
      capStyle: ShapePath.RoundCap
      joinStyle: ShapePath.RoundJoin
      PathSvg { path: Icons.pathFor(root.destination) }
    }
  }
}
