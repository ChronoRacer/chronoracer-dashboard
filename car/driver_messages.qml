import QtQuick 6.8
import QtQuick.Controls 6.8

Rectangle {
    id: root
    anchors.fill: parent
    color: "#0a0e14"

    // F1-style palette
    readonly property color cAccent: "#29ABE2"
    readonly property color cBrand:  "#E10600"
    readonly property color cText:   "#FFFFFF"
    readonly property color cDim:    "#5a6b7a"
    readonly property color cLine:   "#1e2a38"

    property var messages: [
        "Fuel low box soon",
        "Box full",
        "Driver change",
        "Box for fuel",
        "Problem",
        "Update"
    ]

    property int currentIndex: 0

    // Pit-wall mirror: list + cursor as actually shown to the driver.
    // Pit-wall reporting is only for the driver's dash; the admin window embeds a
    // second DashContent (mirrorInstance) whose copies of us must stay silent.
    function _isMirror() {
        for (var p = parent; p; p = p.parent)
            if (p.mirrorInstance !== undefined) return p.mirrorInstance
        return false
    }

    function reportUi() {
        if (_isMirror()) return
        dashboard.report_ui("driver_messages", { "title": "MESSAGE TO PIT", "items": messages, "index": currentIndex })
    }
    onCurrentIndexChanged: reportUi()
    Component.onDestruction: dashboard.report_ui("driver_messages", null)

    // Gradient backdrop
    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0.0; color: "#0b1018" }
            GradientStop { position: 1.0; color: "#11171f" }
        }
    }

    // Entrance animation
    opacity: 0
    transform: Translate { id: slideIn; x: -48 }
    Component.onCompleted: { introAnim.start(); reportUi() }
    ParallelAnimation {
        id: introAnim
        NumberAnimation { target: root;    property: "opacity"; from: 0; to: 1;  duration: 200; easing.type: Easing.OutCubic }
        NumberAnimation { target: slideIn; property: "x";       from: -48; to: 0; duration: 320; easing.type: Easing.OutCubic }
    }

    // ── Header ────────────────────────────────────────────────────────────────
    Item {
        id: header
        anchors.top: parent.top
        anchors.left: parent.left; anchors.right: parent.right
        height: 50

        Rectangle {
            id: brandBlock
            anchors.left: parent.left; anchors.leftMargin: 14
            anchors.verticalCenter: parent.verticalCenter
            width: 6; height: 22; color: root.cBrand
            transform: Matrix4x4 { matrix: Qt.matrix4x4(1,-0.45,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1) }
        }
        Text {
            anchors.left: brandBlock.right; anchors.leftMargin: 14
            anchors.verticalCenter: parent.verticalCenter
            text: "MESSAGE TO PIT"
            color: root.cText; font.pixelSize: 15; font.bold: true; font.letterSpacing: 4
        }
        Rectangle {
            anchors.bottom: parent.bottom
            anchors.left: parent.left; anchors.leftMargin: 12
            anchors.right: parent.right; anchors.rightMargin: 12
            height: 2; color: root.cLine
            Rectangle {
                height: parent.height; width: parent.width * 0.34
                gradient: Gradient {
                    orientation: Gradient.Horizontal
                    GradientStop { position: 0.0; color: "transparent" }
                    GradientStop { position: 0.5; color: root.cAccent }
                    GradientStop { position: 1.0; color: "transparent" }
                }
                SequentialAnimation on x {
                    running: true; loops: Animation.Infinite
                    NumberAnimation { from: 0; to: parent.width - (parent.width * 0.34); duration: 2600; easing.type: Easing.InOutSine }
                    NumberAnimation { to: 0; duration: 2600; easing.type: Easing.InOutSine }
                }
            }
        }
    }

    // ── Message list ──────────────────────────────────────────────────────────
    ListView {
        id: msgList
        anchors.top: header.bottom; anchors.topMargin: 8
        anchors.left: parent.left; anchors.right: parent.right
        anchors.bottom: hintBar.top; anchors.bottomMargin: 6
        anchors.leftMargin: 10; anchors.rightMargin: 10
        spacing: 4; clip: true
        model: root.messages
        currentIndex: root.currentIndex

        delegate: Rectangle {
            id: card
            required property int    index
            required property string modelData
            property bool current: index === root.currentIndex

            width: ListView.view.width; height: 46
            radius: 6
            color:        current ? "#16334a" : "#0f141b"
            border.color: current ? root.cAccent : root.cLine
            border.width: current ? 2 : 1
            scale: current ? 1.0 : 0.98
            Behavior on scale       { NumberAnimation { duration: 130; easing.type: Easing.OutCubic } }
            Behavior on border.color { ColorAnimation { duration: 130 } }
            Behavior on color        { ColorAnimation { duration: 130 } }

            // Left accent bar (pulses when selected)
            Rectangle {
                anchors.left: parent.left
                anchors.top: parent.top;    anchors.topMargin: 8
                anchors.bottom: parent.bottom; anchors.bottomMargin: 8
                width: 4; radius: 2
                color: card.current ? root.cAccent : "#26323e"
                SequentialAnimation on opacity {
                    running: card.current; loops: Animation.Infinite
                    NumberAnimation { to: 1.0;  duration: 650; easing.type: Easing.InOutSine }
                    NumberAnimation { to: 0.35; duration: 650; easing.type: Easing.InOutSine }
                }
            }

            Text {
                anchors.left: parent.left; anchors.leftMargin: 20
                anchors.right: chevron.left; anchors.rightMargin: 8
                anchors.verticalCenter: parent.verticalCenter
                text:  card.modelData
                color: card.current ? root.cText : root.cDim
                font.pixelSize: 15; font.bold: card.current
                elide: Text.ElideRight
            }

            Text {
                id: chevron
                anchors.right: parent.right; anchors.rightMargin: 14
                anchors.verticalCenter: parent.verticalCenter
                text: "›"; color: root.cAccent; font.pixelSize: 22; font.bold: true
                visible: card.current
            }

            MouseArea {
                anchors.fill: parent
                onClicked: {
                    root.currentIndex = card.index
                    dashboard.send_driver_message(root.messages[card.index])
                }
            }
        }
    }

    // ── Hint bar ──────────────────────────────────────────────────────────────
    Rectangle {
        id: hintBar
        anchors.bottom: parent.bottom
        anchors.left: parent.left; anchors.right: parent.right
        height: 26; color: "transparent"
        Rectangle { anchors.top: parent.top; anchors.left: parent.left; anchors.right: parent.right; height: 1; color: root.cLine }
        Text {
            anchors.centerIn: parent
            text: "▲▼  NAVIGATE      OK  SEND      CANCEL  BACK"
            color: "#3a4a58"; font.pixelSize: 9; font.bold: true; font.letterSpacing: 2
        }
    }

    // ── Button handling ───────────────────────────────────────────────────────
    Connections {
        target: dashboard

        function onButtonPressed(btn) {
            if (dashboard.dashboardLevel !== 27) return
            switch (btn) {
                case "Up":
                    root.currentIndex = (root.currentIndex - 1 + root.messages.length) % root.messages.length
                    break
                case "Down":
                    root.currentIndex = (root.currentIndex + 1) % root.messages.length
                    break
                case "OK":
                    dashboard.send_driver_message(root.messages[root.currentIndex])
                    break
                case "Cancel":
                    dashboard.close_driver_messages()
                    break
            }
        }
    }
}
