import QtQuick 6.8

// The module menu, drawn once for every slot module: the header with the red
// brand bar and the animated underline, an optional strip of the module's
// own controls (cell pills, TOP/BOTTOM, the MIN/MAX cards), the list of rows
// with the cursor and the live reading of each, and the key hint. The module
// owns the state (which row is current, what a key does) and binds it here;
// a click on a row comes back as picked(index).
Rectangle {
    id: picker
    objectName: "channelPicker"
    anchors.fill: parent
    visible: active
    color: "#0a0e14"

    property bool active: false
    property string title: "SELECT SENSOR"
    // Rows: {key, name, unit, ...} — a channel entry; the live reading comes from `values` by key.
    property var items: []
    property int currentIndex: 0
    property var values: ({})
    property string hint: "▲▼  SELECT      OK/CANCEL  CLOSE"
    property bool numbered: false       // "01" before each row (SixData's six positions)
    property bool arrows: false         // ◀ value ▶ on the current row instead of a chevron
    property Component extra: null      // the module's own controls between the header and the list;
                                        // with no rows it fills the whole body (TirePressure's cards)
    signal picked(int index)

    // "12 °C", "—" without a fresh reading.
    function liveText(prof) {
        if (!prof || !prof.key) return "—"
        var v = values[prof.key]
        if (v === undefined) return "—"
        var s = prof.unit === "bar" ? v.toFixed(2) : Math.round(v).toString()
        return prof.unit ? s + " " + prof.unit : s
    }

    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0.0; color: "#0b1018" }
            GradientStop { position: 1.0; color: "#11171f" }
        }
    }

    // ── Header ──────────────────────────────────────────────────────────────
    Item {
        id: header
        anchors.top: parent.top; anchors.left: parent.left; anchors.right: parent.right
        height: 40

        Rectangle {
            id: brand
            anchors.left: parent.left; anchors.leftMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            width: 5; height: 18; color: "#E10600"
            transform: Matrix4x4 { matrix: Qt.matrix4x4(1,-0.45,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1) }
        }
        Text {
            anchors.left: brand.right; anchors.leftMargin: 12
            anchors.right: parent.right; anchors.rightMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            text: picker.title; color: "#FFFFFF"
            font.pixelSize: 13; font.bold: true; font.letterSpacing: 3
            elide: Text.ElideRight
        }
        Rectangle {
            anchors.bottom: parent.bottom
            anchors.left: parent.left; anchors.leftMargin: 12
            anchors.right: parent.right; anchors.rightMargin: 12
            height: 2; color: "#1e2a38"
            Rectangle {
                height: parent.height; width: parent.width * 0.34
                gradient: Gradient {
                    orientation: Gradient.Horizontal
                    GradientStop { position: 0.0; color: "transparent" }
                    GradientStop { position: 0.5; color: "#29ABE2" }
                    GradientStop { position: 1.0; color: "transparent" }
                }
                SequentialAnimation on x {
                    running: picker.visible; loops: Animation.Infinite
                    NumberAnimation { from: 0; to: parent.width - (parent.width * 0.34); duration: 2600; easing.type: Easing.InOutSine }
                    NumberAnimation { to: 0; duration: 2600; easing.type: Easing.InOutSine }
                }
            }
        }
    }

    // ── The module's own controls ──────────────────────────────────────────
    Item {
        id: extraHost
        anchors.top: header.bottom; anchors.topMargin: 6
        anchors.left: parent.left; anchors.right: parent.right
        // With no rows the controls are the whole menu and get the whole body;
        // otherwise they take their own size, centred, above the list.
        readonly property bool whole: picker.items.length === 0
        height: whole ? hintBar.y - y : extraLoader.height
        Loader {
            id: extraLoader
            sourceComponent: picker.extra
            active: picker.extra !== null
            anchors.horizontalCenter: parent.horizontalCenter
            width:  extraHost.whole ? parent.width  : (item ? item.implicitWidth  : 0)
            height: extraHost.whole ? parent.height : (item ? item.implicitHeight : 0)
        }
    }

    // ── Rows ────────────────────────────────────────────────────────────────
    ListView {
        id: list
        anchors.top: extraHost.bottom; anchors.topMargin: 6
        anchors.left: parent.left; anchors.right: parent.right
        anchors.bottom: hintBar.top
        anchors.leftMargin: 8; anchors.rightMargin: 8
        visible: picker.items.length > 0
        spacing: 2
        clip: true
        model: picker.items
        currentIndex: picker.currentIndex
        highlightFollowsCurrentItem: true
        highlightMoveDuration: 160
        highlightResizeDuration: 0
        highlight: Item {
            z: 0
            Rectangle {
                anchors.fill: parent; radius: 4
                gradient: Gradient {
                    orientation: Gradient.Horizontal
                    GradientStop { position: 0.0; color: "#16334a" }
                    GradientStop { position: 1.0; color: "transparent" }
                }
            }
            Rectangle {
                anchors.left: parent.left; anchors.top: parent.top; anchors.bottom: parent.bottom
                width: 4; radius: 2; color: "#29ABE2"
                SequentialAnimation on opacity {
                    running: picker.visible; loops: Animation.Infinite
                    NumberAnimation { to: 1.0;  duration: 650; easing.type: Easing.InOutSine }
                    NumberAnimation { to: 0.35; duration: 650; easing.type: Easing.InOutSine }
                }
            }
        }

        delegate: Item {
            id: row
            required property int index
            required property var modelData
            width: ListView.view.width
            height: 38
            property bool current: index === picker.currentIndex

            Text {
                visible: picker.numbered
                text: (row.index + 1).toString().padStart(2, "0")
                color: row.current ? "#29ABE2" : "#2f3e4c"
                font.pixelSize: 11; font.bold: true; font.family: "monospace"
                anchors.left: parent.left; anchors.leftMargin: 16
                anchors.verticalCenter: parent.verticalCenter
            }
            Text {
                text: row.modelData.name || String(row.modelData.key || "")
                color: row.current ? "#FFFFFF" : "#5a6b7a"
                font.pixelSize: 14; font.bold: row.current
                anchors.left: parent.left; anchors.leftMargin: picker.numbered ? 56 : 16
                anchors.right: valueRow.left; anchors.rightMargin: 8
                anchors.verticalCenter: parent.verticalCenter
                elide: Text.ElideRight
                Behavior on color { ColorAnimation { duration: 120 } }
            }
            Row {
                id: valueRow
                anchors.right: parent.right; anchors.rightMargin: 14
                anchors.verticalCenter: parent.verticalCenter
                spacing: 8
                Text {
                    visible: picker.arrows && row.current
                    text: "◀"; color: "#29ABE2"; font.pixelSize: 13; font.bold: true
                    anchors.verticalCenter: parent.verticalCenter
                }
                Text {
                    text: picker.liveText(row.modelData)
                    color: row.current ? "#e8edf2" : "#3a4a58"; font.pixelSize: 12; font.family: "monospace"
                    anchors.verticalCenter: parent.verticalCenter
                }
                Text {
                    visible: picker.arrows && row.current
                    text: "▶"; color: "#29ABE2"; font.pixelSize: 13; font.bold: true
                    anchors.verticalCenter: parent.verticalCenter
                }
                Text {
                    visible: !picker.arrows
                    text: "›"; color: "#29ABE2"; font.pixelSize: 20; font.bold: true
                    opacity: row.current ? 1 : 0
                    anchors.verticalCenter: parent.verticalCenter
                    Behavior on opacity { NumberAnimation { duration: 140 } }
                }
            }
            MouseArea {
                anchors.fill: parent
                onClicked: picker.picked(row.index)
            }
        }
    }

    // ── Key hint ────────────────────────────────────────────────────────────
    Rectangle {
        id: hintBar
        anchors.bottom: parent.bottom
        anchors.left: parent.left; anchors.right: parent.right
        height: 24
        color: "transparent"
        Rectangle { anchors.top: parent.top; anchors.left: parent.left; anchors.right: parent.right; height: 1; color: "#1e2a38" }
        Text {
            text: picker.hint
            color: "#3a4a58"; font.pixelSize: 9; font.bold: true; font.letterSpacing: 2
            anchors.centerIn: parent
        }
    }
}
