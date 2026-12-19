import QtQuick
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "Curve.js" as Curve

BarWidget {
  id: root
  moduleName: "example.real-battery"
  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  property bool popupOpen: false
  property bool acOnline: true
  property string batStatus: "Not charging"
  property real voltageV: 12.6
  property real currentA: 0.0
  property real powerW: 0.0
  property real smoothPowerW: 0.0
  property real realPct: 100.0
  property int bmsPct: 100
  property int chargeNowMah: 0
  property int chargeFullMah: 0
  property real lastLogEpoch: 0

  readonly property bool isFull: acOnline && (batStatus === "Full" || batStatus === "Not charging" || (currentA < 0.05 && voltageV >= 12.60))
  readonly property real remWh: Curve.TOTAL_WH * (realPct / 100.0)
  readonly property real etaHours: (!acOnline && smoothPowerW > 0.3) ? (remWh / smoothPowerW) : 0
  readonly property string etaText: Curve.formatDuration(etaHours)
  readonly property int displayPct: Math.round(realPct)

  function close() { popupOpen = false }

  Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  function maybeLogDischarge(epoch, voltageUv, currentUa, powerWVal, bmsVal, estVal) {
    if (root.acOnline || voltageUv <= 0) return
    if (epoch - root.lastLogEpoch < 55) return
    if (logger.running) return
    root.lastLogEpoch = epoch
    logger.command = [
      "sh", "-c",
      "dir=\"$HOME/.local/share/real-battery\"; " +
      "file=\"$dir/discharge.csv\"; " +
      "mkdir -p \"$dir\"; " +
      "[ -s \"$file\" ] || printf 'epoch,voltage_uV,current_uA,power_W,bms_pct,est_pct\\n' > \"$file\"; " +
      "printf '%s,%s,%s,%s,%s,%s\\n' \"$1\" \"$2\" \"$3\" \"$4\" \"$5\" \"$6\" >> \"$file\"",
      "--",
      String(epoch),
      String(voltageUv),
      String(currentUa),
      powerWVal.toFixed(2),
      String(bmsVal),
      estVal.toFixed(1)
    ]
    logger.running = true
  }

  function applySample(text) {
    var map = {}
    var lines = String(text || "").split("\n")
    for (var i = 0; i < lines.length; i++) {
      var eq = lines[i].indexOf("=")
      if (eq <= 0) continue
      map[lines[i].substring(0, eq).trim()] = lines[i].substring(eq + 1).trim()
    }
    var ac = (map.ac === "1")
    var st = map.status || "Unknown"
    var voltageUv = Math.round(Number(map.voltage_now) || 0)
    var currentUa = Math.round(Math.abs(Number(map.current_now) || 0))
    var v = voltageUv / 1e6
    var cur = currentUa / 1e6
    var w = v * cur

    var switchedMode = (ac !== root.acOnline)
    root.acOnline = ac
    root.batStatus = st
    root.voltageV = v
    root.currentA = cur
    root.powerW = w
    root.bmsPct = Math.round(Number(map.capacity) || 0)
    root.chargeNowMah = Math.round((Number(map.charge_now) || 0) / 1000)
    root.chargeFullMah = Math.round((Number(map.charge_full) || 0) / 1000)

    var est = Curve.estimatePct(v, cur, ac, st)
    if (switchedMode || root.smoothPowerW <= 0) {
      root.smoothPowerW = w
      root.realPct = est
    } else {
      root.smoothPowerW = root.smoothPowerW * 0.7 + w * 0.3
      root.realPct = root.realPct * 0.6 + est * 0.4
    }

    var nowEpoch = Math.floor(Date.now() / 1000)
    root.maybeLogDischarge(nowEpoch, voltageUv, currentUa, w, root.bmsPct, root.realPct)
  }

  Process {
    id: reader
    command: [
      "sh", "-c",
      "printf 'ac=%s\\nstatus=%s\\ncapacity=%s\\nvoltage_now=%s\\ncurrent_now=%s\\ncharge_now=%s\\ncharge_full=%s\\n' " +
      "\"$(cat /sys/class/power_supply/AC0/online 2>/dev/null || echo 0)\" " +
      "\"$(cat /sys/class/power_supply/BAT0/status 2>/dev/null || echo Unknown)\" " +
      "\"$(cat /sys/class/power_supply/BAT0/capacity 2>/dev/null || echo 0)\" " +
      "\"$(cat /sys/class/power_supply/BAT0/voltage_now 2>/dev/null || echo 0)\" " +
      "\"$(cat /sys/class/power_supply/BAT0/current_now 2>/dev/null || echo 0)\" " +
      "\"$(cat /sys/class/power_supply/BAT0/charge_now 2>/dev/null || echo 0)\" " +
      "\"$(cat /sys/class/power_supply/BAT0/charge_full 2>/dev/null || echo 0)\""
    ]
    stdout: SplitParser {
      splitMarker: ""
      onRead: function(data) { root.applySample(data) }
    }
  }

  Process {
    id: logger
  }

  Timer {
    id: pollTimer
    interval: 15000
    running: true
    repeat: true
    triggeredOnStart: true
    onTriggered: {
      if (!reader.running) reader.running = true
    }
  }

  WidgetButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    active: !root.acOnline && root.displayPct <= 15
    text: {
      var icon = Curve.batteryIcon(root.realPct, root.acOnline, root.isFull)
      if (!root.acOnline && root.etaText.length > 0) {
        return icon + " " + root.displayPct + "% · " + root.etaText
      }
      return icon + " " + root.displayPct + "%"
    }
    tooltipText: {
      if (root.isFull) {
        return strings.t("tooltip.full")
          .arg(Commons.I18n.formatNumber(Curve.TOTAL_WH, 1))
          .arg(Commons.I18n.formatNumber(root.voltageV, 2))
      }
      if (root.acOnline) {
        return strings.t("tooltip.charging")
          .arg(Commons.I18n.formatNumber(root.displayPct))
          .arg(Commons.I18n.formatNumber(root.powerW, 1))
          .arg(Commons.I18n.formatNumber(root.voltageV, 2))
          .arg(Commons.I18n.formatNumber(root.bmsPct))
      }
      return strings.t("tooltip.discharging")
        .arg(Commons.I18n.formatNumber(root.displayPct))
        .arg(Commons.I18n.formatNumber(root.remWh, 1))
        .arg(root.etaText || "—")
        .arg(Commons.I18n.formatNumber(root.smoothPowerW, 1))
        .arg(Commons.I18n.formatNumber(root.voltageV, 2))
    }
    onPressed: function(mouseButton) {
      if (mouseButton === Qt.LeftButton) {
        root.popupOpen = !root.popupOpen
        if (root.popupOpen && !reader.running) reader.running = true
      }
    }
  }

  PopupCard {
    id: popup
    anchorItem: root
    bar: root.bar
    owner: root
    open: root.popupOpen
    contentWidth: popup.fittedContentWidth(Style.space(260))
    contentHeight: popup.fittedContentHeight(column.implicitHeight)

    Column {
      id: column
      width: parent.width
      spacing: Style.space(6)

      Row {
        width: parent.width
        spacing: Style.space(8)
        Text {
          textFormat: Text.PlainText
          text: strings.t("title")
          color: Commons.Color.popups.text
          font.family: Style.font.family
          font.pixelSize: Style.font.subtitle
          font.bold: true
        }
        Text {
          textFormat: Text.PlainText
          text: root.isFull ? strings.t("state.full") : (root.acOnline ? strings.t("state.charging") : strings.t("state.onBattery"))
          color: Commons.Color.muted
          font.family: Style.font.family
          font.pixelSize: Style.font.body
          anchors.baseline: parent.children[0].baseline
        }
      }

      Text {
        textFormat: Text.PlainText
        text: strings.t("label.real") + ": " + Commons.I18n.formatNumber(root.displayPct) + "% · " +
              Commons.I18n.formatNumber(root.remWh, 1) + " / " + Commons.I18n.formatNumber(Curve.TOTAL_WH, 1) + " Wh"
        color: Commons.Color.popups.text
        font.family: Style.font.family
        font.pixelSize: Style.font.body
      }

      Text {
        visible: !root.acOnline
        textFormat: Text.PlainText
        text: strings.t("label.eta") + ": " + (root.etaText || "—")
        color: Commons.Color.popups.text
        font.family: Style.font.family
        font.pixelSize: Style.font.body
      }

      Text {
        textFormat: Text.PlainText
        text: strings.t("label.draw") + ": " + Commons.I18n.formatNumber(root.powerW, 2) + " W · " +
              Commons.I18n.formatNumber(root.voltageV, 2) + " V"
        color: Commons.Color.popups.text
        font.family: Style.font.family
        font.pixelSize: Style.font.body
      }

      Text {
        textFormat: Text.PlainText
        text: strings.t("label.bms") + ": " + Commons.I18n.formatNumber(root.bmsPct) + "% · " +
              Commons.I18n.formatNumber(root.chargeNowMah) + " / " + Commons.I18n.formatNumber(root.chargeFullMah) + " mAh"
        color: Commons.Color.muted
        font.family: Style.font.family
        font.pixelSize: Style.font.bodySmall
      }

      Text {
        textFormat: Text.PlainText
        text: strings.t("label.calibratedNote").arg(Commons.I18n.formatNumber(Curve.TOTAL_WH, 1))
        color: Commons.Color.muted
        font.family: Style.font.family
        font.pixelSize: Style.font.bodySmall
        wrapMode: Text.WordWrap
        width: parent.width
      }
    }
  }
}
