import QtQuick
import qs.Commons
import qs.Ui

// TopStats bar widget, collapsed to one icon: hovering shows every enabled
// metric stacked in one popup (bar.showTooltip). Offline image: the sampler
// is replaced by a fixed sample.
BarWidget {
  id: root
  moduleName: "io.github.kaplanhalil.topstats"

  readonly property bool showCpuValue: boolSetting("showCpuValue", true)
  readonly property bool showGpuValue: boolSetting("showGpuValue", true)
  readonly property bool showRamValue: boolSetting("showRamValue", true)
  readonly property bool showNetwork: boolSetting("showNetwork", true)
  readonly property bool gpuVisible: String(setting("gpuDevice", "auto")) !== "off"

  // Fixed sample instead of the live /proc sampler.
  property real cpuPercent: 37
  property real cpuGhz: 3.1
  property real gpuPercent: 12
  property real ramUsedGiB: 9.4
  property real ramTotalGiB: 31
  property string netDown: "1.2 MB/s"
  property string netUp: "84 KB/s"

  function boolSetting(name, fallback) {
    var value = setting(name, fallback)
    return value === true || value === 1
  }

  function escapeHtml(text) {
    return String(text).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
  }

  function cpuTooltip() { return root.escapeHtml("CPU " + Math.round(root.cpuPercent) + "% · " + root.cpuGhz.toFixed(1) + " GHz") }
  function gpuTooltip() { return root.escapeHtml("GPU " + Math.round(root.gpuPercent) + "%") }
  function memoryTooltip() { return root.escapeHtml("RAM " + root.ramUsedGiB.toFixed(1) + "/" + Math.round(root.ramTotalGiB) + " GiB") }
  function netTooltip() { return root.escapeHtml("NET ↓" + root.netDown + " ↑" + root.netUp) }

  // One combined block for the single-icon hover popup, each metric on its
  // own line. The "<html>" prefix asks the bar for rich text.
  function combinedTooltip() {
    var lines = []
    if (root.showCpuValue) lines.push(root.cpuTooltip())
    if (root.gpuVisible && root.showGpuValue) lines.push(root.gpuTooltip())
    if (root.showRamValue) lines.push(root.memoryTooltip())
    if (root.showNetwork) lines.push(root.netTooltip())
    return "<html><div align=\"center\">" + lines.join("<br>") + "</div></html>"
  }

  function showHoverTooltip() {
    if (root.bar) root.bar.showTooltip(root, root.combinedTooltip())
  }

  Text {
    id: icon
    anchors.centerIn: parent
    text: "\uf4bc"
    color: root.bar ? root.bar.foreground : "white"
  }

  MouseArea {
    anchors.fill: parent
    hoverEnabled: true
    onEntered: root.showHoverTooltip()
    onExited: if (root.bar) root.bar.hideTooltip(root)
  }
}
