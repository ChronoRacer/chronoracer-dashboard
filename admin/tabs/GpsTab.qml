import QtQuick 6.8
import QtLocation 6.8
import QtPositioning 6.8

Item {
    id: root
    anchors.fill: parent
    property var win: null

    // ── Placement state ───────────────────────────────────────────────────────
    property int  placingLine:    -1   // -1=none, 0=start/finish, 1=sector1, 2=sector2
    property real placingLat:      0
    property real placingLon:      0
    property real placingHeading:  90
    property real placingWidth:    50
    property int  stepIdx:         1
    readonly property var stepSizes:  [0.5, 2.0, 10.0, 50.0]
    readonly property var stepLabels: ["0.5m", "2m", "10m", "50m"]
    readonly property var lineKeys:   ["start", "sector1", "sector2"]
    readonly property var lineNames:  ["START/FINISH", "SECTOR 1", "SECTOR 2"]
    readonly property var lineColors: ["#ffffff", "#FFD700", "#00e5ff"]

    function hasAdmin() { return typeof admin !== "undefined" && admin !== null }

    function fmtTime(secs) {
        if (!secs || secs <= 0) return "--:--.--"
        var m  = Math.floor(secs / 60)
        var s  = Math.floor(secs % 60)
        var ms = Math.floor((secs % 1) * 100)
        return m + ":" + (s < 10 ? "0" : "") + s + "." + (ms < 10 ? "0" : "") + ms
    }

    function _mLat(m)       { return m / 111320.0 }
    function _mLon(m, lat)  { return m / (111320.0 * Math.cos(lat * Math.PI / 180)) }

    function startPlacing(lineIdx) {
        var p = dashboard.activeTrackProfile
        if (!p || !p.id) return
        var k   = lineKeys[lineIdx]
        var lat = p[k + "_lat"]     || 0
        var lon = p[k + "_lon"]     || 0
        var hdg = p[k + "_heading"] || 90
        var w   = p[k + "_width"]   || 50
        if (!lat) { lat = dashboard.currentLat; lon = dashboard.currentLon }
        placingLat = lat; placingLon = lon; placingHeading = hdg; placingWidth = w
        placingLine = lineIdx
        adminMap.center = QtPositioning.coordinate(lat, lon)
    }

    function movePlacing(ns, ew) {
        var step = stepSizes[stepIdx]
        placingLat += ns * _mLat(step)
        placingLon += ew * _mLon(step, placingLat)
    }

    function confirmPlacing() {
        var p = dashboard.activeTrackProfile
        if (!p || !p.id || placingLine < 0) { placingLine = -1; return }
        var updated = {}
        for (var key in p) updated[key] = p[key]
        var k = lineKeys[placingLine]
        updated[k + "_lat"]     = placingLat
        updated[k + "_lon"]     = placingLon
        updated[k + "_heading"] = placingHeading
        updated[k + "_width"]   = placingWidth
        dashboard.saveTrackProfile(updated)
        placingLine = -1
    }

    function isLineSet(lineIdx) {
        var p = dashboard.activeTrackProfile
        if (!p) return false
        var k = lineKeys[lineIdx]
        return !!(p[k + "_lat"] && p[k + "_lat"] !== 0)
    }

    // ── Inline components ─────────────────────────────────────────────────────
    component SLabel: Text { color: "#FFD700"; font.pixelSize: 11; font.bold: true; font.letterSpacing: 2 }
    component HDivider: Rectangle { height: 1; color: "#222"; anchors.left: parent.left; anchors.right: parent.right }

    // Directional / rotate button with auto-repeat on hold
    component DirBtn: Rectangle {
        id: _db
        property string lbl:     "↑"
        property real   ns:       0    // north(+1) / south(-1) movement
        property real   ew:       0    // east(+1)  / west(-1)  movement
        property real   rotDeg:   0    // non-zero = rotation mode
        width: 44; height: 44; radius: 8
        color: _dbMa.pressed ? "#2a3a4a" : (_dbMa.containsMouse ? "#1e2a36" : "#141e28")
        border.color: "#2a5070"; border.width: 1
        Text { anchors.centerIn: parent; text: _db.lbl; color: "#5aaae0"; font.pixelSize: 20; font.bold: true }
        Timer {
            id: _dbT; interval: 90; repeat: true
            onTriggered: {
                if (_db.rotDeg !== 0) root.placingHeading = (_db.rotDeg > 0)
                    ? (root.placingHeading + _db.rotDeg) % 360
                    : (root.placingHeading + _db.rotDeg + 360) % 360
                else root.movePlacing(_db.ns, _db.ew)
            }
        }
        MouseArea {
            id: _dbMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
            onPressed: {
                if (_db.rotDeg !== 0) root.placingHeading = (_db.rotDeg > 0)
                    ? (root.placingHeading + _db.rotDeg) % 360
                    : (root.placingHeading + _db.rotDeg + 360) % 360
                else root.movePlacing(_db.ns, _db.ew)
                _dbT.restart()
            }
            onReleased: _dbT.stop()
        }
    }

    component WBtn: Rectangle {
        id: _wb
        property string lbl: "+"
        property int    dm:   5
        width: 52; height: 38; radius: 6
        color: _wbMa.containsMouse ? "#141e14" : "#0e160e"
        border.color: "#2ECC71"; border.width: 1
        Text { anchors.centerIn: parent; text: _wb.lbl; color: "#2ECC71"; font.pixelSize: 20; font.bold: true }
        MouseArea { id: _wbMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
            onClicked: root.placingWidth = Math.max(5, Math.min(300, root.placingWidth + _wb.dm)) }
    }

    // ── Layout ────────────────────────────────────────────────────────────────
    Row {
        anchors.fill: parent; spacing: 0

        // ── Left panel ────────────────────────────────────────────────────────
        Rectangle {
            id: leftPanel
            width: 384; height: parent.height
            color: "#0d0d0d"; border.color: "#2a2a2a"; border.width: 1; clip: true

            // ── Normal view ──────────────────────────────────────────────────
            Flickable {
                anchors.fill: parent
                visible: root.placingLine < 0
                contentHeight: leftCol.height + 24; contentWidth: width
                flickableDirection: Flickable.VerticalFlick; clip: true

                Column {
                    id: leftCol
                    width: parent.width - 20; x: 10; y: 10; spacing: 8

                    // ── Track Profiles ──────────────────────────────────────
                    SLabel { text: "TRACK PROFILES" }
                    HDivider {}

                    Row {
                        width: parent.width; spacing: 6; height: 160

                        Rectangle {
                            id: profileListRect
                            width: parent.width - 46; height: 160
                            color: "#0a0a0a"; border.color: "#333"; border.width: 1; radius: 4; clip: true

                            property var profiles: dashboard.getTrackProfiles()
                            property int selectedId: dashboard.activeTrackProfile.id || -1

                            Connections {
                                target: dashboard
                                function onTrackProfilesChanged() { profileListRect.profiles = dashboard.getTrackProfiles() }
                                function onActiveTrackChanged()   { profileListRect.selectedId = dashboard.activeTrackProfile.id || -1 }
                            }

                            ListView {
                                anchors.fill: parent; anchors.margins: 2
                                clip: true; spacing: 1
                                model: profileListRect.profiles
                                delegate: Rectangle {
                                    required property var modelData
                                    required property int index
                                    id: profRow
                                    width: ListView.view.width; height: 34; radius: 3
                                    color: profileListRect.selectedId === modelData.id ? "#1a2a1a"
                                         : index % 2 === 0 ? "#121212" : "#0e0e0e"
                                    border.color: profileListRect.selectedId === modelData.id ? "#2ECC71" : "transparent"
                                    border.width: 1

                                    MouseArea {
                                        anchors.fill: parent
                                        onClicked: dashboard.loadTrackProfile(profRow.modelData.id)
                                    }

                                    Row {
                                        anchors.fill: parent
                                        anchors.leftMargin: 8; anchors.rightMargin: 6
                                        spacing: 0

                                        TextInput {
                                            id: nameInput
                                            text: profRow.modelData.name || "—"
                                            color: "#fff"; font.pixelSize: 12; font.bold: true
                                            width: parent.width - 32; clip: true
                                            anchors.verticalCenter: parent.verticalCenter
                                            // Editable only on the selected row; otherwise it
                                            // behaves like a label and clicks fall through to load.
                                            enabled: profileListRect.selectedId === profRow.modelData.id
                                            readOnly: !enabled
                                            selectByMouse: enabled
                                            onEditingFinished: {
                                                if (!readOnly && text !== profRow.modelData.name)
                                                    dashboard.renameTrackProfile(profRow.modelData.id, text)
                                            }
                                        }

                                        // Delete (only on selected row)
                                        Rectangle {
                                            visible: profileListRect.selectedId === profRow.modelData.id
                                            width: 26; height: 22; radius: 3
                                            color: "#2a1010"; border.color: "#6a1a1a"; border.width: 1
                                            anchors.verticalCenter: parent.verticalCenter
                                            Text { anchors.centerIn: parent; text: "×"; color: "#E74C3C"; font.pixelSize: 15; font.bold: true }
                                            MouseArea {
                                                anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                                                onClicked: {
                                                    mouse.accepted = true
                                                    var pid = profRow.modelData.id
                                                    if (pid) dashboard.deleteTrackProfile(pid)
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }

                        // "+" add button
                        Rectangle {
                            width: 36; height: 36
                            radius: 4; color: "#0a1a0a"
                            border.color: "#2ECC71"; border.width: 1
                            Text { anchors.centerIn: parent; text: "+"; color: "#2ECC71"; font.pixelSize: 22; font.bold: true }
                            MouseArea {
                                anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                                onClicked: {
                                    var nid = dashboard.saveTrackProfile({"name": "New Track"})
                                    if (nid > 0) dashboard.loadTrackProfile(nid)
                                }
                            }
                        }
                    }

                    // ── Checkpoints ─────────────────────────────────────────
                    HDivider {}
                    SLabel { text: "CHECKPOINTS" }

                    Column {
                        width: parent.width; spacing: 4

                        Repeater {
                            model: 3
                            delegate: Rectangle {
                                id: cpRow
                                required property int index
                                property bool  lineSet:   root.isLineSet(index)
                                property color lineColor: root.lineColors[index]
                                property string lineName: root.lineNames[index]

                                width: leftCol.width; height: lineSet ? 52 : 38; radius: 4
                                color: "#101010"; border.color: "#1e1e1e"; border.width: 1

                                Connections {
                                    target: dashboard
                                    function onActiveTrackChanged() { cpRow.lineSet = root.isLineSet(cpRow.index) }
                                    function onTrackProfilesChanged() { cpRow.lineSet = root.isLineSet(cpRow.index) }
                                }

                                Item {
                                    anchors.fill: parent; anchors.margins: 8

                                    // Status dot
                                    Rectangle {
                                        id: cpDot
                                        width: 10; height: 10; radius: 5
                                        anchors.left: parent.left
                                        anchors.verticalCenter: parent.top
                                        anchors.verticalCenterOffset: cpRow.lineSet ? 13 : 0
                                        color: cpRow.lineSet ? cpRow.lineColor : "transparent"
                                        border.color: cpRow.lineSet ? cpRow.lineColor : "#444"; border.width: 2
                                    }

                                    // Line type label
                                    Column {
                                        anchors.left: cpDot.right; anchors.leftMargin: 8
                                        anchors.right: placeBtn.left; anchors.rightMargin: 8
                                        anchors.top: parent.top; anchors.topMargin: cpRow.lineSet ? 4 : 0
                                        anchors.verticalCenter: cpRow.lineSet ? undefined : parent.verticalCenter
                                        spacing: 3

                                        Text {
                                            text: cpRow.lineName
                                            color: cpRow.lineSet ? "#e8e8e8" : "#666"
                                            font.pixelSize: 11; font.bold: true
                                        }
                                        Text {
                                            visible: cpRow.lineSet
                                            text: {
                                                var p = dashboard.activeTrackProfile
                                                if (!p) return ""
                                                var k = root.lineKeys[cpRow.index]
                                                var hdg = p[k + "_heading"] || 0
                                                var w   = p[k + "_width"]   || 0
                                                return "hdg " + hdg.toFixed(0) + "°  ·  w " + w.toFixed(0) + " m"
                                            }
                                            color: "#555"; font.pixelSize: 9
                                        }
                                    }

                                    // Place / Edit button
                                    Rectangle {
                                        id: placeBtn
                                        width: 72; height: 28; radius: 4
                                        anchors.right: parent.right
                                        anchors.verticalCenter: parent.verticalCenter
                                        color: cpRow.lineSet ? "#131313" : "#081608"
                                        border.color: cpRow.lineSet ? "#555" : "#2ECC71"; border.width: 1
                                        Text {
                                            anchors.centerIn: parent
                                            text: cpRow.lineSet ? "✎ EDIT" : "+ PLACE"
                                            color: cpRow.lineSet ? "#aaa" : "#2ECC71"; font.pixelSize: 10; font.bold: true
                                        }
                                        MouseArea {
                                            anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                                            onClicked: root.startPlacing(cpRow.index)
                                        }
                                    }
                                }
                            }
                        }
                    }

                    // ── GPS Status ──────────────────────────────────────────
                    HDivider {}
                    SLabel { text: "GPS STATUS" }

                    Row {
                        spacing: 8
                        Rectangle {
                            width: 80; height: 30; radius: 4
                            color: !dashboard.gpsFix ? "#2a0a0a" : dashboard.gpsQuality < 2 ? "#2a2a00" : "#0a1a0a"
                            border.color: !dashboard.gpsFix ? "#c00" : dashboard.gpsQuality < 2 ? "#FFD700" : "#2ECC71"; border.width: 1
                            Text {
                                anchors.centerIn: parent
                                text: !dashboard.gpsFix ? "NO FIX" : (dashboard.gpsQuality >= 2 ? "3D FIX" : "2D FIX")
                                color: !dashboard.gpsFix ? "#c00" : dashboard.gpsQuality < 2 ? "#FFD700" : "#2ECC71"
                                font.pixelSize: 11; font.bold: true
                            }
                        }
                        Column {
                            spacing: 2
                            Text { text: "SATs: " + dashboard.gpsSats;                  color: "#aaa"; font.pixelSize: 11 }
                            Text { text: "SPD: "  + dashboard.gpsSpeed.toFixed(1) + " km/h"; color: "#aaa"; font.pixelSize: 11 }
                            Text { text: "HDG: "  + dashboard.gpsHeading.toFixed(1) + "°";   color: "#aaa"; font.pixelSize: 11 }
                        }
                    }

                    // ── Lap Timing ──────────────────────────────────────────
                    HDivider {}
                    SLabel { text: "LAP TIMING" }
                    Grid {
                        columns: 2; columnSpacing: 12; rowSpacing: 4
                        Text { text: "LAP:";     color: "#555"; font.pixelSize: 11 }
                        Text { text: dashboard.lapCount;               color: "#fff";    font.pixelSize: 13; font.bold: true }
                        Text { text: "CURRENT:"; color: "#555"; font.pixelSize: 11 }
                        Text { text: fmtTime(dashboard.currentLapTime); color: "#2ECC71"; font.pixelSize: 13; font.bold: true }
                        Text { text: "LAST:";    color: "#555"; font.pixelSize: 11 }
                        Text { text: fmtTime(dashboard.lastLapTime);   color: "#fff";    font.pixelSize: 13; font.bold: true }
                        Text { text: "BEST:";    color: "#555"; font.pixelSize: 11 }
                        Text { text: fmtTime(dashboard.bestLapTime);   color: "#FFD700"; font.pixelSize: 13; font.bold: true }
                    }

                    // ── Manual Triggers ─────────────────────────────────────
                    HDivider {}
                    SLabel { text: "MANUAL TRIGGERS" }
                    Row {
                        spacing: 6
                        Repeater {
                            model: [
                                {lbl:"FORCE\nLAP", col:"#1a1a2a", fn: function(){ if (root.hasAdmin()) admin.forceLapTrigger() }},
                                {lbl:"FORCE\nS1",  col:"#2a2000", fn: function(){ if (root.hasAdmin()) admin.forceSector1Trigger() }},
                                {lbl:"FORCE\nS2",  col:"#002a2a", fn: function(){ if (root.hasAdmin()) admin.forceSector2Trigger() }}
                            ]
                            Rectangle {
                                required property var modelData
                                width: 72; height: 38; radius: 4
                                color: _tma.containsMouse ? Qt.lighter(modelData.col, 1.4) : modelData.col
                                border.color: Qt.lighter(modelData.col, 1.8); border.width: 1
                                Text { text: parent.modelData.lbl; color: "#fff"; font.pixelSize: 11; font.bold: true; anchors.centerIn: parent; horizontalAlignment: Text.AlignHCenter }
                                MouseArea { id: _tma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: parent.modelData.fn() }
                            }
                        }
                    }

                    // ── GPS Metrics ─────────────────────────────────────────
                    HDivider {}
                    SLabel { text: "GPS METRICS" }
                    Grid {
                        columns: 2; columnSpacing: 12; rowSpacing: 4; width: parent.width
                        Text { text: "HDOP:";  color: "#555"; font.pixelSize: 11 }
                        Text {
                            text: dashboard.gpsHdop > 0 ? dashboard.gpsHdop.toFixed(1) : "—"
                            color: dashboard.gpsHdop <= 0 ? "#555" : dashboard.gpsHdop < 1.5 ? "#2ECC71" : dashboard.gpsHdop < 3.0 ? "#FFD700" : "#E74C3C"
                            font.pixelSize: 12; font.bold: true
                        }
                        Text { text: "DIST:";  color: "#555"; font.pixelSize: 11 }
                        Text { text: dashboard.gpsLapDistance.toFixed(0) + " m"; color: "#fff"; font.pixelSize: 12; font.bold: true }
                        Text { text: "DELTA:"; color: "#555"; font.pixelSize: 11 }
                        Text {
                            text: {
                                if (dashboard.gpsTrackProgress < 0.05) return "—"
                                var d = dashboard.gpsDeltaBest
                                return (d >= 0 ? "+" : "") + d.toFixed(3) + "s"
                            }
                            color: dashboard.gpsDeltaBest <= 0 ? "#2ECC71" : "#E74C3C"; font.pixelSize: 12; font.bold: true
                        }
                        Text { text: "PRED:";  color: "#555"; font.pixelSize: 11 }
                        Text { text: dashboard.gpsPredictedTime > 0 ? fmtTime(dashboard.gpsPredictedTime) : "—"; color: "#fff"; font.pixelSize: 12; font.bold: true }
                    }
                    Rectangle {
                        width: parent.width; height: 20; color: "#111"; radius: 3
                        Rectangle {
                            width: parent.width * dashboard.gpsTrackProgress; height: parent.height; color: "#1a4a1a"; radius: 3
                            Behavior on width { NumberAnimation { duration: 600; easing.type: Easing.OutCubic } }
                        }
                        Text { anchors.centerIn: parent; text: (dashboard.gpsTrackProgress * 100).toFixed(0) + "%"; color: "#fff"; font.pixelSize: 10; font.bold: true }
                    }

                } // Column leftCol
            } // Flickable (normal view)

            // ── Placement view ───────────────────────────────────────────────
            Item {
                anchors.fill: parent
                visible: root.placingLine >= 0

                Column {
                    anchors.fill: parent; anchors.margins: 12; spacing: 9

                    // Header
                    Row {
                        spacing: 8
                        Rectangle {
                            width: 10; height: 10; radius: 5; anchors.verticalCenter: parent.verticalCenter
                            color: root.placingLine >= 0 ? root.lineColors[root.placingLine] : "#888"
                        }
                        Text {
                            text: "PLACING: " + (root.placingLine >= 0 ? root.lineNames[root.placingLine] : "")
                            color: root.placingLine >= 0 ? root.lineColors[root.placingLine] : "#888"
                            font.pixelSize: 13; font.bold: true; font.letterSpacing: 1
                        }
                    }

                    HDivider {}

                    // Current coords
                    Grid {
                        columns: 2; columnSpacing: 10; rowSpacing: 3; width: parent.width
                        Text { text: "LAT:";   color: "#3a3a3a"; font.pixelSize: 10 }
                        Text { text: root.placingLat.toFixed(6);      color: "#bbb"; font.pixelSize: 10; font.family: "monospace" }
                        Text { text: "LON:";   color: "#3a3a3a"; font.pixelSize: 10 }
                        Text { text: root.placingLon.toFixed(6);      color: "#bbb"; font.pixelSize: 10; font.family: "monospace" }
                        Text { text: "HDG:";   color: "#3a3a3a"; font.pixelSize: 10 }
                        Text { text: root.placingHeading.toFixed(1) + "°"; color: "#bbb"; font.pixelSize: 10; font.family: "monospace" }
                        Text { text: "WIDTH:"; color: "#3a3a3a"; font.pixelSize: 10 }
                        Text { text: root.placingWidth.toFixed(0) + " m"; color: "#bbb"; font.pixelSize: 10; font.family: "monospace" }
                    }

                    HDivider {}

                    // ── Move D-pad ───────────────────────────────────────────
                    Text { text: "MOVE"; color: "#3a3a3a"; font.pixelSize: 9; font.bold: true; font.letterSpacing: 2 }

                    Item {
                        width: parent.width; height: 148

                        Grid {
                            anchors.centerIn: parent
                            columns: 3; rows: 3
                            columnSpacing: 4; rowSpacing: 4

                            Item { width: 44; height: 44 }
                            DirBtn { lbl: "↑"; ns: 1; ew: 0 }
                            Item { width: 44; height: 44 }

                            DirBtn { lbl: "←"; ns: 0; ew: -1 }
                            Rectangle {
                                width: 44; height: 44; radius: 22
                                color: "#0d1520"; border.color: "#1e3050"; border.width: 1
                                Text { anchors.centerIn: parent; text: "⊕"; color: "#1e3050"; font.pixelSize: 22 }
                            }
                            DirBtn { lbl: "→"; ns: 0; ew: 1 }

                            Item { width: 44; height: 44 }
                            DirBtn { lbl: "↓"; ns: -1; ew: 0 }
                            Item { width: 44; height: 44 }
                        }
                    }

                    // ── Step size ────────────────────────────────────────────
                    Text { text: "STEP SIZE"; color: "#3a3a3a"; font.pixelSize: 9; font.bold: true; font.letterSpacing: 2 }
                    Row {
                        width: parent.width; spacing: 4
                        Repeater {
                            model: root.stepLabels
                            Rectangle {
                                required property string modelData; required property int index
                                width: (parent.width - 12) / 4; height: 28; radius: 4
                                color: root.stepIdx === index ? "#1a2a3a" : "#111"
                                border.color: root.stepIdx === index ? "#4a90d9" : "#2a2a2a"; border.width: 1
                                Text {
                                    anchors.centerIn: parent; text: modelData
                                    color: root.stepIdx === index ? "#4a90d9" : "#666"
                                    font.pixelSize: 10; font.bold: root.stepIdx === index
                                }
                                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.stepIdx = index }
                            }
                        }
                    }

                    // ── Rotate ───────────────────────────────────────────────
                    Text { text: "ROTATE"; color: "#3a3a3a"; font.pixelSize: 9; font.bold: true; font.letterSpacing: 2 }
                    Item {
                        width: parent.width; height: 40
                        DirBtn { lbl: "↶"; rotDeg: -5; width: 66; height: 38; anchors.left: parent.left }
                        Text {
                            anchors.centerIn: parent
                            text: root.placingHeading.toFixed(1) + "°"
                            color: "#ccc"; font.pixelSize: 15; font.bold: true; font.family: "monospace"
                        }
                        DirBtn { lbl: "↷"; rotDeg: 5; width: 66; height: 38; anchors.right: parent.right }
                    }

                    // ── Width ────────────────────────────────────────────────
                    Text { text: "LINE WIDTH"; color: "#3a3a3a"; font.pixelSize: 9; font.bold: true; font.letterSpacing: 2 }
                    Item {
                        width: parent.width; height: 40
                        WBtn { lbl: "−"; dm: -5; anchors.left: parent.left }
                        Text {
                            anchors.centerIn: parent
                            text: root.placingWidth.toFixed(0) + " m"
                            color: "#ccc"; font.pixelSize: 15; font.bold: true
                        }
                        WBtn { lbl: "+"; dm: 5; anchors.right: parent.right }
                    }

                    // ── Center map ───────────────────────────────────────────
                    Rectangle {
                        width: parent.width; height: 28; radius: 4; color: "#0d0d1a"; border.color: "#252540"; border.width: 1
                        Text { anchors.centerIn: parent; text: "⊙  CENTER MAP ON LINE"; color: "#4a70a0"; font.pixelSize: 10; font.bold: true }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                            onClicked: adminMap.center = QtPositioning.coordinate(root.placingLat, root.placingLon) }
                    }

                    Item { width: 1; height: 4 }

                    // ── Confirm / Cancel ─────────────────────────────────────
                    Item {
                        width: parent.width; height: 40
                        Rectangle {
                            anchors.left: parent.left; width: (parent.width - 8) / 2; height: 40; radius: 5
                            color: "#1a0808"; border.color: "#6a1a1a"; border.width: 1
                            Text { anchors.centerIn: parent; text: "✕  CANCEL"; color: "#E74C3C"; font.pixelSize: 11; font.bold: true }
                            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.placingLine = -1 }
                        }
                        Rectangle {
                            anchors.right: parent.right; width: (parent.width - 8) / 2; height: 40; radius: 5
                            color: "#081a08"; border.color: "#1a6a1a"; border.width: 1
                            Text { anchors.centerIn: parent; text: "✓  CONFIRM"; color: "#2ECC71"; font.pixelSize: 11; font.bold: true }
                            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.confirmPlacing() }
                        }
                    }

                } // Column (placement view)
            } // Item (placement view)

        } // leftPanel

        // ── Right panel: map ─────────────────────────────────────────────────
        Item {
            width: parent.width - leftPanel.width; height: parent.height

            Rectangle {
                id: mapArea
                anchors.fill: parent; anchors.margins: 4
                color: "#1a1a1a"; radius: 6; clip: true

                property var lineData: ({
                    "start": { lat: 0, lon: 0, heading: 90, width: 50 },
                    "s1":    { lat: 0, lon: 0, heading: 90, width: 50 },
                    "s2":    { lat: 0, lon: 0, heading: 90, width: 50 }
                })

                function _mLat(m)      { return m / 111320.0 }
                function _mLon(m, lat) { return m / (111320.0 * Math.cos(lat * Math.PI / 180)) }

                function computeLinePolygonCoords(cLat, cLon, headingDeg, widthMeters) {
                    var headingRad = headingDeg * Math.PI / 180.0
                    var halfWidth  = widthMeters / 2.0
                    var perpRad    = headingRad + Math.PI / 2.0
                    var deltaLat   = _mLat(halfWidth) * Math.cos(perpRad)
                    var deltaLon   = _mLon(halfWidth, cLat) * Math.sin(perpRad)
                    var halfLength = 2.5
                    var latOL      = _mLat(halfLength) * Math.cos(headingRad)
                    var lonOL      = _mLon(halfLength, cLat) * Math.sin(headingRad)
                    return [
                        QtPositioning.coordinate(cLat + deltaLat + latOL, cLon + deltaLon + lonOL),
                        QtPositioning.coordinate(cLat - deltaLat + latOL, cLon - deltaLon + lonOL),
                        QtPositioning.coordinate(cLat - deltaLat - latOL, cLon - deltaLon - lonOL),
                        QtPositioning.coordinate(cLat + deltaLat - latOL, cLon + deltaLon - lonOL)
                    ]
                }

                Connections {
                    target: dashboard
                    function onActiveTrackChanged() {
                        var p = dashboard.activeTrackProfile
                        if (!p || !p.id) return
                        mapArea.lineData = {
                            "start": { lat: p.start_lat,  lon: p.start_lon,  heading: p.start_heading,   width: p.start_width   },
                            "s1":    { lat: p.sector1_lat, lon: p.sector1_lon, heading: p.sector1_heading, width: p.sector1_width },
                            "s2":    { lat: p.sector2_lat, lon: p.sector2_lon, heading: p.sector2_heading, width: p.sector2_width }
                        }
                        if (p.map_lat && p.map_lon)
                            adminMap.center = QtPositioning.coordinate(p.map_lat, p.map_lon)
                        if (p.map_zoom) adminMap.zoomLevel = p.map_zoom
                    }
                }

                Map {
                    id: adminMap
                    anchors.fill: parent
                    plugin: Plugin {
                        name: "osm"
                        PluginParameter { name: "osm.mapping.providersrepository.disabled"; value: "true" }
                        PluginParameter { name: "osm.useragent";               value: "DashboardApp/1.0" }
                        PluginParameter { name: "osm.mapping.custom.host";     value: "https://tile.openstreetmap.org/" }
                        PluginParameter { name: "osm.mapping.custom.min.zoom"; value: "0" }
                        PluginParameter { name: "osm.mapping.custom.max.zoom"; value: "19" }
                    }
                    zoomLevel: 15
                    center: QtPositioning.coordinate(dashboard.currentLat, dashboard.currentLon)

                    function _applyMapType() {
                        if (supportedMapTypes.length === 0) return
                        for (var i = 0; i < supportedMapTypes.length; i++) {
                            if (supportedMapTypes[i].name.toLowerCase().indexOf("custom") >= 0) {
                                activeMapType = supportedMapTypes[i]; return
                            }
                        }
                        activeMapType = supportedMapTypes[supportedMapTypes.length - 1]
                    }
                    onSupportedMapTypesChanged: _applyMapType()
                    Component.onCompleted:      _applyMapType()
                    Timer { interval: 400; running: true; repeat: false; onTriggered: adminMap._applyMapType() }

                    // Live car position
                    MapQuickItem {
                        anchorPoint.x: 8; anchorPoint.y: 8
                        coordinate: QtPositioning.coordinate(dashboard.currentLat, dashboard.currentLon)
                        sourceItem: Rectangle {
                            width: 14; height: 14; radius: 7
                            color: dashboard.gpsFix ? "#2ECC71" : "#888"
                            border.color: "white"; border.width: 2
                        }
                    }

                    // Start/Finish (hidden while being placed)
                    MapPolygon {
                        visible: root.placingLine !== 0
                        color: "#cccccc"; opacity: 0.85
                        path: {
                            var d = mapArea.lineData["start"]
                            return d.lat !== 0 ? mapArea.computeLinePolygonCoords(d.lat, d.lon, d.heading, d.width) : []
                        }
                    }
                    // Sector 1 (hidden while being placed)
                    MapPolygon {
                        visible: root.placingLine !== 1
                        color: "#FFD700"; opacity: 0.85
                        path: {
                            var d = mapArea.lineData["s1"]
                            return d.lat !== 0 ? mapArea.computeLinePolygonCoords(d.lat, d.lon, d.heading, d.width) : []
                        }
                    }
                    // Sector 2 (hidden while being placed)
                    MapPolygon {
                        visible: root.placingLine !== 2
                        color: "#00e5ff"; opacity: 0.85
                        path: {
                            var d = mapArea.lineData["s2"]
                            return d.lat !== 0 ? mapArea.computeLinePolygonCoords(d.lat, d.lon, d.heading, d.width) : []
                        }
                    }

                    // ── Placement preview line ────────────────────────────────
                    MapPolygon {
                        visible: root.placingLine >= 0
                        color: root.placingLine >= 0 ? root.lineColors[root.placingLine] : "#ffffff"
                        opacity: 0.9
                        path: root.placingLine >= 0
                            ? mapArea.computeLinePolygonCoords(root.placingLat, root.placingLon, root.placingHeading, root.placingWidth)
                            : []
                    }
                    // Glow ring around placement line centre
                    MapQuickItem {
                        visible: root.placingLine >= 0
                        anchorPoint.x: 14; anchorPoint.y: 14
                        coordinate: QtPositioning.coordinate(root.placingLat, root.placingLon)
                        sourceItem: Rectangle {
                            width: 28; height: 28; radius: 14; color: "transparent"
                            border.color: root.placingLine >= 0 ? root.lineColors[root.placingLine] : "#fff"; border.width: 2
                            opacity: 0.6
                        }
                    }

                    // Gate crossings
                    Repeater {
                        model: dashboard.gpsLastCrossings
                        MapCircle {
                            required property var modelData
                            center: QtPositioning.coordinate(modelData.lat, modelData.lon)
                            radius: 5
                            color: modelData.line === "start" ? "#ffffff" : modelData.line === "s1" ? "#FFD700" : "#00e5ff"
                            border.color: "black"; border.width: 1
                        }
                    }
                }

                // Track progress strip
                Rectangle {
                    anchors.top: parent.top; anchors.left: parent.left; anchors.right: parent.right
                    height: 6; color: "#80111111"; z: 2
                    Rectangle {
                        width: parent.width * dashboard.gpsTrackProgress; height: parent.height
                        color: dashboard.gpsTrackProgress > 0.05 && dashboard.gpsDeltaBest <= 0 ? "#a02ECC71" : "#a0FFFFFF"
                        Behavior on width { NumberAnimation { duration: 800; easing.type: Easing.OutCubic } }
                    }
                }

                // Placement hint overlay on map
                Rectangle {
                    visible: root.placingLine >= 0
                    anchors.top: parent.top; anchors.horizontalCenter: parent.horizontalCenter
                    anchors.topMargin: 10; z: 5
                    width: hintText.implicitWidth + 20; height: 24; radius: 12
                    color: "#cc000000"; border.color: root.placingLine >= 0 ? root.lineColors[root.placingLine] : "#fff"; border.width: 1
                    Text {
                        id: hintText
                        anchors.centerIn: parent
                        text: "Use ← ↑ ↓ → in left panel to position line"
                        color: "#ccc"; font.pixelSize: 9
                    }
                }

                // Lap times overlay (bottom-right corner)
                Rectangle {
                    visible: root.placingLine < 0
                    anchors.bottom: parent.bottom; anchors.right: parent.right; anchors.margins: 8
                    width: 240; height: lapTimesCol.height + 12
                    color: "#cc000000"; radius: 6

                    Column {
                        id: lapTimesCol
                        anchors.top: parent.top; anchors.left: parent.left; anchors.margins: 6
                        spacing: 2; width: parent.width - 12

                        Text { text: "GPS LAP TIMES"; color: "#FFD700"; font.pixelSize: 10; font.bold: true; font.letterSpacing: 1 }
                        Row {
                            spacing: 0
                            Text { text: "LAP";  color: "#444"; font.pixelSize: 9; width: 36 }
                            Text { text: "TIME"; color: "#444"; font.pixelSize: 9; width: 70 }
                            Text { text: "S1";   color: "#444"; font.pixelSize: 9; width: 52 }
                            Text { text: "S2";   color: "#444"; font.pixelSize: 9; width: 52 }
                        }
                        Repeater {
                            model: Math.min(dashboard.gpsLapTimes.length, 8)
                            Row {
                                required property int index
                                property var lapData: dashboard.gpsLapTimes[index]
                                spacing: 0
                                Text { text: lapData ? "L" + lapData.lap_num : ""; color: lapData && !lapData.valid ? "#555" : "#888"; font.pixelSize: 9; width: 36 }
                                Text { text: lapData ? root.fmtTime(lapData.lap_time) : ""; color: lapData && !lapData.valid ? "#555" : "#fff"; font.pixelSize: 9; font.bold: true; width: 70 }
                                Text { text: lapData && lapData.s1 ? root.fmtTime(lapData.s1) : "—"; color: "#FFD700"; font.pixelSize: 9; width: 52 }
                                Text { text: lapData && lapData.s2 ? root.fmtTime(lapData.s2) : "—"; color: "#00e5ff"; font.pixelSize: 9; width: 52 }
                            }
                        }
                    }
                }
            }
        }
    }
}
