import QtQuick 6.8
import QtQuick.Controls 6.8
import QtLocation 6.8
import QtPositioning 6.8

Rectangle {
    id: root
    anchors.fill: parent
    color: "#0a0e14"
    border.color: "#1e2a38"
    border.width: 2
    radius: 8

    // ── GPS live position ─────────────────────────────────────────────────────
    property var  gpsCoord: QtPositioning.coordinate(dashboard.currentLat, dashboard.currentLon)

    // ── Edit state machine: "start" | "s1" | "s2" ────────────────────────────
    property string editMode: "start"

    // ── Step sizes ────────────────────────────────────────────────────────────
    readonly property var moveSizes: [0.5, 1.0, 5.0]
    readonly property var rotSizes:  [1.0, 5.0, 15.0]
    property int moveSizeIdx: 1
    property int rotSizeIdx:  1
    property real moveStep: moveSizes[moveSizeIdx]
    property real rotStep:  rotSizes[rotSizeIdx]

    // Pit-wall mirror: which line is being edited + step sizes (as shown).
    // Pit-wall reporting is only for the driver's dash; the admin window embeds a
    // second DashContent (mirrorInstance) whose copies of us must stay silent.
    function _isMirror() {
        for (var p = parent; p; p = p.parent)
            if (p.mirrorInstance !== undefined) return p.mirrorInstance
        return false
    }

    function reportUi() {
        if (_isMirror()) return
        dashboard.report_ui("gps_map", { "title": "GPS MAP", "editMode": editMode, "moveStep": moveStep, "rotStep": rotStep,
                                         "gpsFix": dashboard.gpsFix })
    }
    onEditModeChanged: reportUi()
    onMoveStepChanged: reportUi()
    onRotStepChanged: reportUi()
    Component.onDestruction: dashboard.report_ui("gps_map", null)

    // ── Per-line data ─────────────────────────────────────────────────────────
    property var lineData: ({
        "start": { lat: 0, lon: 0, heading: 90, width: 50 },
        "s1":    { lat: 0, lon: 0, heading: 90, width: 50 },
        "s2":    { lat: 0, lon: 0, heading: 90, width: 50 }
    })

    // ── Breadcrumb ring buffer (last 30 GPS points) ───────────────────────────
    property var breadcrumbs: []

    // ── Geometry helpers ──────────────────────────────────────────────────────
    function metersToDegreesLat(m) { return m / 111320.0 }
    function metersToDegreesLon(m, lat) { return m / (111320.0 * Math.cos(lat * Math.PI / 180)) }

    function computeLinePolygonCoords(cLat, cLon, headingDeg, widthMeters) {
        var headingRad = headingDeg * Math.PI / 180.0
        var halfWidth  = widthMeters / 2.0
        var perpRad    = headingRad + Math.PI / 2.0
        var deltaLat   = metersToDegreesLat(halfWidth) * Math.cos(perpRad)
        var deltaLon   = metersToDegreesLon(halfWidth, cLat) * Math.sin(perpRad)
        var halfLength = 2.5
        var latOL      = metersToDegreesLat(halfLength) * Math.cos(headingRad)
        var lonOL      = metersToDegreesLon(halfLength, cLat) * Math.sin(headingRad)
        return [
            QtPositioning.coordinate(cLat + deltaLat + latOL, cLon + deltaLon + lonOL),
            QtPositioning.coordinate(cLat - deltaLat + latOL, cLon - deltaLon + lonOL),
            QtPositioning.coordinate(cLat - deltaLat - latOL, cLon - deltaLon - lonOL),
            QtPositioning.coordinate(cLat + deltaLat - latOL, cLon + deltaLon - lonOL)
        ]
    }

    function moveLine(name, dMeters) {
        var d   = lineData[name]
        var rad = d.heading * Math.PI / 180.0
        var dLat = metersToDegreesLat(dMeters) * Math.cos(rad)
        var dLon = metersToDegreesLon(dMeters, d.lat) * Math.sin(rad)
        lineData[name] = { lat: d.lat + dLat, lon: d.lon + dLon, heading: d.heading, width: d.width }
        lineDataChanged()
    }

    function rotateLine(name, dDeg) {
        var d = lineData[name]
        lineData[name] = { lat: d.lat, lon: d.lon, heading: (d.heading + dDeg + 360) % 360, width: d.width }
        lineDataChanged()
    }

    function snapLineToGps(name) {
        var d = lineData[name]
        lineData[name] = { lat: dashboard.currentLat, lon: dashboard.currentLon, heading: dashboard.gpsHeading, width: d.width }
        map.center = QtPositioning.coordinate(dashboard.currentLat, dashboard.currentLon)
        lineDataChanged()
    }

    // ── Load from active track profile ────────────────────────────────────────
    function loadFromProfile(p) {
        if (!p || !p.id) return
        lineData = {
            "start": { lat: p.start_lat,   lon: p.start_lon,   heading: p.start_heading,   width: p.start_width   },
            "s1":    { lat: p.sector1_lat,  lon: p.sector1_lon, heading: p.sector1_heading, width: p.sector1_width },
            "s2":    { lat: p.sector2_lat,  lon: p.sector2_lon, heading: p.sector2_heading, width: p.sector2_width }
        }
        if (p.map_lat && p.map_lon)
            map.center = QtPositioning.coordinate(p.map_lat, p.map_lon)
        if (p.map_zoom)
            map.zoomLevel = p.map_zoom
    }

    // ── Build a save dict from current state ──────────────────────────────────
    function buildSaveDict(profileName, profileId) {
        var d = {
            "name":           profileName || "Track",
            "map_lat":        map.center.latitude,
            "map_lon":        map.center.longitude,
            "map_zoom":       map.zoomLevel,
            "start_lat":      lineData["start"].lat,
            "start_lon":      lineData["start"].lon,
            "start_heading":  lineData["start"].heading,
            "start_width":    lineData["start"].width,
            "sector1_lat":    lineData["s1"].lat,
            "sector1_lon":    lineData["s1"].lon,
            "sector1_heading":lineData["s1"].heading,
            "sector1_width":  lineData["s1"].width,
            "sector2_lat":    lineData["s2"].lat,
            "sector2_lon":    lineData["s2"].lon,
            "sector2_heading":lineData["s2"].heading,
            "sector2_width":  lineData["s2"].width
        }
        if (profileId > 0) d["id"] = profileId
        return d
    }

    // ── Map ───────────────────────────────────────────────────────────────────
    Map {
        id: map
        anchors {
            top: topBar.bottom; topMargin: 4
            left: parent.left; leftMargin: 4
            right: parent.right; rightMargin: 4
            bottom: bottomBar.top; bottomMargin: 4
        }
        plugin: Plugin {
            name: "osm"
            PluginParameter { name: "osm.mapping.providersrepository.disabled"; value: "true" }
            PluginParameter { name: "osm.useragent";              value: "DashboardApp/1.0" }
            PluginParameter { name: "osm.mapping.custom.host";    value: "https://tile.openstreetmap.org/" }
            PluginParameter { name: "osm.mapping.custom.min.zoom"; value: "0" }
            PluginParameter { name: "osm.mapping.custom.max.zoom"; value: "19" }
        }
        zoomLevel: 15
        center: gpsCoord

        function _applyMapType() {
            if (supportedMapTypes.length === 0) return
            // Prefer custom URL map type (no API key, OSM tiles)
            for (var i = 0; i < supportedMapTypes.length; i++) {
                var n = supportedMapTypes[i].name.toLowerCase()
                if (n.indexOf("custom") >= 0) { activeMapType = supportedMapTypes[i]; return }
            }
            // Fallback: last type in list (custom types are appended last)
            activeMapType = supportedMapTypes[supportedMapTypes.length - 1]
        }
        onSupportedMapTypesChanged: _applyMapType()
        Component.onCompleted:      _applyMapType()

        Timer { interval: 400; running: true; repeat: false; onTriggered: map._applyMapType() }

        // Live position marker
        MapQuickItem {
            anchorPoint.x: 8; anchorPoint.y: 8
            coordinate: root.gpsCoord
            sourceItem: Rectangle {
                width: 16; height: 16; radius: 8
                color: dashboard.gpsFix ? "#2ECC71" : "#888"
                border.color: "white"; border.width: 2
            }
        }

        // Breadcrumb trail
        MapPolyline {
            id: breadcrumbLine
            line.color: "white"; line.width: 2
            opacity: 0.5
            path: root.breadcrumbs
        }

        // Start/Finish line (white)
        MapPolygon {
            id: startPoly
            color: root.editMode === "start" ? "#ffffff" : "#aaaaaa"
            border.color: root.editMode === "start" ? "#FFD700" : "transparent"
            border.width: root.editMode === "start" ? 3 : 0
            opacity: 0.85
            path: {
                var d = root.lineData["start"]
                return d.lat !== 0
                    ? root.computeLinePolygonCoords(d.lat, d.lon, d.heading, d.width)
                    : []
            }
        }

        // Sector-1 line (yellow)
        MapPolygon {
            id: s1Poly
            color: root.editMode === "s1" ? "#FFD700" : "#ccaa00"
            border.color: root.editMode === "s1" ? "#FFD700" : "transparent"
            border.width: root.editMode === "s1" ? 3 : 0
            opacity: 0.85
            path: {
                var d = root.lineData["s1"]
                return d.lat !== 0
                    ? root.computeLinePolygonCoords(d.lat, d.lon, d.heading, d.width)
                    : []
            }
        }

        // Sector-2 line (cyan)
        MapPolygon {
            id: s2Poly
            color: root.editMode === "s2" ? "#00e5ff" : "#009ab5"
            border.color: root.editMode === "s2" ? "#00e5ff" : "transparent"
            border.width: root.editMode === "s2" ? 3 : 0
            opacity: 0.85
            path: {
                var d = root.lineData["s2"]
                return d.lat !== 0
                    ? root.computeLinePolygonCoords(d.lat, d.lon, d.heading, d.width)
                    : []
            }
        }

        // Gate crossing debug markers
        Repeater {
            model: dashboard.gpsLastCrossings
            MapCircle {
                required property var modelData
                center: QtPositioning.coordinate(modelData.lat, modelData.lon)
                radius: 5
                color: modelData.line === "start" ? "#ffffff"
                     : modelData.line === "s1"    ? "#FFD700" : "#00e5ff"
                border.color: "black"; border.width: 1
            }
        }
    }

    // ── Top bar ───────────────────────────────────────────────────────────────
    Rectangle {
        id: topBar
        anchors { top: parent.top; left: parent.left; right: parent.right; margins: 4 }
        height: 38; color: "#111"; radius: 6

        Row {
            anchors.fill: parent; anchors.leftMargin: 8; anchors.rightMargin: 8; spacing: 8

            Row {
                anchors.verticalCenter: parent.verticalCenter; spacing: 10
                Rectangle {
                    anchors.verticalCenter: parent.verticalCenter
                    width: 5; height: 18; color: "#E10600"
                    transform: Matrix4x4 { matrix: Qt.matrix4x4(1,-0.45,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1) }
                }
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: "GPS MAP"
                    color: "#FFFFFF"; font.pixelSize: 14; font.bold: true; font.letterSpacing: 3
                }
            }

            // Edit mode selector
            Row {
                anchors.verticalCenter: parent.verticalCenter; spacing: 4
                Repeater {
                    model: ["start", "s1", "s2"]
                    Rectangle {
                        required property var modelData
                        required property int index
                        width: 56; height: 26; radius: 4
                        color: root.editMode === modelData
                            ? (index === 0 ? "#555" : index === 1 ? "#554400" : "#004455")
                            : "#222"
                        border.color: root.editMode === modelData
                            ? (index === 0 ? "#fff" : index === 1 ? "#FFD700" : "#00e5ff")
                            : "#444"
                        Text {
                            anchors.centerIn: parent
                            text: parent.modelData === "start" ? "S/F"
                                : parent.modelData === "s1"    ? "S1" : "S2"
                            color: root.editMode === parent.modelData ? "#fff" : "#666"
                            font.pixelSize: 12; font.bold: true
                        }
                        MouseArea {
                            anchors.fill: parent
                            onClicked: root.editMode = parent.modelData
                        }
                    }
                }
            }

            Item { width: 8; height: 1 }

            // Step size controls
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: "MOVE: " + root.moveStep + "m"
                color: "#aaa"; font.pixelSize: 11
                MouseArea { anchors.fill: parent; onClicked: root.moveSizeIdx = (root.moveSizeIdx + 1) % 3 }
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: "ROT: " + root.rotStep + "°"
                color: "#aaa"; font.pixelSize: 11
                MouseArea { anchors.fill: parent; onClicked: root.rotSizeIdx = (root.rotSizeIdx + 1) % 3 }
            }

            // GPS fix indicator
            Rectangle {
                anchors.verticalCenter: parent.verticalCenter
                width: 60; height: 22; radius: 4
                color: !dashboard.gpsFix ? "#3a1111"
                     : dashboard.gpsQuality < 2 ? "#3a3a00" : "#0a2a0a"
                border.color: !dashboard.gpsFix ? "#c00"
                            : dashboard.gpsQuality < 2 ? "#aa0" : "#2ECC71"
                border.width: 1
                Text {
                    anchors.centerIn: parent
                    text: !dashboard.gpsFix ? "NO FIX"
                        : (dashboard.gpsQuality >= 2 ? "3D " : "2D ") + dashboard.gpsSats + "S"
                    color: !dashboard.gpsFix ? "#c00"
                         : dashboard.gpsQuality < 2 ? "#FFD700" : "#2ECC71"
                    font.pixelSize: 10; font.bold: true
                }
            }

            // Close button
            Rectangle {
                anchors.verticalCenter: parent.verticalCenter
                width: 36; height: 26; radius: 4; color: "#2a1111"; border.color: "#c00"; border.width: 1
                Text { anchors.centerIn: parent; text: "✕"; color: "#c00"; font.pixelSize: 14; font.bold: true }
                MouseArea { anchors.fill: parent; onClicked: dashboard.closeGpsMap() }
            }
        }
    }

    // ── Bottom bar ────────────────────────────────────────────────────────────
    Rectangle {
        id: bottomBar
        anchors { bottom: parent.bottom; left: parent.left; right: parent.right; margins: 4 }
        height: 40; color: "#111"; radius: 6

        Row {
            anchors.fill: parent; anchors.leftMargin: 8; anchors.rightMargin: 8; spacing: 8
            anchors.verticalCenter: parent.verticalCenter

            // Current line info
            Text {
                anchors.verticalCenter: parent.verticalCenter
                property var d: root.lineData[root.editMode]
                text: {
                    var ld = root.lineData[root.editMode]
                    var lineName = root.editMode === "start" ? "START/FINISH"
                                 : root.editMode === "s1"    ? "SECTOR 1" : "SECTOR 2"
                    return lineName + "  " +
                           (ld.lat !== 0 ? ld.lat.toFixed(6) + ", " + ld.lon.toFixed(6) : "not set") +
                           "  HDG: " + ld.heading.toFixed(1) + "°" +
                           "  W: " + ld.width.toFixed(0) + "m"
                }
                color: "#aaa"; font.pixelSize: 11
            }

            Item { width: 8; height: 1 }

            // Snap to GPS
            Rectangle {
                anchors.verticalCenter: parent.verticalCenter
                width: 80; height: 28; radius: 4; color: "#1a2a1a"; border.color: "#2ECC71"; border.width: 1
                Text { anchors.centerIn: parent; text: "SNAP GPS"; color: "#2ECC71"; font.pixelSize: 11; font.bold: true }
                MouseArea { anchors.fill: parent; onClicked: root.snapLineToGps(root.editMode) }
            }

            // Save
            Rectangle {
                anchors.verticalCenter: parent.verticalCenter
                width: 60; height: 28; radius: 4; color: "#1a1a2a"; border.color: "#4a90d9"; border.width: 1
                Text { anchors.centerIn: parent; text: "SAVE"; color: "#4a90d9"; font.pixelSize: 11; font.bold: true }
                MouseArea {
                    anchors.fill: parent
                    onClicked: {
                        var pid = 0
                        var pname = "Track"
                        var active = dashboard.activeTrackProfile
                        if (active && active.id) { pid = active.id; pname = active.name || pname }
                        var savedId = dashboard.saveTrackProfile(root.buildSaveDict(pname, pid))
                        // A brand-new save must become the active profile so the
                        // crossing lines arm against what was just drawn.
                        if (!pid && savedId > 0) dashboard.loadTrackProfile(savedId)
                    }
                }
            }
        }
    }

    // ── GPS update connection ─────────────────────────────────────────────────
    Connections {
        target: dashboard
        function onCurrentLatChanged() {
            root.gpsCoord = QtPositioning.coordinate(dashboard.currentLat, dashboard.currentLon)
            updateBreadcrumb()
        }
        function onCurrentLonChanged() {
            root.gpsCoord = QtPositioning.coordinate(dashboard.currentLat, dashboard.currentLon)
        }
        function onActiveTrackChanged() {
            root.loadFromProfile(dashboard.activeTrackProfile)
        }
    }

    function updateBreadcrumb() {
        var crumbs = root.breadcrumbs.slice()
        crumbs.push(QtPositioning.coordinate(dashboard.currentLat, dashboard.currentLon))
        if (crumbs.length > 30) crumbs = crumbs.slice(crumbs.length - 30)
        root.breadcrumbs = crumbs
    }

    // ── Physical button handling ──────────────────────────────────────────────
    Connections {
        target: dashboard
        function onButtonPressed(button) {
            handleButton(button)
        }
    }

    function handleButton(btn) {
        switch (btn) {
        case "Left":    root.rotateLine(root.editMode, -root.rotStep); break
        case "Right":   root.rotateLine(root.editMode,  root.rotStep); break
        case "Up":      root.moveLine(root.editMode,  root.moveStep); break
        case "Down":    root.moveLine(root.editMode, -root.moveStep); break
        case "OK":
            // Cycle edit mode
            if (root.editMode === "start")     root.editMode = "s1"
            else if (root.editMode === "s1")   root.editMode = "s2"
            else                               root.editMode = "start"
            break
        case "Cancel":
        case "Escape":
            dashboard.closeGpsMap()
            break
        }
    }

    // ── Load active track profile on first show ───────────────────────────────
    Component.onCompleted: {
        var p = dashboard.activeTrackProfile
        if (p && p.id) loadFromProfile(p)
        root.editMode = dashboard.gpsMapMode || "start"
        reportUi()
    }
}
