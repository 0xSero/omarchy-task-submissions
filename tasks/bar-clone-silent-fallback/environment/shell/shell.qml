//@ pragma UseQApplication
// Omarchy 4.6.1 shell entry point (excerpt: the bar host).
//
// This offline image has no Wayland session. `omarchy-restart-shell` runs a
// headless stand-in for Quickshell that follows the bar-host rules below and
// writes the usual log under $XDG_RUNTIME_DIR/quickshell/by-id/.
import Quickshell
import QtQuick
import qs.Commons
import qs.Ui
import "plugins/bar"

ShellRoot {
  id: shell

  readonly property string defaultBarId: "omarchy.bar"
  // shell.json `bar.id`, unless that option already failed this session.
  readonly property string activeBarId: failedBarId !== "" && failedBarId === configuredBarId
    ? defaultBarId : configuredBarId
  property string configuredBarId: defaultBarId
  property string failedBarId: ""
  property var bar: null

  function configureBar(target, manifest) {
    if (!target) return
    if ("omarchyPath" in target) target.omarchyPath = shell.omarchyPath
    if ("shell" in target) target.shell = shell.pluginShellFor(manifest)
    if ("manifest" in target) target.manifest = shell.publicPluginManifest(manifest)
    if ("barWidgetRegistry" in target) target.barWidgetRegistry = shell.pluginBarWidgetRegistryFor(manifest)
    if ("pluginRegistry" in target) target.pluginRegistry = shell.pluginRegistryFor(manifest)
    if ("barConfig" in target) target.barConfig = shell.barConfigFor(manifest)
    shell.bar = target
  }

  Component {
    id: defaultBarComponent

    Bar {
      omarchyPath: shell.omarchyPath
      barWidgetRegistry: shell.barWidgetRegistry
      barConfig: shell.barConfig
      shell: shell
      manifest: shell.barManifestFor(shell.defaultBarId)
    }
  }

  Loader {
    id: defaultBarLoader

    active: shell.activeBarId === shell.defaultBarId
    sourceComponent: defaultBarComponent
    onLoaded: shell.configureBar(item, shell.barManifestFor(shell.defaultBarId))
  }

  // Installed bar options (a plugin whose manifest lists the "bar" kind) are
  // loaded from their own folder. Anything that stops the component from
  // being created puts the Loader into Error and the stock bar takes over.
  Loader {
    id: pluginBarLoader

    active: shell.activeBarId !== shell.defaultBarId && shell.activeBarSourceUrl !== ""
    source: shell.activeBarId !== shell.defaultBarId ? shell.activeBarSourceUrl : ""
    asynchronous: true
    onLoaded: shell.configureBar(item, shell.activeBarManifest)
    onStatusChanged: {
      if (status === Loader.Error) {
        console.warn("bar option " + shell.activeBarId + " failed to load, falling back to " + shell.defaultBarId)
        shell.failedBarId = shell.activeBarId
      }
    }
  }
}
