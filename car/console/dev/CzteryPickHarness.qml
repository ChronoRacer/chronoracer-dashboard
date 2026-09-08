import QtQuick 6.8
import console 1.0

// Dev-only render harness (task-8-brief.md fix round 1, "pick mode" render):
// the real UI only reaches a multi/pair module's menu "pick" mode via a live
// OK button press inside "cells" mode — tools/render_console.py has no way
// to simulate a button press, only set properties/wait. This replicates
// SlotHost's own Loader wiring (see SlotHost.qml — same objectName, same
// scale/transformOrigin math) so it can call the loaded module's own
// _showPick() once it's ready, exactly the transition Up/Down+OK would
// drive at runtime. 416×334 (one slot frame), not the full 1280×400 shell,
// since this exists purely to render the ModuleMenu content in pick mode
// for comparison — not used by the running dashboard (see
// docs/design/scenarios/overview_pick.json, docs/design/renders/
// overview_pick.png).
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
            source: "../modules/Cztery.qml"
            onLoaded: {
                item.sectionIndex = 0
                item.menu = moduleMenu
                dashboard.layout_changed()
                // Drive straight to pick mode for cell 0 — same call the
                // module's own onButtonPressed makes on OK in cells mode.
                item._showPick()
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
