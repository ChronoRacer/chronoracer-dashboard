pragma ComponentBehavior: Bound
import QtQuick 6.8
import console 1.0

// Boks — the pit-wall message stays on screen (large) until the driver
// marks it done; a short scrollable history sits below. See
// task-10-brief.md Interfaces, spec R36,
// docs/design/console-mockup.html `<!-- ══ 2. BOKS VIEW -->`.
Item {
    id: root
    property string name: ""

    // "now" = the newest incoming (non-outgoing) message, whether it has
    // been marked done or not — literally `dashboard.inbox.find(incoming
    // && !done)` (task-10-brief.md Interfaces) while it's still pending;
    // once OK marks it done it keeps being displayed (dimmed, no amber
    // edge — "krawędź znika po done") until a genuinely newer incoming
    // message supersedes it, matching the mockup's own note that the
    // message "zostaje" (stays) after the takeover fades. `inbox` is
    // already newest-first (backend/inbox.py `items()`), so the first
    // non-outgoing entry is exactly that.
    readonly property var now: {
        var list = dashboard.inbox
        for (var i = 0; i < list.length; i++) {
            if (!list[i].outgoing) return list[i]
        }
        return null
    }
    // Everything else in the inbox, newest-first, minus the `now` entry —
    // "4 kolejne wpisy" (task-10-brief.md), windowed 4-at-a-time below.
    readonly property var history: {
        var list = dashboard.inbox
        var out = []
        for (var i = 0; i < list.length; i++) {
            if (!root.now || list[i].id !== root.now.id) out.push(list[i])
        }
        return out
    }
    property int historyScroll: 0
    readonly property int historyRows: 4
    // How many whole history rows actually fit below the "now" block — see
    // `histArea.fitRows` below; never more than `historyRows` (4), but fewer
    // when a tall (e.g. two-line) "now" message leaves less room (review
    // fix round 1 — a fixed 4-row window used to overflow past the view's
    // own bottom edge into Rail regardless of how much room was left).
    readonly property var visibleHistory: root.history.slice(root.historyScroll, root.historyScroll + histArea.fitRows)

    function fmtHM(ts) {
        if (ts === null || ts === undefined) return ""
        var d = new Date(ts * 1000)
        var h = d.getUTCHours()
        var m = d.getUTCMinutes()
        return (h < 10 ? "0" + h : String(h)) + ":" + (m < 10 ? "0" + m : String(m))
    }
    // Named distinctly from the `Text { id: metaLine }` it feeds (review fix
    // round 1 — a same-named `metaText` function *and* id shadowed each
    // other, an accident waiting to bite the first time either changed).
    function formatMeta(entry) {
        var t = root.fmtHM(entry.ts)
        return entry.acked ? (t + " · potwierdzone o " + root.fmtHM(entry.ackedTs)) : (t + " · niepotwierdzone")
    }

    // Up/Down scroll the history window, OK marks `now` done — only while
    // this view actually owns the buttons (dashboardLevel === 1 &&
    // currentView === "pit", task-10-brief.md Interfaces).
    Connections {
        target: dashboard
        function onButtonPressed(btn) {
            if (dashboard.dashboardLevel !== 1 || dashboard.currentView !== "pit") return
            if (btn === "Up") {
                root.historyScroll = Math.max(0, root.historyScroll - 1)
            } else if (btn === "Down") {
                root.historyScroll = Math.min(Math.max(0, root.history.length - histArea.fitRows), root.historyScroll + 1)
            } else if (btn === "OK") {
                if (root.now) dashboard.inbox_mark_done(root.now.id)
            }
        }
    }

    Column {
        anchors.fill: parent

        // ── "now" block — mockup `.boks .now` ──
        Item {
            id: nowBlock
            width: parent.width
            height: 20 + nowText.implicitHeight + 12 + metaLine.implicitHeight + 16
            visible: root.now !== null

            Rectangle {
                id: edge
                visible: root.now !== null && !root.now.done
                x: 0; y: 0
                width: 7
                height: parent.height
                color: Theme.amber
            }
            Column {
                anchors.left: parent.left; anchors.leftMargin: 24 + 7
                anchors.right: parent.right; anchors.rightMargin: 24
                anchors.top: parent.top; anchors.topMargin: 20
                anchors.bottom: parent.bottom; anchors.bottomMargin: 16
                spacing: 12

                Text {
                    id: nowText
                    width: parent.width
                    text: root.now ? root.now.text : ""
                    font.family: Theme.fontTextMedium
                    font.weight: Font.DemiBold
                    font.pixelSize: 52
                    lineHeight: 1.1
                    wrapMode: Text.WordWrap
                    color: (root.now && root.now.done) ? Theme.slateHi : Theme.bone
                }
                Text {
                    id: metaLine
                    text: root.now ? root.formatMeta(root.now) : ""
                    font.family: Theme.fontText
                    font.pixelSize: 14
                    color: Theme.slate
                }
            }
        }

        Rectangle {
            width: parent.width
            height: 1
            color: Theme.ruleHi
        }

        // ── history — mockup `.boks .hist` (padding calc(13*u) vertical,
        // calc(24*u) horizontal; content vertically centred in the
        // remaining space, "justify-content:center") ──
        Item {
            id: histArea
            width: parent.width
            height: Math.max(0, parent.height - nowBlock.height - 1)
            // Defensive: even a correct `fitRows` computation shouldn't be
            // the *only* thing standing between this list and Rail — clip
            // so a future miscalculation (or a "now" block taller than any
            // scenario here exercises) can never bleed past this area's own
            // bottom edge (review fix round 1).
            clip: true

            // Mockup `.boks .hist` padding is calc(13*u) vertical — used
            // here as the *minimum reserve* `fitRows` requires before it
            // will show a given row count (the block's actual rendered
            // margin, once N rows fit, is `(histArea.height - content) / 2`
            // via `verticalCenter` below, not this value directly).
            readonly property real padV: 14
            // Fixed row height, not Math.max(timeText.implicitHeight,
            // msgText.implicitHeight) — Saira's line-height metrics run far
            // taller than the visible ink at these sizes (the same class of
            // bug StintView.qml's ChanRange hit, see task-10-report.md "Fix
            // round 1"), which is exactly why this fixed 4-row list used to
            // land flush against Rail regardless of how tall the "now"
            // block above actually was (review fix round 1 finding: 11px
            // measured clearance at rowH 28/padV 13 — now 15px at rowH
            // 24/padV 14, all four rows still shown for the base scenario).
            // Text isn't clipped by a shorter box, it just centres.
            readonly property real rowH: 24
            readonly property real rowGap: 11
            // How many whole rows actually fit in the padded area — never
            // more than `historyRows` (4), but fewer when the "now" block
            // is tall (e.g. a two-line message) and leaves less room.
            readonly property int fitRows: {
                var avail = histArea.height - 2 * histArea.padV
                if (avail <= 0) return 0
                var n = Math.floor((avail + histArea.rowGap) / (histArea.rowH + histArea.rowGap))
                return Math.max(0, Math.min(root.historyRows, n))
            }

            Column {
                id: histCol
                anchors.left: parent.left; anchors.leftMargin: 24
                anchors.right: parent.right; anchors.rightMargin: 24
                anchors.verticalCenter: parent.verticalCenter
                spacing: histArea.rowGap

                Repeater {
                    model: root.visibleHistory
                    delegate: Item {
                        id: histRow
                        required property var modelData
                        width: histCol.width
                        height: histArea.rowH

                        Text {
                            id: timeText
                            text: root.fmtHM(histRow.modelData.ts)
                            font.family: Theme.fontDigits
                            font.pixelSize: 21
                            color: Theme.slate
                            width: 62
                            anchors.left: parent.left
                            anchors.baseline: msgText.baseline
                        }
                        Text {
                            id: msgText
                            text: histRow.modelData.outgoing ? ("→ wysłane: " + histRow.modelData.text) : histRow.modelData.text
                            font.family: Theme.fontText
                            font.italic: histRow.modelData.outgoing
                            font.pixelSize: 24
                            color: histRow.modelData.outgoing ? Theme.slateHi : Theme.textBody
                            elide: Text.ElideRight
                            anchors.left: timeText.right; anchors.leftMargin: 16
                            anchors.right: parent.right
                            anchors.top: parent.top
                        }
                    }
                }
            }
        }
    }
}
