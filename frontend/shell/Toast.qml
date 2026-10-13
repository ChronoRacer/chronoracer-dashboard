import QtQuick 6.8
import console 1.0

// A short message ("Zapisano tor: Tor Poznań") — Python decides when it
// appears and when it is gone (backend/shell/navigator.py, 2.5 s).
Rectangle {
    id: root
    property var toast: null
    readonly property string level: toast ? toast.level : "info"

    visible: toast !== null && toast !== undefined
    width: label.implicitWidth + 48
    height: 44
    radius: 22
    color: Theme.panel2
    border.width: 2
    border.color: level === "ok" ? Theme.fresh : level === "error" ? Theme.redline : Theme.ruleHi

    Text {
        id: label
        anchors.centerIn: parent
        text: root.toast ? root.toast.text : ""
        font.family: Theme.fontText
        font.pixelSize: 18
        color: Theme.bone
    }
}
