import QtQuick 6.8

Item {
    id: root
    anchors.fill: parent

    property var win: null

    function hasAdmin()  { return typeof admin !== "undefined" && admin !== null }
    function flagColor(f) {
        switch (f) {
            case "safety":    return "#FFF200"
            case "yellow":    return "#FFD700"
            case "green":     return "#27AE60"
            case "red":       return "#E74C3C"
            case "blue":      return "#2980B9"
            case "checkered": return "#EEEEEE"
            case "pit":       return "#D35400"
            case "info":      return "#1A2744"
            default:          return "#333333"
        }
    }
    function flagTextColor(f) {
        switch (f) {
            case "green": case "blue": case "pit": case "info": return "#ffffff"
            default: return "#111111"
        }
    }

    property var pendingComms: null
    property int pitLapsValue: 1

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

        // ── Left: Race Flags (380 px) ─────────────────────────────────────────
        Item {
            width: 380; height: parent.height

            Column {
                id: flagsCol
                anchors.fill: parent; anchors.margins: 12; spacing: 8

                SLabel { text: "RACE FLAGS" }

                Rectangle {
                    width: parent.width; height: 72; radius: 6
                    color: root.hasAdmin() && admin.currentFlag !== "" ? root.flagColor(admin.currentFlag) : "#1a1a1a"
                    border.color: root.hasAdmin() && admin.currentFlag !== "" ? "transparent" : "#222"; border.width: 1
                    Row {
                        anchors.fill: parent; anchors.margins: 10; spacing: 10
                        Column {
                            anchors.verticalCenter: parent.verticalCenter; spacing: 3; width: parent.width - 120
                            Text {
                                text: root.hasAdmin() && admin.currentFlag !== "" ? admin.currentFlag.toUpperCase() + " FLAG" : "NO FLAG"
                                color: root.hasAdmin() && admin.currentFlag !== "" ? root.flagTextColor(admin.currentFlag) : "#444"
                                font.pixelSize: 18; font.bold: true; font.letterSpacing: 2
                            }
                            Text {
                                visible: root.hasAdmin() && admin.currentFlag !== ""
                                text: { if (!root.hasAdmin()) return ""; var f = dashboard.activeFlagOverlay; return (f && f.message && f.message !== "") ? f.message : "(no message)" }
                                color: root.hasAdmin() ? root.flagTextColor(admin.currentFlag) : "#444"; opacity: 0.70; font.pixelSize: 11
                            }
                        }
                        Column {
                            anchors.verticalCenter: parent.verticalCenter; spacing: 3; width: 110
                            visible: root.hasAdmin() && admin.currentFlag !== ""
                            Text {
                                text: { if (!root.hasAdmin()) return ""; var s = Math.ceil(admin.flagCountdown); return s > 0 ? s + "s" : "0s" }
                                color: root.hasAdmin() ? root.flagTextColor(admin.currentFlag) : "#fff"
                                font.pixelSize: 26; font.bold: true; font.family: "monospace"; anchors.horizontalCenter: parent.horizontalCenter
                            }
                            Rectangle {
                                width: 90; height: 16; radius: 3; anchors.horizontalCenter: parent.horizontalCenter
                                color: Qt.rgba(0, 0, 0, 0.25)
                                Text { anchors.centerIn: parent; text: root.hasAdmin() ? admin.flagState.toUpperCase() : ""; color: root.hasAdmin() && admin.currentFlag !== "" ? root.flagTextColor(admin.currentFlag) : "#777"; font.pixelSize: 8; font.bold: true; font.letterSpacing: 1 }
                            }
                        }
                    }
                }

                Row {
                    width: parent.width; spacing: 6; height: 30
                    Rectangle {
                        width: parent.width - 68; height: parent.height
                        color: "#1a1a1a"; radius: 4; border.color: "#333"; border.width: 1
                        TextInput {
                            id: flagMsgField
                            anchors.fill: parent; anchors.margins: 7
                            color: "#ddd"; font.pixelSize: 12; maximumLength: 60
                            Text { visible: flagMsgField.text.length === 0; text: "Optional message..."; color: "#444"; font.pixelSize: 12; anchors.verticalCenter: parent.verticalCenter }
                        }
                    }
                    ABtn { label: "Clear"; width: 62; height: 30; onClicked: flagMsgField.text = "" }
                }

                SLabel { text: "SIGNAL FLAG" }

                Flow {
                    width: parent.width; spacing: 5
                    Repeater {
                        model: [
                            {n:"safety",    l:"Safety Car"},
                            {n:"yellow",    l:"Yellow"},
                            {n:"green",     l:"Green"},
                            {n:"red",       l:"Red"},
                            {n:"blue",      l:"Blue"},
                            {n:"checkered", l:"Chequered"}
                        ]
                        Rectangle {
                            required property var modelData
                            width: (flagsCol.width - 5) / 2; height: 34; radius: 5
                            color: root.flagColor(modelData.n)
                            border.color: root.hasAdmin() && admin.currentFlag === modelData.n ? "#fff" : "transparent"; border.width: 2
                            Text { anchors.centerIn: parent; text: modelData.l; color: root.flagTextColor(modelData.n); font.pixelSize: 12; font.bold: true }
                            MouseArea {
                                anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                                onClicked: {
                                    if (!root.hasAdmin()) return
                                    var capturedType  = modelData.n
                                    var capturedLabel = modelData.l
                                    var capturedMsg   = flagMsgField.text.trim()
                                    root.pendingComms = {
                                        label:    capturedLabel.toUpperCase() + " FLAG",
                                        detail:   capturedMsg.length > 0 ? "\"" + capturedMsg + "\"" : "",
                                        flagType: capturedType,
                                        message:  capturedMsg
                                    }
                                }
                            }
                        }
                    }
                }

                ABtn { label: "Clear Flag"; width: 90; btnColor: "#1e1e1e"; onClicked: if (root.hasAdmin()) admin.clearFlag() }
            }
        }

        Rectangle { width: 1; height: parent.height; color: "#222" }

        // ── Middle: Pit Commands ──────────────────────────────────────────────
        Item {
            width: 420; height: parent.height

            Column {
                anchors.fill: parent; anchors.margins: 12; spacing: 8

                SLabel { text: "PIT COMMANDS" }

                Rectangle {
                    width: parent.width; height: 40; radius: 5
                    color: "#2a1a08"; border.color: "#D35400"; border.width: 1
                    Text { anchors.centerIn: parent; text: "PITSTOP NOW"; color: "#E67E22"; font.pixelSize: 14; font.bold: true; font.letterSpacing: 2 }
                    MouseArea {
                        anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                        onClicked: root.pendingComms = { label: "PITSTOP NOW", detail: "Immediate pit stop command", flagType: "pit", message: "PITSTOP NOW" }
                    }
                }

                Row {
                    spacing: 6; width: parent.width
                    ABtn { label: "−"; width: 34; height: 36; onClicked: if (root.pitLapsValue > 1) root.pitLapsValue-- }
                    Rectangle {
                        width: 42; height: 36; radius: 4; color: "#1a1a1a"; border.color: "#444"; border.width: 1
                        Text { anchors.centerIn: parent; text: root.pitLapsValue; color: "#FFD700"; font.pixelSize: 18; font.bold: true }
                    }
                    ABtn { label: "+"; width: 34; height: 36; onClicked: if (root.pitLapsValue < 20) root.pitLapsValue++ }
                    ABtn {
                        label: "Box in " + root.pitLapsValue + (root.pitLapsValue === 1 ? " lap" : " laps")
                        width: parent.width - 34 - 42 - 34 - 18; height: 36; btnColor: "#2a1a08"
                        onClicked: {
                            var laps = root.pitLapsValue
                            var msg  = "BOX IN " + laps + (laps === 1 ? " LAP" : " LAPS")
                            root.pendingComms = { label: msg, detail: "", flagType: "pit", message: msg }
                        }
                    }
                }

                HDivider {}

                Flow {
                    width: parent.width; spacing: 5
                    Repeater {
                        model: [
                            {l:"Box Box",    m:"BOX BOX",    t:"pit"},
                            {l:"Push Push",  m:"PUSH PUSH",  t:"info"},
                            {l:"Save Fuel",  m:"SAVE FUEL",  t:"info"},
                            {l:"Out Lap",    m:"OUT LAP",    t:"info"},
                            {l:"Engine Off", m:"ENGINE OFF", t:"info"}
                        ]
                        Rectangle {
                            required property var modelData
                            width: (parent.width - 5) / 2; height: 34; radius: 5
                            color: modelData.t === "pit" ? "#2a1a08" : "#0d1a28"
                            border.color: modelData.t === "pit" ? "#6a3a0a" : "#1a3a5a"; border.width: 1
                            Text { anchors.centerIn: parent; text: modelData.l; color: "#ddd"; font.pixelSize: 12; font.bold: true }
                            MouseArea {
                                anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                                onClicked: root.pendingComms = { label: modelData.m, detail: "", flagType: modelData.t, message: modelData.m }
                            }
                        }
                    }
                }

                HDivider {}
                SLabel { text: "CUSTOM MESSAGE" }
                Row {
                    width: parent.width; spacing: 6; height: 34
                    Rectangle {
                        width: parent.width - 86; height: parent.height
                        color: "#1a1a1a"; radius: 4; border.color: "#333"; border.width: 1
                        TextInput {
                            id: customMsgField
                            anchors.fill: parent; anchors.margins: 8
                            color: "#ddd"; font.pixelSize: 12; maximumLength: 50
                            Text { visible: customMsgField.text.length === 0; text: "Type message..."; color: "#444"; font.pixelSize: 12; anchors.verticalCenter: parent.verticalCenter }
                        }
                    }
                    ABtn {
                        label: "Send"; width: 80; height: 34; btnColor: "#1a2a3a"
                        onClicked: {
                            var txt = customMsgField.text.trim()
                            if (txt.length === 0) return
                            var captured = txt
                            root.pendingComms = { label: captured, detail: "Custom message to driver", flagType: "info", message: captured }
                        }
                    }
                }
            }
        }

        Rectangle { width: 1; height: parent.height; color: "#222" }

        // ── Right: Event Log + Driver Messages ────────────────────────────────
        Item {
            width: parent.width - 380 - 1 - 420 - 1; height: parent.height

            Column {
                id: evtLogHdr
                anchors.top: parent.top; anchors.topMargin: 12
                anchors.left: parent.left; anchors.leftMargin: 12
                anchors.right: parent.right; anchors.rightMargin: 12
                spacing: 6
                SLabel { text: "COMMUNICATION LOG" }
            }

            ListView {
                id: evtLogList
                anchors.top: evtLogHdr.bottom; anchors.topMargin: 6
                anchors.left: parent.left; anchors.leftMargin: 12
                anchors.right: parent.right; anchors.rightMargin: 12
                anchors.bottom: driverMsgDivider.top; anchors.bottomMargin: 8
                clip: true; spacing: 1
                model: root.hasAdmin() ? admin.flagHistory : []
                delegate: Rectangle {
                    required property int index
                    required property var modelData
                    width: ListView.view.width; height: 28; radius: 2
                    color: index % 2 === 0 ? "#181818" : "#141414"
                    function evtColor(ev) {
                        switch(ev) {
                            case "raised":    return "#1a3a1a"
                            case "acked":     return "#1a2a3a"
                            case "expired":   return "#2e2a10"
                            case "cancelled": return "#2e1010"
                            case "replaced":  return "#2e1a0a"
                            default:          return "#222"
                        }
                    }
                    Row {
                        anchors.fill: parent; anchors.leftMargin: 8; anchors.rightMargin: 8; spacing: 6
                        Rectangle { width: 8; height: 8; radius: 2; color: root.flagColor(modelData.flag_type); anchors.verticalCenter: parent.verticalCenter }
                        Rectangle {
                            width: 64; height: 14; radius: 3; color: evtColor(modelData.event); anchors.verticalCenter: parent.verticalCenter
                            Text { anchors.centerIn: parent; text: modelData.event.toUpperCase(); color: "#bbb"; font.pixelSize: 8; font.bold: true }
                        }
                        Text { text: modelData.flag_type ? modelData.flag_type.toUpperCase() : "—"; color: "#ccc"; font.pixelSize: 11; width: 70; elide: Text.ElideRight; anchors.verticalCenter: parent.verticalCenter }
                        Text { text: modelData.message || ""; color: "#555"; font.pixelSize: 10; width: parent.width - 220; elide: Text.ElideRight; anchors.verticalCenter: parent.verticalCenter }
                        Text { text: Qt.formatTime(new Date(modelData.ts * 1000), "HH:mm:ss"); color: "#444"; font.pixelSize: 10; anchors.verticalCenter: parent.verticalCenter }
                    }
                }
            }

            Rectangle {
                id: driverMsgDivider
                anchors.left: parent.left; anchors.leftMargin: 12
                anchors.right: parent.right; anchors.rightMargin: 12
                anchors.bottom: driverMsgHdr.top; anchors.bottomMargin: 8
                height: 1; color: "#222"
            }

            Column {
                id: driverMsgHdr
                anchors.bottom: driverMsgList.top; anchors.bottomMargin: 6
                anchors.left: parent.left; anchors.leftMargin: 12
                anchors.right: parent.right; anchors.rightMargin: 12
                height: 22
                SLabel { text: "DRIVER MESSAGES" }
            }

            ListView {
                id: driverMsgList
                anchors.bottom: parent.bottom; anchors.bottomMargin: 6
                anchors.left: parent.left; anchors.leftMargin: 12
                anchors.right: parent.right; anchors.rightMargin: 12
                height: 130
                clip: true; spacing: 1
                model: root.hasAdmin() ? admin.driverMessages : []

                Text {
                    anchors.centerIn: parent
                    visible: driverMsgList.count === 0
                    text: "No messages from driver"
                    color: "#333"; font.pixelSize: 11
                }

                delegate: Rectangle {
                    required property int index
                    required property var modelData
                    width: ListView.view.width; height: 26; radius: 2
                    color: index % 2 === 0 ? "#151515" : "#111"
                    Row {
                        anchors.fill: parent; anchors.leftMargin: 8; anchors.rightMargin: 8; spacing: 8
                        Rectangle { width: 3; height: parent.height - 8; radius: 1.5; anchors.verticalCenter: parent.verticalCenter; color: "#4a90d9" }
                        Text { text: modelData.driver || ""; color: "#4a90d9"; font.pixelSize: 10; font.bold: true; width: 80; elide: Text.ElideRight; anchors.verticalCenter: parent.verticalCenter }
                        Text { text: modelData.message || ""; color: "#ddd"; font.pixelSize: 11; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 170; elide: Text.ElideRight }
                        Text { text: Qt.formatTime(new Date((modelData.ts || 0) * 1000), "HH:mm:ss"); color: "#444"; font.pixelSize: 10; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter }
                    }
                }
            }
        }
    }

    // ── Confirmation overlay ──────────────────────────────────────────────────
    Rectangle {
        anchors.fill: parent
        visible: root.pendingComms !== null
        z: 9999; color: "#e8111111"; radius: 4
        Column {
            anchors.centerIn: parent; spacing: 18
            Text { text: "CONFIRM SEND"; color: "#FFD700"; font.pixelSize: 12; font.bold: true; font.letterSpacing: 4; anchors.horizontalCenter: parent.horizontalCenter }
            Rectangle {
                anchors.horizontalCenter: parent.horizontalCenter
                color: root.pendingComms ? root.flagColor(root.pendingComms.flagType) : "#333"
                radius: 8
                width: cmdLbl.implicitWidth + 48; height: 56
                Text { id: cmdLbl; anchors.centerIn: parent; text: root.pendingComms ? root.pendingComms.label : ""; color: root.pendingComms ? root.flagTextColor(root.pendingComms.flagType) : "#fff"; font.pixelSize: 22; font.bold: true; font.letterSpacing: 3 }
            }
            Text { visible: !!(root.pendingComms && root.pendingComms.detail && root.pendingComms.detail.length > 0); text: root.pendingComms ? root.pendingComms.detail : ""; color: "#888"; font.pixelSize: 13; anchors.horizontalCenter: parent.horizontalCenter }
            Row {
                spacing: 24; anchors.horizontalCenter: parent.horizontalCenter
                Rectangle {
                    width: 160; height: 50; radius: 6; color: "#1a4a1a"; border.color: "#2ECC71"; border.width: 1
                    Text { anchors.centerIn: parent; text: "CONFIRM"; color: "#2ECC71"; font.pixelSize: 14; font.bold: true; font.letterSpacing: 3 }
                    MouseArea {
                        anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            if (root.pendingComms && root.hasAdmin()) {
                                admin.setFlagWithMessage(root.pendingComms.flagType, root.pendingComms.message || "")
                                if (root.pendingComms.flagType !== "info" && root.pendingComms.flagType !== "pit") flagMsgField.text = ""
                                customMsgField.text = ""
                            }
                            root.pendingComms = null
                        }
                    }
                }
                Rectangle {
                    width: 160; height: 50; radius: 6; color: "#2a1010"; border.color: "#E74C3C"; border.width: 1
                    Text { anchors.centerIn: parent; text: "CANCEL"; color: "#E74C3C"; font.pixelSize: 14; font.bold: true; font.letterSpacing: 3 }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.pendingComms = null }
                }
            }
        }
    }
}
