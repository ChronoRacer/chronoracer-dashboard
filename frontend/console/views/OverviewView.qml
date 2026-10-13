import QtQuick 6.8
import console 1.0

// Przegląd — three configurable slots. See task-8-brief.md Interfaces,
// spec R35, docs/design/console-mockup.html `<!-- ══ 3. SLOT GRID -->`.
Item {
    id: root
    // Console.qml's viewLoader Binding sets `item.name` on every view root
    // (see PlaceholderView.qml) — accepted no-op here, just avoids a
    // "Cannot assign to non-existent property" warning under --strict.
    property string name: ""

    // Global Constraints: "margines boczny 6 px" — *side* margin only; the
    // slot height (334) already exactly fills the view area, so top/bottom
    // get none.
    Row {
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.left: parent.left
        anchors.leftMargin: 6
        anchors.right: parent.right
        anchors.rightMargin: 6
        spacing: 10

        SlotHost { sectionIndex: 0 }
        SlotHost { sectionIndex: 1 }
        SlotHost { sectionIndex: 2 }
    }
}
