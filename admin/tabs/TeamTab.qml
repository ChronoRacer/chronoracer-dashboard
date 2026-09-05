import QtQuick 6.8
import QtQuick.Controls 6.8

Item {
    id: root
    anchors.fill: parent
    property var win: null

    function hasAdmin()  { return typeof admin !== "undefined" && admin !== null }
    function canRisk()   { return !isDriving() || (hasAdmin() && admin.adminUnlocked) }
    function isDriving() { return hasAdmin() && admin.adminMode === "driving" }
    function roleColor(role) {
        switch (role) {
        case "driver":   return root._green
        case "engineer": return root._cyan
        case "mechanic": return root._purple
        default:         return root._textSec
        }
    }

    property string selectedName: ""
    property string newRole:     "driver"
    property bool   _saveOk:    false

    // ── Design tokens ────────────────────────────────────────────────────────
    readonly property color _bg:         "#13161d"
    readonly property color _card:       "#1a1e2b"
    readonly property color _cardBorder: "#232b3d"
    readonly property color _cyan:       "#29ABE2"
    readonly property color _green:      "#2ECC71"
    readonly property color _textPri:    "#e8edf2"
    readonly property color _textSec:    "#7a8a9a"
    readonly property color _textDim:    "#3a4a5a"
    readonly property color _textHdr:    "#c8d8e8"
    readonly property color _warn:       "#F39C12"
    readonly property color _alarm:      "#E74C3C"
    readonly property color _purple:     "#9b59b6"

    // Auto-clear save confirmation after 2.5 s
    Timer {
        id: saveOkTimer
        interval: 2500; repeat: false
        onTriggered: root._saveOk = false
    }

    // ── Card component ───────────────────────────────────────────────────────
    component Card: Rectangle {
        color: root._card; radius: 12
        border.color: root._cardBorder; border.width: 1
    }

    // ── Button component ─────────────────────────────────────────────────────
    component Btn: Rectangle {
        id: _btn
        property string label:    ""
        property color  accent:   root._cyan
        property bool   disabled: false
        signal clicked()
        radius: 9; height: 36
        color: _bma.containsMouse && !disabled
               ? Qt.rgba(accent.r * 0.25, accent.g * 0.25, accent.b * 0.25, 1)
               : Qt.rgba(accent.r * 0.12, accent.g * 0.12, accent.b * 0.12, 1)
        border.color: disabled ? root._textSec : accent; border.width: 1
        opacity: disabled ? 0.35 : 1.0
        Text {
            anchors.centerIn: parent; text: _btn.label
            color: _btn.disabled ? root._textSec : _btn.accent
            font.pixelSize: 12; font.bold: true
        }
        MouseArea {
            id: _bma; anchors.fill: parent; enabled: !_btn.disabled
            hoverEnabled: true; cursorShape: Qt.PointingHandCursor
            onClicked: _btn.clicked()
        }
    }

    // ── Background ───────────────────────────────────────────────────────────
    Rectangle { anchors.fill: parent; color: root._bg }

    // ── Add Member popup ─────────────────────────────────────────────────────
    Popup {
        id: addMemberPopup
        x: Math.round((root.width  - width)  / 2)
        y: Math.round((root.height - height) / 2)
        width: 300; height: 170
        modal: true; focus: true
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

        background: Rectangle {
            color: root._card
            border.color: root._cyan; border.width: 1
            radius: 12
        }

        Column {
            anchors.fill: parent; anchors.margins: 14; spacing: 10

            Text {
                text: "ADD TEAM MEMBER"
                color: root._textHdr; font.pixelSize: 10; font.bold: true; font.letterSpacing: 2
            }

            Rectangle {
                width: parent.width; height: 30; radius: 7
                color: "#111827"; border.color: root._cardBorder; border.width: 1
                TextField {
                    id: newMemberField
                    anchors.fill: parent; anchors.margins: 5
                    placeholderText: "Name..."
                    color: root._textPri; font.pixelSize: 12
                    placeholderTextColor: root._textSec
                    maximumLength: 20; background: Item {}
                }
            }

            Row {
                width: parent.width; spacing: 5
                Repeater {
                    model: ["driver", "engineer", "mechanic"]
                    Rectangle {
                        required property string modelData
                        property bool sel: root.newRole === modelData
                        width: Math.floor((parent.width - 10) / 3); height: 28; radius: 7
                        color: sel ? Qt.rgba(root.roleColor(modelData).r * 0.20,
                                             root.roleColor(modelData).g * 0.20,
                                             root.roleColor(modelData).b * 0.20, 1)
                                   : "#111827"
                        border.color: sel ? root.roleColor(modelData) : root._cardBorder; border.width: 1
                        Behavior on border.color { ColorAnimation { duration: 120 } }
                        Text {
                            anchors.centerIn: parent
                            text: modelData.charAt(0).toUpperCase() + modelData.slice(1)
                            color: sel ? root.roleColor(modelData) : root._textSec
                            font.pixelSize: 10; font.bold: sel
                            Behavior on color { ColorAnimation { duration: 120 } }
                        }
                        MouseArea {
                            anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                            onClicked: root.newRole = modelData
                        }
                    }
                }
            }

            Row {
                width: parent.width; spacing: 8

                Btn {
                    width: parent.width - 82; height: 30; label: "Add Member"
                    onClicked: {
                        var n = newMemberField.text.trim()
                        if (n.length > 0 && root.hasAdmin()) {
                            admin.createTeamMember(n, root.newRole)
                            newMemberField.text = ""
                            addMemberPopup.close()
                        }
                    }
                }

                Btn {
                    width: 74; height: 30; label: "Cancel"; accent: root._alarm
                    onClicked: { newMemberField.text = ""; addMemberPopup.close() }
                }
            }
        }
    }

    // ── Layout ───────────────────────────────────────────────────────────────
    Row {
        anchors.fill: parent; anchors.margins: 14; spacing: 12

        // ════════════════════════════════════════════════════════════════════
        // LEFT COLUMN  (44%) — team roster (full height)
        // ════════════════════════════════════════════════════════════════════
        Item {
            id: leftCol
            width: Math.round(parent.width * 0.44)
            height: parent.height

            Card {
                id: rosterCard
                anchors.fill: parent
                clip: true

                // Header: title + active driver badge + delete chip
                Item {
                    id: rHdr
                    anchors.top: parent.top; anchors.topMargin: 14
                    anchors.left: parent.left; anchors.leftMargin: 16
                    anchors.right: parent.right; anchors.rightMargin: 16
                    height: 22

                    Text {
                        anchors.left: parent.left; anchors.verticalCenter: parent.verticalCenter
                        text: "TEAM MEMBERS"
                        color: root._textHdr; font.pixelSize: 10; font.bold: true; font.letterSpacing: 2
                    }

                    // Active driver badge
                    Rectangle {
                        anchors.right: root.selectedName !== "" ? delChip.left : parent.right
                        anchors.rightMargin: root.selectedName !== "" ? 6 : 0
                        anchors.verticalCenter: parent.verticalCenter
                        implicitWidth: activeTxt.implicitWidth + 14
                        height: 20; radius: 10
                        color: Qt.rgba(root._green.r * 0.07, root._green.g * 0.07, root._green.b * 0.07, 1)
                        border.color: Qt.rgba(root._green.r * 0.35, root._green.g * 0.35, root._green.b * 0.35, 1)
                        border.width: 1
                        Text {
                            id: activeTxt
                            anchors.centerIn: parent
                            text: dashboard.activeProfileName
                            color: root._green; font.pixelSize: 10; font.bold: true
                        }
                    }

                    // Delete selected member chip
                    Rectangle {
                        id: delChip
                        anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                        visible: root.selectedName !== ""
                        width: 62; height: 20; radius: 6
                        color: _dcMa.containsMouse ? "#2e0d0d" : "#1a0808"
                        border.color: root._alarm; border.width: 1
                        Text {
                            anchors.centerIn: parent; text: "DELETE"
                            color: root._alarm; font.pixelSize: 9; font.bold: true; font.letterSpacing: 1
                        }
                        MouseArea {
                            id: _dcMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            onClicked: {
                                if (!root.canRisk() || root.selectedName === "" || !root.hasAdmin()) return
                                admin.deleteTeamMember(root.selectedName)
                                root.selectedName = ""
                            }
                        }
                    }
                }

                Rectangle {
                    id: rSep1
                    anchors.top: rHdr.bottom; anchors.topMargin: 10
                    anchors.left: parent.left; anchors.leftMargin: 16
                    anchors.right: parent.right; anchors.rightMargin: 16
                    height: 1; color: root._cardBorder
                }

                // Scrollable member list
                ListView {
                    id: memberList
                    anchors.top: rSep1.bottom; anchors.topMargin: 6
                    anchors.left: parent.left; anchors.leftMargin: 16
                    anchors.right: parent.right; anchors.rightMargin: 16
                    anchors.bottom: rosterFooter.top; anchors.bottomMargin: 8
                    clip: true; spacing: 4

                    model: root.hasAdmin() ? admin.teamMembers : []

                    delegate: Rectangle {
                        id: memberDelegate
                        required property int index
                        required property var modelData
                        property bool isActive:   modelData.isActive
                        property bool isSelected: modelData.name === root.selectedName && !modelData.isActive

                        width: memberList.width
                        height: isSelected ? 58 : 36
                        radius: 8
                        clip: true
                        color: isSelected ? Qt.rgba(root._cyan.r*0.10, root._cyan.g*0.10, root._cyan.b*0.10, 1)
                             : isActive   ? Qt.rgba(root._green.r*0.07, root._green.g*0.07, root._green.b*0.07, 1)
                                          : "#161d2c"
                        border.color: isSelected ? root._cyan : isActive ? root._green : root._cardBorder
                        border.width: 1
                        Behavior on height       { NumberAnimation { duration: 150; easing.type: Easing.OutQuad } }
                        Behavior on color        { ColorAnimation { duration: 150 } }
                        Behavior on border.color { ColorAnimation { duration: 150 } }

                        // Active indicator bar (left edge)
                        Rectangle {
                            visible: isActive
                            anchors.left: parent.left; anchors.top: parent.top; anchors.bottom: parent.bottom
                            anchors.topMargin: 7; anchors.bottomMargin: 7
                            width: 3; radius: 2; color: root._green
                        }

                        // ── Top row: name + badges + click-to-select ──────────
                        Item {
                            id: memberTopRow
                            anchors.top: parent.top
                            anchors.left: parent.left; anchors.right: parent.right
                            height: 36

                            Row {
                                anchors.fill: parent
                                anchors.leftMargin: isActive ? 14 : 10; anchors.rightMargin: 10
                                spacing: 8

                                Text {
                                    text: modelData.name
                                    color: isActive ? root._green : isSelected ? root._cyan : root._textPri
                                    font.pixelSize: 13; font.bold: isActive || isSelected
                                    anchors.verticalCenter: parent.verticalCenter
                                    Behavior on color { ColorAnimation { duration: 150 } }
                                }

                                // Role badge
                                Rectangle {
                                    anchors.verticalCenter: parent.verticalCenter
                                    width: _rTxt.implicitWidth + 12; height: 17; radius: 9
                                    color: Qt.rgba(root.roleColor(modelData.role).r * 0.10,
                                                   root.roleColor(modelData.role).g * 0.10,
                                                   root.roleColor(modelData.role).b * 0.10, 1)
                                    border.color: Qt.rgba(root.roleColor(modelData.role).r * 0.40,
                                                          root.roleColor(modelData.role).g * 0.40,
                                                          root.roleColor(modelData.role).b * 0.40, 1)
                                    border.width: 1
                                    Text {
                                        id: _rTxt; anchors.centerIn: parent
                                        text: modelData.role || "driver"
                                        color: root.roleColor(modelData.role)
                                        font.pixelSize: 9; font.bold: true
                                    }
                                }

                                // ACTIVE badge
                                Rectangle {
                                    visible: isActive
                                    anchors.verticalCenter: parent.verticalCenter
                                    width: 44; height: 17; radius: 9
                                    color: Qt.rgba(root._green.r*0.12, root._green.g*0.12, root._green.b*0.12, 1)
                                    border.color: root._green; border.width: 1
                                    Text { anchors.centerIn: parent; text: "ACTIVE"; color: root._green; font.pixelSize: 9; font.bold: true }
                                }
                            }

                            MouseArea {
                                anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                                onClicked: {
                                    if (!modelData.isActive)
                                        root.selectedName = (root.selectedName === modelData.name) ? "" : modelData.name
                                    else
                                        root.selectedName = ""
                                }
                            }
                        }

                        // ── Bottom row: inline driver-change controls ──────────
                        Item {
                            visible: isSelected
                            anchors.top: memberTopRow.bottom
                            anchors.left: parent.left; anchors.leftMargin: 10
                            anchors.right: parent.right; anchors.rightMargin: 8
                            height: 22

                            Text {
                                anchors.left: parent.left; anchors.verticalCenter: parent.verticalCenter
                                text: dashboard.activeProfileName + "  →  " + memberDelegate.modelData.name
                                color: root._textSec; font.pixelSize: 10
                            }

                            Row {
                                anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                                spacing: 6

                                Rectangle {
                                    width: 80; height: 22; radius: 5
                                    color: _cmA.containsMouse ? "#0d2e1a" : "#091a10"
                                    border.color: root._green; border.width: 1
                                    Text { anchors.centerIn: parent; text: "Confirm"; color: root._green; font.pixelSize: 10; font.bold: true }
                                    MouseArea {
                                        id: _cmA; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                        onClicked: {
                                            if (!root.hasAdmin()) return
                                            admin.approveDriverChange(memberDelegate.modelData.name, "", true)
                                            root.selectedName = ""
                                        }
                                    }
                                }

                                Rectangle {
                                    width: 26; height: 22; radius: 5
                                    color: _cnA.containsMouse ? "#2e0d0d" : "#1a0808"
                                    border.color: root._alarm; border.width: 1
                                    Text { anchors.centerIn: parent; text: "✕"; color: root._alarm; font.pixelSize: 11 }
                                    MouseArea {
                                        id: _cnA; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                        onClicked: root.selectedName = ""
                                    }
                                }
                            }
                        }
                    }
                }

                // Add Member button (pinned at card bottom)
                Item {
                    id: rosterFooter
                    anchors.bottom: parent.bottom; anchors.bottomMargin: 10
                    anchors.left: parent.left; anchors.leftMargin: 16
                    anchors.right: parent.right; anchors.rightMargin: 16
                    height: 36

                    Btn {
                        anchors.fill: parent
                        label: "＋  Add Member"
                        onClicked: addMemberPopup.open()
                    }
                }
            }
        }

        // ════════════════════════════════════════════════════════════════════
        // RIGHT COLUMN — two side-by-side sub-columns
        // ════════════════════════════════════════════════════════════════════
        Item {
            id: rightCol
            width: parent.width - leftCol.width - 12
            height: parent.height

            Row {
                anchors.fill: parent; spacing: 12

                // ── Role Assignment column (left, ~40%) ───────────────────────
                Item {
                    id: roleCol
                    width: Math.round((parent.width - 12) * 0.40)
                    height: parent.height

                    Card {
                        anchors.fill: parent
                        clip: true

                        Item {
                            id: roleHdr
                            anchors.top: parent.top; anchors.topMargin: 14
                            anchors.left: parent.left; anchors.leftMargin: 16
                            anchors.right: parent.right; anchors.rightMargin: 16
                            height: 22

                            Text {
                                anchors.left: parent.left; anchors.verticalCenter: parent.verticalCenter
                                text: "ROLE ASSIGNMENT"
                                color: root._textHdr; font.pixelSize: 10; font.bold: true; font.letterSpacing: 2
                            }
                        }

                        Rectangle {
                            id: roleSep
                            anchors.top: roleHdr.bottom; anchors.topMargin: 10
                            anchors.left: parent.left; anchors.leftMargin: 16
                            anchors.right: parent.right; anchors.rightMargin: 16
                            height: 1; color: root._cardBorder
                        }

                        Column {
                            anchors.top: roleSep.bottom; anchors.topMargin: 12
                            anchors.left: parent.left; anchors.leftMargin: 16
                            anchors.right: parent.right; anchors.rightMargin: 16
                            spacing: 14

                            Repeater {
                                model: ["driver", "engineer", "mechanic"]
                                Column {
                                    required property string modelData
                                    property string roleKey: modelData
                                    width: parent.width; spacing: 5

                                    Text {
                                        text: roleKey.toUpperCase() + "S"
                                        color: root.roleColor(roleKey)
                                        font.pixelSize: 9; font.bold: true; font.letterSpacing: 1
                                    }

                                    Flow {
                                        width: parent.width; spacing: 4

                                        Repeater {
                                            model: root.hasAdmin() ? admin.teamMembers : []
                                            delegate: Rectangle {
                                                required property var modelData
                                                visible: modelData.role === roleKey
                                                width: visible ? (chipTxt.implicitWidth + 14) : 0
                                                height: 22; radius: 11
                                                color: modelData.isActive
                                                    ? Qt.rgba(root.roleColor(roleKey).r*0.15, root.roleColor(roleKey).g*0.15, root.roleColor(roleKey).b*0.15, 1)
                                                    : "#1a2030"
                                                border.color: modelData.isActive
                                                    ? root.roleColor(roleKey)
                                                    : Qt.rgba(root.roleColor(roleKey).r*0.35, root.roleColor(roleKey).g*0.35, root.roleColor(roleKey).b*0.35, 1)
                                                border.width: 1
                                                Text {
                                                    id: chipTxt; anchors.centerIn: parent
                                                    text: modelData.name
                                                    color: modelData.isActive ? root.roleColor(roleKey) : root._textSec
                                                    font.pixelSize: 10; font.bold: modelData.isActive
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }

                // ── Layout Configs column (right, ~60%) ───────────────────────
                Item {
                    id: cfgCol
                    width: parent.width - roleCol.width - 12
                    height: parent.height

                    Card {
                        id: configCard
                        anchors.fill: parent
                        clip: true

                        Item {
                            id: cfgHdr
                            anchors.top: parent.top; anchors.topMargin: 14
                            anchors.left: parent.left; anchors.leftMargin: 16
                            anchors.right: parent.right; anchors.rightMargin: 16
                            height: 22

                            Text {
                                anchors.left: parent.left; anchors.verticalCenter: parent.verticalCenter
                                text: "LAYOUT CONFIGS"
                                color: root._textHdr; font.pixelSize: 10; font.bold: true; font.letterSpacing: 2
                            }

                            Rectangle {
                                anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                                width: cfgDriverTxt.implicitWidth + 14; height: 20; radius: 10
                                color: Qt.rgba(root._cyan.r*0.07, root._cyan.g*0.07, root._cyan.b*0.07, 1)
                                border.color: Qt.rgba(root._cyan.r*0.35, root._cyan.g*0.35, root._cyan.b*0.35, 1)
                                border.width: 1
                                Text {
                                    id: cfgDriverTxt; anchors.centerIn: parent
                                    text: dashboard.activeProfileName
                                    color: root._cyan; font.pixelSize: 10; font.bold: true
                                }
                            }
                        }

                        Rectangle {
                            id: cfgSep1
                            anchors.top: cfgHdr.bottom; anchors.topMargin: 10
                            anchors.left: parent.left; anchors.leftMargin: 16
                            anchors.right: parent.right; anchors.rightMargin: 16
                            height: 1; color: root._cardBorder
                        }

                        ListView {
                            id: configList
                            anchors.top: cfgSep1.bottom; anchors.topMargin: 6
                            anchors.left: parent.left; anchors.leftMargin: 16
                            anchors.right: parent.right; anchors.rightMargin: 16
                            anchors.bottom: cfgSep2.top; anchors.bottomMargin: 6
                            clip: true; spacing: 4

                            model: dashboard.driverConfigs

                            delegate: Rectangle {
                                required property int index
                                required property var modelData
                                property bool isActive: index === dashboard.activeConfigIndex

                                width: configList.width; height: 36; radius: 8
                                color: isActive ? Qt.rgba(root._cyan.r*0.08, root._cyan.g*0.08, root._cyan.b*0.08, 1) : "#161d2c"
                                border.color: isActive ? root._cyan : root._cardBorder; border.width: 1

                                Rectangle {
                                    visible: isActive
                                    anchors.left: parent.left; anchors.top: parent.top; anchors.bottom: parent.bottom
                                    anchors.topMargin: 7; anchors.bottomMargin: 7
                                    width: 3; radius: 2; color: root._cyan
                                }

                                Text {
                                    anchors.left: parent.left; anchors.leftMargin: 12
                                    anchors.right: cfgBtnRow.left; anchors.rightMargin: 6
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: (index + 1) + ".  " + (modelData.name || ("Config " + (index + 1)))
                                    color: isActive ? root._cyan : root._textPri
                                    font.pixelSize: 13; font.bold: isActive
                                    elide: Text.ElideRight
                                }

                                Row {
                                    id: cfgBtnRow
                                    anchors.right: parent.right; anchors.rightMargin: 8
                                    anchors.verticalCenter: parent.verticalCenter; spacing: 6

                                    Rectangle {
                                        width: 52; height: 22; radius: 6
                                        color: isActive
                                            ? Qt.rgba(root._green.r*0.10, root._green.g*0.10, root._green.b*0.10, 1)
                                            : _loadMa.containsMouse
                                                ? Qt.rgba(root._cyan.r*0.20, root._cyan.g*0.20, root._cyan.b*0.20, 1)
                                                : Qt.rgba(root._cyan.r*0.08, root._cyan.g*0.08, root._cyan.b*0.08, 1)
                                        border.color: isActive ? root._green : root._cyan; border.width: 1
                                        Text {
                                            anchors.centerIn: parent
                                            text: isActive ? "ACTIVE" : "LOAD"
                                            color: isActive ? root._green : root._cyan
                                            font.pixelSize: 9; font.bold: true
                                        }
                                        MouseArea {
                                            id: _loadMa; anchors.fill: parent; hoverEnabled: true
                                            cursorShape: Qt.PointingHandCursor; enabled: !isActive
                                            onClicked: dashboard.loadConfig(index)
                                        }
                                    }

                                    Rectangle {
                                        width: 32; height: 22; radius: 6
                                        color: _delMa.containsMouse ? "#2e0d0d" : "#180808"
                                        border.color: dashboard.driverConfigs.length > 1 ? root._alarm : root._textSec
                                        border.width: 1
                                        opacity: dashboard.driverConfigs.length > 1 ? 1.0 : 0.35
                                        Text { anchors.centerIn: parent; text: "DEL"; color: root._alarm; font.pixelSize: 9; font.bold: true }
                                        MouseArea {
                                            id: _delMa; anchors.fill: parent; hoverEnabled: true
                                            cursorShape: Qt.PointingHandCursor; enabled: dashboard.driverConfigs.length > 1
                                            onClicked: dashboard.deleteConfig(index)
                                        }
                                    }
                                }
                            }
                        }

                        Rectangle {
                            id: cfgSep2
                            anchors.bottom: saveSection.top; anchors.bottomMargin: 10
                            anchors.left: parent.left; anchors.leftMargin: 16
                            anchors.right: parent.right; anchors.rightMargin: 16
                            height: 1; color: root._cardBorder
                        }

                        // SAVE CONFIG section (fixed at card bottom)
                        Item {
                            id: saveSection
                            anchors.bottom: parent.bottom; anchors.bottomMargin: 14
                            anchors.left: parent.left; anchors.leftMargin: 16
                            anchors.right: parent.right; anchors.rightMargin: 16
                            height: 84

                            Column {
                                anchors.fill: parent; spacing: 8

                                // Label / saved confirmation
                                Item {
                                    width: parent.width; height: 16

                                    Text {
                                        visible: !root._saveOk
                                        text: "SAVE CONFIG"
                                        color: root._textSec; font.pixelSize: 9; font.bold: true; font.letterSpacing: 2
                                        anchors.verticalCenter: parent.verticalCenter
                                    }

                                    Row {
                                        visible: root._saveOk
                                        spacing: 5; anchors.verticalCenter: parent.verticalCenter
                                        Text { text: "✓"; color: root._green; font.pixelSize: 12; font.bold: true; anchors.verticalCenter: parent.verticalCenter }
                                        Text { text: "Config saved"; color: root._green; font.pixelSize: 10; font.bold: true; anchors.verticalCenter: parent.verticalCenter }
                                    }
                                }

                                // Name input + Save New
                                Row {
                                    width: parent.width; spacing: 8

                                    Rectangle {
                                        width: parent.width - saveNewBtn.width - 8; height: 30; radius: 7
                                        color: "#111827"; border.color: root._cardBorder; border.width: 1
                                        TextField {
                                            id: configNameField
                                            anchors.fill: parent; anchors.margins: 5
                                            placeholderText: "Config name..."
                                            color: root._textPri; font.pixelSize: 12
                                            placeholderTextColor: root._textSec
                                            maximumLength: 20; background: Item {}
                                        }
                                    }

                                    Btn {
                                        id: saveNewBtn
                                        width: 90; height: 30; label: "Save New"
                                        disabled: dashboard.driverConfigs.length >= 5
                                        onClicked: {
                                            var n = configNameField.text.trim()
                                            if (n.length === 0) n = "Config " + (dashboard.driverConfigs.length + 1)
                                            dashboard.saveConfigAs(n)
                                            configNameField.text = ""
                                            root._saveOk = true
                                            saveOkTimer.restart()
                                        }
                                    }
                                }

                                // Count + Overwrite Active
                                Row {
                                    width: parent.width; spacing: 8

                                    Text {
                                        id: cfgCount
                                        anchors.verticalCenter: parent.verticalCenter
                                        text: dashboard.driverConfigs.length + " / 5 configs"
                                        color: dashboard.driverConfigs.length >= 5 ? root._alarm : root._textSec
                                        font.pixelSize: 10
                                    }

                                    Btn {
                                        width: parent.width - cfgCount.implicitWidth - 8; height: 30
                                        label: "Overwrite Active"; accent: root._warn
                                        onClicked: {
                                            dashboard.saveCurrentConfig()
                                            root._saveOk = true
                                            saveOkTimer.restart()
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
