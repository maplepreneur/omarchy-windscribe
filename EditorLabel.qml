import QtQuick
import qs.Commons as Commons

Text {
  property bool secondary: false
  textFormat: Text.PlainText
  color: Commons.Color.popups.text
  opacity: secondary ? 0.76 : 1
  font.family: Commons.Style.font.family
  font.pixelSize: secondary ? Commons.Style.font.bodySmall : Commons.Style.font.body
  elide: Text.ElideRight
  verticalAlignment: Text.AlignVCenter
}
