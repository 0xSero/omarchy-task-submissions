import QtQuick
import QtTest

Item {
    width: 180
    height: 70
    WorkspaceBar { id: bar }
    BarButton { id: optionalButton; y: 40 }

    // Independent visual reference, rendered by the same font engine as the bar.
    Rectangle {
        id: reference
        y: 40
        x: 40
        width: 24
        height: 24
        color: "#202020"
        property int number: 1
        property bool marked: false
        Text {
            anchors.centerIn: parent
            text: String(reference.number)
            font.family: "DejaVu Sans"
            font.pixelSize: 14
            color: "white"
            visible: !reference.marked
        }
        Rectangle {
            anchors.centerIn: parent
            width: 10
            height: 10
            border.color: "white"
            border.width: 2
            color: "transparent"
            visible: reference.marked
        }
    }

    SignalSpy { id: requests; target: bar; signalName: "switchRequested" }
    TestCase {
        name: "WorkspaceBar"
        when: windowShown

        function test_display() {
            requests.clear()
            for (const focus of [3, 5, 1, 4, 2]) {
                bar.activeWorkspace = focus
                wait(0)
                const actual = grabImage(bar)
                for (let slot = 1; slot <= 5; ++slot) {
                    reference.number = slot
                    reference.marked = slot === focus
                    wait(0)
                    const expected = grabImage(reference)
                    for (let y = 0; y < 24; ++y) {
                        for (let x = 0; x < 24; ++x) {
                            if (actual.pixel((slot - 1) * 24 + x, y) !== expected.pixel(x, y))
                                fail("Wrong appearance in slot " + slot + " with focus on " + focus)
                        }
                    }
                }
            }
            compare(requests.count, 0, "External focus changes must not request a switch")
        }

        function test_hitTargets() {
            for (const focus of [1, 4, 2, 5, 3]) {
                bar.activeWorkspace = focus
                wait(0)
                for (const slot of [5, 1, 3, 2, 4]) {
                    for (const offset of [1, 12, 22]) {
                        requests.clear()
                        mouseClick(bar, (slot - 1) * 24 + offset, offset)
                        compare(requests.count, 1)
                        compare(requests.signalArguments[0][0], slot)
                        compare(bar.activeWorkspace, focus, "Wait for compositor acknowledgement")
                    }
                }
            }
        }

        function test_sharedButton() {
            optionalButton.label = ""
            compare(optionalButton.visible, false)
            optionalButton.label = "X"
            compare(optionalButton.visible, true)
            optionalButton.label = ""
            compare(optionalButton.visible, false)
        }
    }
}
