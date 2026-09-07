import QtQuick 6.8
import console 1.0

// One sensor tile, used by the kafle (tiled) styles of Cztery/Szesc — see
// task-3-brief.md Interfaces. Not registered under its own `import console
// 1.0` version bump requirement beyond the qmldir line (Tile 1.0 Tile.qml).
Item {
    id: tile
    property string key: ""
    property int digitPx: 66
    property bool dense: false

    // `(SensorFeed.tick, ...)` forces this binding to re-evaluate every
    // SensorFeed tick (100 ms) — see dev/BandGallery.qml for the same
    // established pattern. Tile has no timer of its own (module contract).
    readonly property var rawValue: (SensorFeed.tick, SensorFeed.value(tile.key))
    readonly property bool stale: tile.rawValue === undefined
    readonly property real numValue: tile.stale ? NaN : tile.rawValue
    readonly property var thr: (SensorFeed.tick, SensorFeed.threshold(tile.key))
    // Renamed from `state` (Item already declares a non-final `state`
    // property for QML States, and Band.qml avoids the same collision by
    // calling its equivalent `st`).
    readonly property string st: tile.stale ? "calm" : SensorFeed.state(tile.key)
    readonly property var driftStats: (!tile.dense) ? (SensorFeed.tick, SensorFeed.stats(tile.key, 360)) : null
    readonly property var driftVal: (tile.driftStats && tile.driftStats.first !== undefined)
        ? ({ from: tile.driftStats.first, to: tile.driftStats.last }) : null

    Rectangle {
        id: bg
        anchors.fill: parent
        color: Theme.tile
        border.width: (tile.st === "warn" || tile.st === "alarm") ? 2 : 0
        border.color: Theme.stateColor(tile.st)
    }

    Text {
        id: nameText
        anchors.top: parent.top; anchors.topMargin: 7
        anchors.left: parent.left; anchors.leftMargin: 9
        anchors.right: parent.right; anchors.rightMargin: 9
        text: SensorFeed.label(tile.key)
        font.family: Theme.fontTextMedium
        font.pixelSize: 15
        color: Theme.slateHi
        elide: Text.ElideRight
    }

    Band {
        id: band
        anchors.left: parent.left; anchors.leftMargin: 9
        anchors.right: parent.right; anchors.rightMargin: 9
        anchors.bottom: parent.bottom; anchors.bottomMargin: 6
        dense: tile.dense
        value: tile.numValue
        thr: tile.thr
        drift: tile.driftVal
    }

    Item {
        id: valueArea
        anchors.top: nameText.bottom
        anchors.bottom: band.top
        anchors.left: parent.left
        anchors.right: parent.right
    }

    Text {
        id: digitText
        anchors.left: parent.left; anchors.leftMargin: 9
        anchors.verticalCenter: valueArea.verticalCenter
        text: tile.stale ? "—" : SensorFeed.fmt(tile.rawValue, SensorFeed.unit(tile.key))
        font.family: Theme.fontDigitsBold
        font.pixelSize: tile.digitPx
        color: tile.stale ? Theme.slate : Theme.stateColor(tile.st)
    }

    Text {
        id: unitText
        anchors.left: digitText.right; anchors.leftMargin: font.pixelSize * 0.2
        anchors.baseline: digitText.baseline
        text: tile.stale ? "" : SensorFeed.unit(tile.key)
        font.family: Theme.fontText
        font.pixelSize: tile.digitPx * 0.32
        color: Theme.slate
    }
}
