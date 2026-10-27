import QtQuick 6.8

// One of the three gauge slots: a frame, the module inside it and the
// slide animation between modules. `show(file, id, fromTop)` swaps the
// module with a vertical slide; `load(file, id)` puts it in place without
// one (first paint). The module gets its sectionIndex and moduleId from
// here, after it is created — only the instance that ends up in `main`
// gets the id, so the sliding-in copy never reports to the dash.
Rectangle {
    id: slot
    property int slotIndex: 0
    property int moduleId: -1
    readonly property bool selected: typeof dash !== "undefined" && dash !== null
                                     && dash.dashboardLevel === 2 && dash.selectedSection === slotIndex

    color: "#171920"
    border.color: selected ? "#29ABE2" : "#1f2129"
    border.width: 1
    radius: 16
    clip: true

    Behavior on border.color { ColorAnimation { duration: 200 } }

    property bool _animating: false

    function currentSource() { return main.source.toString() }

    function load(src, id) {
        moduleId = id
        main.source = src
    }

    function show(newSrc, id, fromTop) {
        moduleId = id
        if (_animating) {
            animIn.stop(); animOut.stop()
            main._swapping = false
            main.y = 0; main.z = 1
            incoming.y = height; incoming.z = 0
            incoming._pendingAnim = false
            incoming.source = ""
            _animating = false
        }
        // Compare resolved forms: an already-loaded module must short-circuit
        // instead of starting a slide that can leave the slot empty.
        if (Qt.resolvedUrl(newSrc).toString() === Qt.resolvedUrl(main.source).toString()) return
        _animating = true
        incoming._pendingFromTop = fromTop
        incoming._pendingAnim    = true
        incoming.z = 0
        incoming.source = newSrc
    }

    Loader {
        id: incoming
        width: parent.width; height: parent.height
        y: slot.height; z: 0
        property bool _pendingAnim:    false
        property bool _pendingFromTop: false
        onLoaded: {   // NB: not onStatusChanged — status stays Ready across a synchronous source swap
            if (item) item.sectionIndex = slot.slotIndex
            if (_pendingAnim) {
                _pendingAnim = false
                var enterY = _pendingFromTop ? -slot.height : slot.height
                var exitY  = _pendingFromTop ?  slot.height : -slot.height
                incoming.y = enterY
                animIn.from  = enterY; animIn.to  = 0;     animIn.start()
                animOut.from = 0;      animOut.to = exitY; animOut.start()
            }
        }
    }

    Loader {
        id: main
        objectName: "slotLoader" + slot.slotIndex
        width: parent.width; height: parent.height
        y: 0; z: 1
        property bool _swapping: false
        onLoaded: {
            if (item) { item.moduleId = slot.moduleId; item.sectionIndex = slot.slotIndex }
            if (_swapping) {
                _swapping = false
                main.y = 0; main.z = 1
                incoming.y = slot.height; incoming.z = 0
                incoming.source = ""
                slot._animating = false
                dash.layout_changed()   // pit-wall mirror: module now really on screen
            }
        }
    }

    NumberAnimation {
        id: animIn
        target: incoming; property: "y"
        duration: 280; easing.type: Easing.OutCubic
        onFinished: {
            animOut.stop()   // its final frame must not override the y=0 reset below
            incoming.z = 1; main.z = 0
            var newSrc = incoming.source.toString()
            if (main.source.toString() === newSrc) {
                main.y = 0; main.z = 1
                incoming.y = slot.height; incoming.z = 0
                incoming.source = ""
                slot._animating = false
                dash.layout_changed()
            } else {
                main._swapping = true
                main.source = newSrc
            }
        }
    }
    NumberAnimation {
        id: animOut
        target: main; property: "y"
        duration: 280; easing.type: Easing.OutCubic
    }
}
