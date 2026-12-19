pragma Singleton
import QtQuick
QtObject {
    property var font: ({display: 24, title: 16, heading: 16, body: 14, caption: 12, bodySmall: 12})
    property var spacing: ({md: 8, rowPaddingX: 8})
    function space(value) { return value }
    function duration(value) { return value }
    function heroTitleInset(value) { return 8 }
    function hoverFillFor(foreground, accent) { return "transparent" }
    function selectedFillFor(foreground, accent) { return "transparent" }
}
