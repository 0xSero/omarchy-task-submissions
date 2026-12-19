import QtQuick
Item {
    property var anchorItem
    property var owner
    property var bar
    property bool open: false
    property var focusTarget
    property real contentWidth
    property real contentHeight
    property Component content
    readonly property var loadedContent: loader.item
    readonly property real loadedContentHeight: loader.item ? loader.item.implicitHeight : 0
    function fittedContentWidth(n) { return n }
    function fittedContentHeight(n) { return n }
    y: 30
    width: contentWidth
    height: contentHeight
    visible: open
    Loader {
        id: loader
        sourceComponent: parent.content
        width: parent.contentWidth
        height: parent.contentHeight
    }
}
