import QtQuick 6.8
import QtQuick.Controls 6.8
import QtQuick.Layouts 6.8

Rectangle {
    width: parent.width
    height: parent.height
    color: "transparent"

    property int sectionIndex: 0

    // Local cache of sensor values — updated via Connections (works reliably
    // in Qt 6 where context-property bindings inside delegates may not fire).
    property var cachedValues: []

    property var cachedAvail: []   // per index: fresh reading present (else show "—")
    Timer {
        interval: 50; running: true; repeat: true
        onTriggered: {
            var v = dashboard.getSensorValues()
            if (v && v.length > 0) cachedValues = v
            cachedAvail = dashboard.getSensorAvailable()
        }
    }

    Connections {
        target: dashboard
        function onSensorListChanged() {
            barSensors = buildBarSensors()
        }
    }

    Component.onCompleted: {
        cachedValues = dashboard.getSensorValues(); cachedAvail = dashboard.getSensorAvailable()
        barSensors   = buildBarSensors()
    }

    function buildBarSensors() {
        var list = dashboard.sensorList
        if (!list || list.length === 0) return []
        var count = Math.min(6, list.length)
        var result = []
        for (var i = 0; i < count; i++) result.push(list[i])
        return result
    }

    property var barSensors: []

    Column {
        anchors.fill: parent
        anchors.margins: 10
        spacing: 12

        Repeater {
            model: barSensors.length
            delegate: Column {
                required property int index
                width: parent.width
                height: parent.height / 8
                spacing: 4

                property var    sensor: barSensors[index]
                property int    sIdx:   sensor ? sensor.sensorIndex : 0
                property real   sValue: cachedValues.length > sIdx ? cachedValues[sIdx] : 0
                property bool   sAvail: cachedAvail.length > sIdx && cachedAvail[sIdx] === true
                property real   sMax:   sensor ? sensor.max : 100
                property string sUnit:  sensor ? sensor.unit : ""

                Text {
                    text: sensor ? sensor.displayName : ""
                    color: "white"
                    font.pixelSize: 18
                    font.bold: true
                    horizontalAlignment: Text.AlignHCenter
                    anchors.horizontalCenter: parent.horizontalCenter
                }

                Rectangle {
                    width: parent.width
                    height: parent.height * 0.6
                    radius: 8
                    color: "#222222"
                    anchors.horizontalCenter: parent.horizontalCenter

                    Rectangle {
                        id: bar
                        // Clamp the fill fraction to 0..1 and guard sMax<=0, so an
                        // over-range reading can't spill past the track and a zero
                        // max can't produce an Infinity width.
                        width: Math.max(sAvail ? 5 : 0, parent.width * Math.max(0, Math.min(1, (sAvail && sMax > 0) ? sValue / sMax : 0)))
                        height: parent.height
                        radius: 8
                        color: getBarColor(index)

                        Behavior on width {
                            NumberAnimation {
                                duration: 500
                                easing.type: Easing.OutQuad
                            }
                        }
                    }

                    Text {
                        text: {
                            if (!sAvail) return "—"
                            if (sUnit === "bar") return sValue.toFixed(2) + " " + sUnit
                            return Math.round(sValue) + " " + sUnit
                        }
                        color: "white"
                        font.pixelSize: 18
                        font.bold: true
                        anchors.centerIn: parent
                    }
                }
            }
        }
    }

    function getBarColor(index) {
        var colors = ["#DCDCDD", "#C5C3C6", "#46494C", "#4C5C68", "#1985A1", "#C5C3C6", "#FF5733"];
        return colors[index % colors.length];
    }
}
