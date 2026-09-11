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

    // Set false via the harness's `--root-set showSplash=false` for every
    // Console-level render — the splash otherwise still covers the screen
    // at the harness's 400 ms grab (Task 2 ruling, carried item 2).
    property bool showSplash: true

    // view id -> QML file under views/. Every view now has its own file
    // (Task 10: PitView/StintView; Task 11's StopView/DiagView committed at
    // 9f14d6f but left this mapping unwired for Task 10 to finish — see
    // task-11-report.md "Console.qml wiring — deliberately left for a
    // follow-up").
    readonly property var viewSources: ({
        "overview": "views/OverviewView.qml",
        "pit":      "views/PitView.qml",
        "stint":    "views/StintView.qml",
        "stop":     "views/StopView.qml",
        "diag":     "views/DiagView.qml"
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
    }

    // ── legacy overlay Loaders — same objectNames as DashContent.qml ──
    // Root-level siblings (not nested inside `viewArea`, which is fix
    // round 1: QML `z` is sibling-scoped, so a `viewArea`-nested z 9999+
    // Loader painted *above* a root-level z:500 `Takeover` regardless of
    // the numbers — z only orders siblings against each other, not
    // descendants against an ancestor's other children). Living at root
    // also means these now correctly span the full 1280×400 (previously
    // only `viewArea`'s 334 px band, under the strip/above the rail) —
    // matching a full-screen overlay's actual job, not a change any test
    // pins.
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

    Rail {
        id: rail
        x: 0; y: Theme.strip + Theme.slotH
        width: root.width
        // Przegląd's hint depends on the nav level (R10/R11 — SlotHost's
        // amber outline follows the same >=2 threshold, see SlotHost.qml);
        // every other view now sets its own per-screen hint (task-10-brief.md
        // Interfaces for pit/stint; task-11-brief.md's ZJAZD/DIAGNOSTYKA
        // rail hints, left unwired by Task 11 — see its report — landed
        // here alongside Task 10's own two).
        hint: dashboard.currentView === "overview"
              ? (dashboard.dashboardLevel === 1 ? "OK — zmień układ"
                 // LEVEL_SECTION — a single-style module with no positions
                 // (Opony/Wyścig) has no menu to open, so say why OK does
                 // nothing rather than letting the press vanish.
                 : dashboard.dashboardLevel === 2
                   ? (dashboard.selectedModuleHasMenu
                      ? "◀ ▶ slot · ▲ ▼ moduł · OK ustawienia · Cancel zapisz"
                      : "◀ ▶ slot · ▲ ▼ moduł · ten moduł nie ma ustawień · Cancel zapisz")
                 // LEVEL_GAUGE_MENU — the module menu's three levels
                 // (backend.commands MENU_LEVEL_*, mirrored to QML as
                 // dashboard.gaugeMenuLevel). This repeats ModuleMenu's own
                 // _hintText() conditions from the same three facts, so the
                 // rail and the card can never say different things about
                 // the same press — and the rail is the one the driver
                 // reads, sitting at the edge of vision.
                 : dashboard.gaugeMenuLevel === 1 ? "◀ ▶ styl · OK zatwierdź"
                 : dashboard.gaugeMenuLevel === 3 ? "▲ ▼ kanał · OK zatwierdź · Cancel wróć"
                 : "▲ ▼ pozycja · OK "
                   + (dashboard.gaugeMenuCursorCycles ? "zmień okno" : "wybierz kanał")
                   + " · Cancel "
                   + (dashboard.gaugeMenuLevel <= dashboard.gaugeMenuFirstLevel ? "zapisz" : "wróć"))
              : dashboard.currentView === "pit" ? "▲ ▼ historia · OK wykonane"
              : dashboard.currentView === "stint" ? "OK — poprzedni stint"
              : dashboard.currentView === "stop" ? "OK odhacza · Cancel kończy postój"
              : dashboard.currentView === "diag" ? "OK — lista kanałów"
              : "◀ ▶ widok · OK szczegóły · Menu"
    }

    // Screen takeover for a pit-wall message / race flag (Task 9, spec R31)
    // — root-level sibling (fix round 1: z is sibling-scoped, so this MUST
    // sit among the same-parent items it needs to out/under-rank) at
    // z 500: above Strip/viewArea/Rail (z 0), below the legacy overlay
    // Loaders (z 9999+, also root-level now) and SplashScreen (z 100000).
    Takeover {
        id: takeover
        anchors.fill: parent
        z: 500
    }

    SplashScreen {
        anchors.fill: parent
        z: 100000
        visible: root.showSplash
    }
}
