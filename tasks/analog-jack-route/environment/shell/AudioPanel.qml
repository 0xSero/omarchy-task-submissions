import QtQuick
import "PanelModel.js" as Model

Item {
  property var sinks: []
  property var volumeSink: null
  property real outputVolume: 0
  property bool outputMuted: false

  function outputIcon(volume) {
    if (!volumeSink || !volumeSink.audio) return ""
    if (Model.isHeadphones(volumeSink)) return "󰋋"
    if (outputMuted) return ""
    var v = volume === undefined ? outputVolume : volume
    if (v >= 0.67) return ""
    if (v >= 0.34) return ""
    if (v > 0) return ""
    return ""
  }

  function outputRows() {
    return sinks.map(node => ({
      name: node.name,
      label: Model.nodeLabel(node),
      glyph: Model.sinkGlyph(node)
    }))
  }
}
