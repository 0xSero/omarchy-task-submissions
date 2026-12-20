import QtQuick

Rectangle {
    id: bar
    property int activeWorkspace: 1
    signal switchRequested(int workspace)

    width: 120
    height: 24
    color: "#202020"

    Row {
        Repeater {
            model: 5
            BarButton {
                required property int index
                readonly property int workspace: index + 1
                readonly property bool focused: workspace === bar.activeWorkspace
                label: focused ? "" : String(workspace)
                onPressed: bar.switchRequested(workspace)

                Rectangle {
                    anchors.centerIn: parent
                    width: 10
                    height: 10
                    color: "transparent"
                    border.color: "white"
                    border.width: 2
                    visible: parent.focused
                }
            }
        }
    }
}
