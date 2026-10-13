import QtQuick 6.8

// Stand-in for the real settings_menu.qml overlay (which lives outside
// frontend/console/ and needs a real QQmlApplicationEngine + main.py's
// `_set_overlay` to load — neither exists in the render harness). Only
// used by dev/StackingProbe.qml to prove z-stacking; loud/obviously-fake
// on purpose so it's never mistaken for the real overlay in a render.
Rectangle {
    anchors.fill: parent
    color: "#2050C0"
    Text {
        anchors.centerIn: parent
        text: "SETTINGS OVERLAY (dev probe)"
        color: "white"
        font.pixelSize: 28
    }
}
