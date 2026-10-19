import QtQuick 6.8
import console 1.0

// Stand-in body for every view slot (y 44, h 334) until Task 3+ fill in the
// real Overview/Pit/Stint/Stop/Diag QML — Console.qml's view Loader points
// every `dashboard.currentView` at this component in this task, passing the
// view's display name in.
Rectangle {
    id: root
    property string name: ""
    color: Theme.panel
    Text {
        anchors.centerIn: parent
        text: root.name
        font.family: Theme.fontText
        font.pixelSize: 40
        color: Theme.bone
    }
}
