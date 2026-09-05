import QtQuick 6.8

Window {
    id: root
    // Python assigns screen and calls showFullScreen() — do NOT auto-show here.
    visible: false
    flags: Qt.FramelessWindowHint
    width: 1280
    height: 400
    title: "Racing Dashboard"
    color: "#09090e"

    DashContent {
        anchors.fill: parent
    }
}
