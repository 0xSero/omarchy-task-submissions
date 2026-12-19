import QtQml
QtObject {
    property var objects: []
    onObjectsChanged: mockBackend.track(objects)
    Component.onCompleted: mockBackend.track(objects)
}
