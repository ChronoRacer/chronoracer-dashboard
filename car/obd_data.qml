import QtQuick 6.8
import QtQuick.Controls 6.8
import QtQuick.Layouts 6.8

Rectangle {
    property bool selected: false
    width: parent.width
    height: parent.height
    color: "transparent"

    Text {
        text: "OBD"
        color: "white"
        font.pixelSize: parent.width * 0.25
        font.bold: true
        anchors.centerIn: parent
    }
}
