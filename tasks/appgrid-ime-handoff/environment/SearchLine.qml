import QtQuick

Item {
    id: line
    property string typed: ""
    readonly property string preview: typed
    signal edited(string value)
    signal command(int key)

    focus: true
    Text {
        anchors.fill: parent
        verticalAlignment: Text.AlignVCenter
        text: line.typed
        color: "#ffffff"
    }

    Keys.onPressed: function(event) {
        switch (event.key) {
        case Qt.Key_Down:
        case Qt.Key_Up:
        case Qt.Key_Enter:
        case Qt.Key_Return:
        case Qt.Key_Escape:
            command(event.key)
            break
        case Qt.Key_Backspace:
            if (!typed.length) return
            typed = typed.slice(0, -1)
            edited(typed)
            break
        default:
            if (event.text.length !== 1 || event.text.charCodeAt(0) < 32) return
            typed += event.text
            edited(typed)
        }
        event.accepted = true
    }
}
