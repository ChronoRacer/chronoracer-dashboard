import QtQuick 6.8
import console 1.0

// Yes/no over the page below ("Zakończyć jazdę?"). "Nie" is preselected;
// Python moves the choice and acts on OK.
Item {
    id: root
    property var page: null
    readonly property var options: page ? page.options : []

    Rectangle {
        anchors.fill: parent
        color: Theme.asphalt
        opacity: 0.78
    }

    Rectangle {
        anchors.centerIn: parent
        width: 620
        height: 230
        radius: 8
        color: Theme.panel2
        border.width: 1
        border.color: Theme.ruleHi

        Column {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: 26
            spacing: 10
            Text {
                text: root.page ? root.page.title : ""
                font.family: Theme.fontTextMedium
                font.pixelSize: 27
                color: Theme.bone
            }
            Text {
                width: parent.width
                text: root.page ? root.page.message : ""
                wrapMode: Text.WordWrap
                font.family: Theme.fontText
                font.pixelSize: 18
                color: Theme.slateHi
            }
        }

        Row {
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            anchors.margins: 24
            spacing: 14
            Repeater {
                model: root.options
                Rectangle {
                    required property int index
                    required property string modelData
                    readonly property bool selected: root.page && index === root.page.index
                    width: 170
                    height: 52
                    radius: 6
                    color: selected ? Theme.amber : Theme.panel
                    border.width: selected ? 0 : 1
                    border.color: Theme.rule
                    Text {
                        anchors.centerIn: parent
                        text: modelData
                        font.family: Theme.fontTextMedium
                        font.pixelSize: 21
                        color: parent.selected ? Theme.asphalt : Theme.bone
                    }
                }
            }
        }
    }
}
