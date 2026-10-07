import QtQuick 6.8
import console 1.0

// Over the gauge dash while a layout is being edited (Ustawienia › Układy):
// a bar along the bottom that says which layout and what the keys do now —
// the dash above shows the slot/module menus themselves.
Item {
    id: root
    property var page: null

    Rectangle {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: 26
        color: Theme.panel2

        Rectangle {
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right
            height: 2
            color: Theme.amber
        }
        Text {
            anchors.left: parent.left
            anchors.leftMargin: 14
            anchors.verticalCenter: parent.verticalCenter
            text: "Edycja układu: " + (root.page ? root.page.layout : "")
            font.family: Theme.fontTextMedium
            font.pixelSize: 14
            color: Theme.bone
        }
        Text {
            anchors.right: parent.right
            anchors.rightMargin: 14
            anchors.verticalCenter: parent.verticalCenter
            text: root.page ? root.page.hint : ""
            font.family: Theme.fontText
            font.pixelSize: 13
            color: Theme.slateHi
        }
    }
}
