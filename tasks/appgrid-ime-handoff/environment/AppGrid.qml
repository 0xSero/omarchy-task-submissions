import QtQuick

Rectangle {
    id: grid
    width: 390
    height: 260
    color: "#1c2332"

    property bool shown: false
    property string query: ""
    readonly property string preview: input.item ? input.item.preview : ""
    property var matches: []
    property int selection: 0
    readonly property string currentId: matches[selection] || ""
    readonly property int matchCount: matches.length
    property int sequence: 0

    signal lookup(int ticket, string text)
    signal launch(string appId)

    function request(text) {
        query = text
        lookup(++sequence, text)
    }

    function openGrid() {
        if (shown) return
        sequence = 0
        shown = true
        input.item.forceActiveFocus()
        request("")
    }

    function closeGrid() {
        shown = false
        query = ""
        matches = []
        selection = 0
    }

    function reply(ticket, ids) {
        if (!shown || ticket !== sequence) return
        matches = ids
        selection = 0
    }

    function handle(key) {
        if (!shown) return
        if (key === Qt.Key_Escape) {
            closeGrid()
            return
        }
        if (!matchCount) return
        if (key === Qt.Key_Down || key === Qt.Key_Up) {
            const step = key === Qt.Key_Down ? 1 : -1
            selection = (selection + step + matchCount) % matchCount
        } else if (key === Qt.Key_Return || key === Qt.Key_Enter) {
            launch(currentId)
            closeGrid()
        }
    }

    Loader {
        id: input
        x: 20
        y: 12
        width: parent.width - 40
        height: 35
        active: grid.shown
        focus: true
        sourceComponent: SearchLine {
            onEdited: value => grid.request(value)
            onCommand: key => grid.handle(key)
        }
    }

    Column {
        x: 20
        y: 60
        visible: grid.shown
        Repeater {
            model: grid.matches
            Text {
                required property int index
                required property string modelData
                color: grid.selection === index ? "#fbc407" : "#d9dee7"
                text: modelData
                height: 22
            }
        }
    }
}
