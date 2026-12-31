#!/bin/bash
set -eu
cat > /app/AppGrid.qml <<'QML'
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
    property bool pending: false

    signal lookup(int ticket, string text)
    signal launch(string appId)

    function request(text) {
        matches = []
        selection = 0
        pending = true
        query = text
        lookup(++sequence, text)
    }

    function openGrid() {
        if (shown) return
        shown = true
        input.item.forceActiveFocus()
        request("")
    }

    function closeGrid() {
        pending = false
        shown = false
        query = ""
        matches = []
        selection = 0
    }

    function reply(ticket, ids) {
        if (!shown || !pending || ticket !== sequence) return
        pending = false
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
QML
cat > /app/SearchLine.qml <<'QML'
import QtQuick

TextInput {
    id: line
    readonly property string preview: displayText
    signal edited(string value)
    signal command(int key)

    focus: true
    clip: true
    color: "#ffffff"
    verticalAlignment: TextInput.AlignVCenter
    onTextEdited: edited(text)

    Keys.priority: Keys.BeforeItem
    Keys.onPressed: function(event) {
        switch (event.key) {
        case Qt.Key_Down:
        case Qt.Key_Up:
        case Qt.Key_Enter:
        case Qt.Key_Return:
        case Qt.Key_Escape:
            event.accepted = true
            if (!inputMethodComposing) command(event.key)
            break
        }
    }
}
QML
