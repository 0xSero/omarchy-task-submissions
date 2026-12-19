import QtQuick
Item {
    property string iconText
    property string tooltipText
    property string fontFamily
    property color foreground
    property color hoverColor
    property bool hasCursor
    signal clicked()
    implicitWidth: 20
    implicitHeight: 20
}
