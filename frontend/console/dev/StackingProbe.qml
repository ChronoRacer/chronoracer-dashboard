import QtQuick 6.8

// Dev-only render target (fix round 1, Task 9 review) — proves Takeover
// paints BELOW the legacy overlay Loaders, which the render harness's fake
// `dashboard`/`admin` can't otherwise drive: `open_settings_menu` on the
// real Dashboard walks `QQmlApplicationEngine.rootObjects()` doing a C++
// `findChild("loaderSettings")` + `setProperty` (main.py `_set_overlay`) —
// there's no real `QQmlApplicationEngine`/`_appEngine` under
// tools/render_console.py (a plain `QQuickView`), and `FakeDashboard`'s
// `open_settings_menu` slot is just a call-logger, so no scenario JSON can
// reach the loader at all. This probe reaches in directly instead: loads
// Console.qml, walks its item tree by objectName once loaded, and forces
// `loaderSettings` open with a loud stand-in overlay
// (FakeSettingsOverlay.qml) so a single render can show both Takeover
// (from the scenario, e.g. takeover_with_settings.json) and the "legacy
// overlay" stacked correctly.
//
// Not part of frontend/console/qmldir (dev-only, not a reusable module type) —
// rendered directly by path:
//   tools/render_console.py frontend/console/dev/StackingProbe.qml \
//     docs/design/scenarios/takeover_with_settings.json OUT.png \
//     --size 1280x400 --after-ms 600 --strict
Item {
    id: probe
    width: 1280
    height: 400

    function findByObjectName(node, name) {
        if (node.objectName === name) return node
        for (var i = 0; i < node.children.length; i++) {
            var found = findByObjectName(node.children[i], name)
            if (found) return found
        }
        return null
    }

    Loader {
        id: consoleLoader
        anchors.fill: parent
        source: "../Console.qml"
        onLoaded: {
            item.showSplash = false
            var overlay = probe.findByObjectName(item, "loaderSettings")
            if (overlay) {
                // Relative to Console.qml (frontend/console/), which is where
                // `loaderSettings`'s `source` property is *declared* — a
                // Loader's relative `source` always resolves against its
                // own defining file, not whichever file happens to set the
                // property at runtime (this one, frontend/console/dev/).
                overlay.source = "dev/FakeSettingsOverlay.qml"
                overlay.visible = true
            } else {
                console.warn("StackingProbe: loaderSettings not found")
            }
        }
    }
}
