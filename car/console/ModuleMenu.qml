import QtQuick 6.8
import console 1.0
import "menuGlue.js" as MenuGlue

// Generic module-menu overlay: covers the whole slot (SlotHost's own
// 416×334 frame) while `dashboard.gaugeMenuActive[sectionIndex]` is true.
// One instance lives inside every SlotHost; the currently-loaded module
// (whichever configKind) drives it entirely through plain property
// assignment + moveCursor()/picked — this component owns no navigation
// logic of its own (Left/Right stays the module's job, so this never
// double-handles it — task-8-brief.md carried item 4).
//
// `keys`: candidate channel entries in caller-chosen display order (dead/
// stale entries last — R11), each `{key, name, unit}` (a real SensorFeed
// key) or `{key, name, value}` (a synthetic row — Nadzor's "okno" row).
// See docs/design/console-mockup.html `<!-- ══ 5. CONFIG FLOW -->` second
// screen (`.pcard`/`.ttl`/`.plist`/`.pitem`).
Item {
    id: root

    property string title: ""
    property var keys: []      // [{key, name, unit}] or [{key, name, value}]
    property int cursor: 0
    property int style: 1
    property int styleCount: 1

    signal picked(string key)

    function moveCursor(d) {
        if (keys.length === 0) return
        cursor = (cursor + d + keys.length) % keys.length
        picked(keys[cursor].key)
    }

    Rectangle {
        anchors.fill: parent
        color: Theme.panel2
    }

    Text {
        id: titleText
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.margins: 8
        text: root.title
        font.family: Theme.fontText
        font.pixelSize: 13
        color: Theme.slate
        elide: Text.ElideRight
    }
    Rectangle {
        id: rule
        anchors.top: titleText.bottom
        anchors.topMargin: 4
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.leftMargin: 8
        anchors.rightMargin: 8
        height: 1
        color: Theme.rule
    }

    // Footer (style line + hint) gets a *reserved*, fixed-height block
    // anchored to the bottom first — `list` below anchors *up to* its top,
    // so with 7 rows at 38px each (266px) the list simply clips instead of
    // painting over "styl N/M" the way a plain `parent.bottom`-anchored
    // footer over an independently-sized list did (fix round 1 — the
    // overlap the controller found in the first overview_picker.png).
    Item {
        id: footer
        height: 34
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom

        Text {
            visible: root.styleCount > 1
            anchors.top: parent.top
            anchors.right: parent.right
            anchors.rightMargin: 8
            text: "styl " + root.style + " / " + root.styleCount
            font.family: Theme.fontText
            font.pixelSize: 11
            color: Theme.slate
        }
        Text {
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 6
            anchors.horizontalCenter: parent.horizontalCenter
            text: "▲ ▼ kanał · ◀ ▶ styl · OK zatwierdź"
            font.family: Theme.fontText
            font.pixelSize: 11
            color: Theme.slate
        }
    }

    ListView {
        id: list
        anchors.top: rule.bottom
        anchors.topMargin: 8
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: footer.top
        anchors.leftMargin: 2
        anchors.rightMargin: 2
        clip: true
        interactive: false
        boundsBehavior: Flickable.StopAtBounds
        model: root.keys
        currentIndex: root.cursor
        highlightMoveDuration: 0
        onCurrentIndexChanged: positionViewAtIndex(currentIndex, ListView.Contain)
        delegate: Rectangle {
            id: row
            required property int index
            required property var modelData
            width: list.width
            height: 38
            color: index === root.cursor ? Theme.amber : "transparent"
            Text {
                anchors.left: parent.left
                anchors.leftMargin: 8
                anchors.right: valueText.left
                anchors.rightMargin: 12
                anchors.verticalCenter: parent.verticalCenter
                text: row.modelData.name
                font.family: Theme.fontText
                font.pixelSize: 19
                elide: Text.ElideRight
                opacity: MenuGlue.entryDead(SensorFeed, row.modelData) ? 0.42 : 1
                color: index === root.cursor ? Theme.asphalt : Theme.slateHi
            }
            Text {
                id: valueText
                anchors.right: parent.right
                anchors.rightMargin: 8
                anchors.verticalCenter: parent.verticalCenter
                text: MenuGlue.entryValueText(SensorFeed, row.modelData)
                font.family: Theme.fontDigits
                font.pixelSize: 17
                opacity: MenuGlue.entryDead(SensorFeed, row.modelData) ? 0.42 : 1
                color: index === root.cursor ? Qt.rgba(10 / 255, 14 / 255, 20 / 255, .66) : Theme.slate
            }
        }
    }
}
