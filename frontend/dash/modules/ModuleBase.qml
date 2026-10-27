import QtQuick 6.8

// The base of every slot module. It gives a module:
//   sectionIndex   which of the three slots it sits in (the slot's Loader sets it)
//   moduleId       which module it is (modules.py id; the slot sets it with
//                  sectionIndex) — the dash drops a report from a module that is
//                  no longer the slot's, e.g. the old one during a layout switch
//   menuActive     whether this slot's module menu is open (dash.gaugeMenuActive)
//   values         fresh readings by channel key, pushed by the dash every tick
//                  (dash.values) — a module binds to it and never polls
//   applyRequested(cfg)  the slot's saved configuration, on load and whenever
//                  the dash announces new slot configurations (a layout switch)
//   currentConfig  what the module shows now; the module binds it to its own
//                  state ({"sensorKey": selectedSensorKey}) and the base reports
//                  every change to the dash (dash.set_slot_config), which is
//                  what gets saved — no Python reads the QML tree.
Rectangle {
    id: base
    anchors.fill: parent
    color: "transparent"

    property int sectionIndex: -1
    property int moduleId: -1
    readonly property bool dashReady: typeof dash !== "undefined" && dash !== null
    property bool menuActive: dashReady && sectionIndex >= 0 && dash.gaugeMenuActive.length > sectionIndex
                              ? dash.gaugeMenuActive[sectionIndex] : false
    property var values: dashReady ? dash.values : ({})
    property var currentConfig: ({})
    signal applyRequested(var cfg)

    property bool _applying: false

    // "12 °C", "—" without a fresh reading: the live column of a sensor picker.
    function liveText(prof) {
        if (!prof) return "—"
        var v = values[prof.key]
        if (v === undefined) return "—"
        var s = prof.unit === "bar" ? v.toFixed(2) : Math.round(v).toString()
        return prof.unit ? s + " " + prof.unit : s
    }

    // The slot's saved configuration ({} when the profile has none).
    function savedConfig() {
        if (!dashReady || sectionIndex < 0) return null
        var configs = dash.slotConfigs
        if (!configs || configs.length <= sectionIndex) return null
        var slot = configs[sectionIndex]
        return slot && slot.config ? slot.config : {}
    }

    function applyConfig() {
        var cfg = savedConfig()
        if (cfg === null) return
        _applying = true
        applyRequested(cfg)
        _applying = false
        pushConfig()
    }

    function pushConfig() {
        if (_applying || !dashReady || sectionIndex < 0 || moduleId < 0) return
        dash.set_slot_config(sectionIndex, moduleId, currentConfig)
    }

    // The slot's Loader sets sectionIndex in onLoaded, i.e. AFTER
    // Component.onCompleted — so the configuration is applied here, not there.
    onSectionIndexChanged: applyConfig()
    onCurrentConfigChanged: pushConfig()

    Connections {
        target: base.dashReady ? dash : null
        function onSlotConfigsChanged() { base.applyConfig() }
    }
}
