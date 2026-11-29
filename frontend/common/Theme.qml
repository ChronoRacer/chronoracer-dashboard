pragma Singleton
import QtQuick 6.8
QtObject {
    readonly property color asphalt: "#0A0E14"; readonly property color panel: "#141922"; readonly property color panel2: "#161C26"
    readonly property color tile: "#0E1219";    readonly property color bone: "#E8EDF2";   readonly property color slate: "#5A6B7A"
    readonly property color slateHi: "#7C8C99"; readonly property color amber: "#FFA51F";  readonly property color redline: "#D5261C"
    readonly property color fresh: "#35D07F"
    // Diagnostyka's "off" pip — a plan-mandated literal (task-11-brief.md /
    // carried item 3), not derived from any other token.
    readonly property color pipOff: "#3A434E"
    // Boks history message text (mockup `.boks .item .m`, task-10-brief.md)
    // — a plan-mandated literal, the one in-screen use of this exact hex
    // (every other #B8C4CE/#C4CDD6 in console-mockup.html sits outside a
    // `.screen`, in the design-doc's own prose styling, not the dash UI).
    readonly property color textBody: "#B8C4CE"
    readonly property color rule:     Qt.rgba(232/255, 237/255, 242/255, 0.10)
    readonly property color ruleHi:   Qt.rgba(232/255, 237/255, 242/255, 0.16)
    readonly property color track:    Qt.rgba(232/255, 237/255, 242/255, 0.13)
    readonly property color fillCalm: Qt.rgba(232/255, 237/255, 242/255, 0.62)
    readonly property color driftCalm: Qt.rgba(232/255, 237/255, 242/255, 0.5)
    readonly property string fontDigits: "Saira Condensed"; readonly property string fontDigitsBold: "Saira Condensed SemiBold"
    readonly property string fontText: "Saira";              readonly property string fontTextMedium: "Saira Medium"
    readonly property int strip: 44; readonly property int rail: 22; readonly property int slotW: 416; readonly property int slotH: 334
    readonly property int moduleW: 425; readonly property int gutter: 10
    // Mockup `.slot` padding (docs/design/console-mockup.html:199-201) — for
    // modules that aren't a full-bleed tile grid (Cztery/Szesc style 1 are
    // the only exception).
    readonly property int slotPadV: 16; readonly property int slotPadH: 18
    function stateColor(s) { return s === "alarm" ? redline : s === "warn" ? amber : bone }
}
