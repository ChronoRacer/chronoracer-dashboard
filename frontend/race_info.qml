import QtQuick 6.8
import QtQuick.Controls 6.8

Rectangle {
    id: root
    width: parent ? parent.width : 420
    height: parent ? parent.height : 400
    color: "transparent"

    property int sectionIndex: 0

    function hasAdmin() { return typeof admin !== "undefined" }

    // ── Time formatters ───────────────────────────────────────────────────────

    function fmtRace(secs) {                        // HH:MM:SS
        var h  = Math.floor(secs / 3600)
        var m  = Math.floor((secs % 3600) / 60)
        var s  = Math.floor(secs % 60)
        return (h < 10 ? "0" : "") + h + ":"
             + (m < 10 ? "0" : "") + m + ":"
             + (s < 10 ? "0" : "") + s
    }

    function fmtLap(secs) {                         // M:SS.t (tenths)
        if (secs <= 0) return "—:—.—"
        var m  = Math.floor(secs / 60)
        var s  = Math.floor(secs % 60)
        var t  = Math.floor((secs % 1) * 10)
        return m + ":" + (s < 10 ? "0" : "") + s + "." + t
    }

    function fmtLap3(secs) {                        // M:SS.mmm (milliseconds)
        if (secs <= 0) return "—:—.———"
        var m  = Math.floor(secs / 60)
        var s  = Math.floor(secs % 60)
        var ms = Math.floor((secs % 1) * 1000)
        var mss = (ms < 100 ? "0" : "") + (ms < 10 ? "0" : "") + ms
        return m + ":" + (s < 10 ? "0" : "") + s + "." + mss
    }

    function fmtGap(secs) {                         // +SS.mmm or +M:SS.mmm
        if (secs <= 0) return "—"
        var m  = Math.floor(secs / 60)
        var s  = Math.floor(secs % 60)
        var ms = Math.floor((secs % 1) * 1000)
        var mss = (ms < 100 ? "0" : "") + (ms < 10 ? "0" : "") + ms
        if (m > 0) return "+" + m + ":" + (s < 10 ? "0" : "") + s + "." + mss
        return "+" + s + "." + mss
    }

    // ── Freshness ─────────────────────────────────────────────────────────────
    // admin.now updates every 100 ms via adminStateChanged, so this recomputes
    // smoothly without a separate QML Timer.
    property real freshness: {
        if (!root.hasAdmin()) return 0.0
        if (!admin.lastPositionUpdateTs || admin.lastPositionUpdateTs === 0.0) return 0.0
        var elapsed = admin.now - admin.lastPositionUpdateTs
        return Math.max(0.0, 1.0 - elapsed / admin.positionDecayDuration)
    }

    // Lerp: #2ECC71 (green, fresh) → #555555 (gray, stale)
    function freshnessColor(f) {
        var r = Math.round(85  + (46  - 85)  * f)
        var g = Math.round(85  + (204 - 85)  * f)
        var b = Math.round(85  + (113 - 85)  * f)
        return Qt.rgba(r / 255, g / 255, b / 255, 1.0)
    }

    // ── Layout (anchors-based so last row fills remaining space) ──────────────
    readonly property int pad: 14    // outer margin
    readonly property int divH: 1    // divider thickness

    // Laid out for a 400 px slot. Under the race strip the slot is shorter:
    // the whole module is drawn scaled down to fit instead of losing its
    // bottom rows (stint).
    readonly property real fit: height > 0 ? Math.min(1.0, height / 400) : 1.0

    Item {
        id: content
        width: root.width / root.fit
        height: root.height / root.fit
        scale: root.fit
        transformOrigin: Item.TopLeft

        // Section 1: Race Timer (fixed height)
        Item {
            id: secRace
            anchors { top: parent.top; left: parent.left; right: parent.right }
            anchors.topMargin: root.pad; anchors.leftMargin: root.pad; anchors.rightMargin: root.pad
            height: 86

            Column { anchors.fill: parent; spacing: 1
                Text {
                    text: "RACE"
                    color: "#555"; font.pixelSize: 10; font.letterSpacing: 3; font.bold: true
                }
                // Countdown to end of race (from device clock, survives restart).
                Text {
                    text: root.hasAdmin() ? root.fmtRace(admin.raceRemaining) : "06:00:00"
                    color: root.hasAdmin() && admin.raceCountdownStarted
                           ? (admin.raceRemaining > 0 ? "#2ECC71" : "#E74C3C")
                           : "#FFFFFF"
                    font.pixelSize: 50; font.bold: true; font.family: "monospace"
                    // Blink when time is up
                    SequentialAnimation on opacity {
                        running: root.hasAdmin() && admin.raceCountdownStarted
                                 && admin.raceRemaining <= 0
                        loops: Animation.Infinite
                        NumberAnimation { to: 0.35; duration: 600; easing.type: Easing.InOutSine }
                        NumberAnimation { to: 1.0;  duration: 600; easing.type: Easing.InOutSine }
                    }
                }
            }
        }

        Rectangle {
            id: div1
            anchors { top: secRace.bottom; left: parent.left; right: parent.right }
            anchors.topMargin: 2; height: root.divH; color: "#242424"
        }

        // Section 2: Target + Best lap (split 50/50)
        Item {
            id: secLap
            anchors { top: div1.bottom; left: parent.left; right: parent.right }
            anchors.topMargin: 0; anchors.leftMargin: root.pad; anchors.rightMargin: root.pad
            height: 74

            Row {
                anchors.fill: parent; anchors.topMargin: 8

                // Target lap (goal, from server)
                Column {
                    width: parent.width / 2; height: parent.height; spacing: 1
                    Text {
                        text: "TARGET"
                        color: "#555"; font.pixelSize: 10; font.letterSpacing: 3; font.bold: true
                    }
                    Text {
                        text: root.hasAdmin() && admin.targetLapTime > 0
                              ? root.fmtLap3(admin.targetLapTime) : "—:—.———"
                        color: "#4AA3FF"; font.pixelSize: 32; font.bold: true; font.family: "monospace"
                    }
                }

                // Vertical divider
                Rectangle { width: 1; height: parent.height * 0.65; color: "#242424"; anchors.verticalCenter: parent.verticalCenter }

                // Best lap (fastest achieved)
                Column {
                    width: parent.width / 2 - 1; height: parent.height; spacing: 1; leftPadding: 12
                    Text {
                        text: "BEST"
                        color: "#555"; font.pixelSize: 10; font.letterSpacing: 3; font.bold: true
                    }
                    Text {
                        text: root.hasAdmin() && admin.bestLapTime > 0
                              ? root.fmtLap3(admin.bestLapTime) : "—:—.———"
                        color: "#2ECC71"; font.pixelSize: 32; font.bold: true; font.family: "monospace"
                    }
                }
            }

            // "On target" tick — best is within 0.3 s of target, shown between the two
            Rectangle {
                id: onTargetBadge
                visible: root.hasAdmin() && admin.targetLapTime > 0 && admin.bestLapTime > 0
                         && Math.abs(admin.bestLapTime - admin.targetLapTime) <= 0.3
                anchors.horizontalCenter: parent.horizontalCenter
                anchors.verticalCenter: parent.verticalCenter
                anchors.verticalCenterOffset: 16
                width: 40; height: 40; radius: 20
                color: "#0f4020"; border.color: "#2ECC71"; border.width: 3
                z: 5
                Text {
                    anchors.centerIn: parent
                    text: "✓"; color: "#5DFF9C"; font.pixelSize: 26; font.bold: true
                }
                // Gentle pulse to draw the eye when it lights up
                SequentialAnimation on scale {
                    running: onTargetBadge.visible
                    loops: Animation.Infinite
                    NumberAnimation { to: 1.12; duration: 700; easing.type: Easing.InOutSine }
                    NumberAnimation { to: 1.0;  duration: 700; easing.type: Easing.InOutSine }
                }
            }
        }

        Rectangle {
            id: div2
            anchors { top: secLap.bottom; left: parent.left; right: parent.right }
            height: root.divH; color: "#242424"
        }

        // Section 3: Position in class + freshness bar (fixed height)
        Item {
            id: secPos
            anchors { top: div2.bottom; left: parent.left; right: parent.right }
            anchors.leftMargin: root.pad; anchors.rightMargin: root.pad
            height: 66

            Column {
                anchors.fill: parent; anchors.topMargin: 6; spacing: 4

                Text {
                    text: "POSITION IN CLASS"
                    color: "#555"; font.pixelSize: 10; font.letterSpacing: 3; font.bold: true
                }

                // Freshness bar container (fills remaining height in this column)
                Item {
                    id: barContainer
                    width: parent.width; height: 40

                    // Track background
                    Rectangle { anchors.fill: parent; color: "#1a1a1a"; radius: 6 }

                    // Decay fill — shrinks as freshness drops
                    Rectangle {
                        id: freshnessBar
                        width: Math.max(6, barContainer.width * root.freshness)
                        height: parent.height; radius: 6
                        color: root.freshnessColor(root.freshness)
                        Behavior on width {
                            NumberAnimation { duration: 500; easing.type: Easing.OutQuad }
                        }
                    }

                    // Position value — always centered, drawn above bar fill
                    Text {
                        anchors.centerIn: parent
                        text: {
                            if (!root.hasAdmin()) return "—"
                            return admin.positionInClass > 0 ? "P" + admin.positionInClass : "—"
                        }
                        color: "#FFFFFF"
                        font.pixelSize: 30; font.bold: true; font.family: "monospace"
                        style: Text.Outline; styleColor: "#00000088"
                    }

                    // Stale badge appears when bar is almost gone
                    Text {
                        visible: root.freshness < 0.08
                                 && root.hasAdmin() && admin.lastPositionUpdateTs > 0
                        anchors { right: parent.right; rightMargin: 8; verticalCenter: parent.verticalCenter }
                        text: "STALE"
                        color: "#555555"; font.pixelSize: 8; font.letterSpacing: 2; font.bold: true
                    }
                }
            }
        }

        Rectangle {
            id: div3
            anchors { top: secPos.bottom; left: parent.left; right: parent.right }
            height: root.divH; color: "#242424"
        }

        // Section 4: Gap to the car ahead in class
        Item {
            id: secGap
            anchors { top: div3.bottom; left: parent.left; right: parent.right }
            anchors.leftMargin: root.pad; anchors.rightMargin: root.pad
            height: 74

            Column {
                anchors.fill: parent; anchors.topMargin: 8; spacing: 2

                Text {
                    text: root.hasAdmin() && admin.positionInClass > 1
                          ? "GAP TO P" + (admin.positionInClass - 1) : "GAP AHEAD"
                    color: "#555"; font.pixelSize: 10; font.letterSpacing: 3; font.bold: true
                }
                Text {
                    text: root.hasAdmin() && admin.gapAhead > 0
                          ? "+" + Math.round(admin.gapAhead) + " s" : "—"
                    color: "#F39C12"; font.pixelSize: 40; font.bold: true; font.family: "monospace"
                }
            }
        }

        Rectangle {
            id: div4
            anchors { top: secGap.bottom; left: parent.left; right: parent.right }
            height: root.divH; color: "#242424"
        }

        // Section 5: Stint time — fills remaining space at the bottom.
        // Placeholder for now; stint logic to be wired later (admin.stintElapsed).
        Item {
            id: secStint
            anchors {
                top: div4.bottom; left: parent.left; right: parent.right
                bottom: parent.bottom; bottomMargin: root.pad
                leftMargin: root.pad; rightMargin: root.pad
            }

            Column {
                anchors.fill: parent; anchors.topMargin: 8; spacing: 2

                Text {
                    text: "STINT"
                    color: "#555"; font.pixelSize: 10; font.letterSpacing: 3; font.bold: true
                }
                Text {
                    text: root.hasAdmin() && admin.stintStarted
                          ? root.fmtRace(admin.stintElapsedWall) : "0:00:00"
                    color: root.hasAdmin() && admin.stintStarted ? "#FFFFFF" : "#666666"
                    font.pixelSize: 34; font.bold: true; font.family: "monospace"
                }
            }
        }
    }
}
