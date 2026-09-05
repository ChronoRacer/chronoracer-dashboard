import QtQuick 6.8

// Racing startup splash referencing the Mazda MX-5 NC roadster.
// Sequence (~3.3 s): speed streaks + red roadster slides in + wordmark, then an
// F1 5-light start gantry counts up, holds, "lights out" → green GO flash, then
// the whole splash fades to reveal the dashboard.
Rectangle {
    id: splash
    anchors.fill: parent
    color: "#06090e"

    readonly property color cRed:  "#E10600"   // Mazda / F1 red
    readonly property color cCyan: "#29ABE2"
    readonly property bool  reduce: false       // could disable anims on weak HW

    property int  litCount: 0      // F1 lights illuminated (0..5)
    property bool lightsOut: false // "lights out, away we go"

    signal finished()

    // Dark vignette backdrop
    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0.0; color: "#0b1018" }
            GradientStop { position: 1.0; color: "#05070a" }
        }
    }

    // ── Speed streaks (motion lines flying right→left) ──────────────────────────
    Item {
        id: streaks
        anchors.fill: parent
        opacity: 0.55
        Repeater {
            model: 14
            Rectangle {
                height: 2 + (index % 3)
                width: 60 + (index * 17) % 180
                radius: height / 2
                y: (index * 53) % splash.height
                color: index % 4 === 0 ? splash.cRed : "#2a3a4a"
                opacity: 0.25 + (index % 5) * 0.12
                x: splash.width + width
                SequentialAnimation on x {
                    running: true; loops: Animation.Infinite
                    NumberAnimation {
                        from: splash.width + 200; to: -260
                        duration: 600 + (index * 120) % 900
                        easing.type: Easing.InQuad
                    }
                    PauseAnimation { duration: (index * 70) % 400 }
                }
            }
        }
    }

    // ── MX-5 NC roadster silhouette ─────────────────────────────────────────────
    Item {
        id: carWrap
        width: Math.min(560, splash.width * 0.46)
        height: width * 0.42
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.verticalCenter: parent.verticalCenter
        anchors.verticalCenterOffset: -18
        opacity: 0
        // slide in from the left
        x: -width
        transform: Translate { id: carSlide; x: 0 }

        // headlight glow
        Rectangle {
            width: parent.height * 0.9; height: width; radius: width / 2
            x: parent.width * 0.86; y: parent.height * 0.30
            gradient: Gradient {
                GradientStop { position: 0.0; color: "#aaffffff" }
                GradientStop { position: 0.4; color: "#33ffffff" }
                GradientStop { position: 1.0; color: "transparent" }
            }
            opacity: carWrap.opacity
        }

        Canvas {
            id: carCanvas
            anchors.fill: parent
            onPaint: {
                var ctx = getContext("2d")
                var w = width, h = height
                ctx.clearRect(0, 0, w, h)
                var g = h * 0.80          // ground line
                var rw = h * 0.17         // wheel radius
                var rxa = w * 0.26        // rear axle x
                var fxa = w * 0.74        // front axle x

                // body — red metallic gradient
                var grad = ctx.createLinearGradient(0, h * 0.18, 0, g)
                grad.addColorStop(0.0, "#ff3b35")
                grad.addColorStop(0.5, "#E10600")
                grad.addColorStop(1.0, "#7a0a08")
                ctx.fillStyle = grad
                ctx.beginPath()
                ctx.moveTo(w * 0.04, g)
                ctx.lineTo(w * 0.04, h * 0.56)
                ctx.quadraticCurveTo(w * 0.10, h * 0.40, w * 0.25, h * 0.38)   // rear deck → cockpit
                ctx.quadraticCurveTo(w * 0.33, h * 0.37, w * 0.40, h * 0.24)   // roll hoop / screen top
                ctx.lineTo(w * 0.45, h * 0.24)
                ctx.quadraticCurveTo(w * 0.50, h * 0.44, w * 0.60, h * 0.45)   // windshield rake → cowl
                ctx.quadraticCurveTo(w * 0.76, h * 0.41, w * 0.90, h * 0.48)   // long hood → nose
                ctx.quadraticCurveTo(w * 0.99, h * 0.52, w * 0.965, g)         // nose down to bumper
                ctx.closePath()
                ctx.fill()

                // subtle body highlight line
                ctx.strokeStyle = "#ff8a85"; ctx.lineWidth = 2
                ctx.beginPath()
                ctx.moveTo(w * 0.12, h * 0.50)
                ctx.quadraticCurveTo(w * 0.55, h * 0.46, w * 0.90, h * 0.52)
                ctx.stroke()

                // windshield glass
                ctx.fillStyle = "#1b3144"
                ctx.beginPath()
                ctx.moveTo(w * 0.42, h * 0.27)
                ctx.lineTo(w * 0.455, h * 0.27)
                ctx.quadraticCurveTo(w * 0.49, h * 0.42, w * 0.55, h * 0.43)
                ctx.lineTo(w * 0.44, h * 0.43)
                ctx.closePath()
                ctx.fill()

                // headlight
                ctx.fillStyle = "#fffbe8"
                ctx.beginPath(); ctx.arc(w * 0.91, h * 0.47, h * 0.05, 0, 2 * Math.PI); ctx.fill()

                // wheels
                function wheel(cx) {
                    ctx.fillStyle = "#0b0e13"
                    ctx.beginPath(); ctx.arc(cx, g, rw, 0, 2 * Math.PI); ctx.fill()
                    ctx.strokeStyle = "#29ABE2"; ctx.lineWidth = 3
                    ctx.beginPath(); ctx.arc(cx, g, rw * 0.98, 0, 2 * Math.PI); ctx.stroke()
                    ctx.fillStyle = "#1a2230"
                    ctx.beginPath(); ctx.arc(cx, g, rw * 0.42, 0, 2 * Math.PI); ctx.fill()
                    // spokes
                    ctx.strokeStyle = "#33485e"; ctx.lineWidth = 2
                    for (var i = 0; i < 5; i++) {
                        var a = i * 2 * Math.PI / 5
                        ctx.beginPath(); ctx.moveTo(cx, g)
                        ctx.lineTo(cx + Math.cos(a) * rw * 0.9, g + Math.sin(a) * rw * 0.9)
                        ctx.stroke()
                    }
                }
                wheel(rxa); wheel(fxa)

                // ground shadow (scaled circle → ellipse)
                ctx.fillStyle = "#000000"; ctx.globalAlpha = 0.35
                ctx.save()
                ctx.translate(w * 0.5, g + rw * 0.95)
                ctx.scale(1.0, 0.12)
                ctx.beginPath(); ctx.arc(0, 0, w * 0.46, 0, 2 * Math.PI); ctx.fill()
                ctx.restore()
                ctx.globalAlpha = 1.0
            }
        }
    }

    // ── Wordmark ────────────────────────────────────────────────────────────────
    Column {
        id: wordmark
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.top: carWrap.bottom
        anchors.topMargin: 6
        spacing: 1
        opacity: 0
        scale: 0.92

        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            text: "MAZDA"
            color: "#8a99a8"; font.pixelSize: 13; font.bold: true; font.letterSpacing: 10
        }
        Row {
            anchors.horizontalCenter: parent.horizontalCenter
            spacing: 10
            Text {
                text: "MX-5"
                color: "#FFFFFF"; font.pixelSize: 40; font.bold: true; font.letterSpacing: 4
                anchors.verticalCenter: parent.verticalCenter
            }
            Rectangle {
                width: 2; height: 34; color: splash.cRed
                anchors.verticalCenter: parent.verticalCenter
            }
            Column {
                anchors.verticalCenter: parent.verticalCenter
                spacing: 0
                Text { text: "MIATA"; color: splash.cRed; font.pixelSize: 16; font.bold: true; font.letterSpacing: 6 }
                Text { text: "NC · 2.0 MZR"; color: "#5a6b7a"; font.pixelSize: 10; font.bold: true; font.letterSpacing: 2 }
            }
        }
    }

    // ── F1 start-light gantry ────────────────────────────────────────────────────
    Row {
        id: gantry
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.top: parent.top
        anchors.topMargin: 26
        spacing: 14
        Repeater {
            model: 5
            Rectangle {
                required property int index
                width: 26; height: 26; radius: 13
                property bool on: !splash.lightsOut && (index < splash.litCount)
                color: on ? "#ff2a1e" : "#23090a"
                border.color: on ? "#ff6a55" : "#3a1416"; border.width: 2
                // glow when lit
                Rectangle {
                    anchors.centerIn: parent
                    width: parent.width + 16; height: width; radius: width / 2
                    color: "transparent"; border.color: "#ff2a1e"; border.width: 3
                    opacity: parent.on ? 0.5 : 0
                    Behavior on opacity { NumberAnimation { duration: 120 } }
                }
                Behavior on color { ColorAnimation { duration: 90 } }
            }
        }
    }

    // ── GO flash (lights out) ────────────────────────────────────────────────────
    Text {
        id: goText
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.top: gantry.bottom
        anchors.topMargin: 8
        text: "● LIGHTS OUT"
        color: "#2ECC71"
        font.pixelSize: 14; font.bold: true; font.letterSpacing: 4
        opacity: 0
        scale: 0.8
    }
    Rectangle {   // brief green wash on go
        id: goWash
        anchors.fill: parent
        color: "#2ECC71"
        opacity: 0
    }

    // bottom accent sweep
    Rectangle {
        anchors.bottom: parent.bottom
        anchors.left: parent.left; anchors.right: parent.right
        height: 3; color: "#11202c"
        Rectangle {
            height: parent.height; width: parent.width * 0.3
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0.0; color: "transparent" }
                GradientStop { position: 0.5; color: splash.cCyan }
                GradientStop { position: 1.0; color: "transparent" }
            }
            SequentialAnimation on x {
                running: true; loops: Animation.Infinite
                NumberAnimation { from: -splash.width * 0.3; to: splash.width; duration: 1400; easing.type: Easing.InOutSine }
            }
        }
    }

    // Absorb any touches while the splash is up.
    MouseArea { anchors.fill: parent }

    // ── Choreography ─────────────────────────────────────────────────────────────
    Component.onCompleted: intro.start()

    ParallelAnimation {
        id: intro
        // car slide + fade
        NumberAnimation { target: carWrap; property: "opacity"; from: 0; to: 1; duration: 420; easing.type: Easing.OutCubic }
        NumberAnimation { target: carSlide; property: "x"; from: -carWrap.width; to: 0; duration: 620; easing.type: Easing.OutCubic }
        // wordmark in (slightly delayed)
        SequentialAnimation {
            PauseAnimation { duration: 420 }
            ParallelAnimation {
                NumberAnimation { target: wordmark; property: "opacity"; from: 0; to: 1; duration: 300 }
                NumberAnimation { target: wordmark; property: "scale";   from: 0.92; to: 1; duration: 360; easing.type: Easing.OutBack }
            }
        }
        onStopped: lightSeq.start()
    }

    // F1 lights counter, hold, lights-out, then dismiss.
    Timer {
        id: lightSeq
        interval: 420; repeat: true
        property int step: 0
        onTriggered: {
            step++
            if (step <= 5) {
                splash.litCount = step
            } else if (step === 6) {
                // hold all five lit
            } else if (step === 7) {
                splash.lightsOut = true        // lights out!
                goAnim.start()
            } else {
                lightSeq.stop()
                outro.start()
            }
        }
    }

    SequentialAnimation {
        id: goAnim
        ParallelAnimation {
            NumberAnimation { target: goText;  property: "opacity"; from: 0; to: 1; duration: 140 }
            NumberAnimation { target: goText;  property: "scale";   from: 0.8; to: 1.1; duration: 200; easing.type: Easing.OutBack }
            SequentialAnimation {
                NumberAnimation { target: goWash; property: "opacity"; from: 0; to: 0.22; duration: 90 }
                NumberAnimation { target: goWash; property: "opacity"; to: 0; duration: 320 }
            }
        }
    }

    // Fade the whole splash away to reveal the dash.
    SequentialAnimation {
        id: outro
        PauseAnimation { duration: 220 }
        NumberAnimation { target: splash; property: "opacity"; to: 0; duration: 360; easing.type: Easing.InCubic }
        ScriptAction { script: { splash.visible = false; splash.finished() } }
    }
}
