import QtQuick
import Quickshell
import Quickshell.Io
import "Store.js" as Store

Item {
  id: service

  // The fixture supplies the narrow live-row display boundary of the shell.
  property var liveKeys: ({})
  property bool doNotDisturb: false

  function restoreRows(rows, replay) {
    var keys = {}
    for (var row of rows) keys[row.key] = true
    liveKeys = keys
  }

  function changeQuiet(enabled) {
    doNotDisturb = enabled
    saveSoon("quiet")
  }
  //
  // State, not cache, in ~/.local/state/omarchy/notifications/: live.json (on
  // screen), history.json and quiet.json, formats in Store.js. Each file is
  // read once at startup and rewritten whole a moment after it changes, so a
  // burst of arrivals writes it once.
  readonly property string stateDir: Quickshell.env("NOTIFY_STATE")
  property bool storeReady: false
  property bool liveLoaded: false
  property bool historyLoaded: false
  property bool quietLoaded: false
  // Persisted rows: on screen oldest first, history newest first.
  property var liveEntries: []
  property var historyEntries: []
  property var unsaved: ({})
  property var storeReloads: ({})

  function storePut(row) {
    // The transient hint asks to by-pass persistence: such a card is not
    // restored after a restart or kept in history, and its sender sends it
    // again when it still applies. An update that turns a card transient takes
    // its stored row out.
    if (row.transient) {
      storeDrop(row.key)
      return
    }
    liveEntries = Store.putLive(liveEntries, Store.persistable(row))
    saveSoon("live")
  }

  // A row that closes moves from live to history.
  function storeClose(key, reason) {
    var entry = Store.liveEntry(liveEntries, key)
    if (!entry) return
    storeDrop(key)
    storeRecord(entry, reason)
  }

  function storeDrop(key) {
    if (!Store.liveEntry(liveEntries, key)) return
    liveEntries = Store.dropLive(liveEntries, key)
    saveSoon("live")
  }

  // Straight to history: a row that closed, or one quiet kept off the screen.
  function storeRecord(row, reason) {
    var now = Date.now() / 1000
    historyEntries = Store.addHistory(historyEntries, Store.closedEntry(row, reason, now), now)
    saveSoon("history")
  }

  // History as of now: rows past their retention go, from disk too.
  function currentHistory() {
    var kept = Store.retain(historyEntries, Date.now() / 1000)
    if (kept.length !== historyEntries.length) {
      historyEntries = kept
      saveSoon("history")
    }
    return kept
  }

  function saveSoon(file) {
    unsaved[file] = true
    if (!saveTimer.running) saveTimer.start()
  }

  // Started, never restarted, so a flood still writes every quarter second.
  Timer {
    id: saveTimer
    interval: 250
    onTriggered: service.flushStore()
  }

  // A file is written only once it has been read, so startup never
  // overwrites what the last session left; its loader saves again.
  function flushStore(closing) {
    if (unsaved.live && liveLoaded) flushFile("live", liveFile, Store.serialise(liveEntries), closing)
    if (unsaved.history && historyLoaded) flushFile("history", historyFile, Store.serialise(historyEntries), closing)
    if (unsaved.quiet && quietLoaded) flushFile("quiet", quietFile, Store.serialiseQuiet({ dnd: doNotDisturb }), closing)
  }

  function flushFile(file, view, contents, closing) {
    if (storeReloads[file] === "reading") return
    if (storeReloads[file] === "failed") {
      if (closing) return
      // FileView caches even failed writes and skips identical text until reloaded.
      storeReloads[file] = "reading"
      view.reload()
      return
    }
    delete unsaved[file]
    view.setText(contents)
  }

  function storeSaveFailed(file, error) {
    unsaved[file] = true
    storeReloads[file] = "failed"
    console.warn("Could not save notification " + file + " state (FileView error " + error + ")")
  }

  function storeRead(file, load, text) {
    if (storeReloads[file] === "reading") {
      storeResumed(file)
    } else {
      load(text)
    }
  }

  function storeResumed(file) {
    if (!storeReloads[file]) return
    // A newer write can finish in place of a reload. Defer the next write in either case.
    delete storeReloads[file]
    saveSoon(file)
  }

  function loadLive(text) {
    if (liveLoaded) return
    var stored = Store.parseLive(text)
    liveLoaded = true
    restoreRows(stored, false)
    // A row with no room to come back is not on screen to close later, and
    // anything that arrived while the file was being read is newer.
    liveEntries = Store.mergeLive(stored.filter(function(entry) { return !!service.liveKeys[entry.key] }), liveEntries)
    if (unsaved.live || Store.serialise(liveEntries) !== String(text)) saveSoon("live")
  }

  function loadHistory(text) {
    if (historyLoaded) return
    historyEntries = Store.retain(historyEntries.concat(Store.parseHistory(text)), Date.now() / 1000)
    historyLoaded = true
    if (unsaved.history || Store.serialise(historyEntries) !== String(text)) saveSoon("history")
  }

  function loadQuiet(text) {
    if (quietLoaded) return
    applyQuiet(Store.parseQuiet(text))
  }

  function applyQuiet(read) {
    if (quietLoaded) return
    if (read) {
      doNotDisturb = read.dnd
    }
    quietLoaded = true
    if (unsaved.quiet) saveSoon("quiet")
  }

  // The files exist before anything writes them, at 0600; an atomic write
  // keeps the mode of the file it replaces.
  FileView {
    id: liveFile
    path: service.storeReady ? service.stateDir + "/live.json" : ""
    atomicWrites: true
    printErrors: true
    onLoaded: service.storeRead("live", service.loadLive, text())
    onLoadFailed: service.storeRead("live", service.loadLive, "")
    onSaveFailed: function(error) { service.storeSaveFailed("live", error) }
    onSaved: service.storeResumed("live")
  }

  FileView {
    id: historyFile
    path: service.storeReady ? service.stateDir + "/history.json" : ""
    atomicWrites: true
    printErrors: true
    onLoaded: service.storeRead("history", service.loadHistory, text())
    onLoadFailed: service.storeRead("history", service.loadHistory, "")
    onSaveFailed: function(error) { service.storeSaveFailed("history", error) }
    onSaved: service.storeResumed("history")
  }

  FileView {
    id: quietFile
    path: service.storeReady ? service.stateDir + "/quiet.json" : ""
    atomicWrites: true
    printErrors: true
    onLoaded: service.storeRead("quiet", service.loadQuiet, text())
    onLoadFailed: service.storeRead("quiet", service.loadQuiet, "")
    onSaveFailed: function(error) { service.storeSaveFailed("quiet", error) }
    onSaved: service.storeResumed("quiet")
  }


  Component.onCompleted: storeReady = true
  Component.onDestruction: flushStore(true)
}
