import QtQuick 6.8
import console 1.0
import "menuGlue.js" as MenuGlue

// Generic module-menu overlay: lives inside every SlotHost (the slot's own
// 416×334 frame) while `dashboard.gaugeMenuActive[sectionIndex]` is true.
// The currently-loaded module (whichever configKind) drives it entirely
// through plain property assignment — this component owns no navigation
// logic of its own. Buttons stay the module's job (it asks
// `dashboard.menu_action()` what each press means, backend/commands.py), so
// nothing here can ever double-handle a press — the rule Task 8 established
// for ◀ ▶ and which now covers every button.
//
// Three levels (USER RULING 2026-09-08, task-8-followup-brief.md):
//
//   1 STYL     — the module stays *visible underneath*, shrunk by SlotHost
//                into the space above this band, and ◀ ▶ change its style
//                live: picking a style means watching the module change,
//                not reading a list of names. Only the band at the bottom
//                belongs to the menu.
//   2 POZYCJA  — full-slot card: the module's positions (komórka 1..N,
//                czujnik A/B, one channel, plus Nadzór's "okno" row), each
//                showing the channel currently assigned to it.
//   3 KANAŁ    — full-slot card: the sensor candidates for one position.
//
// `keys`: the rows of the level on screen, in caller-chosen display order
// (dead/stale entries last — R11). `{key, name, unit}` resolves its value
// text from SensorFeed (level 3); `{name, value}` carries its own text
// (levels 1 and 2 — a style's description, a position's assigned channel,
// Nadzór's 5/20/60 window row). See docs/design/console-mockup.html
// `<!-- ══ 5. CONFIG FLOW -->` for the level-2/3 card.
Item {
    id: root

    property string title: ""
    property var keys: []      // [{key, name, unit}] or [{name, value}]
    property int cursor: 0
    property int style: 1
    property int styleCount: 1
    // Which of the three levels is on screen, and which level this module's
    // menu *opens* on (2 when styleCount is 1 — there is no style to pick,
    // so level 1 is skipped entirely). `hasPositions` is false only for
    // Opony/Wyścig, whose channels are fixed: their menu has nothing below
    // the first level, so it says so instead of showing an empty list.
    property int level: 2
    property int firstLevel: 2
    property bool hasPositions: true
    // Level 2 only: the row under the cursor is a value row OK cycles in
    // place (Nadzór's "okno" — 5/20/60 min), not a channel row OK opens
    // level 3 for. The hint has to follow the *row*, not just the level:
    // "OK wybierz kanał" over the okno row would have a driver aiming at
    // the channel change the trace window instead, with no undo short of
    // two more presses.
    property bool cursorCycles: false

    // How much of the slot the style band claims at level 1 — SlotHost
    // reads this to work out how far to shrink the live module above it.
    readonly property int styleBandHeight: 118

    function moveCursor(d) {
        if (keys.length === 0) return
        cursor = (cursor + d + keys.length) % keys.length
    }

    // The one place the menu's keymap line is written. Everything that
    // shows it reads *this string*: the card's own footer below, the rail at
    // the edge of the screen (via dashboard.gaugeMenuHint) and the pit-wall
    // mirror (via the report_ui payload's `hint` field, menuGlue.showLevel).
    // It cannot be re-derived from the level alone — it depends on the row
    // under the cursor (`cursorCycles`) and on whether this level is the
    // first one shown (Cancel saves there, steps back anywhere above) — so
    // anyone recomputing it from the numbers gets it wrong, which is
    // exactly how the rail and the mirror have each drifted once already.
    readonly property string hintText:
        root._hintFor(root.level, root.firstLevel, root.hasPositions, root.cursorCycles)

    // Arguments rather than direct property reads so the binding above
    // declares every dependency in one visible place.
    function _hintFor(level, firstLevel, hasPositions, cursorCycles) {
        if (level === 1) return "◀ ▶ styl · OK zatwierdź"
        if (level === 3) return "▲ ▼ kanał · OK zatwierdź · Cancel wróć"
        if (!hasPositions) return "OK · Cancel — zapisz"
        // The brief's literal level-2 hint ends "Cancel zapisz", which is
        // only true when level 2 is the first level shown (styleCount 1).
        // With a style level above it Cancel steps back there instead, so
        // the hint says so rather than promising a save that isn't
        // happening on this press.
        return "▲ ▼ pozycja · OK " + (cursorCycles ? "zmień okno" : "wybierz kanał")
               + " · Cancel " + (level <= firstLevel ? "zapisz" : "wróć")
    }

    // ── Level 1: style band ─────────────────────────────────────────────
    // No full-slot background here on purpose: everything above the band is
    // the real module, live, in the style ◀ ▶ currently selects.
    Item {
        id: styleBand
        visible: root.level === 1
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: root.styleBandHeight

        Rectangle {
            anchors.fill: parent
            color: Theme.panel2
        }
        Rectangle {
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right
            height: 1
            color: Theme.ruleHi
        }

        Text {
            id: bandTitle
            anchors.top: parent.top
            anchors.topMargin: 8
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.leftMargin: 10
            anchors.rightMargin: 10
            text: root.title
            font.family: Theme.fontText
            font.pixelSize: 13
            color: Theme.slate
            elide: Text.ElideRight
        }

        Row {
            id: chips
            anchors.top: bandTitle.bottom
            anchors.topMargin: 6
            anchors.left: parent.left
            anchors.leftMargin: 10
            spacing: 8

            Repeater {
                model: root.keys
                delegate: Rectangle {
                    required property int index
                    required property var modelData
                    height: 30
                    width: chipLabel.implicitWidth + 24
                    radius: 4
                    color: index === root.cursor ? Theme.amber : "transparent"
                    border.width: index === root.cursor ? 0 : 1
                    border.color: Theme.rule
                    Text {
                        id: chipLabel
                        anchors.centerIn: parent
                        text: modelData.name
                        font.family: Theme.fontText
                        font.pixelSize: 15
                        color: index === root.cursor ? Theme.asphalt : Theme.slateHi
                    }
                }
            }
        }

        // Short description of the style under the cursor — the one thing
        // the shrunken preview above can't say for itself.
        Text {
            anchors.top: chips.bottom
            anchors.topMargin: 8
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.leftMargin: 10
            anchors.rightMargin: 10
            text: (root.keys.length && root.cursor < root.keys.length)
                  ? (root.keys[root.cursor].value || "") : ""
            font.family: Theme.fontText
            font.pixelSize: 12
            color: Theme.slate
            elide: Text.ElideRight
        }

        Text {
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 6
            anchors.horizontalCenter: parent.horizontalCenter
            text: root.hintText
            font.family: Theme.fontText
            font.pixelSize: 11
            color: Theme.slate
        }
    }

    // ── Levels 2 and 3: the full-slot list card ─────────────────────────
    Item {
        id: listCard
        visible: root.level !== 1
        anchors.fill: parent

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

        // Footer gets a *reserved*, fixed (34px, never grows — see the note
        // below) height block anchored to the bottom first; `listArea`
        // below anchors *up to* its top. Both the style line ("styl N/M")
        // and the scroll indicator ("▼ więcej") sit on the *same* top row
        // of this block (left/right, independently visible) rather than
        // stacking a 3rd line — keeping the footer's height a constant is
        // what lets `_visibleRows` below be computed without a circular
        // binding (a "grow when there's more" footer would depend on
        // `_hasMore`, which depends on `_visibleRows`, which depends on the
        // footer's own height).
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
                text: root.hintText
                font.family: Theme.fontText
                font.pixelSize: 11
                color: Theme.slate
            }
        }

        // `listArea` claims exactly the space between the rule and the
        // (fixed-height) footer via normal anchoring — a perfectly
        // ordinary, non-circular binding, since footer.height above never
        // depends on anything computed from this area. `list` itself is
        // then sized to a *whole* multiple of `_rowH` (never
        // `listArea.height` directly, which may leave a few leftover px) so
        // it only ever shows complete rows — 7 rows × 38px didn't fit the
        // ~257px available and clipped the 7th row's bottom; 36px rows fit
        // exactly 7 in that same space, and for a longer candidate list
        // `_visibleRows` naturally caps to however many whole rows *do*
        // fit, with "▼ więcej" (above) and positionViewAtIndex (below)
        // covering the rest.
        Item {
            id: listArea
            anchors.top: rule.bottom
            anchors.topMargin: 8
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: footer.top

            readonly property int _rowH: 36
            readonly property int _visibleRows: Math.max(1, Math.floor(height / _rowH))

            // Opony/Wyścig: fixed channels, nothing to assign. Their menu
            // exists only so every module answers OK the same way — it says
            // what it is instead of showing an empty list.
            Text {
                visible: root.keys.length === 0
                anchors.centerIn: parent
                text: "brak ustawień do zmiany"
                font.family: Theme.fontText
                font.pixelSize: 15
                color: Theme.slate
            }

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
                        // A channel name (level 2) can be long enough to
                        // run under the row's own name; cap it at half the
                        // row and let the name keep the rest.
                        width: Math.min(implicitWidth, list.width * 0.5)
                        horizontalAlignment: Text.AlignRight
                        elide: Text.ElideRight
                        text: MenuGlue.entryValueText(SensorFeed, row.modelData)
                        // A level-2 row's value is the *name* of the
                        // channel assigned to that position, not a reading
                        // — text, not digits.
                        font.family: root.level === 2 ? Theme.fontText : Theme.fontDigits
                        font.pixelSize: 17
                        opacity: MenuGlue.entryDead(SensorFeed, row.modelData) ? 0.42 : 1
                        color: index === root.cursor ? Qt.rgba(10 / 255, 14 / 255, 20 / 255, .66) : Theme.slate
                    }
                }
            }
        }
    }

    readonly property bool _hasMore: root.keys.length > listArea._visibleRows
}
