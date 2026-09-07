import QtQuick 6.8
import console 1.0
Item {
    // NOTE: the interface is specified as `name`/`right` (see task-1-brief.md
    // and the plan's later tasks), but on this Qt 6.8 build `Item` itself
    // already has a FINAL `right` property (QQuickAnchorLine — Qt 6 added
    // left/right/top/bottom/etc. as shorthand for `anchors.*`), so a QML
    // component rooted on Item cannot redeclare `property string right`
    // (verified with a minimal repro: "Cannot override FINAL property").
    // Every Item-derived root hits the same collision, so the property is
    // named `rightText` here; consumers (Task 4/5 NameBar usages) must bind
    // `rightText:` instead of `right:`. See task-1-report.md.
    id: bar
    property string name: ""
    property string rightText: ""
    height: 40
    Text {
        id: nameText
        text: bar.name
        font.family: Theme.fontTextMedium
        font.pixelSize: 28
        color: Theme.bone
        elide: Text.ElideRight
        anchors.left: parent.left
        anchors.right: rightLabel.left
        anchors.rightMargin: 10
        anchors.verticalCenter: parent.verticalCenter
    }
    Text {
        id: rightLabel
        text: bar.rightText
        font.family: Theme.fontDigits
        font.pixelSize: 20
        color: Theme.slateHi
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
    }
    Rectangle {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: 1
        color: Theme.rule
    }
}
