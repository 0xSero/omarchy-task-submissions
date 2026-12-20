import QtQuick

Item {
    id: button
    property string label: ""
    signal pressed()

    width: 24
    height: 24
    visible: label.length > 0

    Text {
        anchors.centerIn: parent
        text: button.label
        color: "white"
        font.family: "DejaVu Sans"
        font.pixelSize: 14
    }
    MouseArea {
        anchors.fill: parent
        onClicked: button.pressed()
    }
}
