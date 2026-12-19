import QtQuick
Item {
    property bool opened: false
    property string moduleName: ""
    property string ipcTarget: ""
    property bool manageIpc: true
    readonly property var bar: QtObject {
        property color foreground: "white"
        property string fontFamily: "Sans"
        function moduleWidgets(name) { return mockBackend.panels }
    }
    function open() { opened = true }
    function close() { opened = false }
    function toggle() { opened = !opened }
    function switchPanel(direction) {}
}
