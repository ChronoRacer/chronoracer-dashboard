import QtQuick 6.8
import console 1.0

// A plain menu (Ustawienia, a track's actions…): one row per item, the
// cursor row amber; a greyed item can't be chosen.
Item {
    id: root
    property var page: null
    readonly property var items: page ? page.items : []

    ListView {
        id: list
        anchors.fill: parent
        anchors.margins: 18
        clip: true
        interactive: false
        spacing: 6
        model: root.items
        currentIndex: root.page ? root.page.index : -1
        onCurrentIndexChanged: if (currentIndex >= 0) positionViewAtIndex(currentIndex, ListView.Contain)

        delegate: Rectangle {
            required property int index
            required property var modelData
            readonly property bool selected: root.page && index === root.page.index
            width: list.width
            height: 50
            radius: 4
            color: selected ? Theme.amber : Theme.panel

            Text {
                anchors.left: parent.left
                anchors.leftMargin: 20
                anchors.verticalCenter: parent.verticalCenter
                text: modelData.label
                font.family: Theme.fontTextMedium
                font.pixelSize: 21
                color: parent.selected ? Theme.asphalt : modelData.enabled ? Theme.bone : Theme.slate
            }
            Text {
                anchors.right: parent.right
                anchors.rightMargin: 20
                anchors.verticalCenter: parent.verticalCenter
                text: modelData.detail
                font.family: Theme.fontText
                font.pixelSize: 17
                color: parent.selected ? Qt.rgba(10 / 255, 14 / 255, 20 / 255, 0.7) : Theme.slateHi
            }
        }
    }
}
