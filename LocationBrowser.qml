import QtQuick
import QtQuick.Controls as Controls
import QtQuick.Layouts
import qs.Ui as Ui
import qs.Commons as Commons
import "Model.js" as Model

FocusScope {
  id: root
  required property var vpn
  signal edit(var profile)
  signal protection()
  readonly property color ink: Commons.Color.popups.text
  readonly property color accent: Commons.Color.accent
  readonly property bool wide: width >= Commons.Style.space(688)
  property bool expanded: false
  property int filter: 0
  property var serverView: null
  // Polling changes status frequently. Only changes to the catalogue and
  // saved rows should replace delegates or move keyboard selection.
  readonly property string listing: JSON.stringify([vpn.data.profiles,vpn.data.stars,vpn.data.recents])
  readonly property var saved: {
    const s = JSON.parse(listing)
    return {profiles:s[0],stars:s[1],recents:s[2]}
  }
  readonly property var matches: Model.results(vpn.destinations, saved, filter, query.text, serverView?.city)
  readonly property var selected: matches[results.currentIndex] || null
  readonly property string nickname: vpn.connected && !vpn.staticVerified ? Model.splitPlace(vpn.status.where).nickname : ""
  function scrollTo(value) { results.contentY = Math.max(0,Number(value) || 0) }
  function focusSearch() { query.forceActiveFocus(); query.selectAll() }
  function searchFor(text) { serverView = null; filter = 0; expanded = false; query.text = text; focusSearch() }
  function browseServers(r) {
    if (!r || !r.row.serverCount) return
    serverView = {city:r.row, query:query.text}
    query.clear()
    results.currentIndex = 0
    results.positionViewAtBeginning()
    results.forceActiveFocus()
  }
  function leaveServers() {
    const previous = serverView
    serverView = null
    query.text = previous.query
    const key = Model.destinationKey(previous.city)
    results.currentIndex = matches.findIndex(r => r.kind === "city" && Model.destinationKey(r.row) === key)
    move(0)
    Qt.callLater(revealSelection)
  }
  function back() {
    if (expanded && !wide) expanded = false
    else if (query.text) query.clear()
    else if (serverView) { leaveServers(); return true }
    else if (filter) filter = 0
    else return false
    focusSearch()
    return true
  }
  function move(d) {
    results.forceActiveFocus()
    if (matches.length) {
      results.currentIndex = Math.max(0,Math.min(matches.length-1,results.currentIndex+d))
      revealSelection()
    }
  }
  function revealSelection() {
    if (results.currentIndex >= 0) results.positionViewAtIndex(results.currentIndex,ListView.Contain)
  }
  function connectTo(r) {
    if (!r || r.reason || vpn.busy || vpn.wifi.active) return
    vpn.send(r.profile ? {action:"connect",id:r.profile.id} : {action:"connect",row:r.row})
  }
  function star(r) { if (r && !r.profile) vpn.send({action:"star",row:r.row}) }
  // Replacing a JS array resets ListView selection to the first row. Preserve
  // the actual destination across a star toggle, even when its group moves.
  function rowKey(r) { return r.profile ? "profile:" + r.profile.id : Model.destinationKey(r.row) }
  function updateResults() {
    const old = results.activeFocus ? results.model?.[results.currentIndex] : null
    const key = old ? rowKey(old) : ""
    const index = key ? matches.findIndex(r => rowKey(r) === key) : -1
    results.model = matches
    results.currentIndex = matches.length ? Math.max(0,index) : -1
    if (results.activeFocus) Qt.callLater(revealSelection)
  }
  onMatchesChanged: if (results) updateResults()
  Component.onCompleted: updateResults()
  onFilterChanged: { results.currentIndex = 0; results.positionViewAtBeginning() }

  RowLayout {
    anchors.fill:parent
    spacing: Commons.Style.space(20)
    ColumnLayout {
      Layout.fillWidth:true; Layout.fillHeight:true; Layout.minimumWidth:0
      visible:root.wide || !root.expanded
      spacing: Commons.Style.space(9)
      RowLayout {
        Layout.fillWidth:true
        Ui.TextField {
          id:query
          Layout.fillWidth:true; Layout.minimumWidth:50
          placeholderText:root.serverView ? "Search servers…" : "Search cities, servers, profiles, IPs…"
          foreground:root.ink
          focus:true
          horizontalPadding:12; verticalPadding:10
          Keys.onPressed: event => {
            if (event.key === Qt.Key_Down || event.key === Qt.Key_Up) {
              root.move(event.key === Qt.Key_Down ? 0 : -1)
              event.accepted = true
            } else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
              if (!event.isAutoRepeat) root.connectTo(root.selected)
              event.accepted = true
            }
          }
          onTextChanged: { results.currentIndex = 0; results.positionViewAtBeginning() }
        }
        EditorButton { visible:!root.wide; text:"Details"; onClicked:root.expanded=true }
      }
      RowLayout {
        visible:!root.serverView
        Layout.fillWidth:true
        spacing: 3
        Repeater {
          model: ["All","Favourites","Static IPs","Profiles"]
          EditorButton {
            required property string modelData
            required property int index
            text:modelData
            quiet:true; selected:root.filter === index
            horizontalPadding:Commons.Style.space(5)
            Layout.fillWidth:true; Layout.minimumWidth:0
            onClicked: { root.filter=index; root.focusSearch() }
          }
        }
      }
      RowLayout {
        visible:!!root.serverView
        Layout.fillWidth:true
        EditorButton { text:"←  Back"; onClicked:root.leaveServers() }
        EditorLabel {
          Layout.fillWidth:true
          font.bold:true
          text:root.serverView ? root.serverView.city.title + " · " + root.serverView.city.region : ""
        }
      }
      ListView {
        id: results
        Layout.fillHeight:true; Layout.fillWidth:true; Layout.minimumHeight:0
        highlightMoveDuration:0
        clip:true
        activeFocusOnTab:true
        onHeightChanged: if (activeFocus) Qt.callLater(root.revealSelection)
        boundsBehavior:Flickable.StopAtBounds
        keyNavigationEnabled:false
        Controls.ScrollBar.vertical: Controls.ScrollBar { }
        Keys.onPressed: e => {
          const k = e.key
          if (k === Qt.Key_Down || k === Qt.Key_J) root.move(1)
          else if (k === Qt.Key_Up || k === Qt.Key_K) root.move(-1)
          else if (k === Qt.Key_Right) root.browseServers(root.selected)
          else if (k === Qt.Key_Left && root.serverView) root.leaveServers()
          else if (k === Qt.Key_Slash) root.focusSearch()
          else if (k === Qt.Key_Home) root.move(-count)
          else if (k === Qt.Key_End) root.move(count)
          else if (k === Qt.Key_F && !e.isAutoRepeat) root.star(root.selected)
          else if (k === Qt.Key_E && root.selected && root.selected.profile) root.edit(root.selected.profile)
          else if (k === Qt.Key_Return || k === Qt.Key_Enter || k === Qt.Key_Space) {
            if (!e.isAutoRepeat) root.connectTo(root.selected)
          } else return
          e.accepted = true
        }
        delegate: Item {
          id: result
          required property int index
          required property var modelData
          readonly property var r: modelData
          readonly property bool firstInGroup: index === 0 || (root.matches[index-1] && root.matches[index-1].group !== r.group)
          readonly property bool current: {
            const v = root.vpn
            if (!v.connected) return false
            if (r.profile) return !!(v.active && v.active.id === r.profile.id)
            if (r.kind === "static") return v.status.ip === r.args[1] + " (VPN)"
            if (v.staticVerified) return false
            if (r.kind === "city") return v.currentCity === r.title
            return r.kind === "server" && v.status.where === r.title.replace(" · "," - ")
          }
          width:results.width-6
          height:box.height+(firstInGroup?Commons.Style.space(27):0)
          EditorLabel {
            visible:result.firstInGroup
            height:Commons.Style.space(27)
            text:result.r.group.toUpperCase()
            secondary:true; font.letterSpacing:1
          }
          Rectangle {
            id:box
            width:parent.width
            height:Commons.Style.space(49)
            anchors.bottom:parent.bottom
            radius:Commons.Style.cornerRadius
            color:result.ListView.isCurrentItem ? Qt.alpha(root.accent,0.15) :
                    pointer.containsMouse ? Qt.alpha(root.ink,0.06) : "transparent"
            border.color:result.ListView.isCurrentItem && results.activeFocus ? root.accent : "transparent"
            MouseArea {
              id:pointer
              anchors.fill:parent; hoverEnabled:true
              cursorShape:Qt.PointingHandCursor
              onClicked:{ results.currentIndex=result.index; results.forceActiveFocus(); root.connectTo(result.r) }
            }
            RowLayout {
              anchors.fill:parent; anchors.leftMargin:10; anchors.rightMargin:4; spacing:9
              EditorLabel {
                text: result.r.profile ? "◆" : result.r.kind === "static" ? "IP" : result.r.kind === "best" ? "↯" :
                       result.r.kind === "region" ? "◎" : result.r.kind === "server" ? "≡" : "○"
                color: result.r.profile ? root.vpn.themeColor(result.r.profile.color) : root.ink
                font.bold:true; horizontalAlignment: Text.AlignHCenter
                Layout.preferredWidth:Commons.Style.space(21)
              }
              ColumnLayout {
                Layout.fillWidth:true; spacing:1
                EditorLabel {
                  Layout.fillWidth:true; font.pixelSize:Commons.Style.font.subtitle; opacity:result.r.reason?0.6:1
                  text:root.serverView && result.r.kind === "server" ? result.r.args[0] : result.r.title
                }
                EditorLabel {
                  Layout.fillWidth:true; secondary:true
                  text:result.r.reason ? result.r.reason + " · " + result.r.subtitle : result.r.subtitle
                }
              }
              EditorLabel { text:"✓"; color:root.accent; visible:result.current && !result.r.reason }
              EditorButton {
                readonly property int count: result.r.row.serverCount || 0
                visible: count > 0
                activeFocusOnTab:false
                text:count + (count === 1 ? " server ›" : " servers ›")
                Accessible.name:"Browse servers in " + result.r.title
                onClicked:root.browseServers(result.r)
              }
              EditorButton {
                activeFocusOnTab:false
                quiet:true
                text:result.r.profile ? "Edit" : result.r.starred ? "★" : "☆"
                Accessible.name:result.r.profile ? "Edit profile" : result.r.starred ? "Remove favourite" : "Add favourite"
                selected:result.r.starred
                onClicked: {
                  results.currentIndex=result.index
                  if (result.r.profile) root.edit(result.r.profile)
                  else root.star(result.r)
                }
              }
            }
          }
        }
        EditorLabel {
          visible: !results.count
          anchors.centerIn:parent
          width:parent.width
          wrapMode:Text.Wrap
          horizontalAlignment:Text.AlignHCenter
          text:root.serverView ? (query.text ? "No matching servers." : "No servers available in this city.") :
            query.text ? "No matches. Try a city, country or nickname." :
            root.filter === 1 ? "Star a location to keep it here." :
            root.filter === 3 ? "Create a profile for a favourite connection." : "No static IPs available."
          secondary:true
        }
      }
      EditorButton {
        visible:!root.wide
        Layout.fillWidth:true; text:"+  New profile"; onClicked:root.edit(null)
        EditorLabel {
          anchors.right: parent.right; anchors.rightMargin:Commons.Style.spacing.controlPaddingX
          anchors.verticalCenter:parent.verticalCenter; secondary:true; text:"Ctrl+N"
        }
      }
      EditorLabel {
        Layout.fillWidth:true
        text:root.selected?.row.serverCount ? "↑ ↓  Move    →  Servers    Enter  Connect    F  Star" :
          "↑ ↓  Move    Enter  Connect    " + (root.selected && root.selected.profile ? "E  Edit" : "F  Star") + "    Esc  Back"
        secondary:true
      }
    }
    Rectangle { visible:root.wide; implicitWidth:1; Layout.fillHeight:true; color:Qt.alpha(root.ink,0.17) }
    Controls.ScrollView {
      id: detail
      visible:root.wide || root.expanded
      Layout.preferredWidth:root.wide ? Math.round(root.width*0.43) : root.width
      Layout.fillWidth:!root.wide
      Layout.fillHeight:true; Layout.minimumWidth:0
      contentWidth:availableWidth; clip:true
      ColumnLayout {
        width:detail.availableWidth
        spacing:Commons.Style.space(9)
        EditorButton { visible:!root.wide; text:"←  Back to locations"; onClicked:root.back() }
        EditorLabel {
          Layout.fillWidth:true; secondary:true
          text:(root.vpn.active ? root.vpn.active.name + " profile" : "Connection").toUpperCase()
               + (root.nickname ? "  ·  " + root.nickname : "")
          font.letterSpacing:1
        }
        EditorLabel {
          Layout.fillWidth:true
          text:root.vpn.currentCity || (root.vpn.data.pending && root.vpn.data.pending.title) || root.vpn.summary
          font.pixelSize:Commons.Style.font.display; font.bold:true
        }
        EditorLabel {
          Layout.fillWidth:true
          text:root.vpn.statusError ? "Cannot confirm the current address" :
            root.vpn.staticVerified ? "Static IP verified · " + root.vpn.status.ip.split(" ")[0] :
            root.vpn.data.pending && root.vpn.data.pending.args[0] === "static" ?
              "Checking static IP · " + root.vpn.data.pending.args[1] :
            root.vpn.status.ip || (root.vpn.connected ? "Checking address…" :
              root.vpn.status.internet ? "Internet " + root.vpn.status.internet.toLowerCase() : "No active VPN address")
          secondary:true
        }
        WorldMap {
          Layout.fillWidth:true
          Layout.preferredHeight: Math.min(Commons.Style.space(152),width*0.42)
          cities:root.vpn.places; current:root.vpn.currentPlace; connected:root.vpn.connected
          foreground:root.ink
          onCityClicked: city => root.searchFor(city.city)
        }
        Repeater {
          model: [
            ["Protocol",root.vpn.status.protocol || "—"],
            ["Firewall mode",root.vpn.actual.mode || "Unknown"],
            ["Firewall now",root.vpn.firewallLabel === "Always On" ? "Always On mode" : root.vpn.firewallLabel],
            ["Auto-reconnect",root.vpn.retryLabel]
          ]
          RowLayout {
            required property var modelData
            Layout.fillWidth:true
            EditorLabel { secondary:true; text:modelData[0]; Layout.fillWidth:true }
            EditorLabel { text:modelData[1] }
          }
        }
        Traffic {
          Layout.fillWidth:true; Layout.topMargin:6; visible:root.vpn.connected
          foreground:root.ink; rxHistory:root.vpn.rxHistory; txHistory:root.vpn.txHistory
          rxRate:root.vpn.rxRate; txRate:root.vpn.txRate; uptimeSec:root.vpn.uptimeSec
          sessionRx:root.vpn.sessionRx; sessionTx:root.vpn.sessionTx
        }
        RowLayout {
          EditorButton { text:"Protection"; Layout.fillWidth:true; onClicked:root.protection() }
          EditorButton {
            text:"Rotate IP"; Layout.fillWidth:true
            visible:root.vpn.connected && !root.vpn.staticVerified && !(root.vpn.target && root.vpn.target.args[0]==="static")
            onClicked:root.vpn.send({action:"rotate"})
          }
        }
      }
    }
  }
}
