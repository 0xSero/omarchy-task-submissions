import QtQuick

Rectangle {
    id: shelf
    required property var skin
    property bool strongFocus: true
    property int selectedIndex: 1

    width: 480
    height: 140
    color: skin.palette.panel

    Text {
        x: 22
        y: 16
        text: "Sound output"
        font.family: "DejaVu Sans"
        font.pixelSize: 17
        font.bold: true
        color: shelf.skin.palette.text
    }

    Row {
        x: 22
        y: 48
        spacing: 14
        Repeater {
            model: ["Speakers", "Headphones", "Display"]
            ActionTile {
                required property int index
                required property string modelData
                objectName: "tile" + index
                label: modelData
                width: 136
                height: 48
                skin: shelf.skin
                chosen: index === shelf.selectedIndex
                strongFocus: shelf.strongFocus
                focus: index === 0
                onPick: shelf.selectedIndex = index
            }
        }
    }

    Text {
        x: 22
        y: 110
        text: "Tab to move     Enter to select"
        font.family: "DejaVu Sans"
        font.pixelSize: 12
        color: shelf.skin.palette.text
    }
}
