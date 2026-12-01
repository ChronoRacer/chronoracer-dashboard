import QtQuick 6.8
import common 1.0
import "components"

// The app menu on screen: draws the page Python has on top of the screen
// stack (`menu.state`, backend/menu/navigator.py snapshot()), a dialog over
// it, and the toast. Pages are dumb — they only render the dict their screen
// returns from view(); every key press goes to Python.
//
// "mode" and "layout_editor" pages are the gauge dash itself (DashView,
// drawn by DashWindow underneath); for those this view draws only what goes
// over the dash (the editor bar, dialogs, the toast).
Item {
    id: root

    readonly property var state: (typeof menu !== "undefined" && menu) ? menu.state : null
    readonly property var base: state && state.base ? state.base : null
    readonly property var overlay: state && state.overlay ? state.overlay : null
    readonly property string baseKind: base ? base.kind : ""
    readonly property bool overDash: baseKind === "mode" || baseKind === "layout_editor"
    readonly property string homeAlarm: baseKind === "home" && base.status ? (base.status.alarm || "") : ""

    function pageFile(kind) {
        switch (kind) {
        case "": return ""
        case "mode": return ""
        case "home": return "pages/HomePage.qml"
        case "menu": return "pages/MenuPage.qml"
        case "list": return "pages/ListPage.qml"
        case "text": return "pages/TextEntryPage.qml"
        case "value_edit": return "pages/ValuePage.qml"
        case "track_detail": return "pages/TrackPage.qml"
        case "track_record": return "pages/RecordPage.qml"
        case "gate_editor": return "pages/GateEditorPage.qml"
        case "layout_editor": return "pages/LayoutEditorBar.qml"
        default: return "pages/UnknownPage.qml"
        }
    }

    // ── a normal page: header, content, key hints ────────────────────────
    Rectangle {
        anchors.fill: parent
        color: Theme.asphalt
        visible: root.base !== null && !root.overDash
    }

    Header {
        id: header
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        visible: root.base !== null && !root.overDash && root.homeAlarm === ""
        crumbs: root.state && root.state.crumbs ? root.state.crumbs : []
    }

    // On the main menu an active alarm takes the header's place, drawn like
    // the alarm badges on the dash (DashView.qml, alarmBadgeStrip).
    Rectangle {
        anchors.fill: header
        anchors.margins: 4
        visible: root.homeAlarm !== ""
        radius: height / 2
        color: "#1a0505"
        border.color: "#E74C3C"
        border.width: 2
        Text {
            anchors.centerIn: parent
            text: "⚠ Alarm: " + root.homeAlarm
            color: "#E74C3C"
            font.pixelSize: 20
            font.bold: true
        }
    }

    Loader {
        id: pageLoader
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: root.overDash ? parent.top : header.bottom
        anchors.bottom: root.overDash ? parent.bottom : hints.top
        source: root.pageFile(root.baseKind)
        onLoaded: item.page = Qt.binding(function () { return root.base })
    }

    HintBar {
        id: hints
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        visible: root.base !== null && !root.overDash
        text: root.base && root.base.hint ? root.base.hint : ""
    }

    // ── a dialog over whatever is below (a page or the dash) ─────────────
    Loader {
        id: dialogLoader
        anchors.fill: parent
        z: 50
        source: !root.overlay ? ""
              : root.overlay.kind === "confirm" ? "components/ConfirmDialog.qml"
              : "components/MessageDialog.qml"
        onLoaded: item.page = Qt.binding(function () { return root.overlay })
    }

    Toast {
        z: 60
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        anchors.bottomMargin: root.overDash ? 24 : 26 + 18
        toast: root.state ? root.state.toast : null
    }
}
