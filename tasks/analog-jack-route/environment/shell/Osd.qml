import QtQuick
import "OsdModel.js" as Model

Item {
  property var defaultSink: null
  property var sinks: []
  property var state: ({})

  function show(payload) {
    const p = JSON.parse(payload)
    state = Model.stateForShow(p.icon || "", p.message || "",
      p.value === undefined ? "" : String(p.value),
      p.max === undefined ? "100" : String(p.max),
      p.progressText || "", p.duration === undefined ? "1200" : String(p.duration))
  }
}
