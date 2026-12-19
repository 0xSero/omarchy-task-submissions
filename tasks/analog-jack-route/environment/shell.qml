import Quickshell
import Quickshell.Io
import "shell" as Audio

ShellRoot {
  id: root
  property var machine: ({ sinks: [] })

  Audio.AudioPanel {
    id: panel
    sinks: root.machine.sinks
    volumeSink: root.machine.volumeSink
    outputVolume: root.machine.volume || 0
    outputMuted: root.machine.muted === true
  }

  Audio.Osd {
    id: osd
    defaultSink: root.machine.defaultSink
    sinks: root.machine.sinks
  }

  IpcHandler {
    target: "desktop"

    function configure(json: string): void {
      root.machine = JSON.parse(json)
      Audio.UntypedInput.source = root.machine.source || null
    }

    function inspect(): string {
      return JSON.stringify({
        bar: panel.outputIcon(),
        rows: panel.outputRows(),
        osd: osd.state,
        microphone: {
          known: Audio.UntypedInput.known,
          volume: Audio.UntypedInput.volume,
          muted: Audio.UntypedInput.muted
        }
      })
    }
  }

  IpcHandler {
    target: "osd"
    function show(payload: string): void { osd.show(payload) }
  }
}
