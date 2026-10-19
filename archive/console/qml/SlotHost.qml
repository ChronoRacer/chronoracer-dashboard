import QtQuick 6.8
import console 1.0

// One of the three Przegląd slots: a fixed 416×334 frame holding a Loader
// that pulls in whichever module `dashboard.sectionModuleIds[sectionIndex]`
// currently names (via `dashboard.moduleRegistry`), scaled down from the
// module's native 425×334 design size, plus the ModuleMenu overlay that
// covers the slot while its gauge-menu is open. See task-8-brief.md
// Interfaces, spec R35, docs/design/console-mockup.html
// `<!-- ══ 3. SLOT GRID -->` / `<!-- ══ 5. CONFIG FLOW -->`.
Item {
    id: root
    width: Theme.slotW
    height: Theme.slotH

    property int sectionIndex: 0

    readonly property int moduleId: (dashboard.sectionModuleIds && dashboard.sectionModuleIds.length > sectionIndex)
                                     ? dashboard.sectionModuleIds[sectionIndex] : 1
    readonly property bool menuActive: (dashboard.gaugeMenuActive && dashboard.gaugeMenuActive.length > sectionIndex)
                                        ? dashboard.gaugeMenuActive[sectionIndex] : false
    // R35's literal "wybrany slot obrys 3px amber w LEVEL_SECTION" reads as
    // dashboardLevel===2 only, but the mockup's own CONFIG FLOW picker
    // screen (dashboardLevel 3, menu open) keeps the *same* 3px amber
    // outline around the slot under the menu card
    // (`.slot-live.picked{box-shadow:...var(--amber)}` applies whether or
    // not `.pcard` covers it) — so this follows the pixel reference: any
    // level ≥ SECTION where this slot is the selected one.
    readonly property bool picked: dashboard.dashboardLevel >= 2 && dashboard.selectedSection === sectionIndex

    function _fileForModuleId(mid) {
        var reg = dashboard.moduleRegistry
        for (var i = 0; i < reg.length; i++) if (reg[i].id === mid) return reg[i].file
        return ""
    }
    // moduleRegistry.file is frontend/-relative ("console/modules/Nadzor.qml") —
    // that's what the *legacy* DashWindow loader would need if it ever read
    // `file` (it doesn't; main.py's _apply_profile uses legacyFile so the
    // production dash is unaffected by this registry switch). SlotHost
    // itself lives in frontend/console/, so it resolves relative to *itself* —
    // strip the leading "console/" to get there.
    function _localSource(file) { return file.replace(/^console\//, "") }

    // Breathing room above and below the shrunken module in the style
    // preview (see the Loader below).
    readonly property int _previewMargin: 6

    Rectangle {
        id: frame
        anchors.fill: parent
        radius: 8
        color: Theme.panel
        border.width: root.picked ? 3 : 1
        border.color: root.picked ? Theme.amber : Theme.rule
    }

    Item {
        id: clipArea
        anchors.fill: parent
        anchors.margins: 1   // keep the module render inside frame's own border
        clip: true

        Loader {
            id: loader
            objectName: root.sectionIndex === 0 ? "loaderLeft"
                        : (root.sectionIndex === 1 ? "loaderMiddle" : "loaderRight")
            // Level 1 of the module menu (styl) does not cover the module:
            // picking a style means *watching* the module change, so the
            // menu only claims a band at the bottom of the slot and the
            // live module shrinks into the space above it — still whole,
            // still updating, just smaller. Uniform scale, top-centred, so
            // nothing inside the module relayouts (it never learns it is
            // being previewed).
            readonly property bool stylePreview: root.menuActive && moduleMenu.level === 1
            readonly property real fullScale: Theme.slotW / Theme.moduleW
            readonly property real previewScale:
                (Theme.slotH - moduleMenu.styleBandHeight - 2 * root._previewMargin) / Theme.slotH
            width: Theme.moduleW
            height: Theme.slotH
            scale: stylePreview ? previewScale : fullScale
            x: stylePreview ? (parent.width - Theme.moduleW * previewScale) / 2 : 0
            y: stylePreview ? root._previewMargin : 0
            transformOrigin: Item.TopLeft
            source: root._localSource(root._fileForModuleId(root.moduleId))
            onLoaded: {
                if (item) {
                    item.sectionIndex = root.sectionIndex
                    item.menu = moduleMenu
                    // Lets tools/render_console.py's --item-set reach the
                    // module itself (e.g. moduleLeft:menuLevel=3) so all
                    // three menu levels render through the real shell
                    // instead of a per-level dev harness.
                    item.objectName = root.sectionIndex === 0 ? "moduleLeft"
                                      : (root.sectionIndex === 1 ? "moduleMiddle" : "moduleRight")
                }
                dashboard.layout_changed()
            }
        }
    }

    ModuleMenu {
        id: moduleMenu
        // Inset by `frame`'s own (up to 3px) border so its amber "picked"
        // ring stays visible around the menu card — an opaque sibling at
        // the *exact* same bounds as `frame` would paint straight over
        // those edge pixels (mockup: `.slot-live.picked`'s ring stays
        // visible around `.pcard` in the CONFIG FLOW picker screen).
        anchors.fill: parent
        anchors.margins: 3
        visible: root.menuActive
    }
}
