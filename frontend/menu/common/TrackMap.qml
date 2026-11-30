import QtQuick 6.8
import common 1.0

// A track drawn from Python's map dict (backend/menu/screens/maps.py): metres
// east/north, north up, scaled to fit with a margin. No map tiles — works
// with no internet. Repaints only when the map or the size changes.
//
//   map = {line: [[x, y]…], closed, gates: [{a, b, label, role}],
//          marker: {a, b, label} | null, car: [x, y] | null}
Canvas {
    id: root
    property var map: null
    property real margin: 16

    onMapChanged: requestPaint()
    onWidthChanged: requestPaint()
    onHeightChanged: requestPaint()

    function _bounds(m) {
        var b = {minx: Infinity, maxx: -Infinity, miny: Infinity, maxy: -Infinity}
        function add(p) {
            if (!p) return
            b.minx = Math.min(b.minx, p[0]); b.maxx = Math.max(b.maxx, p[0])
            b.miny = Math.min(b.miny, p[1]); b.maxy = Math.max(b.maxy, p[1])
        }
        var i
        for (i = 0; i < (m.line || []).length; i++) add(m.line[i])
        for (i = 0; i < (m.gates || []).length; i++) { add(m.gates[i].a); add(m.gates[i].b) }
        if (m.marker) { add(m.marker.a); add(m.marker.b) }
        add(m.car)
        return b
    }

    onPaint: {
        var ctx = getContext("2d")
        ctx.reset()
        var m = root.map
        if (!m) return
        var b = _bounds(m)
        if (!isFinite(b.minx)) return
        var w = width - 2 * margin, h = height - 2 * margin
        var spanX = Math.max(b.maxx - b.minx, 1), spanY = Math.max(b.maxy - b.miny, 1)
        var s = Math.min(w / spanX, h / spanY)
        var ox = margin + (w - spanX * s) / 2, oy = margin + (h - spanY * s) / 2
        function X(p) { return ox + (p[0] - b.minx) * s }
        function Y(p) { return oy + (b.maxy - p[1]) * s }
        var midX = ox + spanX * s / 2, midY = oy + spanY * s / 2

        ctx.lineJoin = "round"
        ctx.lineCap = "round"
        var line = m.line || []
        if (line.length > 1) {
            ctx.globalAlpha = 0.55
            ctx.strokeStyle = String(Theme.bone)
            ctx.lineWidth = 3
            ctx.beginPath()
            ctx.moveTo(X(line[0]), Y(line[0]))
            for (var i = 1; i < line.length; i++) ctx.lineTo(X(line[i]), Y(line[i]))
            if (m.closed) ctx.closePath()
            ctx.stroke()
            ctx.globalAlpha = 1.0
        }

        // Where a gate's label goes: `reach` past the point (ex, ey) in the
        // direction (ux, uy), kept inside the canvas; `moved` says how far the
        // canvas edge pushed it back.
        function labelSpot(ex, ey, ux, uy, tw) {
            var th = 15
            var reach = 7 + Math.abs(ux) * tw / 2 + Math.abs(uy) * th / 2
            var x = ex + ux * reach, y = ey + uy * reach
            var cx = Math.min(Math.max(x, tw / 2 + 2), width - tw / 2 - 2)
            var cy = Math.min(Math.max(y, th / 2 + 2), height - th / 2 - 2)
            return {x: cx, y: cy, w: tw, moved: Math.abs(cx - x) + Math.abs(cy - y)}
        }
        var placed = []                                  // labels drawn so far
        function clashes(spot) {
            for (var i = 0; i < placed.length; i++)
                if (Math.abs(spot.x - placed[i].x) < (spot.w + placed[i].w) / 2 + 3
                        && Math.abs(spot.y - placed[i].y) < 17)
                    return true
            return false
        }

        // A 30 m gate is a few pixels on a 4 km circuit: draw it at least
        // `minGate` px long (same centre and direction) so it can be seen.
        var minGate = 24
        function gate(g, colour, widthPx) {
            var ax = X(g.a), ay = Y(g.a), bx = X(g.b), by = Y(g.b)
            var len = Math.sqrt((bx - ax) * (bx - ax) + (by - ay) * (by - ay))
            if (len > 0 && len < minGate) {
                var cx = (ax + bx) / 2, cy = (ay + by) / 2, k = minGate / len
                ax = cx - (cx - ax) * k; ay = cy - (cy - ay) * k
                bx = cx + (bx - cx) * k; by = cy + (by - cy) * k
            }
            ctx.strokeStyle = colour
            ctx.lineWidth = widthPx
            ctx.beginPath()
            ctx.moveTo(ax, ay)
            ctx.lineTo(bx, by)
            ctx.stroke()
            if (g.label) {
                // Off the line and clear of other labels: past the gate's end
                // farther from the middle of the map (outside the loop), else
                // beside that end, else past the inner end.
                var outB = (bx - midX) * (bx - midX) + (by - midY) * (by - midY)
                         >= (ax - midX) * (ax - midX) + (ay - midY) * (ay - midY)
                var ex = outB ? bx : ax, ey = outB ? by : ay, ix = outB ? ax : bx, iy = outB ? ay : by
                var gl = Math.sqrt((ex - ix) * (ex - ix) + (ey - iy) * (ey - iy)) || 1
                var ux = (ex - ix) / gl, uy = (ey - iy) / gl
                ctx.font = "600 15px 'Saira'"
                var tw = ctx.measureText(g.label).width
                var spots = [labelSpot(ex, ey, ux, uy, tw), labelSpot(ex, ey, -uy, ux, tw),
                             labelSpot(ex, ey, uy, -ux, tw), labelSpot(ix, iy, -ux, -uy, tw)]
                var spot = null
                for (var k = 0; k < spots.length && spot === null; k++)
                    if (spots[k].moved <= 4 && !clashes(spots[k])) spot = spots[k]
                if (spot === null) {
                    spot = spots[0]
                    for (k = 1; k < spots.length; k++)
                        if (spots[k].moved < spot.moved) spot = spots[k]
                }
                placed.push(spot)
                ctx.fillStyle = colour
                ctx.textAlign = "center"
                ctx.textBaseline = "middle"
                ctx.fillText(g.label, spot.x, spot.y)
            }
        }
        var gates = m.gates || []
        for (var j = 0; j < gates.length; j++)
            gate(gates[j], gates[j].role === "start" ? String(Theme.bone) : String(Theme.slateHi),
                 gates[j].role === "start" ? 5 : 3)
        if (m.marker) gate(m.marker, String(Theme.amber), 5)

        if (m.car) {
            ctx.beginPath()
            ctx.arc(X(m.car), Y(m.car), 7, 0, 2 * Math.PI)
            ctx.fillStyle = String(Theme.fresh)
            ctx.fill()
            ctx.lineWidth = 2
            ctx.strokeStyle = String(Theme.asphalt)
            ctx.stroke()
        }
    }
}
