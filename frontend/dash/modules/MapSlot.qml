import QtQuick 6.8
import QtLocation 6.8
import QtPositioning 6.8

// Slot module: OSM map following the car's GPS position (RaceBox), with the
// fix / satellites / speed in a corner. No editing — that is the track screen.
Rectangle {
    id: root
    anchors.fill: parent
    color: "#0e0e0e"
    property int sectionIndex: 0
    property var pos: QtPositioning.coordinate(dashboard.currentLat, dashboard.currentLon)

    Map {
        id: map
        anchors.fill: parent
        plugin: Plugin {
            name: "osm"
            PluginParameter { name: "osm.mapping.providersrepository.disabled"; value: "true" }
            PluginParameter { name: "osm.useragent";              value: "DashboardApp/1.0" }
            PluginParameter { name: "osm.mapping.custom.host";    value: "https://tile.openstreetmap.org/" }
            PluginParameter { name: "osm.mapping.custom.min.zoom"; value: "0" }
            PluginParameter { name: "osm.mapping.custom.max.zoom"; value: "19" }
        }
        zoomLevel: 16
        center: root.pos
        function _applyMapType() {
            for (var i = 0; i < supportedMapTypes.length; i++)
                if (supportedMapTypes[i].name.toLowerCase().indexOf("custom") >= 0) { activeMapType = supportedMapTypes[i]; return }
            if (supportedMapTypes.length > 0) activeMapType = supportedMapTypes[supportedMapTypes.length - 1]
        }
        onSupportedMapTypesChanged: _applyMapType()
        Component.onCompleted: _applyMapType()

        MapQuickItem {
            anchorPoint.x: 9; anchorPoint.y: 9
            coordinate: root.pos
            sourceItem: Rectangle {
                width: 18; height: 18; radius: 9
                color: dashboard.gpsFix ? "#2ECC71" : "#888"
                border.color: "white"; border.width: 2
            }
        }
    }

    Rectangle {
        anchors.left: parent.left; anchors.top: parent.top; anchors.margins: 8
        width: info.width + 16; height: info.height + 10; radius: 6
        color: "#cc000000"
        Text {
            id: info
            objectName: "mapInfo"
            anchors.centerIn: parent
            color: dashboard.gpsFix ? "#2ECC71" : "#E74C3C"
            font.pixelSize: 15; font.bold: true
            text: (dashboard.gpsFix ? "GPS FIX" : "BRAK FIX") + "   " + dashboard.currentLat.toFixed(5) + ", " + dashboard.currentLon.toFixed(5)
        }
    }
}
