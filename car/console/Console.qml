import QtQuick 6.8
import console 1.0
import ".."

// Console shell: verdict strip / current view / nav rail, plus the legacy
// overlay Loaders (Settings, sensor list, driver profile/messages, GPS map)
// carried over from car/DashContent.qml so main.py's `_set_overlay` keeps
// working once this replaces it (Task 12). Only rendered through
// tools/render_console.py for now — DashContent.qml stays the live UI.
Item {
    id: root
    width: 1280
    height: 400

    // view id -> QML file under views/. Every view resolves to the shared
    // placeholder until its dedicated view lands in a later task.
    readonly property var viewSources: ({
        "overview": "views/PlaceholderView.qml",
        "pit":      "views/PlaceholderView.qml",
        "stint":    "views/PlaceholderView.qml",
        "stop":     "views/PlaceholderView.qml",
        "diag":     "views/PlaceholderView.qml"
    })
    readonly property var viewNames: ({
        "overview": "Przegląd",
        "pit":      "Boks",
        "stint":    "Stint",
        "stop":     "Zjazd",
        "diag":     "Diagnostyka"
    })

    Rectangle {
        anchors.fill: parent
        color: Theme.asphalt
    }

    Strip {
        id: strip
        x: 0; y: 0
        width: root.width
    }

    Item {
        id: viewArea
        x: 0; y: Theme.strip
        width: root.width
        height: Theme.slotH

        Loader {
            id: viewLoader
            anchors.fill: parent
            source: root.viewSources[dashboard.currentView] || "views/PlaceholderView.qml"
        }
        // A plain `onLoaded: item.name = ...` would only fire the one time
        // the Loader actually reloads a *different* source — every
        // `viewSources` entry points at the same PlaceholderView.qml this
        // task, so the Loader never reloads on a currentView change and the
        // name would go stale. A live Binding re-evaluates on every
        // dashboard.currentView change regardless.
        Binding {
            target: viewLoader.item
            property: "name"
            value: root.viewNames[dashboard.currentView] || dashboard.currentView
            when: viewLoader.item !== null
        }

        // ── legacy overlay Loaders — same objectNames as DashContent.qml ──
        Loader {
            id: loaderSettings
            objectName: "loaderSettings"
            anchors.fill: parent; visible: false; z: 9999; source: ""
        }
        Loader {
            id: loaderMap
            objectName: "loaderMap"
            anchors.fill: parent; visible: false; z: 10000
        }
        Loader {
            id: loaderSensorList
            objectName: "loaderSensorList"
            anchors.fill: parent; visible: false; z: 10000; source: ""
        }
        Loader {
            id: loaderDriverProfile
            objectName: "loaderDriverProfile"
            anchors.fill: parent; visible: false; z: 10001; source: ""
        }
        Loader {
            id: loaderDriverMessages
            objectName: "loaderDriverMessages"
            anchors.fill: parent; visible: false; z: 10002; source: ""
        }
    }

    Rail {
        id: rail
        x: 0; y: Theme.strip + Theme.slotH
        width: root.width
    }

    // Takeover overlay lands in Task 9 — empty placeholder for now.
    Item {
        id: takeover
    }

    SplashScreen {
        anchors.fill: parent
        z: 100000
    }
}
