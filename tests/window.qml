import QtQuick
import QtQuick.Window
import QtTest
import Quickshell
import qs.Commons as Commons
import "plugin" as Plugin

ShellRoot {
  id: harness
  property int step: 0
  property int attempts: 0
  property Item priorFocus
  Plugin.Service { id: vpn; settings: ({notifications:"off"}) }
  QtObject {
    id: fakeBar
    property bool vertical: false
    property int barSize: 26
    property string fontFamily: Commons.Style.font.family
    property color barForeground: Commons.Color.foreground
    property color urgent: Commons.Color.urgent
    property bool foregroundAnimationEnabled: false
    property var shell: QtObject {
      function serviceFor(id) { return id === vpn.pluginId ? vpn : null }
      function summon(id, payload) {
        if (id !== vpn.pluginId) return
        panelLoader.payload = payload
        if (integration) integration.open(payload)
        else panelLoader.active = true
      }
      function hide(id) { if (id === vpn.pluginId && integration) integration.close() }
    }
    function hideTooltip() {}
    function showTooltip() {}
  }
  Plugin.Panel { id: secondBarIcon; bar:fakeBar; settings:({notifications:"off"}) }
  readonly property var integration: panelLoader.item
  Loader {
    id: panelLoader
    active: false
    asynchronous: true
    property string payload
    sourceComponent: Plugin.ManagerPanel {}
    onLoaded: { item.service = vpn; item.open(payload) }
  }
  Window {
    id: win
    width:890; height:624; visible:true
    Rectangle {
      id: barStrip
      width:80; height:fakeBar.barSize; color:"#1e1c20"
      Plugin.Panel {
        id: barIcon; anchors.centerIn:parent
        bar:fakeBar; settings:({notifications:"off"})
      }
    }
    Rectangle {
      id: frame
      anchors.fill:parent; color:Commons.Color.background
      TestEvent { id: keys }
      Plugin.ManagerView { id: view; anchors.fill:parent; vpn:vpn }
    }
  }
  function check(ok, what) { if (!ok) console.error("WINDOW_FAIL",what) }
  function key(code, mods) { keys.keyClick(code,mods || Qt.NoModifier,1) }
  function toggleStar(selector) {
    vpn.send({action:"star",row:vpn.destinations.find(r=>r.args[0]===selector)})
  }
  // Never render address digits into release screenshots. Mask even the
  // simulated addresses, then draw a soft blur over the empty span.
  Component {
    id: maskedAddress
    Item {
      id: mask
      required property string prefix
      required property string suffix
      required property int length
      property bool masking: true
      Binding {
        when: mask.masking
        target: mask.parent
        property: "text"
        value: mask.prefix + " ".repeat(mask.length) + mask.suffix
      }
      FontMetrics { id: metrics; font: mask.parent.font }
      x: metrics.advanceWidth(prefix)
      width: metrics.advanceWidth("0".repeat(length))
      height: parent.height
      Repeater {
        model: 7
        Rectangle {
          required property int index
          anchors.centerIn: parent
          width: mask.width - 6 + index * 2
          height: 2 + index * 2
          radius: height / 2
          color: mask.parent.color
          opacity: (7 - index) * 0.022
        }
      }
    }
  }
  function maskAddresses(item, masks) {
    if (!item.visible) return
    if (item instanceof Text) {
      const match = /\b(?:\d{1,3}\.){3}\d{1,3}\b/.exec(item.text)
      if (match) {
        masks.push(maskedAddress.createObject(item, {
          prefix: item.text.slice(0, match.index), length: match[0].length,
          suffix: item.text.slice(match.index + match[0].length)
        }))
      }
      return
    }
    for (const child of item.children) maskAddresses(child, masks)
  }
  function capture(name) {
    const path = Quickshell.env("XDG_RUNTIME_DIR")+"/sample-"+name+".png"
    const masks = []
    maskAddresses(frame, masks)
    if (["main","search","light","shortcuts"].includes(name))
      check(masks.length >= 2, "mask both static IP labels in " + name)
    if (["compact","profile"].includes(name))
      check(masks.length >= 1, "mask static IP in " + name)
    frame.grabToImage(result=>{
      check(result.saveToFile(path), "save " + name)
      for (const mask of masks) if (mask) {
        mask.masking = false
        mask.destroy()
      }
    })
  }
  Timer {
    running:true; repeat:true; interval:400
    onTriggered: {
      switch (harness.step++) {
      case 0:
        harness.check(barIcon.vpn === vpn && secondBarIcon.vpn === vpn,"shared service across displays")
        Commons.Color.background="#282628"; Commons.Color.foreground="#f4f1ed"; Commons.Color.accent="#f28a34"
        Commons.Color.urgent="#f7796b"
        vpn.screenOpened()
        win.requestActivate()
        view.navigate("locations","")
        break
      case 1:
        if (!vpn.statics.length) { console.log("waiting for locations",vpn.lastError,vpn.statusError); harness.step--; break }
        harness.check(vpn.staticVerified,"exact static IP")
        vpn.themePalette={red:"#ef7777",yellow:"#e3c579",green:"#89c889",cyan:"#6ccacd",blue:"#729cdf",magenta:"#dc8bc7"}
        vpn.rxHistory=[300,400,5000,2450,100,1200,700,1100,4000,2400,500,150,100,500,900,1300,580,2000,1500,300,300,1200,600,450,500,2400,900,1700,850,810,1200,850,1300,700,950,660,540,700,3500,1150,450,1500,1300,700,350,300,460,890,1200,400,870,1700,250,580,330,1200,600,500,950,560]
        vpn.txHistory=vpn.rxHistory.map((v,i)=>Math.round(v*(i%5)*0.09))
        vpn.rxRate=12700; vpn.txRate=760; vpn.uptimeSec=913; vpn.sessionRx=17450000; vpn.sessionTx=2311134
        harness.toggleStar("static")
        harness.toggleStar("The 6")
        harness.toggleStar("Cub")
        break
      case 2:
        if (vpn.busy || vpn.queue.length) { harness.step--; break }
        harness.check(vpn.data.stars.map(row=>row.args[0]).join(",")==="static,The 6,Cub","saved favourites")
        barStrip.grabToImage(result=>result.saveToFile(Quickshell.env("XDG_RUNTIME_DIR")+"/sample-bar.png"),Qt.size(240,78))
        harness.capture("main")
        break
      case 3:
        harness.toggleStar("static")
        harness.toggleStar("The 6")
        harness.key(Qt.Key_T); harness.key(Qt.Key_O); harness.key(Qt.Key_R)
        harness.check(win.activeFocusItem.text === "tor","type directly into search")
        break
      case 4:
        if (vpn.busy || vpn.queue.length) { harness.step--; break }
        harness.check(vpn.data.stars.length === 1 && vpn.data.stars[0].args[0] === "Cub","remove exact favourites")
        harness.capture("search")
        break
      case 5:
        harness.check(vpn.openShortcut==="Super+Shift+V","installed shortcut label")
        harness.priorFocus=win.activeFocusItem
        harness.key(Qt.Key_F1)
        harness.check(view.helpOpen,"show keyboard guide")
        harness.capture("shortcuts")
        break
      case 6:
        harness.key(Qt.Key_Escape)
        harness.check(!view.helpOpen && win.activeFocusItem===harness.priorFocus,"restore focus after key guide")
        harness.key(Qt.Key_2,Qt.ControlModifier)
        break
      case 7: harness.check(view.page === "protection","protection shortcut"); harness.capture("protection"); break
      case 8:
        view.navigate("wifi","")
        harness.check(view.dialog.protection && !view.dialog.request && view.dialog.title.includes("Always On"),
                      "Always On offers only the protection panel")
        harness.capture("wifi")
        break
      case 9:
        harness.key(Qt.Key_Tab); harness.key(Qt.Key_Return)
        harness.check(!view.dialog && view.page === "protection" && vpn.connected && vpn.actual.mode === "Always On",
                      "review Wi-Fi restrictions without disconnecting or changing the firewall")
        view.editProfile(vpn.data.profiles[0])
        break
      case 10: harness.capture("profile"); break
      case 11: view.back(); view.editRules(); break
      case 12: harness.capture("split"); break
      case 13: view.back(); win.width=425; win.height=575; view.navigate("locations",""); break
      case 14: harness.capture("compact"); break
      case 15:
        harness.key(Qt.Key_T); harness.key(Qt.Key_O); harness.key(Qt.Key_R)
        harness.key(Qt.Key_Down); harness.key(Qt.Key_Down)
        harness.key(Qt.Key_F)
        break
      case 16:
        harness.check(vpn.data.stars.some(row=>row.args[1]==="203.0.113.24"),"keyboard saves exact static address")
        harness.key(Qt.Key_Slash)
        harness.check(win.activeFocusItem.text === "tor","slash returns to search")
        harness.key(Qt.Key_Escape)
        harness.check(win.activeFocusItem.text === "","escape clears search")
        win.width=890; win.height=624
        Commons.Color.background="#f4f2ee"; Commons.Color.foreground="#202c37"; Commons.Color.accent="#3162ad"
        break
      case 17:
        harness.capture("light")
        break
      case 18:
        view.navigate("locations","203.0.113.24")
        harness.key(Qt.Key_Down); harness.key(Qt.Key_Down)
        harness.key(Qt.Key_Return)
        break
      case 19:
        harness.check(!!(vpn.data.pending || (vpn.data.recents || []).length),"connect on Enter")
        harness.key(Qt.Key_N,Qt.ControlModifier)
        break
      case 20:
        harness.check(view.page === "profile","new profile shortcut")
        view.back()
        vpn.send({action:"stop"})
        break
      case 21:
        if (!vpn.data.paused || vpn.connected) { harness.step--; break }
        harness.check(vpn.actual.mode === "Always On" && !vpn.connected,"offline Always On")
        harness.key(Qt.Key_2,Qt.ControlModifier)
        break
      case 22:
        harness.key(Qt.Key_Tab)
        harness.check(win.activeFocusItem.text === "Use Auto","mode control reachable offline")
        harness.key(Qt.Key_Return)
        break
      case 23:
        harness.check(!!vpn.prompt,"changing Always On needs confirmation")
        harness.key(Qt.Key_Escape)
        harness.check(!view.dialog && vpn.actual.mode === "Always On","cancel preserves firewall mode")
        vpn.change("mode","Auto")
        break
      case 24:
        harness.check(!!vpn.prompt,"ask again after cancellation")
        harness.key(Qt.Key_Tab); harness.key(Qt.Key_Return)
        break
      case 25:
        harness.check(vpn.actual.mode === "Auto" && vpn.firewallLabel === "On","Auto can leave the firewall on")
        view.wifiLogin()
        harness.check(view.dialog.request?.action === "wifi" && view.dialog.reason.includes("unchanged"),
                      "manual mode change allows a separate Wi-Fi confirmation")
        harness.key(Qt.Key_Escape)
        vpn.changeFirewall()
        break
      case 26:
        harness.check(!!vpn.prompt,"turning off live firewall requires its own confirmation")
        harness.key(Qt.Key_Tab); harness.key(Qt.Key_Return)
        break
      case 27:
        harness.check(vpn.firewallLabel === "Off" && vpn.data.paused,"unblock internet without resuming")
        view.navigate("locations","tor")
        harness.key(Qt.Key_Down); harness.key(Qt.Key_Down); harness.key(Qt.Key_Down)
        harness.key(Qt.Key_Right); harness.key(Qt.Key_Down)
        harness.key(Qt.Key_F)
        break
      case 28:
        harness.check(vpn.data.stars.some(row=>row.args[0]==="The 6"),"star specific Toronto server")
        harness.capture("servers")
        harness.key(Qt.Key_Return)
        break
      case 29:
        harness.check(vpn.data.pending?.args[0]==="The 6","Enter connects to the chosen server after starring")
        harness.key(Qt.Key_Left)
        harness.key(Qt.Key_Slash)
        harness.check(win.activeFocusItem.text==="tor","back from servers preserves search")
        vpn.shell=fakeBar.shell
        vpn.panelOpen=false
        barIcon.children[0].triggerPress(Qt.LeftButton)
        break
      case 30:
        if (!integration?.started && harness.attempts++ < 12) { harness.step--; break }
        harness.check(!!integration?.peer,"independent Windscribe window linked to the bar")
        harness.check(vpn.panelOpen,"click W to open manager")
        vpn.open("protection")
        break
      case 31:
        vpn.close()
        harness.check(!vpn.panelOpen,"closing manager detaches traffic polling")
        console.log("WINDOW_OK"); Qt.quit()
      }
    }
  }
}
