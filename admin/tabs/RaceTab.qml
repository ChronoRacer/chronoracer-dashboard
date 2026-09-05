import QtQuick 6.8

Item {
    id: root
    anchors.fill: parent

    property var win: null

    function hasAdmin()  { return typeof admin !== "undefined" && admin !== null }
    function canRisk()   { return !isDriving() || (hasAdmin() && admin.adminUnlocked) }
    function isDriving() { return hasAdmin() && admin.adminMode === "driving" }
    function fmtTime(secs) {
        var h  = Math.floor(secs / 3600)
        var m  = Math.floor((secs % 3600) / 60)
        var s  = Math.floor(secs % 60)
        var t  = Math.floor((secs % 1) * 10)
        var mm = (m < 10 ? "0" : "") + m
        var ss = (s < 10 ? "0" : "") + s
        return (h > 0 ? (h + ":") : "") + mm + ":" + ss + "." + t
    }

    component SLabel: Text { color: "#FFD700"; font.pixelSize: 11; font.bold: true; font.letterSpacing: 2 }
    component HDivider: Rectangle { height: 1; color: "#222"; anchors.left: parent.left; anchors.right: parent.right }
    component VDivider: Rectangle { width: 1; color: "#222"; anchors.top: parent.top; anchors.bottom: parent.bottom }
    component ActBtn: Rectangle {
        id: _act
        property string label: ""
        property color btnColor: "#333"
        signal clicked()
        width: 90; height: 38; radius: 5
        color: _actMa.containsMouse ? Qt.lighter(btnColor, 1.3) : btnColor
        border.color: Qt.lighter(btnColor, 1.5); border.width: 1
        Text { text: parent.label; color: "#fff"; font.pixelSize: 13; font.bold: true; anchors.centerIn: parent }
        MouseArea { id: _actMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: _act.clicked() }
    }

    Row {
        anchors.fill: parent; spacing: 0

        // Left: Race + Stint timers
        Item {
            width: 400; height: parent.height

            Column {
                anchors.fill: parent; anchors.margins: 14; spacing: 10

                SLabel { text: "RACE TIMER" }
                Rectangle {
                    width: parent.width; height: 60; color: "#0e0e0e"; radius: 6
                    border.color: root.hasAdmin() && admin.raceRunning ? "#2ECC71" : "#2a2a2a"; border.width: 1
                    Text { anchors.centerIn: parent; text: root.hasAdmin() ? root.fmtTime(admin.raceElapsed) : "0:00:00.0"; color: root.hasAdmin() && admin.raceRunning ? "#2ECC71" : "#FFFFFF"; font.pixelSize: 32; font.bold: true; font.family: "monospace" }
                }
                Row {
                    spacing: 8
                    ActBtn { label: "START"; btnColor: "#1a4a1a"; onClicked: if (root.hasAdmin()) admin.raceStart() }
                    ActBtn { label: "PAUSE"; btnColor: "#3a3a1a"; onClicked: if (root.hasAdmin()) admin.racePause() }
                    ActBtn { label: "RESET"; btnColor: "#2a2a2a"; opacity: root.canRisk() ? 1.0 : 0.35; enabled: root.canRisk(); onClicked: if (root.hasAdmin() && root.canRisk()) admin.raceReset() }
                }

                HDivider {}
                SLabel { text: "STINT TIMER" }
                Rectangle {
                    width: parent.width; height: 52; color: "#0e0e0e"; radius: 6
                    border.color: root.hasAdmin() && admin.stintRunning ? "#4a90d9" : "#2a2a2a"; border.width: 1
                    Text { anchors.centerIn: parent; text: root.hasAdmin() ? root.fmtTime(admin.stintElapsed) : "0:00:00.0"; color: root.hasAdmin() && admin.stintRunning ? "#4a90d9" : "#AAAAAA"; font.pixelSize: 26; font.bold: true; font.family: "monospace" }
                }
                Row {
                    spacing: 8
                    ActBtn { label: "START"; btnColor: "#1a4a1a"; onClicked: if (root.hasAdmin()) admin.stintStart() }
                    ActBtn { label: "PAUSE"; btnColor: "#3a3a1a"; onClicked: if (root.hasAdmin()) admin.stintPause() }
                    ActBtn { label: "RESET"; btnColor: "#2a2a2a"; opacity: root.canRisk() ? 1.0 : 0.35; enabled: root.canRisk(); onClicked: if (root.hasAdmin() && root.canRisk()) admin.stintReset() }
                }
            }
        }

        VDivider {}

        // Right: Lap times — two sections: timer laps + GPS laps
        Item {
            width: parent.width - 400 - 1; height: parent.height

            // ── Timer-based lap times (top half) ─────────────────────────────
            Column {
                id: lapTimesHeader
                anchors.top: parent.top; anchors.topMargin: 12
                anchors.left: parent.left; anchors.leftMargin: 14
                anchors.right: parent.right; anchors.rightMargin: 14
                spacing: 4
                SLabel { text: "TIMER LAPS" }
                Row {
                    spacing: 0; width: parent.width
                    Text { text: "LAP";     color: "#444"; font.pixelSize: 10; width: 40 }
                    Text { text: "SPLIT";   color: "#444"; font.pixelSize: 10; width: 100 }
                    Text { text: "ELAPSED"; color: "#444"; font.pixelSize: 10; width: 110 }
                    Text { text: "DRIVER";  color: "#444"; font.pixelSize: 10; width: parent.width - 250 }
                }
                Rectangle { width: parent.width; height: 1; color: "#222" }
            }

            ListView {
                id: timerLapList
                anchors.top: lapTimesHeader.bottom; anchors.topMargin: 4
                anchors.left: parent.left; anchors.leftMargin: 14
                anchors.right: parent.right; anchors.rightMargin: 14
                height: Math.min(contentHeight, (parent.height - gpsLapHeader.height - 80) / 2)
                clip: true; spacing: 1
                model: {
                    if (!root.hasAdmin()) return []
                    var laps = admin.lapTimes
                    var out = []
                    for (var i = laps.length - 1; i >= 0; i--) out.push({ lapNum: i + 1, data: laps[i] })
                    return out
                }
                delegate: Rectangle {
                    required property var modelData
                    required property int index
                    width: ListView.view.width; height: 26; radius: 2
                    color: index % 2 === 0 ? "#181818" : "#141414"
                    Row {
                        anchors.fill: parent; anchors.leftMargin: 0; spacing: 0
                        Text { text: "L" + modelData.lapNum; color: "#555"; font.pixelSize: 11; width: 40; anchors.verticalCenter: parent.verticalCenter }
                        Text { text: root.fmtTime(modelData.data.split);   color: "#fff"; font.pixelSize: 12; font.bold: true; width: 100; anchors.verticalCenter: parent.verticalCenter }
                        Text { text: root.fmtTime(modelData.data.elapsed); color: "#555"; font.pixelSize: 11; width: 110; anchors.verticalCenter: parent.verticalCenter }
                        Text { text: modelData.data.driver || ""; color: "#4a90d9"; font.pixelSize: 11; width: parent.width - 250; elide: Text.ElideRight; anchors.verticalCenter: parent.verticalCenter }
                    }
                }
            }

            // ── GPS lap times (bottom half) ───────────────────────────────────
            Column {
                id: gpsLapHeader
                anchors.top: timerLapList.bottom; anchors.topMargin: 10
                anchors.left: parent.left; anchors.leftMargin: 14
                anchors.right: parent.right; anchors.rightMargin: 14
                spacing: 4
                SLabel { text: "GPS LAPS" }
                Row {
                    spacing: 0; width: parent.width
                    Text { text: "LAP"; color: "#444"; font.pixelSize: 10; width: 36 }
                    Text { text: "TIME"; color: "#444"; font.pixelSize: 10; width: 90 }
                    Text { text: "S1";   color: "#FFD700"; font.pixelSize: 10; width: 80 }
                    Text { text: "S2";   color: "#00e5ff"; font.pixelSize: 10; width: 80 }
                    Text { text: "S3";   color: "#aaa"; font.pixelSize: 10; width: 80 }
                    Text { text: "OK";   color: "#444"; font.pixelSize: 10; width: parent.width - 366 }
                }
                Rectangle { width: parent.width; height: 1; color: "#222" }
            }

            ListView {
                anchors.top: gpsLapHeader.bottom; anchors.topMargin: 4
                anchors.left: parent.left; anchors.leftMargin: 14
                anchors.right: parent.right; anchors.rightMargin: 14
                anchors.bottom: parent.bottom; anchors.bottomMargin: 8
                clip: true; spacing: 1
                model: dashboard.gpsLapTimes
                delegate: Rectangle {
                    required property var modelData
                    required property int index
                    width: ListView.view.width; height: 26; radius: 2
                    color: !modelData.valid ? "#140a0a" : (index % 2 === 0 ? "#181818" : "#141414")
                    border.color: modelData.valid ? "transparent" : "#3a1111"; border.width: 1
                    Row {
                        anchors.fill: parent; spacing: 0
                        Text { text: "L" + modelData.lap_num; color: "#666"; font.pixelSize: 11; width: 36; anchors.verticalCenter: parent.verticalCenter }
                        Text { text: root.fmtTime(modelData.lap_time); color: modelData.valid ? "#fff" : "#555"; font.pixelSize: 12; font.bold: true; width: 90; anchors.verticalCenter: parent.verticalCenter }
                        Text { text: modelData.s1 ? root.fmtTime(modelData.s1) : "—"; color: "#FFD700"; font.pixelSize: 11; width: 80; anchors.verticalCenter: parent.verticalCenter }
                        Text { text: modelData.s2 ? root.fmtTime(modelData.s2) : "—"; color: "#00e5ff"; font.pixelSize: 11; width: 80; anchors.verticalCenter: parent.verticalCenter }
                        Text { text: modelData.s3 ? root.fmtTime(modelData.s3) : "—"; color: "#aaa"; font.pixelSize: 11; width: 80; anchors.verticalCenter: parent.verticalCenter }
                        Text { text: modelData.valid ? "✓" : "INVALID"; color: modelData.valid ? "#2ECC71" : "#c00"; font.pixelSize: 11; width: parent.width - 366; anchors.verticalCenter: parent.verticalCenter }
                    }
                }
            }
        }
    }
}
