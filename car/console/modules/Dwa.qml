import QtQuick 6.8
import console 1.0

// Module 3 — Dwa kanały (configKind pair). Two independent sensor channels,
// styleCount 2. Style 1 ("8 two_slot"): two full-width rows split by a
// hairline — each row = 84px state-coloured digit left, name/margin-to-
// threshold/rate column right, full-width Band (with drift from
// stats(key,360)) underneath. Style 2 ("3b two_slot columns"): two columns
// split by a 1px rule — each column = name, 64px digit, and a full-column-
// width SegLadder (gate ticks + threshold captions, per SegLadder.qml's own
// built-in behaviour — task-6-brief carried item 1: reused unmodified, not
// re-implemented). See task-6-brief.md. Contract block below is
// intentionally duplicated (not inherited) per every console module in
// this plan.
Item {
    id: root
    width: Theme.moduleW
    height: Theme.slotH

    property int sectionIndex: 0
    property int style: 1
    readonly property int styleCount: 2
    property string _keyA: "obd_coolant_temp"
    property string _keyB: "obd_long_fuel_trim"
    readonly property bool menuActive: dashboard.gaugeMenuActive.length > sectionIndex ? dashboard.gaugeMenuActive[sectionIndex] : false
    function applySlotConfig() {
        var cfgs = dashboard.slotConfigs
        if (!cfgs || cfgs.length <= sectionIndex) return
        var c = cfgs[sectionIndex].config || {}
        if (c.sensorKeyA) _keyA = c.sensorKeyA
        if (c.sensorKeyB) _keyB = c.sensorKeyB
        if (c.style) style = Math.max(1, Math.min(styleCount, c.style))
    }
    Component.onCompleted: applySlotConfig()
    Connections {
        target: dashboard
        function onSlotConfigsChanged() { applySlotConfig() }
        function onButtonPressed(btn) {
            if (dashboard.selectedSection !== sectionIndex || !menuActive) return
            if (btn === "Left") style = style > 1 ? style - 1 : styleCount
            if (btn === "Right") style = style < styleCount ? style + 1 : 1
            /* Up/Down on the "kanał A/B" menu cursor (ModuleMenu, Task 8). */
        }
    }

    // Mockup `.slot` padding (docs/design/console-mockup.html:199-201) — see
    // Nadzor.qml/Jeden.qml for the same padded-content pattern. Dwa's two
    // mockup fragments ("8 two_slot", "3b two_slot columns") have no
    // module-level NameBar row of their own — each channel names itself
    // inline (hstats' "hn" / lcol's "cn") — so this module doesn't use
    // NameBar at all.
    Item {
        id: content
        anchors.fill: parent
        anchors.leftMargin: Theme.slotPadH
        anchors.rightMargin: Theme.slotPadH
        anchors.topMargin: Theme.slotPadV
        anchors.bottomMargin: Theme.slotPadV

        // ---------------- Style 1: two full-width rows ----------------
        Item {
            id: styleOne
            visible: root.style === 1
            anchors.fill: parent

            // Hairline margin above/below the divider (mockup `.hrule`
            // margin: 14px 0) — a fixed visual-rhythm gap, not a value
            // derived from any one font's metrics (same category as
            // Theme.slotPadH/slotPadV or Cztery's 3px tile gutter).
            readonly property real rowGap: 14

            Item {
                id: rowA
                anchors.top: parent.top
                anchors.left: parent.left
                anchors.right: parent.right
                height: (styleOne.height - 1 - styleOne.rowGap * 2) / 2

                readonly property string key: root._keyA
                readonly property var rawValue: (SensorFeed.tick, SensorFeed.value(rowA.key))
                readonly property bool stale: rowA.rawValue === undefined
                readonly property real numValue: rowA.stale ? NaN : rowA.rawValue
                readonly property var thr: (SensorFeed.tick, SensorFeed.threshold(rowA.key))
                readonly property string st: rowA.stale ? "calm" : SensorFeed.state(rowA.key)
                readonly property string unit: SensorFeed.unit(rowA.key)
                readonly property real span: (rowA.thr && rowA.thr.min !== undefined && rowA.thr.min !== null
                                               && rowA.thr.max !== undefined && rowA.thr.max !== null)
                                              ? (rowA.thr.max - rowA.thr.min) : 0
                readonly property real warningThr: (rowA.thr && rowA.thr.warning !== undefined && rowA.thr.warning !== null) ? rowA.thr.warning : NaN
                readonly property real deltaToWarn: (!rowA.stale && !isNaN(rowA.warningThr)) ? Math.abs(rowA.warningThr - rowA.numValue) : NaN
                readonly property var chStats: (SensorFeed.tick, SensorFeed.stats(rowA.key, 360))
                readonly property real slope6: (rowA.chStats && rowA.chStats.slope_per_min !== undefined) ? rowA.chStats.slope_per_min : 0
                readonly property string rateArrow: (rowA.span > 0 && Math.abs(rowA.slope6) >= 0.02 * rowA.span)
                                                     ? (rowA.slope6 > 0 ? "▲" : "▼") : "—"
                readonly property var driftVal: (rowA.chStats && rowA.chStats.first !== undefined)
                    ? ({ from: rowA.chStats.first, to: rowA.chStats.last }) : null

                Column {
                    id: rowAContent
                    anchors.verticalCenter: rowA.verticalCenter
                    spacing: 9

                    Item {
                        id: hrowA
                        width: rowA.width
                        height: Math.max(digitWrapA.height, statColA.height)

                        Item {
                            id: digitWrapA
                            anchors.left: parent.left
                            anchors.bottom: parent.bottom
                            width: rowDigitA.implicitWidth + 6 + rowUnitA.implicitWidth
                            height: rowDigitA.implicitHeight
                            Text {
                                id: rowDigitA
                                anchors.left: parent.left
                                anchors.bottom: parent.bottom
                                text: rowA.stale ? "—" : SensorFeed.fmt(rowA.rawValue, rowA.unit)
                                font.family: Theme.fontDigitsBold
                                font.pixelSize: 84
                                color: rowA.stale ? Theme.slate : Theme.stateColor(rowA.st)
                            }
                            Text {
                                id: rowUnitA
                                anchors.left: rowDigitA.right
                                anchors.leftMargin: 6
                                anchors.baseline: rowDigitA.baseline
                                text: rowA.stale ? "" : rowA.unit
                                font.family: Theme.fontText
                                font.pixelSize: 84 * 0.3
                                color: Theme.slate
                            }
                        }

                        Item {
                            id: statColA
                            anchors.right: parent.right
                            anchors.bottom: parent.bottom
                            readonly property int statSpacing: 6
                            width: Math.max(nameTextA.implicitWidth, toRowA.implicitWidth, tempoRowA.implicitWidth)
                            height: nameTextA.implicitHeight + statSpacing + toRowA.implicitHeight + statSpacing + tempoRowA.implicitHeight

                            Text {
                                id: nameTextA
                                anchors.top: parent.top
                                anchors.right: parent.right
                                text: SensorFeed.label(rowA.key)
                                font.family: Theme.fontTextMedium
                                font.pixelSize: 21
                                color: Theme.bone
                            }
                            Row {
                                id: toRowA
                                anchors.top: nameTextA.bottom
                                anchors.topMargin: statColA.statSpacing
                                anchors.right: parent.right
                                spacing: 6
                                Text { text: "do progu"; font.family: Theme.fontText; font.pixelSize: 13; color: Theme.slate }
                                Text {
                                    text: isNaN(rowA.deltaToWarn) ? "—" : (Math.round(rowA.deltaToWarn) + " " + rowA.unit)
                                    font.family: Theme.fontText; font.pixelSize: 17; color: Theme.slateHi
                                }
                            }
                            Row {
                                id: tempoRowA
                                anchors.top: toRowA.bottom
                                anchors.topMargin: statColA.statSpacing
                                anchors.right: parent.right
                                spacing: 6
                                Text { text: "tempo"; font.family: Theme.fontText; font.pixelSize: 13; color: Theme.slate }
                                Text {
                                    text: rowA.rateArrow + " " + Math.abs(rowA.slope6).toFixed(1) + " / min"
                                    font.family: Theme.fontText; font.pixelSize: 17
                                    color: rowA.st === "calm" ? Theme.slateHi : Theme.stateColor(rowA.st)
                                }
                            }
                        }
                    }

                    Band {
                        id: bandA
                        width: rowA.width
                        value: rowA.numValue
                        thr: rowA.thr
                        drift: rowA.driftVal
                    }
                }
            }

            Rectangle {
                id: divider
                anchors.top: rowA.bottom
                anchors.topMargin: styleOne.rowGap
                anchors.left: parent.left
                anchors.right: parent.right
                height: 1
                color: Theme.rule
            }

            Item {
                id: rowB
                anchors.top: divider.bottom
                anchors.topMargin: styleOne.rowGap
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom

                readonly property string key: root._keyB
                readonly property var rawValue: (SensorFeed.tick, SensorFeed.value(rowB.key))
                readonly property bool stale: rowB.rawValue === undefined
                readonly property real numValue: rowB.stale ? NaN : rowB.rawValue
                readonly property var thr: (SensorFeed.tick, SensorFeed.threshold(rowB.key))
                readonly property string st: rowB.stale ? "calm" : SensorFeed.state(rowB.key)
                readonly property string unit: SensorFeed.unit(rowB.key)
                readonly property real span: (rowB.thr && rowB.thr.min !== undefined && rowB.thr.min !== null
                                               && rowB.thr.max !== undefined && rowB.thr.max !== null)
                                              ? (rowB.thr.max - rowB.thr.min) : 0
                readonly property real warningThr: (rowB.thr && rowB.thr.warning !== undefined && rowB.thr.warning !== null) ? rowB.thr.warning : NaN
                readonly property real deltaToWarn: (!rowB.stale && !isNaN(rowB.warningThr)) ? Math.abs(rowB.warningThr - rowB.numValue) : NaN
                readonly property var chStats: (SensorFeed.tick, SensorFeed.stats(rowB.key, 360))
                readonly property real slope6: (rowB.chStats && rowB.chStats.slope_per_min !== undefined) ? rowB.chStats.slope_per_min : 0
                readonly property string rateArrow: (rowB.span > 0 && Math.abs(rowB.slope6) >= 0.02 * rowB.span)
                                                     ? (rowB.slope6 > 0 ? "▲" : "▼") : "—"
                readonly property var driftVal: (rowB.chStats && rowB.chStats.first !== undefined)
                    ? ({ from: rowB.chStats.first, to: rowB.chStats.last }) : null

                Column {
                    id: rowBContent
                    anchors.verticalCenter: rowB.verticalCenter
                    spacing: 9

                    Item {
                        id: hrowB
                        width: rowB.width
                        height: Math.max(digitWrapB.height, statColB.height)

                        Item {
                            id: digitWrapB
                            anchors.left: parent.left
                            anchors.bottom: parent.bottom
                            width: rowDigitB.implicitWidth + 6 + rowUnitB.implicitWidth
                            height: rowDigitB.implicitHeight
                            Text {
                                id: rowDigitB
                                anchors.left: parent.left
                                anchors.bottom: parent.bottom
                                text: rowB.stale ? "—" : SensorFeed.fmt(rowB.rawValue, rowB.unit)
                                font.family: Theme.fontDigitsBold
                                font.pixelSize: 84
                                color: rowB.stale ? Theme.slate : Theme.stateColor(rowB.st)
                            }
                            Text {
                                id: rowUnitB
                                anchors.left: rowDigitB.right
                                anchors.leftMargin: 6
                                anchors.baseline: rowDigitB.baseline
                                text: rowB.stale ? "" : rowB.unit
                                font.family: Theme.fontText
                                font.pixelSize: 84 * 0.3
                                color: Theme.slate
                            }
                        }

                        Item {
                            id: statColB
                            anchors.right: parent.right
                            anchors.bottom: parent.bottom
                            readonly property int statSpacing: 6
                            width: Math.max(nameTextB.implicitWidth, toRowB.implicitWidth, tempoRowB.implicitWidth)
                            height: nameTextB.implicitHeight + statSpacing + toRowB.implicitHeight + statSpacing + tempoRowB.implicitHeight

                            Text {
                                id: nameTextB
                                anchors.top: parent.top
                                anchors.right: parent.right
                                text: SensorFeed.label(rowB.key)
                                font.family: Theme.fontTextMedium
                                font.pixelSize: 21
                                color: Theme.bone
                            }
                            Row {
                                id: toRowB
                                anchors.top: nameTextB.bottom
                                anchors.topMargin: statColB.statSpacing
                                anchors.right: parent.right
                                spacing: 6
                                Text { text: "do progu"; font.family: Theme.fontText; font.pixelSize: 13; color: Theme.slate }
                                Text {
                                    text: isNaN(rowB.deltaToWarn) ? "—" : (Math.round(rowB.deltaToWarn) + " " + rowB.unit)
                                    font.family: Theme.fontText; font.pixelSize: 17; color: Theme.slateHi
                                }
                            }
                            Row {
                                id: tempoRowB
                                anchors.top: toRowB.bottom
                                anchors.topMargin: statColB.statSpacing
                                anchors.right: parent.right
                                spacing: 6
                                Text { text: "tempo"; font.family: Theme.fontText; font.pixelSize: 13; color: Theme.slate }
                                Text {
                                    text: rowB.rateArrow + " " + Math.abs(rowB.slope6).toFixed(1) + " / min"
                                    font.family: Theme.fontText; font.pixelSize: 17
                                    color: rowB.st === "calm" ? Theme.slateHi : Theme.stateColor(rowB.st)
                                }
                            }
                        }
                    }

                    Band {
                        id: bandB
                        width: rowB.width
                        value: rowB.numValue
                        thr: rowB.thr
                        drift: rowB.driftVal
                    }
                }
            }
        }

        // ---------------- Style 2: two columns, full-width SegLadder ----------------
        Item {
            id: styleTwo
            visible: root.style === 2
            anchors.fill: parent

            readonly property real colGap: 14
            readonly property real colWidth: (styleTwo.width - 1 - colGap * 2) / 2
            // SegLadder.qml draws its gate ticks 20px right of `width` plus
            // a threshold-value caption further right, and its min/max
            // captions to the *left* of x=0 (task-5-brief carried item 1 /
            // SegLadder.qml comments) — reused unmodified here, so each
            // column reserves fixed pixel margins for those decorations
            // rather than handing SegLadder the column's full pixel width.
            readonly property real ladderLeftMargin: 26
            readonly property real ladderRightMargin: 56

            Item {
                id: colA
                x: 0
                width: styleTwo.colWidth
                anchors.top: parent.top
                anchors.bottom: parent.bottom

                readonly property string key: root._keyA
                readonly property var rawValue: (SensorFeed.tick, SensorFeed.value(colA.key))
                readonly property bool stale: colA.rawValue === undefined
                readonly property real numValue: colA.stale ? NaN : colA.rawValue
                readonly property var thr: (SensorFeed.tick, SensorFeed.threshold(colA.key))
                readonly property string st: colA.stale ? "calm" : SensorFeed.state(colA.key)
                readonly property string unit: SensorFeed.unit(colA.key)

                Text {
                    id: nameA2
                    anchors.top: parent.top
                    anchors.left: parent.left
                    anchors.right: parent.right
                    text: SensorFeed.label(colA.key)
                    font.family: Theme.fontTextMedium
                    font.pixelSize: 19
                    color: Theme.bone
                    elide: Text.ElideRight
                }

                Item {
                    id: digitWrapA2
                    anchors.top: nameA2.bottom
                    anchors.topMargin: 6
                    anchors.left: parent.left
                    width: digitA2.implicitWidth + 4 + unitA2.implicitWidth
                    height: digitA2.implicitHeight

                    Text {
                        id: digitA2
                        anchors.left: parent.left
                        anchors.bottom: parent.bottom
                        text: colA.stale ? "—" : SensorFeed.fmt(colA.rawValue, colA.unit)
                        font.family: Theme.fontDigitsBold
                        font.pixelSize: 64
                        color: colA.stale ? Theme.slate : Theme.stateColor(colA.st)
                    }
                    Text {
                        id: unitA2
                        anchors.left: digitA2.right
                        anchors.leftMargin: 4
                        anchors.baseline: digitA2.baseline
                        text: colA.stale ? "" : colA.unit
                        font.family: Theme.fontText
                        font.pixelSize: 64 * 0.3
                        color: Theme.slate
                    }
                }

                SegLadder {
                    id: ladderA
                    x: styleTwo.ladderLeftMargin
                    width: styleTwo.colWidth - styleTwo.ladderLeftMargin - styleTwo.ladderRightMargin
                    anchors.top: digitWrapA2.bottom
                    anchors.topMargin: 10
                    anchors.bottom: parent.bottom
                    value: colA.numValue
                    thr: colA.thr
                }
            }

            Rectangle {
                id: vrule
                x: styleTwo.colWidth + styleTwo.colGap
                width: 1
                anchors.top: parent.top
                anchors.bottom: parent.bottom
                color: Theme.rule
            }

            Item {
                id: colB
                x: styleTwo.colWidth + styleTwo.colGap * 2 + 1
                width: styleTwo.colWidth
                anchors.top: parent.top
                anchors.bottom: parent.bottom

                readonly property string key: root._keyB
                readonly property var rawValue: (SensorFeed.tick, SensorFeed.value(colB.key))
                readonly property bool stale: colB.rawValue === undefined
                readonly property real numValue: colB.stale ? NaN : colB.rawValue
                readonly property var thr: (SensorFeed.tick, SensorFeed.threshold(colB.key))
                readonly property string st: colB.stale ? "calm" : SensorFeed.state(colB.key)
                readonly property string unit: SensorFeed.unit(colB.key)

                Text {
                    id: nameB2
                    anchors.top: parent.top
                    anchors.left: parent.left
                    anchors.right: parent.right
                    text: SensorFeed.label(colB.key)
                    font.family: Theme.fontTextMedium
                    font.pixelSize: 19
                    color: Theme.bone
                    elide: Text.ElideRight
                }

                Item {
                    id: digitWrapB2
                    anchors.top: nameB2.bottom
                    anchors.topMargin: 6
                    anchors.left: parent.left
                    width: digitB2.implicitWidth + 4 + unitB2.implicitWidth
                    height: digitB2.implicitHeight

                    Text {
                        id: digitB2
                        anchors.left: parent.left
                        anchors.bottom: parent.bottom
                        text: colB.stale ? "—" : SensorFeed.fmt(colB.rawValue, colB.unit)
                        font.family: Theme.fontDigitsBold
                        font.pixelSize: 64
                        color: colB.stale ? Theme.slate : Theme.stateColor(colB.st)
                    }
                    Text {
                        id: unitB2
                        anchors.left: digitB2.right
                        anchors.leftMargin: 4
                        anchors.baseline: digitB2.baseline
                        text: colB.stale ? "" : colB.unit
                        font.family: Theme.fontText
                        font.pixelSize: 64 * 0.3
                        color: Theme.slate
                    }
                }

                SegLadder {
                    id: ladderB
                    x: styleTwo.ladderLeftMargin
                    width: styleTwo.colWidth - styleTwo.ladderLeftMargin - styleTwo.ladderRightMargin
                    anchors.top: digitWrapB2.bottom
                    anchors.topMargin: 10
                    anchors.bottom: parent.bottom
                    value: colB.numValue
                    thr: colB.thr
                }
            }
        }
    } // content
}
