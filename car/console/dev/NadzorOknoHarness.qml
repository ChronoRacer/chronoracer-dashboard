import QtQuick 6.8
import console 1.0

// Dev-only render harness (task-8-brief.md fix round 3): drives two OK
// presses at Nadzor's "okno" row through the *same signal path* a real
// button press uses — `dashboard.buttonPressed("OK")` (a plain signal
// invocation from QML is a real emit; every module's own
// `Connections{target:dashboard; function onButtonPressed(btn)}` reacts to
// it exactly the way it reacts to main.py's `self.buttonPressed.emit(...)`)
// — proving the cursor stays on the okno row across repeated OK presses
// (fix round 3: `_openMenu()` used to re-derive the cursor from
// `selectedSensorKey`, which isn't the okno row, so a second OK no longer
// found it there). Replicates SlotHost's own Loader wiring (see
// SlotHost.qml / dev/CzteryPickHarness.qml — same objectName/scale/
// transformOrigin). Not used by the running dashboard.
Item {
    id: root
    width: Theme.slotW
    height: Theme.slotH

    Rectangle {
        anchors.fill: parent
        radius: 8
        color: Theme.panel
        border.width: 3
        border.color: Theme.amber
    }

    Item {
        anchors.fill: parent
        anchors.margins: 1
        clip: true

        Loader {
            id: loader
            objectName: "loaderLeft"
            width: Theme.moduleW
            height: Theme.slotH
            scale: Theme.slotW / Theme.moduleW
            transformOrigin: Item.TopLeft
            source: "../modules/Nadzor.qml"
            onLoaded: {
                item.sectionIndex = 0
                item.menu = moduleMenu
                dashboard.layout_changed()
                // Style 2 always appends "okno" last — park the cursor
                // there (a plain assignment, not moveCursor(), since this
                // is setup, not the thing under test), then fire two real
                // OK presses.
                item.menu.cursor = item.menu.keys.length - 1
                dashboard.buttonPressed("OK")
                dashboard.buttonPressed("OK")
            }
        }
    }

    ModuleMenu {
        id: moduleMenu
        anchors.fill: parent
        anchors.margins: 3
        visible: true
    }
}
