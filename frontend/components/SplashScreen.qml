import QtQuick 6.8

// Electra Racing startup splash — the team's Mazda MX-5 NC (hardtop, wide-body,
// rear wing) in its real livery, drawn as vector art (assets/splash/*.svg).
//
// Sequence (~3.7 s):
//   0.0–0.9 s  car brakes in from the left: wheels roll from travel, motion-blur
//              ghosts and speed streaks fade with speed, suspension settles
//   0.9–1.2 s  headlamp + LED bar bloom, beam on the tarmac, wordmark slides in
//   1.2–2.9 s  F1 start lights count up and hold
//   2.9 s      lights out → GO flash → car launches off to the right
//   3.3–3.7 s  splash fades to reveal the dashboard
Rectangle {
    id: splash
    anchors.fill: parent
    color: "#05070b"

    readonly property color cBlue:  "#2f9de0"
    readonly property color cBlueL: "#7fd0ff"
    readonly property color cGreen: "#2ECC71"
    readonly property string brandFont: "AspireSCBlackOblique-Regular"

    // ── choreography state ─────────────────────────────────────────────────────
    property real speed: 1.0       // 0..1 — drives streaks, blur ghosts
    property real lightsOn: 0.0    // 0..1 — headlamp / LED bloom
    property int  litCount: 0      // F1 lights illuminated (0..5)
    property bool lightsOut: false

    signal finished()

    // ── car geometry (viewBox 1200×480, ground at y=400, axles at x=300/880 y=322, tyre r=90)
    readonly property real carW: Math.min(720, width * 0.56)
    readonly property real carH: carW * 0.4
    readonly property real cs:   carW / 1200          // viewBox → px
    readonly property real groundY: height * 0.80     // where the tyres touch on screen
    readonly property real carTop: groundY - 400 * cs
    readonly property real restX: width * 0.03        // parked position (left side)

    // ── backdrop: tarmac horizon + vignette ─────────────────────────────────────
    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0.00; color: "#0a0f17" }
            GradientStop { position: 0.55; color: "#05070b" }
            GradientStop { position: 0.80; color: "#080b10" }
            GradientStop { position: 1.00; color: "#030406" }
        }
    }
    // faint blue horizon glow behind the car
    Rectangle {
        width: parent.width * 1.2; height: 160
        anchors.horizontalCenter: parent.horizontalCenter
        y: splash.groundY - 150
        gradient: Gradient {
            GradientStop { position: 0.0; color: "transparent" }
            GradientStop { position: 1.0; color: "#0d2436" }
        }
        opacity: 0.55
    }
    // ground line
    Rectangle {
        anchors.left: parent.left; anchors.right: parent.right
        y: splash.groundY; height: 1
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0.0; color: "transparent" }
            GradientStop { position: 0.35; color: "#1e3a52" }
            GradientStop { position: 0.75; color: "#1e3a52" }
            GradientStop { position: 1.0; color: "transparent" }
        }
    }

    // ── speed streaks (right→left), intensity follows `speed` ───────────────────
    Item {
        id: streaks
        anchors.fill: parent
        opacity: 0.15 + splash.speed * 0.85
        Repeater {
            model: 18
            Rectangle {
                required property int index
                height: 1 + (index % 3)
                width: 90 + (index * 37) % 260
                radius: height / 2
                y: 20 + (index * 61) % (splash.height - 40)
                opacity: 0.18 + (index % 5) * 0.12
                gradient: Gradient {
                    orientation: Gradient.Horizontal
                    GradientStop { position: 0.0; color: "transparent" }
                    GradientStop { position: 1.0; color: index % 3 === 0 ? splash.cBlueL : "#4a6a86" }
                }
                NumberAnimation on x {
                    running: true; loops: Animation.Infinite
                    from: splash.width + 300; to: -400
                    duration: 380 + (index * 97) % 520
                    easing.type: Easing.Linear
                }
            }
        }
    }

    // ── the car ──────────────────────────────────────────────────────────────────
    Item {
        id: car
        width: splash.carW; height: splash.carH
        y: splash.carTop
        x: -width - 40                      // starts off-screen left
        transform: [
            Translate { id: settle; y: 0 },
            Rotation { id: pitch; origin.x: car.width * 0.5; origin.y: car.height * 0.83; angle: 0 }
        ]

        // headlight beam along the tarmac ahead of the nose (thin, low)
        Rectangle {
            x: car.width * 0.90; y: car.height * 0.70
            width: splash.width * 0.36; height: car.height * 0.15
            opacity: splash.lightsOn * 0.16
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0.0; color: "#bfe9ff" }
                GradientStop { position: 0.4; color: "#3aa0d8" }
                GradientStop { position: 1.0; color: "transparent" }
            }
        }

        // ground reflection (mirrored body, fades into the tarmac)
        Item {
            id: reflection
            width: car.width; height: car.height
            y: 2 * (400 * splash.cs) - car.height   // mirror around the ground line
            opacity: 0.16
            transform: Scale { yScale: -1; origin.y: reflection.height / 2 }
            Image { anchors.fill: parent; source: "../../assets/splash/mx5_body.svg"; sourceSize.width: car.width; smooth: true }
            Rectangle {   // fade the reflection out away from the ground
                anchors.fill: parent
                gradient: Gradient {
                    GradientStop { position: 0.0;  color: "#05070b" }
                    GradientStop { position: 0.35; color: "#05070b" }
                    GradientStop { position: 1.0;  color: "transparent" }
                }
            }
        }

        // motion-blur ghosts trailing the car (offset scales with speed)
        Repeater {
            model: 3
            Image {
                required property int index
                anchors.fill: parent
                source: "../../assets/splash/mx5_body.svg"; sourceSize.width: car.width; smooth: true
                x: -splash.speed * (index + 1) * car.width * 0.09
                opacity: splash.speed * (0.38 - index * 0.11)
            }
        }

        // body
        Image {
            id: body
            anchors.fill: parent
            source: "../../assets/splash/mx5_body.svg"
            sourceSize.width: car.width
            smooth: true
        }

        // wheels — rotation derived from distance travelled (real rolling), plus a
        // spin term while launching so they visibly light up.
        readonly property real wheelR: 90 * splash.cs
        property real spinExtra: 0
        Image {
            id: wheelRear
            source: "../../assets/splash/mx5_wheel.svg"; sourceSize.width: 2 * car.wheelR; smooth: true
            width: 2 * car.wheelR; height: width
            x: 300 * splash.cs - car.wheelR; y: 322 * splash.cs - car.wheelR
            rotation: ((car.x + car.spinExtra) / car.wheelR) * 57.2958
        }
        Image {
            id: wheelFront
            source: "../../assets/splash/mx5_wheel.svg"; sourceSize.width: 2 * car.wheelR; smooth: true
            width: 2 * car.wheelR; height: width
            x: 880 * splash.cs - car.wheelR; y: 322 * splash.cs - car.wheelR
            rotation: ((car.x + car.spinExtra) / car.wheelR) * 57.2958
        }

        // headlamp + LED bar bloom (true radial gradients from SVG)
        Image {
            source: "../../assets/splash/glow_round.svg"; smooth: true
            width: car.height * 0.42; height: width; sourceSize.width: width
            x: 1050 * splash.cs - width / 2; y: 250 * splash.cs - height / 2
            opacity: splash.lightsOn * 0.9
        }
        Image {
            source: "../../assets/splash/glow_bar.svg"; smooth: true
            width: car.height * 0.46; height: width / 3; sourceSize.width: width
            x: 1057 * splash.cs - width / 2; y: 331 * splash.cs - height / 2
            opacity: splash.lightsOn * 0.85
        }
        // tail lamp bloom (red) — lit together with the headlamps
        Image {
            source: "../../assets/splash/glow_tail.svg"; smooth: true
            width: car.height * 0.30; height: width; sourceSize.width: width
            x: 119 * splash.cs - width / 2; y: 215 * splash.cs - height / 2
            opacity: splash.lightsOn * 0.75
        }
    }

    // ── wordmark (right side) ───────────────────────────────────────────────────
    Item {
        id: wordmark
        width: splash.width * 0.36
        anchors.right: parent.right; anchors.rightMargin: splash.width * 0.035
        anchors.verticalCenter: parent.verticalCenter
        anchors.verticalCenterOffset: -8
        height: 140
        opacity: 0
        transform: Translate { id: wmSlide; x: 60 }

        Column {
            anchors.right: parent.right
            spacing: -2
            Text {
                anchors.right: parent.right
                text: "ELECTRA"
                color: "#FFFFFF"
                font.family: splash.brandFont; font.pixelSize: 62; font.letterSpacing: 2
            }
            Text {
                anchors.right: parent.right
                text: "RACING"
                color: splash.cBlue
                font.family: splash.brandFont; font.pixelSize: 32; font.letterSpacing: 9
            }
            Item { width: 1; height: 8 }
            Rectangle {   // underline sweep
                id: underline
                anchors.right: parent.right
                width: 0; height: 3; radius: 1.5
                gradient: Gradient {
                    orientation: Gradient.Horizontal
                    GradientStop { position: 0.0; color: "transparent" }
                    GradientStop { position: 0.6; color: splash.cBlue }
                    GradientStop { position: 1.0; color: "#FFFFFF" }
                }
            }
            Item { width: 1; height: 6 }
            Text {
                anchors.right: parent.right
                text: "MAZDA MX-5 NC  ·  2.0 MZR"
                color: "#7d8b99"
                font.pixelSize: 12; font.bold: true; font.letterSpacing: 5
            }
        }
    }

    // ── F1 start-light gantry (carbon bar, top centre) ──────────────────────────
    Rectangle {
        id: gantry
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.top: parent.top; anchors.topMargin: 14
        width: lightsRow.width + 36; height: 44; radius: 6
        color: "#0c0f13"; border.color: "#1e242c"; border.width: 1
        Row {
            id: lightsRow
            anchors.centerIn: parent
            spacing: 14
            Repeater {
                model: 5
                Rectangle {
                    required property int index
                    width: 24; height: 24; radius: 12
                    property bool on: !splash.lightsOut && (index < splash.litCount)
                    color: on ? "#ff2a1e" : "#1c0a0b"
                    border.color: on ? "#ff7a68" : "#33161a"; border.width: 2
                    Rectangle {   // glow ring
                        anchors.centerIn: parent
                        width: parent.width + 18; height: width; radius: width / 2
                        color: "transparent"; border.color: "#ff2a1e"; border.width: 3
                        opacity: parent.on ? 0.45 : 0
                        Behavior on opacity { NumberAnimation { duration: 100 } }
                    }
                    Behavior on color { ColorAnimation { duration: 80 } }
                }
            }
        }
    }
    Text {
        id: goText
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.top: gantry.bottom; anchors.topMargin: 6
        text: "LIGHTS OUT"
        color: splash.cGreen
        font.family: splash.brandFont; font.pixelSize: 18; font.letterSpacing: 6
        opacity: 0; scale: 0.8
    }
    Rectangle { id: goWash; anchors.fill: parent; color: splash.cGreen; opacity: 0 }

    // Absorb any touches while the splash is up.
    MouseArea { anchors.fill: parent }

    // ── choreography ────────────────────────────────────────────────────────────
    Component.onCompleted: intro.start()

    ParallelAnimation {
        id: intro
        // brake in from the left; wheels roll from car.x automatically
        NumberAnimation { target: car; property: "x"; from: -car.width - 40; to: splash.restX; duration: 950; easing.type: Easing.OutCubic }
        NumberAnimation { target: splash; property: "speed"; from: 1.0; to: 0.0; duration: 950; easing.type: Easing.OutQuad }
        // suspension settle as it stops: nose dips, then rebounds
        SequentialAnimation {
            PauseAnimation { duration: 640 }
            NumberAnimation { target: pitch;  property: "angle"; from: 0; to: 1.6; duration: 180; easing.type: Easing.OutQuad }
            NumberAnimation { target: pitch;  property: "angle"; to: 0; duration: 420; easing.type: Easing.OutElastic; easing.amplitude: 1.2; easing.period: 0.5 }
        }
        SequentialAnimation {
            PauseAnimation { duration: 640 }
            NumberAnimation { target: settle; property: "y"; from: 0; to: 5; duration: 180; easing.type: Easing.OutQuad }
            NumberAnimation { target: settle; property: "y"; to: 0; duration: 420; easing.type: Easing.OutElastic; easing.amplitude: 1.2; easing.period: 0.5 }
        }
        // lights bloom once stopped
        SequentialAnimation {
            PauseAnimation { duration: 820 }
            NumberAnimation { target: splash; property: "lightsOn"; from: 0; to: 1; duration: 260; easing.type: Easing.OutCubic }
        }
        // wordmark in
        SequentialAnimation {
            PauseAnimation { duration: 700 }
            ParallelAnimation {
                NumberAnimation { target: wordmark; property: "opacity"; from: 0; to: 1; duration: 320 }
                NumberAnimation { target: wmSlide;  property: "x"; from: 60; to: 0; duration: 420; easing.type: Easing.OutCubic }
                SequentialAnimation {
                    PauseAnimation { duration: 180 }
                    NumberAnimation { target: underline; property: "width"; from: 0; to: wordmark.width; duration: 420; easing.type: Easing.OutCubic }
                }
            }
        }
        onStopped: lightSeq.start()
    }

    // F1 lights: count up, hold, lights-out → launch → dismiss.
    Timer {
        id: lightSeq
        interval: 300; repeat: true
        property int step: 0
        onTriggered: {
            step++
            if (step <= 5) {
                splash.litCount = step
            } else if (step === 6) {
                // hold all five lit
            } else if (step === 7) {
                splash.lightsOut = true
                goAnim.start()
                launch.start()
            } else {
                lightSeq.stop()
                outro.start()
            }
        }
    }

    SequentialAnimation {
        id: goAnim
        ParallelAnimation {
            NumberAnimation { target: goText; property: "opacity"; from: 0; to: 1; duration: 120 }
            NumberAnimation { target: goText; property: "scale";   from: 0.8; to: 1.1; duration: 200; easing.type: Easing.OutBack }
            SequentialAnimation {
                NumberAnimation { target: goWash; property: "opacity"; from: 0; to: 0.18; duration: 80 }
                NumberAnimation { target: goWash; property: "opacity"; to: 0; duration: 320 }
            }
        }
    }

    // Launch: wheelspin, squat, streaks, then the car rockets off to the right.
    ParallelAnimation {
        id: launch
        NumberAnimation { target: splash; property: "speed"; from: 0; to: 1; duration: 380; easing.type: Easing.InQuad }
        NumberAnimation { target: car; property: "spinExtra"; from: 0; to: car.wheelR * 14; duration: 700; easing.type: Easing.InQuad }
        SequentialAnimation {
            NumberAnimation { target: pitch; property: "angle"; from: 0; to: -2.2; duration: 160; easing.type: Easing.OutQuad }
            NumberAnimation { target: pitch; property: "angle"; to: 0; duration: 300 }
        }
        SequentialAnimation {
            PauseAnimation { duration: 140 }
            NumberAnimation { target: car; property: "x"; to: splash.width + car.width; duration: 620; easing.type: Easing.InCubic }
        }
        NumberAnimation { target: splash; property: "lightsOn"; to: 0; duration: 300 }
    }

    // Fade the whole splash away to reveal the dash.
    SequentialAnimation {
        id: outro
        PauseAnimation { duration: 120 }
        NumberAnimation { target: splash; property: "opacity"; to: 0; duration: 380; easing.type: Easing.InCubic }
        ScriptAction { script: { splash.visible = false; splash.finished() } }
    }
}
