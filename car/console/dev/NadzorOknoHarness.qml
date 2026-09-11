import QtQuick 6.8
import console 1.0

// Dev-only render harness: drives two OK presses at Nadzór's "okno" row
// through the *same signal path* a real button press uses —
// `dashboard.buttonPressed("OK")` (a plain signal invocation from QML is a
// real emit; every module's own `Connections{target:dashboard; function
// onButtonPressed(btn)}` reacts to it exactly the way it reacts to
// main.py's `self.buttonPressed.emit(...)`) — proving the cursor stays on
// the okno row across repeated OK presses, so a second press cycles the
// window again instead of landing somewhere else (task-8 fix round 3; the
// three-level menu keeps the property by construction — level 2's cursor
// *is* `menuCell` — and this harness is what keeps it that way).
//
// Every other level renders through the real Console.qml shell now
// (tools/render_console.py --item-set moduleLeft:menuLevel=N); this harness
// exists only because render_console.py cannot press a button, and a
// press is the whole point here. Replicates SlotHost's own Loader wiring
// (same objectName/scale/transformOrigin). Not used by the running
// dashboard.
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
                // Setup, not the thing under test: park the level-2 cursor
                // on the "okno" row (style 2 always appends it last), then
                // fire two real OK presses.
                item.menuCell = item._positionRows().length - 1
                item._goLevel(2)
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
