pragma ComponentBehavior: Bound
import QtQuick 6.8
import console 1.0

// Stint — three columns: lap tempo (from `dashboard.gpsLapTimes`), the
// stint's channel ranges (`Band` with min→max drift), and the four biggest
// movers of the stint. Driving view (spec colour rule: calm carries no
// colour). See task-10-brief.md Interfaces, spec R37,
// docs/design/console-mockup.html `<!-- ══ STINT -->`.
Item {
    id: root
    property string name: ""

    // ── tempo: average/best/spread computed here in QML JS straight off
    // `dashboard.gpsLapTimes` (already in DASHBOARD_API — no new backend
    // surface needed; see backend/stintstats.py's docstring for the pure,
    // unit-tested reference implementation of this same arithmetic that
    // main.py/tools/fake_backend.py aren't wired to call yet). "tylko
    // bieżący [stint] w tej wersji" (R37) — every lap in the array counts,
    // no per-stint slicing. ──
    readonly property var validLaps: (dashboard.gpsLapTimes || []).filter(function (t) { return t !== null && t !== undefined })
    readonly property real lapAvg: root.validLaps.length
        ? root.validLaps.reduce(function (a, b) { return a + b }, 0) / root.validLaps.length : NaN
    readonly property real lapBest: root.validLaps.length ? Math.min.apply(Math, root.validLaps) : NaN
    readonly property real lapSpread: root.validLaps.length
        ? Math.sqrt(root.validLaps.reduce(function (a, b) { return a + Math.pow(b - root.lapAvg, 2) }, 0) / root.validLaps.length)
        : NaN

    function fmtLap(secs) {
        if (isNaN(secs)) return "—"
        var m = Math.floor(secs / 60)
        var s = secs - m * 60
        return m + ":" + (s < 10 ? "0" : "") + s.toFixed(1)
    }

    // ── zakres w stincie: the four fixed stint channels (task-10-brief.md
    // Interfaces), Band drift = min→max over `stats(key, stintElapsedWall)`.
    readonly property var rangeKeys: ["obd_coolant_temp", "obd_intake_temp", "obd_lambda_o2", "obd_module_voltage"]
    readonly property var chanLabels: ({
        "obd_coolant_temp": "ciecz", "obd_intake_temp": "dolot",
        "obd_lambda_o2": "lambda", "obd_module_voltage": "napięcie",
        "tire_pressure_fl": "ciśn. przód L", "tire_pressure_fr": "ciśn. przód P",
        "tire_pressure_rl": "ciśn. tył L", "tire_pressure_rr": "ciśn. tył P"
    })
    readonly property var tireKeys: ["tire_pressure_fl", "tire_pressure_fr", "tire_pressure_rl", "tire_pressure_rr"]

    function rangeSpan(thr) {
        if (!thr || thr.min === undefined || thr.min === null || thr.max === undefined || thr.max === null) return 0
        return Math.abs(thr.max - thr.min)
    }

    // ── co się ruszyło: the four biggest |last-first|/span movers from the
    // zakres set + the four tires (task-10-brief.md Interfaces literal
    // pool — deliberately not the mockup's illustrative "korekta długa"
    // row, which isn't in that pool; see task-10-report.md). ──
    readonly property var topMoves: (SensorFeed.tick, root.computeTopMoves())
    function computeTopMoves() {
        var pool = root.rangeKeys.concat(root.tireKeys)
        var out = []
        for (var i = 0; i < pool.length; i++) {
            var key = pool[i]
            var st = SensorFeed.stats(key, admin.stintElapsedWall)
            var thr = SensorFeed.threshold(key)
            var span = root.rangeSpan(thr)
            if (!st || st.first === undefined || st.last === undefined || span <= 0) continue
            out.push({
                key: key,
                label: root.chanLabels[key] || key,
                fromText: SensorFeed.fmt(st.first, SensorFeed.unit(key)),
                toText: SensorFeed.fmt(st.last, SensorFeed.unit(key)),
                state: SensorFeed.state(key),
                delta: Math.abs(st.last - st.first) / span
            })
        }
        out.sort(function (a, b) { return b.delta - a.delta })
        return out.slice(0, 4)
    }

    // ── shared column shell: header label (top) + centred content list
    // below it (mockup `.col`/`.rows`/`.chs`: header fixed, list
    // `flex:1;justify-content:center`). ──
    component StintCol: Item {
        id: col
        property string header: ""
        property int rowSpacing: 13
        default property alias content: listCol.children

        Text {
            id: hdr
            text: col.header
            font.family: Theme.fontText
            font.pixelSize: 16
            color: Theme.slateHi
            anchors.top: parent.top; anchors.topMargin: 24
            anchors.left: parent.left; anchors.leftMargin: 22
            anchors.right: parent.right; anchors.rightMargin: 22
        }
        Item {
            anchors.top: hdr.bottom; anchors.topMargin: 15
            anchors.bottom: parent.bottom
            anchors.left: parent.left
            anchors.right: parent.right
            Column {
                id: listCol
                anchors.left: parent.left; anchors.leftMargin: 22
                anchors.right: parent.right; anchors.rightMargin: 22
                anchors.verticalCenter: parent.verticalCenter
                spacing: col.rowSpacing
            }
        }
    }

    // one label-left / value-right stat line (tempo column).
    component StatLine: Item {
        id: line
        property string label: ""
        property string value: ""
        property string unit: ""
        property color valueColor: Theme.bone
        property int valuePx: 30
        property bool bold: false
        width: parent ? parent.width : 0
        height: Math.max(lbl.implicitHeight, valRow.implicitHeight)

        Text {
            id: lbl
            text: line.label
            font.family: Theme.fontText
            font.pixelSize: 16
            color: Theme.slateHi
            anchors.left: parent.left
            anchors.verticalCenter: parent.verticalCenter
        }
        Row {
            id: valRow
            spacing: 3
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            Text {
                text: line.value
                font.family: Theme.fontDigits
                font.weight: line.bold ? Font.DemiBold : Font.Normal
                font.pixelSize: line.valuePx
                color: line.valueColor
                anchors.verticalCenter: parent.verticalCenter
            }
            Text {
                visible: line.unit !== ""
                text: line.unit
                font.family: Theme.fontText
                font.pixelSize: Math.round(line.valuePx * 0.44)
                color: Theme.slateHi
                anchors.verticalCenter: parent.verticalCenter
            }
        }
    }

    // one channel range (zakres column): label + "min – max unit" + Band.
    component ChanRange: Item {
        id: ch
        property string label: ""
        property string minText: ""
        property string maxText: ""
        property string unit: ""
        property real value: NaN
        property var thr: null
        property var drift: null
        property string chState: "calm"
        width: parent ? parent.width : 0
        height: top.height + 7 + band.implicitHeight

        Item {
            id: top
            width: parent.width
            // A fixed height, not Math.max(lbl.implicitHeight,
            // valRow.implicitHeight) — Saira Condensed's line-height metrics
            // run far taller than its visible ink (Wyscig.qml's StatRow
            // hits the same thing: "pixelSize 30 -> implicitHeight ~48px,
            // tight ink ~21px"), so the computed height overflowed this
            // column's four rows past the view's own bottom edge and into
            // Rail (task-10-report.md "Fix round 1"). Text isn't clipped,
            // so centring it in a shorter box still renders correctly.
            height: 26
            Text {
                id: lbl
                text: ch.label
                font.family: Theme.fontText
                font.pixelSize: 16
                color: ch.chState === "calm" ? Theme.slateHi : Theme.stateColor(ch.chState)
                anchors.left: parent.left
                anchors.verticalCenter: parent.verticalCenter
            }
            Row {
                id: valRow
                spacing: 3
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                Text {
                    text: ch.minText + " – " + ch.maxText
                    font.family: Theme.fontDigits
                    font.pixelSize: 26
                    color: Theme.stateColor(ch.chState)
                    anchors.verticalCenter: parent.verticalCenter
                }
                Text {
                    visible: ch.unit !== ""
                    text: ch.unit
                    font.family: Theme.fontText
                    font.pixelSize: 12
                    color: Theme.slateHi
                    anchors.verticalCenter: parent.verticalCenter
                }
            }
        }
        Band {
            id: band
            y: top.height + 7
            width: parent.width
            value: ch.value
            thr: ch.thr
            drift: ch.drift
        }
    }

    // one "co się ruszyło" delta row: label + "from → to" (state colour).
    component DeltaLine: Item {
        id: dl
        property string label: ""
        property string fromText: ""
        property string toText: ""
        property string chState: "calm"
        width: parent ? parent.width : 0
        height: Math.max(lbl.implicitHeight, valRow.implicitHeight)

        Text {
            id: lbl
            text: dl.label
            font.family: Theme.fontText
            font.pixelSize: 16
            color: Theme.slateHi
            anchors.left: parent.left
            anchors.verticalCenter: parent.verticalCenter
        }
        Row {
            id: valRow
            spacing: 5
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            readonly property color c: dl.chState === "calm" ? Theme.slateHi : Theme.stateColor(dl.chState)
            Text { text: dl.fromText; font.family: Theme.fontDigits; font.pixelSize: 30; color: valRow.c; anchors.verticalCenter: parent.verticalCenter }
            Text { text: "→"; font.family: Theme.fontText; font.pixelSize: 18; color: Theme.slate; anchors.verticalCenter: parent.verticalCenter }
            Text { text: dl.toText; font.family: Theme.fontDigits; font.pixelSize: 30; color: valRow.c; anchors.verticalCenter: parent.verticalCenter }
        }
    }

    // ── three-column layout: .82fr | 1px | 1fr | 1px | 1fr, 22px side
    // padding each column (mockup `.stint`). ──
    readonly property real frTotal: 0.82 + 1 + 1
    readonly property real availW: root.width - 2
    readonly property real col1W: Math.round(root.availW * 0.82 / root.frTotal)
    readonly property real col3W: Math.round(root.availW * 1 / root.frTotal)
    readonly property real col2W: root.availW - root.col1W - root.col3W

    StintCol {
        x: 0; y: 0; width: root.col1W; height: root.height
        header: "tempo"

        StatLine { label: "średnia"; value: root.fmtLap(root.lapAvg); valuePx: 44; bold: true }
        StatLine { label: "najlepsze"; value: root.fmtLap(root.lapBest); valuePx: 30 }
        StatLine {
            label: "rozrzut"; value: isNaN(root.lapSpread) ? "—" : "±" + root.lapSpread.toFixed(1)
            unit: isNaN(root.lapSpread) ? "" : "s"; valuePx: 30; valueColor: Theme.slateHi
        }
        StatLine {
            label: "l / okr."
            value: (admin.fuelPerLapPct === undefined || admin.fuelPerLapPct === null) ? "—" : admin.fuelPerLapPct.toFixed(2) + " %"
            valuePx: 30; valueColor: Theme.slateHi
        }
    }

    Rectangle { x: root.col1W; y: 0; width: 1; height: root.height; color: Theme.rule }

    StintCol {
        x: root.col1W + 1; y: 0; width: root.col2W; height: root.height
        header: "zakres w stincie"
        rowSpacing: 11

        Repeater {
            model: root.rangeKeys
            delegate: ChanRange {
                id: chDel
                required property string modelData
                readonly property var st: (SensorFeed.tick, SensorFeed.stats(chDel.modelData, admin.stintElapsedWall))
                readonly property var thr_: (SensorFeed.tick, SensorFeed.threshold(chDel.modelData))
                label: root.chanLabels[chDel.modelData] || chDel.modelData
                unit: SensorFeed.unit(chDel.modelData)
                minText: chDel.st && chDel.st.min !== undefined ? SensorFeed.fmt(chDel.st.min, SensorFeed.unit(chDel.modelData)) : "—"
                maxText: chDel.st && chDel.st.max !== undefined ? SensorFeed.fmt(chDel.st.max, SensorFeed.unit(chDel.modelData)) : "—"
                value: (SensorFeed.tick, SensorFeed.value(chDel.modelData) !== undefined ? SensorFeed.value(chDel.modelData) : NaN)
                thr: chDel.thr_
                drift: (chDel.st && chDel.st.min !== undefined && chDel.st.max !== undefined) ? {"from": chDel.st.min, "to": chDel.st.max} : null
                chState: SensorFeed.state(chDel.modelData)
            }
        }
    }

    Rectangle { x: root.col1W + 1 + root.col2W; y: 0; width: 1; height: root.height; color: Theme.rule }

    StintCol {
        x: root.col1W + 1 + root.col2W + 1; y: 0; width: root.col3W; height: root.height
        header: "co się ruszyło"

        Repeater {
            model: root.topMoves
            delegate: DeltaLine {
                required property var modelData
                label: modelData.label
                fromText: modelData.fromText
                toText: modelData.toText
                chState: modelData.state
            }
        }
    }

    // Up/Down = poprzedni stint (R37: "tylko bieżący w tej wersji ...
    // przyciski bez efektu") — no handler; Rail.hint ("OK — poprzedni
    // stint") is set by Console.qml, deliberately inert here.
}
