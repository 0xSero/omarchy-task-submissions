import QtQuick

Item {
  id: root

  property int step: 1

  WheelHandler {
    onWheel: event => root.adjust(event.angleDelta.y > 0 ? step : -step)
  }
}
