import QtQuick 6.8
import menu 1.0
import dash 1.0
import "components"

// The one window. The app menu (`menu`, backend/menu/) decides what is on
// screen: the main menu and its pages (MenuView), or — in a drive, a race
// or the layout editor — the gauge dash (DashView) with the menu's
// strips and dialogs over it. In a race the race strip takes the top 52 px
// and the dash gets the rest; in the layout editor the key hints take the
// bottom 26 px. In a drive or a race the operator's messages that are not on
// the whole screen take a 44 px strip above the dash (OperatorStrip).
Window {
    id: root
    // Python assigns screen and calls showFullScreen() — do NOT auto-show here.
    visible: false
    flags: Qt.FramelessWindowHint
    width: panelWidth
    height: panelHeight
    title: "Racing Dashboard"
    color: "#09090e"

    // Everything is laid out for the car's panel.
    readonly property int panelWidth: 1280
    readonly property int panelHeight: 400

    readonly property var base: (typeof menu !== "undefined" && menu && menu.state) ? menu.state.base : null
    readonly property string kind: base ? base.kind : ""
    readonly property bool race: kind === "mode" && base.mode === "race"
    readonly property bool editor: kind === "layout_editor"
    readonly property bool driving: kind === "mode"
    // The operator's flags and messages; the render tools run without them.
    readonly property var operatorMsgs: (typeof operatorMessages !== "undefined") ? operatorMessages : null

    // The panel's picture. In the car the window is the panel, so the scale is 1.
    // In a window of any other size (a laptop's screen) the same picture is
    // scaled evenly to fit, centred, with the window's colour around it; what
    // slides in from outside the panel stays cut off at its edge.
    Item {
        id: stage
        objectName: "stage"
        width: root.panelWidth
        height: root.panelHeight
        x: (root.width - width) / 2          // not anchors: the window's size is known before it is shown
        y: (root.height - height) / 2
        scale: Math.min(root.width / width, root.height / height)
        clip: true

        DashView {
            id: dashView   // not `dash`: that name is the DashViewModel context property, and an id would shadow it
            objectName: "dashView"
            x: 0
            y: (root.race ? strip.height : 0) + (opStrip.visible ? opStrip.height : 0)
            width: parent.width
            height: parent.height - y - (root.editor ? 26 : 0)
            visible: root.kind === "mode" || root.editor
            showOperatorMessages: root.driving
        }

        OperatorStrip {
            id: opStrip    // not `operatorMessages`: that is the context property
            x: 0
            y: root.race ? strip.height : 0
            width: parent.width
            messages: root.operatorMsgs ? root.operatorMsgs.strip : []
            visible: root.driving && count > 0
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
}
