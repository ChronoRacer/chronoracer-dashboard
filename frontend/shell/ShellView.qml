import QtQuick 6.8
import console 1.0
import shell 1.0

// The app shell on screen: draws the page Python has on top of the screen
// stack (`shell.state`, backend/shell/navigator.py snapshot()), a dialog over
// it, and the toast. Pages are dumb — they only render the dict their screen
// returns from view(); every key press goes to Python.
//
// "mode" and "layout_editor" pages are the gauge dash itself (DashContent,
// drawn by DashWindow underneath); for those this view draws only what goes
// over the dash (the editor bar, dialogs, the toast).
Item {
    id: root

    readonly property var state: (typeof shell !== "undefined" && shell) ? shell.state : null
    readonly property var base: state && state.base ? state.base : null
    readonly property var overlay: state && state.overlay ? state.overlay : null
    readonly property string baseKind: base ? base.kind : ""
    readonly property bool overDash: baseKind === "mode" || baseKind === "layout_editor"

    function pageFile(kind) {
        switch (kind) {
        case "": return ""
        case "mode": return ""
        case "home": return "pages/HomePage.qml"
        case "menu": return "pages/MenuPage.qml"
        case "list": return "pages/ListPage.qml"
        case "text": return "pages/TextPage.qml"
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
        visible: root.base !== null && !root.overDash
        crumbs: root.state && root.state.crumbs ? root.state.crumbs : []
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
              : root.overlay.kind === "confirm" ? "dialogs/ConfirmDialog.qml"
              : "dialogs/MessageDialog.qml"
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
