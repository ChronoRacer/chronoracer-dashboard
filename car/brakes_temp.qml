import QtQuick 6.8
import QtQuick.Controls 6.8
import QtQuick.Shapes 6.8

Rectangle {
    id: root
    anchors.fill: parent
    color: "transparent"

    // So main.qml can do: item.sectionIndex = ...
    property int sectionIndex: 0

    // Brake temps from central registry: FL=3, FR=4, RL=5, RR=6
    property var brakeIndices: [3, 4, 5, 6]

    property var cachedValues: []

    Component.onCompleted: cachedValues = dashboard.getSensorValues()

    Timer {
        interval: 50; running: true; repeat: true
        onTriggered: {
            var v = dashboard.getSensorValues()
            if (v && v.length > 0) cachedValues = v
        }
    }

    function brakeColor(temp) {
        if (temp < 100) return "#30D158";  // Green
        if (temp < 250) return "#FFD60A";  // Yellow
        return "#FF3B30";                  // Red
    }

    // bounding area
    Item {
        id: boundingItem
        anchors.centerIn: parent
        width: parent.width  * 0.9
        height: parent.height * 0.9

        // A shape with the front at the top.
        // We'll do a shape path that arcs around.
        Shape {
            id: carBody
            anchors.centerIn: parent
            width: boundingItem.width * 0.8
            height: boundingItem.height * 0.7

            ShapePath {
                strokeWidth: 1.5
                strokeColor: "#666666"
                fillColor: "#444444"

                // Start top-center => front is at the top
                // We'll do a simplified ellipse approach

                startX: width * 0.5
                startY: 0

                // left curve
                PathCubic {
                    control1X: 0
                    control1Y: 0
                    control2X: 0
                    control2Y: height
                    x: width * 0.5
                    y: height
                }
                // right curve
                PathCubic {
                    control1X: width
                    control1Y: height
                    control2X: width
                    control2Y: 0
                    x: width * 0.5
                    y: 0
                }
            }
        }

        // 4 wheels => top is front => front-left= (0.3, 0.2), front-right=(0.7, 0.2),
        // rear-left= (0.3, 0.8), rear-right=(0.7, 0.8)
        Repeater {
            model: 4

            delegate: Item {
                property int sensorIdx: root.brakeIndices[index]
                property real brakeTemp: root.cachedValues.length > sensorIdx
                                         ? root.cachedValues[sensorIdx]
                                         : 0

                property real wheelX: (index % 2 === 0) ? 0.3 : 0.7
                property real wheelY: (index < 2) ? 0.2 : 0.8

                width: carBody.width * 0.1
                height: width * 1.2

                x: carBody.x + (wheelX * carBody.width) - width/2
                y: carBody.y + (wheelY * carBody.height) - height/2

                Rectangle {
                    anchors.fill: parent
                    radius: width * 0.15
                    color: brakeColor(brakeTemp)
                }

                Text {
                    id: brakeText
                    text: Math.round(brakeTemp).toString() + "�C"
                    color: "#FFFFFF"
                    font.pixelSize: Math.max(24, boundingItem.width * 0.05)
                    font.bold: true

                    anchors.verticalCenter: parent.verticalCenter
                    anchors.margins: boundingItem.width * 0.02
                    anchors.left: (index % 2 === 0) ? parent.right : undefined
                    anchors.right: (index % 2 === 1) ? parent.left : undefined
                }
            }
        }
    }
}
