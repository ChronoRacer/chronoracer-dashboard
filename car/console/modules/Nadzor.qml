import QtQuick 6.8
import console 1.0

// Module 1 — Nadzór (configKind single). Style 1: hero digit + projection
// stat column + compact 20-min trace with dotted projection to threshold.
// Style 2: full-slot trace (former LiveChart), window 5/20/60 min. See
// task-4-brief.md. Contract block below is intentionally duplicated (not
// inherited) per every console module in this plan.
Item {
    id: root
    width: Theme.moduleW
    height: Theme.slotH

    property int sectionIndex: 0
    property int style: 1
    readonly property int styleCount: 2
    property string selectedSensorKey: "obd_coolant_temp"
    property int windowSecs: 1200
    readonly property bool menuActive: dashboard.gaugeMenuActive.length > sectionIndex ? dashboard.gaugeMenuActive[sectionIndex] : false
    function applySlotConfig() {
        var cfgs = dashboard.slotConfigs
        if (!cfgs || cfgs.length <= sectionIndex) return
        var c = cfgs[sectionIndex].config || {}
        if (c.sensorKey) selectedSensorKey = c.sensorKey
        if (c.style) style = Math.max(1, Math.min(styleCount, c.style))
        if (c.window) windowSecs = c.window
    }
    Component.onCompleted: applySlotConfig()
    Connections {
        target: dashboard
        function onSlotConfigsChanged() { applySlotConfig() }
        function onButtonPressed(btn) {
            if (dashboard.selectedSection !== sectionIndex || !menuActive) return
            if (btn === "Left") style = style > 1 ? style - 1 : styleCount
            if (btn === "Right") style = style < styleCount ? style + 1 : 1
            /* Up/Down on the "okno" menu position: cycle windowSecs
               300/1200/3600 (ModuleMenu, Task 8). */
        }
    }

    readonly property string key: root.selectedSensorKey
    readonly property var rawValue: (SensorFeed.tick, SensorFeed.value(root.key))
    readonly property bool stale: root.rawValue === undefined
    readonly property real numValue: root.stale ? NaN : root.rawValue
    readonly property var thr: (SensorFeed.tick, SensorFeed.threshold(root.key))
    readonly property string st: root.stale ? "calm" : SensorFeed.state(root.key)
    readonly property string unit: SensorFeed.unit(root.key)
    readonly property real span: (root.thr && root.thr.min !== undefined && root.thr.min !== null
                                   && root.thr.max !== undefined && root.thr.max !== null)
                                  ? (root.thr.max - root.thr.min) : 0
    readonly property real warningThr: (root.thr && root.thr.warning !== undefined && root.thr.warning !== null) ? root.thr.warning : NaN

    // "tempo zmiany" is read off a short (6 min) window so it reacts to the
    // current trend, not the whole 20-min projection window — see the
    // mockup's "0 single_gauge" caption ("z dryfu z ostatnich 6 min").
    readonly property var stats6: (SensorFeed.tick, SensorFeed.stats(root.key, 360))
    readonly property real slope6: (root.stats6 && root.stats6.slope_per_min !== undefined) ? root.stats6.slope_per_min : 0
    readonly property string rateArrow: (root.span > 0 && Math.abs(root.slope6) >= 0.02 * root.span)
                                         ? (root.slope6 > 0 ? "▲" : "▼") : "—"
    readonly property string rateWord: root.slope6 > 0 ? "rośnie" : (root.slope6 < 0 ? "spada" : "stabilnie")

    // ETA to the warning threshold, via the dedicated slot (backend.
    // projection.eta_for_channel, added this task) — -1 means "no ETA".
    readonly property real etaRaw: (SensorFeed.tick, (typeof dashboard !== "undefined" && dashboard
                                     && typeof dashboard.etaMinutes === "function") ? dashboard.etaMinutes(root.key) : -1)
    readonly property bool hasEta: root.etaRaw >= 0
    readonly property real deltaToWarn: (!root.stale && !isNaN(root.warningThr)) ? Math.abs(root.warningThr - root.numValue) : NaN

    // Nadzór's whole purpose is anticipatory: "ile zapasu do progu i kiedy
    // go dotknie" (see the mockup's "0 single_gauge" caption). A channel
    // still numerically below its warning threshold but on a confirmed
    // collision course with it (a valid ETA) reads as `displaySt: "warn"`
    // here — only for THIS module's own colouring, not SensorFeed.state()
    // itself (Band/Tile elsewhere keep the plain instantaneous threshold
    // check). Matches mockup fragment "0 single_gauge" (104°C, warning
    // 108°C — not yet crossed — rendered amber because of the ≈3 min ETA)
    // vs "0b ... calm" (no ETA, rendered calm). See task-4-report.md.
    readonly property string displaySt: (root.st === "calm" && root.hasEta) ? "warn" : root.st
    // The trace line specifically dims to Theme.fillCalm (not full
    // Theme.bone) when calm — same "should not catch the eye" muting Band
    // uses for its calm fill — while the hero digit/stat text stay at full
    // Theme.stateColor("calm")==bone (see mockup fragment "0b ... calm").
    readonly property color traceColor: (root.stale || root.displaySt === "calm") ? Theme.fillCalm : Theme.stateColor(root.displaySt)

    readonly property int windowMin: Math.round(root.windowSecs / 60)
    readonly property var otherWindowMins: [5, 20, 60].filter(function (m) { return m !== root.windowMin })
    readonly property real dataMin: (SensorFeed.tick, SensorFeed.stats(root.key, root.windowSecs))
                                     ? SensorFeed.stats(root.key, root.windowSecs).min : root.numValue
    readonly property real dataMax: (SensorFeed.tick, SensorFeed.stats(root.key, root.windowSecs))
                                     ? SensorFeed.stats(root.key, root.windowSecs).max : root.numValue
    readonly property real traceYMin: root.span > 0 ? root.thr.min : (isNaN(root.dataMin) ? 0 : root.dataMin)
    readonly property real traceYMax: root.span > 0 ? root.thr.max : (isNaN(root.dataMax) ? 100 : root.dataMax)
    readonly property var traceSeries: (SensorFeed.tick, (typeof dashboard !== "undefined" && dashboard
                                         && typeof dashboard.getChartDataWindowed === "function")
                                         ? dashboard.getChartDataWindowed(root.key, root.windowSecs, 60) : [])

    NameBar {
        id: nameBar
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        name: SensorFeed.label(root.key)
        rightText: root.unit + " · " + root.rateWord
    }

    // ---------------- Style 1: hero digit + stat column + compact trace ----------------
    Item {
        id: styleOne
        visible: root.style === 1
        anchors.top: nameBar.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom

        Item {
            id: hero
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right
            height: 140

            Text {
                id: heroDigit
                anchors.left: parent.left
                anchors.leftMargin: 6
                anchors.verticalCenter: parent.verticalCenter
                text: root.stale ? "—" : SensorFeed.fmt(root.rawValue, root.unit)
                font.family: Theme.fontDigitsBold
                font.pixelSize: 118
                color: root.stale ? Theme.slate : Theme.stateColor(root.displaySt)
            }
            Text {
                id: heroUnit
                anchors.left: heroDigit.right
                anchors.leftMargin: 4
                anchors.baseline: heroDigit.baseline
                text: root.stale ? "" : root.unit
                font.family: Theme.fontText
                font.pixelSize: 118 * 0.26
                color: Theme.slate
            }

            Column {
                id: statsCol
                anchors.right: parent.right
                anchors.rightMargin: 8
                anchors.verticalCenter: parent.verticalCenter
                spacing: 14

                Column {
                    spacing: 2
                    Text { text: "tempo zmiany"; font.family: Theme.fontText; font.pixelSize: 14; color: Theme.slate }
                    // A plain Item (not a Row) — anchors.left/right/
                    // horizontalCenter are unsupported on children of a
                    // Row/Column positioner (see Szesc.qml's valueWrap for
                    // the same digit+unit baseline pairing).
                    Item {
                        width: rateValueText.implicitWidth + rateUnitText.anchors.leftMargin + rateUnitText.implicitWidth
                        height: rateValueText.implicitHeight
                        Text {
                            id: rateValueText
                            anchors.left: parent.left
                            text: root.rateArrow + " " + Math.abs(root.slope6).toFixed(1)
                            font.family: Theme.fontDigitsBold
                            font.pixelSize: 28
                            color: root.stale ? Theme.slate : Theme.stateColor(root.displaySt)
                        }
                        Text {
                            id: rateUnitText
                            anchors.left: rateValueText.right
                            anchors.leftMargin: 5
                            anchors.baseline: rateValueText.baseline
                            text: root.unit + " / min"
                            font.family: Theme.fontText
                            font.pixelSize: 28 * 0.32
                            color: Theme.slate
                        }
                    }
                }
                Column {
                    spacing: 2
                    Text { text: "do progu"; font.family: Theme.fontText; font.pixelSize: 14; color: Theme.slate }
                    Text {
                        text: isNaN(root.deltaToWarn) ? "—"
                              : (Math.round(root.deltaToWarn) + root.unit + " · "
                                 + (root.hasEta ? "≈" + Math.round(root.etaRaw) + " min" : "stabilnie"))
                        font.family: Theme.fontDigitsBold
                        font.pixelSize: 22
                        color: root.stale ? Theme.slate : Theme.stateColor(root.displaySt)
                    }
                }
            }
        }

        Trace {
            id: trace1
            anchors.top: hero.bottom
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: axisRow.top
            series: root.traceSeries
            windowSecs: root.windowSecs
            futureSecs: 480
            yMin: root.traceYMin
            yMax: root.traceYMax
            // Nadzór only ever tracks the warning threshold (R20: "linia
            // progu ostrzegawczego przerywana" — singular); Trace itself
            // supports an optional alarm line too, just unused here.
            warning: root.warningThr
            projectionMinutes: root.hasEta ? root.etaRaw : NaN
            lineColor: root.traceColor
            showFloor: false
        }

        Item {
            id: axisRow
            height: 20
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            Text {
                anchors.left: parent.left
                anchors.verticalCenter: parent.verticalCenter
                text: root.windowMin + " min temu"
                font.family: Theme.fontText
                font.pixelSize: 12
                color: Theme.slate
            }
            Text {
                id: nowLabel
                x: Math.max(0, Math.min(axisRow.width - width, axisRow.width * (root.windowSecs / (root.windowSecs + 480)) - width / 2))
                anchors.verticalCenter: parent.verticalCenter
                text: "teraz"
                font.family: Theme.fontTextMedium
                font.pixelSize: 12
                color: Theme.slateHi
            }
            Text {
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                text: "+" + Math.round(480 / 60) + " min"
                font.family: Theme.fontText
                font.pixelSize: 12
                color: Theme.slate
            }
        }
    }

    // ---------------- Style 2: full-slot trace, selectable window ----------------
    Item {
        id: styleTwo
        visible: root.style === 2
        anchors.top: nameBar.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom

        Item {
            id: chartHeader
            height: 30
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right

            Row {
                id: windowRow
                anchors.left: parent.left
                anchors.verticalCenter: parent.verticalCenter
                spacing: 4
                Text { text: "okno"; font.family: Theme.fontText; font.pixelSize: 14; color: Theme.slate }
                Text { text: root.windowMin + " min"; font.family: Theme.fontTextMedium; font.pixelSize: 14; color: Theme.bone }
                Repeater {
                    model: root.otherWindowMins
                    delegate: Row {
                        id: otherWinDelegate
                        required property int modelData
                        spacing: 4
                        Text { text: "·"; font.family: Theme.fontText; font.pixelSize: 14; color: Theme.slate }
                        Text { text: otherWinDelegate.modelData; font.family: Theme.fontText; font.pixelSize: 14; color: Theme.slate }
                    }
                }
            }

            Item {
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                width: chartValueDigit.implicitWidth + 4 + chartValueUnit.implicitWidth
                height: chartValueDigit.implicitHeight
                Text {
                    id: chartValueDigit
                    text: root.stale ? "—" : SensorFeed.fmt(root.rawValue, root.unit)
                    font.family: Theme.fontDigitsBold
                    font.pixelSize: 40
                    color: root.stale ? Theme.slate : Theme.stateColor(root.displaySt)
                }
                Text {
                    id: chartValueUnit
                    anchors.left: chartValueDigit.right
                    anchors.leftMargin: 4
                    anchors.baseline: chartValueDigit.baseline
                    text: root.stale ? "" : root.unit
                    font.family: Theme.fontText
                    font.pixelSize: 40 * 0.32
                    color: Theme.slate
                }
            }
        }

        Trace {
            id: trace2
            anchors.top: chartHeader.bottom
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: footer2.top
            series: root.traceSeries
            windowSecs: root.windowSecs
            futureSecs: 0
            yMin: root.traceYMin
            yMax: root.traceYMax
            warning: root.warningThr
            projectionMinutes: NaN
            lineColor: root.traceColor
            showFloor: true
        }

        Item {
            id: footer2
            height: 18
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            Text {
                anchors.left: parent.left
                anchors.verticalCenter: parent.verticalCenter
                text: root.windowMin + " min temu"
                font.family: Theme.fontText
                font.pixelSize: 12
                color: Theme.slate
            }
            Text {
                anchors.horizontalCenter: parent.horizontalCenter
                anchors.verticalCenter: parent.verticalCenter
                text: "przerywana = próg"
                font.family: Theme.fontText
                font.pixelSize: 12
                color: Theme.slate
            }
            Text {
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                text: "teraz"
                font.family: Theme.fontText
                font.pixelSize: 12
                color: Theme.slate
            }
        }
    }
}
