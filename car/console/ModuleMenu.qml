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
    // Which hint line to show (fix round 2) — set by the module:
    // "channel" (single-config: browsing the one channel's candidates),
    // "cells" (multi/pair top level: choosing which cell/channel), "pick"
    // (multi/pair second level: browsing candidates for one cell/channel).
    property string mode: "channel"

    signal picked(string key)

    function moveCursor(d) {
        if (keys.length === 0) return
        cursor = (cursor + d + keys.length) % keys.length
        picked(keys[cursor].key)
    }

    function _hintText() {
        if (root.mode === "cells") return "▲ ▼ komórka · ◀ ▶ styl · OK wybierz kanał · Cancel zapisz"
        if (root.mode === "pick") return "▲ ▼ kanał · OK zatwierdź · Cancel wróć"
        return "▲ ▼ kanał · ◀ ▶ styl · OK zatwierdź"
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

    // Footer gets a *reserved*, fixed (34px, never grows — see fix round 2
    // note below) height block anchored to the bottom first; `listArea`
    // below anchors *up to* its top. Both the style line ("styl N/M") and
    // the scroll indicator ("▼ więcej") sit on the *same* top row of this
    // block (left/right, independently visible) rather than stacking a 3rd
    // line — keeping the footer's height a constant is what lets
    // `_visibleRows` below be computed without a circular binding (a
    // "grow when there's more" footer would depend on `_hasMore`, which
    // depends on `_visibleRows`, which depends on the footer's own height).
    Item {
        id: footer
        height: 34
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom

        Text {
            visible: root._hasMore
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.leftMargin: 8
            text: "▼ więcej"
            font.family: Theme.fontText
            font.pixelSize: 10
            color: Theme.slate
        }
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
            text: root._hintText()
            font.family: Theme.fontText
            font.pixelSize: 11
            color: Theme.slate
        }
    }

    // `listArea` claims exactly the space between the rule and the (fixed-
    // height) footer via normal anchoring — a perfectly ordinary,
    // non-circular binding, since footer.height above never depends on
    // anything computed from this area. `list` itself is then sized to a
    // *whole* multiple of `_rowH` (never `listArea.height` directly, which
    // may leave a few leftover px) so it only ever shows complete rows —
    // fix round 2: 7 rows × 38px didn't fit the ~257px available, clipping
    // the 7th row's bottom; 36px rows fit exactly 7 in that same space, and
    // for a longer candidate list `_visibleRows` naturally caps to however
    // many whole rows *do* fit, with "▼ więcej" (above) and
    // positionViewAtIndex (below) covering the rest.
    Item {
        id: listArea
        anchors.top: rule.bottom
        anchors.topMargin: 8
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: footer.top

        readonly property int _rowH: 36
        readonly property int _visibleRows: Math.max(1, Math.floor(height / _rowH))

        ListView {
            id: list
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.leftMargin: 2
            anchors.rightMargin: 2
            height: listArea._visibleRows * listArea._rowH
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
                height: listArea._rowH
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

    readonly property bool _hasMore: root.keys.length > listArea._visibleRows
}
