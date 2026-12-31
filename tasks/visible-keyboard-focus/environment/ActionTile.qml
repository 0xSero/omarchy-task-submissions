import QtQuick

Rectangle {
    id: tile
    required property var skin
    required property bool chosen
    required property bool strongFocus
    required property string label
    signal pick()

    activeFocusOnTab: true
    Keys.onReturnPressed: tile.pick()
    Keys.onSpacePressed: tile.pick()

    color: chosen ? skin.palette.selected : skin.palette.plain
    readonly property var cue: pointer.containsMouse ? skin.hover
                              : activeFocus ? (skin.focus || skin.hover) : skin.idle

    Rectangle {
        anchors.fill: parent
        color: "transparent"
        border.width: tile.strongFocus && tile.activeFocus ? Math.max(2, tile.cue.width) : tile.cue.width
        border.color: Qt.alpha(tile.cue.ink, tile.cue.alpha)
    }

    Text {
        anchors.centerIn: parent
        text: tile.label
        font.family: "DejaVu Sans"
        font.pixelSize: 15
        font.bold: tile.chosen
        color: tile.chosen ? tile.skin.palette.onSelected : tile.skin.palette.text
    }

    MouseArea {
        id: pointer
        objectName: "pointer"
        anchors.fill: parent
        hoverEnabled: true
        onClicked: {
            tile.forceActiveFocus()
            tile.pick()
        }
    }
}
