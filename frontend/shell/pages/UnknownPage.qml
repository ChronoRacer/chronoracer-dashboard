import QtQuick 6.8
import console 1.0

// A page kind this QML doesn't know yet — says so instead of a blank screen.
Item {
    property var page: null
    Text {
        anchors.centerIn: parent
        text: "Ten ekran nie jest jeszcze gotowy (" + (parent.page ? parent.page.kind : "") + ")"
        font.family: Theme.fontText
        font.pixelSize: 20
        color: Theme.slateHi
    }
}
