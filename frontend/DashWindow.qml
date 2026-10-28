import QtQuick 6.8
import menu 1.0
import dash 1.0
import "components"

// The one window. The app menu (`menu`, backend/menu/) decides what is on
// screen: the main menu and its pages (MenuView), or — in a drive, a race
// or the layout editor — the gauge dash (DashView) with the menu's
// strips and dialogs over it. In a race the race strip takes the top 52 px
// and the dash gets the rest; in the layout editor the key hints take the
// bottom 26 px.
Window {
    id: root
    // Python assigns screen and calls showFullScreen() — do NOT auto-show here.
    visible: false
    flags: Qt.FramelessWindowHint
    width: 1280
    height: 400
    title: "Racing Dashboard"
    color: "#09090e"

    readonly property var base: (typeof menu !== "undefined" && menu && menu.state) ? menu.state.base : null
    readonly property string kind: base ? base.kind : ""
    readonly property bool race: kind === "mode" && base.mode === "race"
    readonly property bool editor: kind === "layout_editor"

    DashView {
        id: dashView   // not `dash`: that name is the DashViewModel context property, and an id would shadow it
        x: 0
        y: root.race ? strip.height : 0
        width: parent.width
        height: parent.height - y - (root.editor ? 26 : 0)
        visible: root.kind === "mode" || root.editor
    }

    RaceStrip {
        id: strip
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        visible: root.race
    }

    MenuView {
        anchors.fill: parent
    }

    // Tryb nocny (Ustawienia): the whole screen dimmed, menu and dash alike.
    // Under the splash, over everything else; the panel's own backlight is
    // not controllable from here.
    Rectangle {
        objectName: "nightDim"
        anchors.fill: parent
        z: 50000
        color: "black"
        opacity: (typeof dash !== "undefined" && dash && dash.nightMode) ? 0.55 : 0
        Behavior on opacity { NumberAnimation { duration: 300 } }
    }

    SplashScreen {
        objectName: "splash"
        anchors.fill: parent
        z: 100000
    }
}
