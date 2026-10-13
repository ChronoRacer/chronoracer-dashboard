import QtQuick 6.8
import console 1.0

// Bottom nav rail (y 378, h 22 — Theme.rail). Left: five section tabs, the
// active one bone + underlined. Right: a per-view button hint set by the
// currently loaded view. See docs/design/console-mockup.html,
// `<!-- ══ 3. SLOT GRID` section, `.rail`.
Item {
    id: rail
    height: Theme.rail
    visible: dashboard.dashboardLevel <= 3

    property string hint: "◀ ▶ widok · OK szczegóły · Menu"

    readonly property var tabLabels: ["Przegląd", "Boks", "Stint", "Zjazd", "Diagnostyka"]
    readonly property var tabViews: ["overview", "pit", "stint", "stop", "diag"]

    Row {
        anchors.left: parent.left; anchors.leftMargin: 20
        anchors.verticalCenter: parent.verticalCenter
        spacing: 24

        Repeater {
            model: rail.tabLabels
            delegate: Item {
                id: tab
                required property int index
                required property string modelData
                readonly property bool active: dashboard.currentView === rail.tabViews[index]
                width: label.implicitWidth
                height: label.implicitHeight + 5

                Text {
                    id: label
                    text: tab.modelData
                    font.family: Theme.fontText
                    font.pixelSize: 12
                    color: tab.active ? Theme.bone : Theme.slate
                }
                Rectangle {
                    visible: tab.active
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    height: 2
                    color: Theme.bone
                }
            }
        }
    }

    Text {
        text: rail.hint
        font.family: Theme.fontText
        font.pixelSize: 11
        color: "#4A5762"
        anchors.right: parent.right; anchors.rightMargin: 20
        anchors.verticalCenter: parent.verticalCenter
    }
}
