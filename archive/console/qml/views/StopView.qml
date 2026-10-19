import QtQuick 6.8
import console 1.0

// Zjazd — the only view meant to be read from outside the car (mechanic/
// crew standing at the open window), so the pit-stop clock is huge and the
// checklist short and tickable. Enters automatically (main.py's
// StopDetector, see backend/stopdetect.py); Cancel manually ends the stop.
// See task-11-brief.md Interfaces, spec R38,
// docs/design/console-mockup.html `<!-- ══ ZJAZD -->`.
Item {
    id: root
    // Console.qml's viewLoader Binding sets `item.name` on every view root
    // (see PlaceholderView.qml) — accepted no-op here, same as OverviewView.
    property string name: ""

    readonly property var checklist: dashboard.stopChecklist
    property int cursor: 0
    onChecklistChanged: root.cursor = Math.max(0, Math.min(root.cursor, root.checklist.length - 1))

    function fmtMMSS(totalSecs) {
        var s = Math.max(0, Math.round(totalSecs))
        var m = Math.floor(s / 60)
        var r = s % 60
        return m + ":" + (r < 10 ? "0" + r : String(r))
    }

    // OK odhacza pozycję pod kursorem (dashboard.inbox_mark_done); Up/Down
    // move the cursor. Cancel ("kończy postój") is handled in Python
    // (main.py handle_button, LEVEL_NORMAL) since it needs set_view, exactly
    // like every other Console-level navigation button.
    Connections {
        target: dashboard
        function onButtonPressed(btn) {
            if (btn === "Up") {
                root.cursor = Math.max(0, root.cursor - 1)
            } else if (btn === "Down") {
                root.cursor = Math.min(Math.max(0, root.checklist.length - 1), root.cursor + 1)
            } else if (btn === "OK") {
                var item = root.checklist[root.cursor]
                if (item) dashboard.inbox_mark_done(item.id)
            }
        }
    }

    // ── left / right split (mockup `.pit`: grid-template-columns 1.1fr 1px 1fr) ──
    Item {
        id: leftCol
        anchors.left: parent.left
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        width: Math.round((parent.width - 1) * 1.1 / 2.1)

        Column {
            anchors.left: parent.left; anchors.leftMargin: 26
            anchors.right: parent.right; anchors.rightMargin: 26
            anchors.verticalCenter: parent.verticalCenter
            spacing: 7

            Text {
                text: "czas postoju"
                font.family: Theme.fontText
                font.pixelSize: 16
                color: Theme.slateHi
            }
            Text {
                text: root.fmtMMSS(dashboard.pitStopSecs)
                font.family: Theme.fontDigitsBold
                font.pixelSize: 118
                lineHeightMode: Text.ProportionalHeight
                lineHeight: 0.86
                color: dashboard.pitStopSecs > admin.pitTargetSecs ? Theme.amber : Theme.bone
            }
            Row {
                spacing: 14
                Text {
                    text: "cel " + root.fmtMMSS(admin.pitTargetSecs)
                    font.family: Theme.fontText
                    font.pixelSize: 16
                    color: Theme.slateHi
                }
                Text {
                    text: "zapas " + Math.round(admin.pitTargetSecs - dashboard.pitStopSecs) + " s"
                    font.family: Theme.fontDigits
                    font.pixelSize: 25
                    color: Theme.slateHi
                }
            }
        }
    }

    Rectangle {
        anchors.left: leftCol.right
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        width: 1
        color: Theme.rule
    }

    Item {
        id: rightCol
        anchors.left: leftCol.right
        anchors.leftMargin: 1
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.bottom: parent.bottom

        Column {
            anchors.left: parent.left; anchors.leftMargin: 26
            anchors.right: parent.right; anchors.rightMargin: 26
            anchors.verticalCenter: parent.verticalCenter
            spacing: 13

            Text {
                text: "boks zamówił"
                font.family: Theme.fontText
                font.pixelSize: 16
                color: Theme.slateHi
            }

            Repeater {
                model: root.checklist
                // An Item (not Row) so the text can be width-bound to the
                // column and elided — pit-wall message text is free-form,
                // unlike the mockup's short fixed examples (fix round 1).
                delegate: Item {
                    id: checkRow
                    required property var modelData
                    required property int index
                    width: parent ? parent.width : 0
                    height: box.height

                    Rectangle {
                        id: box
                        width: 21; height: 21
                        anchors.left: parent.left
                        anchors.verticalCenter: parent.verticalCenter
                        color: checkRow.modelData.done ? Theme.fresh : "transparent"
                        border.width: 2
                        border.color: checkRow.modelData.done ? Theme.fresh
                                      : (checkRow.index === root.cursor ? Theme.amber : Theme.slate)
                    }
                    Text {
                        text: checkRow.modelData.text
                        font.family: Theme.fontText
                        font.pixelSize: 23
                        color: checkRow.modelData.done ? Theme.slateHi : Theme.bone
                        anchors.left: box.right; anchors.leftMargin: 14
                        anchors.right: parent.right
                        anchors.verticalCenter: parent.verticalCenter
                        elide: Text.ElideRight
                    }
                }
            }
        }
    }
}
