import QtQuick 6.8
import QtQuick.Controls 6.8

Window {
    id: root
    visibility: Window.FullScreen
    flags: Qt.FramelessWindowHint
    width: 1280
    height: 400
    title: "Racing Dashboard"
    color: "#181818"

    property bool dashboardReady: (typeof dashboard !== "undefined")

    //----------------------------------------
    // Subtle red frame glow when any alarm is active (even if acknowledged)
    //----------------------------------------
    Rectangle {
        id: alarmFrame
        anchors.fill: parent
        color: "transparent"
        border.color: "#E74C3C"
        border.width: dashboard.hasAlarms ? 2 : 0
        z: 200
        opacity: 0

        SequentialAnimation {
            running: dashboard.hasAlarms
            loops: Animation.Infinite
            NumberAnimation { target: alarmFrame; property: "opacity"; to: 0.7; duration: 800; easing.type: Easing.InOutSine }
            NumberAnimation { target: alarmFrame; property: "opacity"; to: 0.2; duration: 800; easing.type: Easing.InOutSine }
        }
        NumberAnimation {
            target: alarmFrame; property: "opacity"; to: 0
            running: !dashboard.hasAlarms; duration: 300
        }
    }

    // Status bar - top right (signal strength + server status)
    Row {
        id: statusBar
        anchors.top: parent.top
        anchors.right: parent.right
        anchors.topMargin: 6
        anchors.rightMargin: 10
        spacing: 8
        z: 50

        // Connected Wi-Fi network name
        Text {
            text: dashboard.networkName !== "" ? dashboard.networkName : "no wifi"
            color: dashboard.networkName !== "" ? "#CCCCCC" : "#777777"
            font.pixelSize: 12
            anchors.verticalCenter: parent.verticalCenter
        }

        // Signal strength bars
        Row {
            spacing: 1
            anchors.bottom: parent.bottom

            Repeater {
                model: 4
                Rectangle {
                    required property int index
                    width: 4
                    height: 5 + index * 4
                    radius: 1
                    color: index < dashboard.signalStrength ? "#FFFFFF" : "#333"
                    anchors.bottom: parent.bottom
                }
            }
        }

        // Server connection dot
        Rectangle {
            width: 8
            height: 8
            radius: 4
            color: dashboard.serverConnected ? "#2ECC71" : "#E74C3C"
            anchors.verticalCenter: parent.verticalCenter
        }
    }

    Row {
        anchors.fill: parent
        spacing: 5

        // Left Section (index 0)
        Rectangle {
            id: sectionLeft
            width: parent.width / 3 - 5
            height: parent.height
            color: "transparent"

            border.color: (dashboardReady
                           && dashboard.dashboardLevel === 2
                           && dashboard.selectedSection === 0)
                          ? "white"
                          : "#555"
            border.width: 2
            radius: 8

            Loader {
                id: loaderLeft
                objectName: "loaderLeft"
                anchors.fill: parent
                source: "single_gauge.qml"
                onLoaded: {
                    if (item) {
                        item.sectionIndex = 0
                    }
                }
            }
        }

        // Middle Section (index 1)
        Rectangle {
            id: sectionMiddle
            width: parent.width / 3 - 5
            height: parent.height
            color: "transparent"

            border.color: (dashboardReady
                           && dashboard.dashboardLevel === 2
                           && dashboard.selectedSection === 1)
                          ? "white"
                          : "#555"
            border.width: 2
            radius: 8

            // Normal center module
            Loader {
                id: loaderMiddle
                objectName: "loaderMiddle"
                anchors.fill: parent
                source: "single_gauge.qml"
                onLoaded: {
                    if (item) {
                        item.sectionIndex = 1
                    }
                }
            }

            // Settings menu loader => will overlay the center
            Loader {
                id: loaderSettings
                objectName: "loaderSettings"
                anchors.fill: parent
                visible: false
                z: 9999
                source: ""
            }

            Loader {
                id: loaderMap
                objectName: "loaderMap"
                anchors.fill: parent
                visible: false
                z: 10000
            }

            // Loader for Sensor List view
            Loader {
                id: loaderSensorList
                objectName: "loaderSensorList"
                anchors.fill: parent
                visible: false
                z: 10000
                source: ""
            }

            // Loader for Driver Profile menu
            Loader {
                id: loaderDriverProfile
                objectName: "loaderDriverProfile"
                anchors.fill: parent
                visible: false
                z: 10001
                source: ""
            }
        }

        // Right Section (index 2)
        Rectangle {
            id: sectionRight
            width: parent.width / 3 - 5
            height: parent.height
            color: "transparent"

            border.color: (dashboardReady
                           && dashboard.dashboardLevel === 2
                           && dashboard.selectedSection === 2)
                          ? "white"
                          : "#555"
            border.width: 2
            radius: 8

            Loader {
                id: loaderRight
                objectName: "loaderRight"
                anchors.fill: parent
                source: "temp_bars.qml"
                onLoaded: {
                    if (item) {
                        item.sectionIndex = 2
                    }
                }
            }
        }
    }

    //----------------------------------------
    // Alarm notification overlay
    //----------------------------------------
    Rectangle {
        id: alarmOverlay
        anchors.fill: parent
        visible: dashboard.isWarningActive
        color: "#000000"
        opacity: 0.92
        z: 300

        property int alarmIndex: 0
        Timer {
            running: dashboard.isWarningActive && dashboard.activeWarnings.length > 1
            interval: 2500
            repeat: true
            onTriggered: {
                alarmOverlay.alarmIndex =
                    (alarmOverlay.alarmIndex + 1) % dashboard.activeWarnings.length
            }
        }

        // Flashing red accent bar at top
        Rectangle {
            id: alarmAccent
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right
            height: 4
            color: "#E74C3C"

            SequentialAnimation on opacity {
                running: dashboard.isWarningActive
                loops: Animation.Infinite
                NumberAnimation { to: 1.0; duration: 400 }
                NumberAnimation { to: 0.3; duration: 400 }
            }
        }

        // Alarm content
        Column {
            anchors.centerIn: parent
            spacing: 8

            Text {
                text: "ALARM"
                color: "#E74C3C"
                font.pixelSize: 16
                font.bold: true
                font.letterSpacing: 6
                horizontalAlignment: Text.AlignHCenter
                anchors.horizontalCenter: parent.horizontalCenter

                SequentialAnimation on opacity {
                    running: dashboard.isWarningActive
                    loops: Animation.Infinite
                    NumberAnimation { to: 1.0; duration: 500 }
                    NumberAnimation { to: 0.4; duration: 500 }
                }
            }

            Text {
                id: alarmNameText
                text: {
                    if (dashboard.activeWarnings.length > alarmOverlay.alarmIndex) {
                        var w = dashboard.activeWarnings[alarmOverlay.alarmIndex]
                        return w.name.toUpperCase()
                    }
                    return ""
                }
                color: "#FFFFFF"
                font.pixelSize: 28
                font.bold: true
                horizontalAlignment: Text.AlignHCenter
                anchors.horizontalCenter: parent.horizontalCenter
            }

            Row {
                anchors.horizontalCenter: parent.horizontalCenter
                spacing: 20

                Text {
                    text: {
                        if (dashboard.activeWarnings.length > alarmOverlay.alarmIndex) {
                            var w = dashboard.activeWarnings[alarmOverlay.alarmIndex]
                            if (w.offline) return "OFFLINE"
                            return w.value.toFixed(1)
                        }
                        return ""
                    }
                    color: "#E74C3C"
                    font.pixelSize: 48
                    font.bold: true
                    anchors.verticalCenter: parent.verticalCenter
                }

                Text {
                    text: {
                        if (dashboard.activeWarnings.length > alarmOverlay.alarmIndex) {
                            var w = dashboard.activeWarnings[alarmOverlay.alarmIndex]
                            if (w.offline) return ""
                            return "+" + w.over.toFixed(1) + " over"
                        }
                        return ""
                    }
                    color: "#F39C12"
                    font.pixelSize: 20
                    font.bold: true
                    anchors.verticalCenter: parent.verticalCenter
                }
            }

            Text {
                text: {
                    if (dashboard.activeWarnings.length > alarmOverlay.alarmIndex) {
                        var w = dashboard.activeWarnings[alarmOverlay.alarmIndex]
                        if (w.offline) return ""
                        return "alarm threshold: " + w.alarm
                    }
                    return ""
                }
                color: "#555"
                font.pixelSize: 12
                horizontalAlignment: Text.AlignHCenter
                anchors.horizontalCenter: parent.horizontalCenter
            }

            Item { width: 1; height: 10 }

            Row {
                anchors.horizontalCenter: parent.horizontalCenter
                spacing: 16

                Text {
                    visible: dashboard.activeWarnings.length > 1
                    text: (alarmOverlay.alarmIndex + 1) + " / " + dashboard.activeWarnings.length
                    color: "#555"
                    font.pixelSize: 12
                    anchors.verticalCenter: parent.verticalCenter
                }

                Text {
                    text: "OK or Cancel to dismiss"
                    color: "#666"
                    font.pixelSize: 12
                    anchors.verticalCenter: parent.verticalCenter
                }
            }
        }
    }

    // Module selection when user changes at Level 2
    Connections {
        target: dashboard
        function onSelectionChanged() {
            var modules = [
                "single_gauge.qml",
                "brakes_temp.qml",
                "tire_pressure.qml",
                "temp_bars.qml",
                "six_data.qml"
            ]
            if (dashboard.sectionSensorSelection.length >= 3) {
                loaderLeft.source = modules[dashboard.sectionSensorSelection[0]]
                loaderMiddle.source = modules[dashboard.sectionSensorSelection[1]]
                loaderRight.source = modules[dashboard.sectionSensorSelection[2]]
            }
        }

        function onActiveProfileChanged() {
            console.log("Profile changed to: " + dashboard.activeProfileName)
        }
    }
}
