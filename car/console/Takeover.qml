import QtQuick 6.8
import console 1.0

// Screen takeover for a pending pit-wall message or an active race flag
// (spec §3.8 R31; docs/design/console-mockup.html `<!-- 1. MESSAGE ALERT
// -->`, class `.tk`). Mounted `anchors.fill: parent, z: 500` in Console.qml
// — below the legacy overlay Loaders (z >= 9999) and SplashScreen
// (z 100000), above Strip/view/Rail.
//
// Two independent sources decide what's shown (carried item 2):
//  - `dashboard.takeoverState` (Inbox-derived: {state:"pending"|"acked"|
//    "none", id, kind, text}) drives a pit/info message.
//  - `dashboard.activeFlagOverlay.flag_type` drives a race flag, but only
//    for the actual flag-colour vocabulary (red/yellow/safety/green/blue/
//    checkered) — `activeFlagOverlay` can also carry flag_type "pit"/
//    "info" (OverlayManager's generic top-of-stack slot); that case is
//    already covered by `takeoverState` and is not this overlay's business.
// `dashboard.takeoverAckFlash` (backend/ackflash.py via main.py) overrides
// both for 1.2 s right after `acknowledge_flag` — the green "POTWIERDZONE"
// screen.
Item {
    id: root

    readonly property var _raceFlagColors: ({
        "red": Theme.redline, "yellow": Theme.flagYellow, "safety": Theme.flagYellow,
        "green": Theme.flagGreen, "blue": Theme.flagBlue, "checkered": Theme.flagCheckered
    })
    // Body-text fallback when the pit wall sends a colour code with no
    // message of its own (fix round 1, Task 9 review — was English "RED
    // FLAG" etc.; "safety" gets its own Polish term rather than sharing
    // yellow's, and checkered's is "META" per spec, not "FINISH"). A
    // pit-wall-provided `message` always wins over this — see _msgText().
    readonly property var _raceFlagFallbackText: ({
        "red": "Czerwona flaga", "yellow": "Żółta flaga", "safety": "Samochód bezpieczeństwa",
        "green": "Zielona flaga", "blue": "Niebieska flaga", "checkered": "META"
    })

    readonly property string flagType: (dashboard.activeFlagOverlay && dashboard.activeFlagOverlay.flag_type) || ""
    readonly property bool showFlag: root._raceFlagColors.hasOwnProperty(flagType)
    readonly property bool showMsg: !showFlag && dashboard.takeoverState && dashboard.takeoverState.state === "pending"
    readonly property bool showAck: dashboard.takeoverAckFlash === true
    readonly property bool isDimTextFlag: flagType === "yellow" || flagType === "safety"

    visible: showAck || showFlag || showMsg

    // One-shot 180 ms flash at the head of every *new* alert (id changes),
    // per R31 — held in `flashPhase`, driven by `flashSeq` below rather
    // than a Timer (this IS the plan's sequence, not an extra one).
    property bool flashPhase: false
    // "BOKS · NIEPOTWIERDZONE" kicks in 3 s into a pit/info message with no
    // OK yet.
    property bool unconfirmed: false

    readonly property string _flagId: (dashboard.activeFlagOverlay && dashboard.activeFlagOverlay.id) || ""
    readonly property string _msgId: (dashboard.takeoverState && dashboard.takeoverState.id) || ""
    // Identifies "a new alert just started" for onTriggerIdChanged below —
    // changes whenever a different flag or a different pending message
    // becomes current; empty when nothing is shown.
    readonly property string triggerId: showFlag ? ("flag:" + _flagId) : (showMsg ? ("msg:" + _msgId) : "")

    function _restartSequence() {
        flashSeq.restart()
        unconfirmedSeq.restart()
    }
    onTriggerIdChanged: if (triggerId !== "") root._restartSequence()
    Component.onCompleted: if (triggerId !== "") root._restartSequence()

    SequentialAnimation {
        id: flashSeq
        PropertyAction { target: root; property: "flashPhase"; value: true }
        PauseAnimation { duration: 180 }
        PropertyAction { target: root; property: "flashPhase"; value: false }
    }
    SequentialAnimation {
        id: unconfirmedSeq
        PropertyAction { target: root; property: "unconfirmed"; value: false }
        PauseAnimation { duration: 3000 }
        PropertyAction { target: root; property: "unconfirmed"; value: true }
    }

    function _fieldColor() {
        if (showAck) return Theme.fresh
        if (showFlag) return root._raceFlagColors[flagType]
        // pit/info message: day flash -> near-white, day settled -> amber;
        // night flash -> amber too (R31: "błysk otwierający ... do
        // bursztynu, nie do bieli"), night settled -> dark field (+ frame,
        // see _borderWidth()).
        if (flashPhase) return dashboard.nightMode ? Theme.amber : Theme.takeoverFlash
        return dashboard.nightMode ? Theme.takeoverNightField : Theme.amber
    }
    function _borderWidth() {
        return (showMsg && !flashPhase && dashboard.nightMode) ? 9 : 0
    }
    function _textSolidColor() {
        if (showAck) return Theme.takeoverAckText
        if (showFlag) return root.isDimTextFlag ? Theme.asphalt : Theme.flagTextLight
        if (flashPhase) return Theme.asphalt
        return dashboard.nightMode ? Theme.amber : Theme.asphalt
    }
    function _textDimColor() {
        if (showAck) return Theme.takeoverAckDim
        if (showFlag) return root.isDimTextFlag ? Theme.takeoverDayDim : Theme.flagTextDim
        if (flashPhase) return Theme.asphalt
        return dashboard.nightMode ? Theme.takeoverNightFoot : Theme.takeoverDayDim
    }
    function _kickerText() {
        if (showAck) return "POTWIERDZONE"
        if (showFlag) return "FLAGA"
        return root.unconfirmed ? "BOKS · NIEPOTWIERDZONE" : "BOKS"
    }
    function _msgText() {
        if (showAck) return "Boks wie, że dotarło"
        if (showFlag) {
            var msg = (dashboard.activeFlagOverlay && dashboard.activeFlagOverlay.message) || ""
            // A pit-wall-provided message always wins; a bare colour code
            // with none falls back to the Polish flag name (checkered's is
            // "META", not the English "FINISH").
            return msg !== "" ? msg : root._raceFlagFallbackText[flagType]
        }
        return (dashboard.takeoverState && dashboard.takeoverState.text) || ""
    }
    readonly property string footText: showAck ? "wracam do widoku" : "OK — potwierdź"

    // Opaque backing so the ~1 Hz "breathe" opacity dip (below) dims the
    // whole takeover toward asphalt instead of exposing the driving view it
    // covers (no MultiEffect/brightness filter allowed on the car).
    Rectangle { anchors.fill: parent; visible: root.visible; color: Theme.asphalt }

    Rectangle {
        id: field
        anchors.fill: parent
        visible: root.visible
        color: root._fieldColor()
        border.width: root._borderWidth()
        border.color: Theme.amber
    }

    // ~1 Hz breathe (R31: "oddech opacity 1↔.62 co 1,15 s", Easing.InOutSine,
    // loops: Infinite) on the field — not during the 180 ms flash and not on
    // the static ack screen.
    SequentialAnimation {
        id: breatheSeq
        loops: Animation.Infinite
        running: root.visible && !root.flashPhase && !root.showAck
        NumberAnimation { target: field; property: "opacity"; to: 0.62; duration: 575; easing.type: Easing.InOutSine }
        NumberAnimation { target: field; property: "opacity"; to: 1.0; duration: 575; easing.type: Easing.InOutSine }
    }
    // Reset to fully lit whenever breathing isn't running (flash phase /
    // ack / hidden) so a mid-dip doesn't get frozen there — a `Binding`
    // (not a plain `opacity:` binding, which an animation would silently
    // and permanently disable) re-establishes itself the instant `when`
    // flips back.
    Binding { target: field; property: "opacity"; value: 1.0; when: !breatheSeq.running }

    Column {
        id: content
        anchors.centerIn: parent
        // 180 ms flash: the field is the event, the text is barely-there
        // (mockup: `.tk.flash .kicker,.msg,.foot{opacity:.16}`) — not
        // meant to be read. Once settled, it tracks the field's own
        // breathe opacity so kicker/msg/foot dim in lockstep with it.
        opacity: root.flashPhase ? 0.16 : field.opacity
        visible: root.visible
        spacing: 16
        width: Math.min(root.width - 80, msgMetrics.averageCharacterWidth * 26)

        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            text: root._kickerText()
            font.family: Theme.fontText
            font.weight: Font.DemiBold
            font.pixelSize: 20
            font.letterSpacing: 5
            color: root._textDimColor()
        }
        Text {
            id: msgText
            anchors.horizontalCenter: parent.horizontalCenter
            width: parent.width
            text: root._msgText()
            font.family: Theme.fontTextMedium
            font.pixelSize: 66
            lineHeight: 1.08
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            maximumLineCount: 2
            elide: Text.ElideRight
            color: root._textSolidColor()
        }
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            text: root.footText
            font.family: Theme.fontText
            font.pixelSize: 19
            color: root._textDimColor()
        }
    }
    FontMetrics { id: msgMetrics; font: msgText.font }
}
