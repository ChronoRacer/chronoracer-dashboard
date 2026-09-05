import QtQuick 6.8
import QtQuick.Controls 6.8

Item {
    id: root
    anchors.fill: parent

    property var win: null
    property var cachedSensorValues: win ? win.cachedSensorValues : []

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

    property bool showHistory: false
    property string plannedDriver: ""
    property var pitTasks: [
        {task: "Front tyres", assignee: "", done: false},
        {task: "Rear tyres",  assignee: "", done: false},
        {task: "Fuel",        assignee: "", done: false},
        {task: "Front wing",  assignee: "", done: false}
    ]
    property real targetFL: 2.0
    property real targetFR: 2.0
    property real targetRL: 1.9
    property real targetRR: 1.9

    component ABtn: Rectangle {
        id: _ab
        property string label: ""
        property color btnColor: "#2a2a2a"
        property bool active: false
        signal clicked()
        height: 34; radius: 5
        color: _abMa.containsMouse ? Qt.lighter(btnColor, 1.4) : (active ? Qt.lighter(btnColor, 1.6) : btnColor)
        border.color: active ? "#FFD700" : "#444"; border.width: active ? 2 : 1
        Text { text: parent.label; color: parent.active ? "#FFD700" : "#ccc"; font.pixelSize: 12; font.bold: parent.active; anchors.centerIn: parent }
        MouseArea { id: _abMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: _ab.clicked() }
    }

    component SLabel: Text { color: "#FFD700"; font.pixelSize: 11; font.bold: true; font.letterSpacing: 2 }
    component HDivider: Rectangle { height: 1; color: "#222"; anchors.left: parent.left; anchors.right: parent.right }

    Row {
        anchors.fill: parent; spacing: 0

        // ── Left: Pit timer + tyre pressures ─────────────────────────────────
        Item {
            width: 380; height: parent.height

            Column {
                anchors.fill: parent; anchors.margins: 12; spacing: 8

                SLabel { text: "PIT STOP TIMER" }

                Rectangle {
                    width: parent.width; height: 60; color: "#0e0e0e"; radius: 6
                    border.color: root.hasAdmin() && admin.pitActive ? "#E74C3C" : "#2a2a2a"; border.width: root.hasAdmin() && admin.pitActive ? 2 : 1
                    Text {
                        anchors.centerIn: parent
                        text: root.hasAdmin() ? root.fmtTime(admin.pitElapsed) : "00:00.0"
                        color: root.hasAdmin() && admin.pitActive ? "#E74C3C" : "#FFFFFF"
                        font.pixelSize: 34; font.bold: true; font.family: "monospace"
                    }
                }

                Row {
                    spacing: 6
                    Rectangle {
                        width: 110; height: 36; radius: 5
                        color: _pitStartMa.containsMouse ? "#1e5a1e" : "#1a4a1a"; border.color: "#2ECC71"; border.width: 1
                        Text { anchors.centerIn: parent; text: "START PIT"; color: "#2ECC71"; font.pixelSize: 12; font.bold: true }
                        MouseArea { id: _pitStartMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: if (root.hasAdmin()) admin.pitStart() }
                    }
                    Rectangle {
                        width: 150; height: 36; radius: 5
                        color: _pitConfirmMa.containsMouse ? "#3a2a08" : "#2a1e08"; border.color: "#F39C12"; border.width: 1
                        Text { anchors.centerIn: parent; text: "CONFIRM PIT COMPLETE"; color: "#F39C12"; font.pixelSize: 10; font.bold: true }
                        MouseArea {
                            id: _pitConfirmMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            onClicked: {
                                if (!root.hasAdmin()) return
                                admin.pitStop()
                                var tasksOut = []
                                for (var ti = 0; ti < root.pitTasks.length; ti++) {
                                    var pt = root.pitTasks[ti]
                                    tasksOut.push({task: pt.task, assignee: pt.assignee, done: pt.done})
                                }
                                admin.savePitstop(root.plannedDriver, pitNotesArea.text, JSON.stringify(tasksOut))
                                pitNotesArea.text = ""
                                var reset = []
                                for (var ri = 0; ri < root.pitTasks.length; ri++) {
                                    reset.push({task: root.pitTasks[ri].task, assignee: root.pitTasks[ri].assignee, done: false})
                                }
                                root.pitTasks = reset
                            }
                        }
                    }
                    ABtn { label: "Reset"; width: 60; height: 36; btnColor: "#222"; onClicked: if (root.hasAdmin()) admin.pitReset() }
                }

                HDivider {}
                SLabel { text: "TYRE PRESSURES" }

                Grid {
                    columns: 2; spacing: 6; width: parent.width

                    Repeater {
                        model: [
                            {label:"FL", key:"tire_pressure_fl"},
                            {label:"FR", key:"tire_pressure_fr"},
                            {label:"RL", key:"tire_pressure_rl"},
                            {label:"RR", key:"tire_pressure_rr"}
                        ]
                        Item {
                            required property var modelData
                            width: (parent.width - 6) / 2; height: 80

                            Rectangle {
                                anchors.fill: parent; radius: 5; color: "#181818"; border.color: "#2a2a2a"; border.width: 1
                                Column {
                                    anchors.centerIn: parent; spacing: 3

                                    // Properties defined here to avoid fragile multi-level parent chains
                                    property real tval: {
                                        var s = dashboard.sensorList
                                        for (var i = 0; i < s.length; i++) {
                                            if (s[i].key === modelData.key) {
                                                var idx = s[i].sensorIndex
                                                return root.cachedSensorValues.length > idx ? root.cachedSensorValues[idx] : 0
                                            }
                                        }
                                        return 0
                                    }
                                    property real targetPsi: {
                                        switch(modelData.label) {
                                            case "FL": return root.targetFL
                                            case "FR": return root.targetFR
                                            case "RL": return root.targetRL
                                            case "RR": return root.targetRR
                                            default:   return 2.0
                                        }
                                    }
                                    property real delta: tval - targetPsi

                                    Text { text: modelData.label; color: "#777"; font.pixelSize: 11; anchors.horizontalCenter: parent.horizontalCenter }
                                    Text { text: parent.tval.toFixed(2) + " bar"; color: "#fff"; font.pixelSize: 14; font.bold: true; anchors.horizontalCenter: parent.horizontalCenter }
                                    Row {
                                        anchors.horizontalCenter: parent.horizontalCenter; spacing: 4
                                        Text { text: "→ " + parent.parent.targetPsi.toFixed(2); color: "#555"; font.pixelSize: 10 }
                                        Text {
                                            property real d: parent.parent.delta
                                            text: d >= 0 ? ("+" + d.toFixed(2)) : d.toFixed(2)
                                            color: Math.abs(d) < 0.05 ? "#2ECC71" : d > 0 ? "#E74C3C" : "#4a90d9"
                                            font.pixelSize: 10; font.bold: true
                                        }
                                    }
                                    Row {
                                        anchors.horizontalCenter: parent.horizontalCenter; spacing: 3
                                        Rectangle {
                                            width: 18; height: 14; radius: 2; color: "#222"; border.color: "#333"; border.width: 1
                                            Text { anchors.centerIn: parent; text: "−"; color: "#aaa"; font.pixelSize: 10 }
                                            MouseArea {
                                                anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                                                onClicked: {
                                                    var v = parent.parent.parent.targetPsi - 0.05
                                                    switch(modelData.label) {
                                                        case "FL": root.targetFL = Math.round(v * 100) / 100; break
                                                        case "FR": root.targetFR = Math.round(v * 100) / 100; break
                                                        case "RL": root.targetRL = Math.round(v * 100) / 100; break
                                                        case "RR": root.targetRR = Math.round(v * 100) / 100; break
                                                    }
                                                }
                                            }
                                        }
                                        Text { text: "target"; color: "#444"; font.pixelSize: 8; anchors.verticalCenter: parent.verticalCenter }
                                        Rectangle {
                                            width: 18; height: 14; radius: 2; color: "#222"; border.color: "#333"; border.width: 1
                                            Text { anchors.centerIn: parent; text: "+"; color: "#aaa"; font.pixelSize: 10 }
                                            MouseArea {
                                                anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                                                onClicked: {
                                                    var v = parent.parent.parent.targetPsi + 0.05
                                                    switch(modelData.label) {
                                                        case "FL": root.targetFL = Math.round(v * 100) / 100; break
                                                        case "FR": root.targetFR = Math.round(v * 100) / 100; break
                                                        case "RL": root.targetRL = Math.round(v * 100) / 100; break
                                                        case "RR": root.targetRR = Math.round(v * 100) / 100; break
                                                    }
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }

        Rectangle { width: 1; height: parent.height; color: "#222" }

        // ── Right: Pit Planner ────────────────────────────────────────────────
        Item {
            width: parent.width - 380 - 1; height: parent.height

            Column {
                anchors.fill: parent; anchors.margins: 12; spacing: 8

                Row {
                    width: parent.width
                    SLabel { id: _plannerLabel; text: "PIT PLANNER"; anchors.verticalCenter: parent.verticalCenter }
                    Item { width: parent.width - (_plannerLabel.implicitWidth + pitHistBtn.width + 6); height: 1 }
                    ABtn {
                        id: pitHistBtn; label: "Pit History"; width: 90; height: 26
                        btnColor: root.showHistory ? "#1a2a3a" : "#222"
                        active: root.showHistory
                        onClicked: root.showHistory = !root.showHistory
                    }
                }

                Row {
                    spacing: 8; width: parent.width
                    Text { text: "Next driver:"; color: "#777"; font.pixelSize: 11; anchors.verticalCenter: parent.verticalCenter }
                    Repeater {
                        model: root.hasAdmin() ? admin.teamMembers : []
                        Rectangle {
                            required property var modelData
                            visible: modelData.role === "driver" || modelData.role === ""
                            width: visible ? (driverLbl.implicitWidth + 16) : 0; height: 26; radius: 4
                            color: root.plannedDriver === modelData.name ? "#1a2a3a" : "#1a1a1a"
                            border.color: root.plannedDriver === modelData.name ? "#4a90d9" : "#2a2a2a"; border.width: 1
                            Text { id: driverLbl; anchors.centerIn: parent; text: modelData.name; color: root.plannedDriver === modelData.name ? "#4a90d9" : "#aaa"; font.pixelSize: 11; font.bold: root.plannedDriver === modelData.name }
                            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.plannedDriver = (root.plannedDriver === modelData.name ? "" : modelData.name) }
                        }
                    }
                }

                HDivider {}
                SLabel { text: "TASKS" }

                Column {
                    width: parent.width; spacing: 4
                    Repeater {
                        model: root.pitTasks
                        delegate: Rectangle {
                            required property var modelData
                            required property int index
                            width: parent.width; height: 34; radius: 4
                            color: modelData.done ? "#0e180e" : "#181818"
                            border.color: modelData.done ? "#2ECC71" : "#2a2a2a"; border.width: 1

                            Row {
                                anchors.fill: parent; anchors.leftMargin: 8; anchors.rightMargin: 8; spacing: 8

                                Rectangle {
                                    width: 18; height: 18; radius: 3; anchors.verticalCenter: parent.verticalCenter
                                    color: modelData.done ? "#2ECC71" : "#222"; border.color: "#444"; border.width: 1
                                    Text { anchors.centerIn: parent; text: "✓"; color: "#111"; font.pixelSize: 10; font.bold: true; visible: modelData.done }
                                    MouseArea {
                                        anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                                        onClicked: {
                                            var copy = []
                                            for (var ci = 0; ci < root.pitTasks.length; ci++) copy.push({task: root.pitTasks[ci].task, assignee: root.pitTasks[ci].assignee, done: root.pitTasks[ci].done})
                                            copy[index].done = !copy[index].done
                                            root.pitTasks = copy
                                        }
                                    }
                                }

                                Text { text: modelData.task; color: modelData.done ? "#2ECC71" : "#ccc"; font.pixelSize: 12; width: 160; anchors.verticalCenter: parent.verticalCenter }
                                Text { text: "→"; color: "#444"; font.pixelSize: 11; anchors.verticalCenter: parent.verticalCenter }

                                Row {
                                    anchors.verticalCenter: parent.verticalCenter; spacing: 3
                                    Repeater {
                                        model: root.hasAdmin() ? admin.teamMembers : []
                                        Rectangle {
                                            required property var modelData
                                            required property int index
                                            property int taskIdx: parent.parent.parent.index
                                            width: Math.min(60, memberLbl.implicitWidth + 10); height: 22; radius: 3
                                            color: root.pitTasks[taskIdx] && root.pitTasks[taskIdx].assignee === modelData.name ? "#1a2a3a" : "#1a1a1a"
                                            border.color: root.pitTasks[taskIdx] && root.pitTasks[taskIdx].assignee === modelData.name ? "#4a90d9" : "#2a2a2a"; border.width: 1
                                            Text { id: memberLbl; anchors.centerIn: parent; text: modelData.name; color: "#888"; font.pixelSize: 9; elide: Text.ElideRight; width: parent.width - 8 }
                                            MouseArea {
                                                anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                                                onClicked: {
                                                    var copy2 = []
                                                    var ti2 = parent.taskIdx
                                                    for (var ci2 = 0; ci2 < root.pitTasks.length; ci2++) copy2.push({task: root.pitTasks[ci2].task, assignee: root.pitTasks[ci2].assignee, done: root.pitTasks[ci2].done})
                                                    copy2[ti2].assignee = (copy2[ti2].assignee === parent.parent.modelData.name) ? "" : parent.parent.modelData.name
                                                    root.pitTasks = copy2
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }

                Row {
                    spacing: 6; width: parent.width
                    Rectangle {
                        width: parent.width - 70; height: 28; color: "#1a1a1a"; radius: 4; border.color: "#333"; border.width: 1
                        TextInput {
                            id: newTaskField
                            anchors.fill: parent; anchors.margins: 6; color: "#ddd"; font.pixelSize: 11; clip: true
                            Text { visible: newTaskField.text.length === 0; text: "Add task..."; color: "#444"; font.pixelSize: 11; anchors.verticalCenter: parent.verticalCenter }
                        }
                    }
                    ABtn {
                        label: "+ Add"; width: 64; height: 28; btnColor: "#1a2a1a"
                        onClicked: {
                            var t = newTaskField.text.trim()
                            if (t.length === 0) return
                            var copy3 = []
                            for (var ci3 = 0; ci3 < root.pitTasks.length; ci3++) copy3.push({task: root.pitTasks[ci3].task, assignee: root.pitTasks[ci3].assignee, done: root.pitTasks[ci3].done})
                            copy3.push({task: t, assignee: "", done: false})
                            root.pitTasks = copy3
                            newTaskField.text = ""
                        }
                    }
                }

                HDivider {}
                SLabel { text: "NOTES" }

                Rectangle {
                    width: parent.width; height: 60; color: "#0e0e0e"; radius: 4; border.color: "#222"
                    TextArea {
                        id: pitNotesArea
                        anchors.fill: parent; anchors.margins: 6
                        placeholderText: "Strategy notes, tyre state, issues..."
                        color: "#ccc"; font.pixelSize: 11; wrapMode: TextArea.Wrap
                        background: Item {}
                    }
                }
            }

            // Pit History overlay
            Rectangle {
                anchors.fill: parent
                visible: root.showHistory
                z: 10; color: "#0d0d0d"; radius: 4

                Column {
                    id: pitHistHeader
                    anchors.top: parent.top; anchors.topMargin: 12
                    anchors.left: parent.left; anchors.leftMargin: 12
                    anchors.right: parent.right; anchors.rightMargin: 12
                    spacing: 8
                    Row {
                        width: parent.width
                        Text { text: "PIT HISTORY"; color: "#FFD700"; font.pixelSize: 11; font.bold: true; font.letterSpacing: 2; anchors.verticalCenter: parent.verticalCenter }
                        Item { width: parent.width - (histLbl.implicitWidth + _closeHistBtn.width + 6); height: 1 }
                        ABtn {
                            id: _closeHistBtn; label: "✕ Close"; width: 70; height: 24; btnColor: "#2a1010"
                            onClicked: root.showHistory = false
                        }
                    }
                    Text { id: histLbl; text: "PIT HISTORY"; visible: false; color: "#FFD700"; font.pixelSize: 11; font.bold: true; font.letterSpacing: 2 }
                    Row {
                        width: parent.width; spacing: 0
                        Text { text: "LAP"; color: "#444"; font.pixelSize: 10; width: 36 }
                        Text { text: "TIME"; color: "#444"; font.pixelSize: 10; width: 70 }
                        Text { text: "DUR"; color: "#444"; font.pixelSize: 10; width: 68 }
                        Text { text: "OUT → IN"; color: "#444"; font.pixelSize: 10; width: parent.width - 174 }
                    }
                    Rectangle { width: parent.width; height: 1; color: "#222" }
                }

                ListView {
                    anchors.top: pitHistHeader.bottom; anchors.topMargin: 4
                    anchors.left: parent.left; anchors.leftMargin: 12
                    anchors.right: parent.right; anchors.rightMargin: 12
                    anchors.bottom: parent.bottom; anchors.bottomMargin: 8
                    clip: true; spacing: 1
                    model: root.hasAdmin() ? admin.pitHistory : []
                    delegate: Rectangle {
                        required property var modelData
                        required property int index
                        width: ListView.view.width; height: 30; radius: 2
                        color: index % 2 === 0 ? "#181818" : "#141414"
                        Row {
                            anchors.fill: parent; anchors.leftMargin: 0; anchors.rightMargin: 8; spacing: 0
                            Text { text: "L" + (modelData.lap || "?"); color: "#555"; font.pixelSize: 11; width: 36; anchors.verticalCenter: parent.verticalCenter }
                            Text { text: Qt.formatTime(new Date(modelData.ts * 1000), "HH:mm:ss"); color: "#777"; font.pixelSize: 11; width: 70; anchors.verticalCenter: parent.verticalCenter }
                            Text { text: root.fmtTime(modelData.duration || 0); color: "#F39C12"; font.pixelSize: 11; font.bold: true; width: 68; anchors.verticalCenter: parent.verticalCenter }
                            Row {
                                anchors.verticalCenter: parent.verticalCenter; spacing: 4
                                Text { text: modelData.driver_out || ""; color: "#E74C3C"; font.pixelSize: 11 }
                                Text { text: "→"; color: "#444"; font.pixelSize: 10 }
                                Text { text: modelData.driver_in || "—"; color: "#2ECC71"; font.pixelSize: 11 }
                            }
                        }
                    }
                }
            }
        }
    }
}
