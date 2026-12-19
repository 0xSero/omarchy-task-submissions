pragma Singleton
import QtQml
QtObject {
    readonly property var nodes: ({ values: mockBackend.nodes })
    readonly property var defaultAudioSink: mockBackend.defaultSink
    property var preferredDefaultAudioSink: null
}
