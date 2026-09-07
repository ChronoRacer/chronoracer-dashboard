import QtQuick 6.8
import console 1.0

// Top verdict strip (y 0, h 44 — Theme.strip). Left: state marker + one-line
// verdict sentence. Right: profile / lap / stint context pairs. See
// docs/design/console-mockup.html, `<!-- ══ 3. SLOT GRID` section, `.strip`.
Item {
    id: strip
    height: Theme.strip

    readonly property string level: dashboard.verdictLevel

    function levelColor(lvl) {
        if (lvl === "alarm") return Theme.redline
        if (lvl === "watch") return Theme.amber
        if (lvl === "call") return Theme.fresh
        return Theme.bone
    }

    function fmtMMSS(totalSecs) {
        var s = Math.max(0, Math.round(totalSecs))
        var m = Math.floor(s / 60)
        var r = s % 60
        return m + ":" + (r < 10 ? "0" + r : String(r))
    }

    // ── left: verdict marker + text ─────────────────────────────────────
    Item {
        id: verdictBlock
        anchors.left: parent.left; anchors.leftMargin: 20
        anchors.right: ctx.left; anchors.rightMargin: 24
        anchors.verticalCenter: parent.verticalCenter
        height: 20

        Rectangle {
            id: mark
            width: 9; height: 20
            visible: strip.level !== "calm"
            color: strip.levelColor(strip.level)
            anchors.left: parent.left
            anchors.verticalCenter: parent.verticalCenter
        }
        Text {
            text: dashboard.verdictText
            font.family: Theme.fontText
            font.pixelSize: 22
            color: strip.levelColor(strip.level)
            elide: Text.ElideRight
            anchors.left: mark.visible ? mark.right : parent.left
            anchors.leftMargin: mark.visible ? 12 : 0
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
        }
    }

    // ── right: context pairs (profil / okr. / stint) ────────────────────
    Row {
        id: ctx
        anchors.right: parent.right; anchors.rightMargin: 20
        anchors.verticalCenter: parent.verticalCenter
        spacing: 18

        Row {
            spacing: 6
            anchors.verticalCenter: parent.verticalCenter
            Text { text: "profil"; font.family: Theme.fontText; font.pixelSize: 14; color: Theme.slate; anchors.verticalCenter: parent.verticalCenter }
            Text { text: dashboard.activeProfileName; font.family: Theme.fontDigitsBold; font.pixelSize: 20; color: Theme.bone; anchors.verticalCenter: parent.verticalCenter }
        }
        Row {
            spacing: 6
            anchors.verticalCenter: parent.verticalCenter
            Text { text: "okr."; font.family: Theme.fontText; font.pixelSize: 14; color: Theme.slate; anchors.verticalCenter: parent.verticalCenter }
            Text { text: dashboard.lapCount; font.family: Theme.fontDigitsBold; font.pixelSize: 20; color: Theme.bone; anchors.verticalCenter: parent.verticalCenter }
        }
        Row {
            spacing: 6
            visible: admin.stintStarted
            anchors.verticalCenter: parent.verticalCenter
            Text { text: "stint"; font.family: Theme.fontText; font.pixelSize: 14; color: Theme.slate; anchors.verticalCenter: parent.verticalCenter }
            Text { text: strip.fmtMMSS(admin.stintElapsedWall); font.family: Theme.fontDigitsBold; font.pixelSize: 20; color: Theme.bone; anchors.verticalCenter: parent.verticalCenter }
        }
    }

    Rectangle {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: 1
        color: Theme.ruleHi
    }
}
