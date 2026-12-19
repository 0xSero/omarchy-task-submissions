pragma Singleton
import QtQml
QtObject {
    readonly property var defaultAdapter: mockBackend.adapter
    readonly property var devices: ({ values: mockBackend.devices })
}
