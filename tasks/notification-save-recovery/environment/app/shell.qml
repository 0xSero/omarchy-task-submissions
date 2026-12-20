import Quickshell
import Quickshell.Io
import "notification" as Notifications

ShellRoot {
  Notifications.Persistence { id: persistence }
  IpcHandler {
    target: "notifications"

    function inspect(): string {
      return JSON.stringify({
        ready: persistence.liveLoaded && persistence.historyLoaded && persistence.quietLoaded,
        live: persistence.liveEntries,
        history: persistence.historyEntries,
        dnd: persistence.doNotDisturb,
      })
    }
    function receive(payload: string): void { persistence.storePut(JSON.parse(payload)) }
    function dismiss(key: string): void { persistence.storeClose(key, "dismissed") }
    function quiet(enabled: string): void { persistence.changeQuiet(enabled === "true") }
    function flush(): void { persistence.flushStore() }
    function quit(): void { Qt.quit() }
  }
}
