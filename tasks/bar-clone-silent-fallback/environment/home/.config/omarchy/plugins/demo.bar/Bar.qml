import Quickshell
import Quickshell.Hyprland
import Quickshell.Io
import Quickshell.Wayland
import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Ui
import "BarModel.js" as BarModel

// demo.bar: a copy of the stock omarchy.bar (Omarchy 4.0.4) with local
// changes, see README.md. The module slots, drag-to-reorder and bar-move
// ghosts are trimmed from this offline image.
Item {
  id: root

  // The omarchy-shell host injects omarchyPath from OMARCHY_PATH.
  property string omarchyPath: Quickshell.env("OMARCHY_PATH")
  // Injected by the host shell so bar slots can resolve enabled widgets.
  property var barWidgetRegistry: fallbackBarWidgetRegistry
  // Read-only registry view for third-party full bars; the built-in bar does
  // not otherwise need it, but declaring it keeps clone construction atomic.
  property var pluginRegistry: null
  // Injected by the host shell every time shell.json is reloaded. Holds the
  // `bar:` subtree: position, centerAnchor, layout. The host owns file IO;
  // the bar just renders whatever it's handed.
  property var barConfig: ({})
  // Injected by the host shell. Used for shell-wide actions such as opening
  // settings and persisting inline widget state.
  property var shell: null
  // Manifest for the active bar option. Present for custom bars and useful for
  // diagnostics; the built-in bar does not otherwise need it.
  property var manifest: null
  QtObject {
    id: fallbackBarWidgetRegistry
    property var widgets: ({})
    property int revision: 0
    function metadataFor(id) { return null }
  }
  // Mirrors the on-disk `bar-off` flag so the user can hide the bar without
  // killing the entire shell.
  property bool barHidden: false
  /* demo-autohide */
  property bool pinPinned: false
  property bool autohideHidden: true
  property bool autohidePinHidden: true
  property int barSlideMs: 200
  readonly property bool parked: barHidden || (!pinPinned && autohideHidden)

  function applyAutohideState(raw) {
    try {
      var data = JSON.parse(String(raw || "").trim() || "{}")
      pinPinned = data.pinned === true
      autohideHidden = data.barHidden === true
      autohidePinHidden = data.pinHidden === true
      if (typeof data.slideMs === "number" && data.slideMs > 0)
        barSlideMs = data.slideMs
    } catch (e) {
    }
  }

  FileView {
    path: (Quickshell.env("XDG_RUNTIME_DIR") || "/run/user/1000") + "/topbar-autohide.json"
    watchChanges: true
    printErrors: false
    onLoaded: root.applyAutohideState(text())
    onFileChanged: reload()
  }
  /* demo-glassy */
  readonly property bool glassy: String((barConfig || {}).background || "") === "glassy"
  property color glassBackground: Qt.rgba(0.08, 0.09, 0.11, 0.55)

  property var layoutConfig: ({ left: [], center: [], right: [] })
  property bool transparent: false
  property string position: "top"
  property string fontFamily: Style.font.family
  property color foreground: Color.bar.foreground
  property color barForeground: foreground
  property bool foregroundAnimationEnabled: true
  property color background: Color.bar.background
  property color urgent: Color.bar.active
  readonly property bool vertical: position === "left" || position === "right"
  readonly property int barSize: vertical ? 34 : 26

  // Hovering the center section reveals the inactive indicators for a beat.
  property bool centerSectionHovered: false
  property bool centerSectionRevealHeld: false
  property bool centerHoverRevealSuppressed: false

  property var tooltipTarget: null
  property string tooltipText: ""
  property bool tooltipShown: false
  property var activePopout: null
  property var clickTargets: []
  property var pluginBarApis: ({})
  property var pluginObjectOwners: []

  Component {
    id: pluginBarApiComponent
    PluginBarApi { }
  }

  function publicLayoutConfig() {
    return JSON.parse(JSON.stringify(root.layoutConfig || {}))
  }

  function bindPluginBarApi(api) {
    if (!api) return
    api.foreground = Qt.binding(function() { return root.foreground })
    api.barForeground = Qt.binding(function() { return root.barForeground })
    api.background = Qt.binding(function() { return root.background })
    api.urgent = Qt.binding(function() { return root.urgent })
    api.fontFamily = Qt.binding(function() { return root.fontFamily })
    api.position = Qt.binding(function() { return root.position })
    api.vertical = Qt.binding(function() { return root.vertical })
    api.barSize = Qt.binding(function() { return root.barSize })
    api.transparent = Qt.binding(function() { return root.transparent })
    api.foregroundAnimationEnabled = Qt.binding(function() { return root.foregroundAnimationEnabled })
    api.centerSectionRevealHeld = Qt.binding(function() { return root.centerSectionRevealHeld })
    api._centerHoverRevealSuppressed = Qt.binding(function() { return root.centerHoverRevealSuppressed })
    root.syncPluginBarApiObjects(api)
  }

  function syncPluginBarApiObjects(api) {
    if (!api) return
    api.activePopout = root.pluginOwnsBarObject(api.pluginId, root.activePopout)
      ? root.activePopout : (root.activePopout ? api.foreignPopoutMarker : null)
    api.clickTargets = root.pluginClickTargets(api.pluginId)
    api.layoutConfig = root.publicLayoutConfig()
  }

  function pluginObjectRecord(target) {
    for (var i = 0; i < pluginObjectOwners.length; i++) {
      var record = pluginObjectOwners[i]
      if (record && record.target === target) return record
    }
    return null
  }

  function pluginOwnsBarObject(pluginId, target) {
    var record = target ? root.pluginObjectRecord(target) : null
    return !!record && record.pluginId === String(pluginId || "")
  }

  function pluginClickTargets(pluginId) {
    var out = []
    for (var i = 0; i < root.clickTargets.length; i++) {
      var target = root.clickTargets[i]
      if (root.pluginOwnsBarObject(pluginId, target)) out.push(target)
    }
    return out
  }

  function syncAllPluginBarApiObjects() {
    for (var id in pluginBarApis) root.syncPluginBarApiObjects(pluginBarApis[id])
  }

  function pluginBarApiFor(pluginId, moduleName, registered) {
    var key = String(pluginId || "")
    if (!key) return null

    var pluginShell = null
    if (registered && root.shell && typeof root.shell.pluginShellForId === "function") {
      // Only the trusted built-in bar receives ShellRoot and can request a
      // service-capable facade for the widget it is instantiating.
      pluginShell = root.shell.pluginShellForId(moduleName)
    } else if (root.shell && typeof root.shell.pluginShellForBarEntry === "function") {
      // Replacement bars receive a service-less entry facade.
      pluginShell = root.shell.pluginShellForBarEntry(key, moduleName)
    }

    if (pluginBarApis[key]) {
      pluginBarApis[key].shell = pluginShell
      return pluginBarApis[key]
    }

    var api = pluginBarApiComponent.createObject(null, {
      pluginId: key,
      moduleName: String(moduleName || ""),
      shell: pluginShell,
      _showTooltip: function(target, text) { root.showTooltip(target, text) },
      _hideTooltip: function(target) { root.hideTooltip(target) },
      _run: function(command) { root.run(command) }
    })
    if (!api) return null
    root.bindPluginBarApi(api)

    var next = ({})
    for (var id in pluginBarApis) next[id] = pluginBarApis[id]
    next[key] = api
    pluginBarApis = next
    return api
  }

  function run(command) {
    Quickshell.execDetached(["bash", "-c", String(command || "")])
  }

  function normalizePosition(value) {
    var next = String(value || "top")
    return ["top", "bottom", "left", "right"].indexOf(next) >= 0 ? next : "top"
  }

  function normalizeLayout(layout) {
    var source = layout || {}
    return {
      left: Array.isArray(source.left) ? source.left.slice() : [],
      center: Array.isArray(source.center) ? source.center.slice() : [],
      right: Array.isArray(source.right) ? source.right.slice() : []
    }
  }

  function applyBarConfig() {
    var config = root.barConfig || {}
    root.position = root.normalizePosition(config.position)
    root.transparent = config.background === "transparent"
    root.layoutConfig = root.normalizeLayout(config.layout)
    root.syncAllPluginBarApiObjects()
  }

  onBarConfigChanged: applyBarConfig()

  function showTooltip(target, text) {
    if (!target || !text) return
    root.tooltipTarget = target
    root.tooltipText = String(text)
    root.tooltipShown = true
  }

  function hideTooltip(target) {
    if (target && root.tooltipTarget !== target) return
    root.tooltipShown = false
    root.tooltipTarget = null
    root.tooltipText = ""
  }

  Variants {
    model: Quickshell.screens

    delegate: Component {
      BarPanel {
        required property var modelData
        screen: modelData
      }
    }
  }

  component BarPanel: PanelWindow {
    id: barWindow

    // Hiding parks the bar just past its screen edge instead of unmapping it.
    // Unmapping frees the layer surface and the whole scene graph, so every
    // reveal has to rebuild them. Parking keeps the surface alive, so showing
    // is only a margin change.
    visible: !remapGuard.remapping
    color: "transparent"
    exclusionMode: (root.parked || !root.pinPinned) ? ExclusionMode.Ignore : ExclusionMode.Auto
    implicitHeight: root.vertical ? 0 : root.barSize
    implicitWidth: root.vertical ? root.barSize : 0

    ScreenMoveRemap {
      id: remapGuard
      window: barWindow
    }

    property int parkMargin: root.parked ? -root.barSize : 0
    Behavior on parkMargin {
      NumberAnimation {
        duration: Math.max(1, root.barSlideMs)
        easing.type: root.barSlideMs >= 400 ? Easing.OutQuint : Easing.OutCubic
      }
    }
    margins {
      top: root.position === "top" ? parkMargin : 0
      bottom: root.position === "bottom" ? parkMargin : 0
      left: root.position === "left" ? parkMargin : 0
      right: root.position === "right" ? parkMargin : 0
    }

    anchors {
      top: root.position === "top" || root.vertical
      bottom: root.position === "bottom" || root.vertical
      left: root.position === "left" || !root.vertical
      right: root.position === "right" || !root.vertical
    }

    Rectangle {
      id: barStrip
      anchors.fill: parent
      color: root.transparent ? "transparent" : (root.glassy ? root.glassBackground : root.background)
    }

    PopupWindow {
      id: tooltipWindow

      visible: root.tooltipShown && root.tooltipTarget !== null && root.tooltipText !== ""
      color: "transparent"
      implicitWidth: Math.ceil(tooltipBubble.implicitWidth)
      implicitHeight: Math.ceil(tooltipBubble.implicitHeight)

      anchor {
        id: tooltipAnchor
        window: barWindow
        adjustment: PopupAdjustment.Slide
        edges: Edges.Top | Edges.Left
        gravity: Edges.Bottom | Edges.Right
        rect.width: 1
        rect.height: 1
      }

      BorderSurface {
        id: tooltipBubble
        implicitWidth: tooltipLabel.implicitWidth + 20
        implicitHeight: tooltipLabel.implicitHeight + 14
        color: Color.tooltip.background
        borderSpec: Border.surfaceSpec("tooltip", "border", Color.tooltip.border, 1)
        radius: Style.cornerRadius

        Text {
          id: tooltipLabel
          // Tooltips that start with "<html>" opt into rich text (TopStats
          // stacks its metrics with <br>); everything else stays plain.
          textFormat: root.tooltipText.indexOf("<html>") === 0 ? Text.RichText : Text.PlainText
          anchors.centerIn: parent
          text: root.tooltipText
          color: Color.tooltip.text
          font.family: root.fontFamily
          font.pixelSize: Style.font.body
          horizontalAlignment: Text.AlignHCenter
          verticalAlignment: Text.AlignVCenter
        }
      }
    }
  }
}
