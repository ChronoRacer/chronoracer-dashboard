import QtQuick 6.8

// The chequered flag: white squares on the dark field, `cell` px each.
Canvas {
    id: root
    property int cell: 50

    onCellChanged: requestPaint()
    onWidthChanged: requestPaint()
    onHeightChanged: requestPaint()
    onPaint: {
        var ctx = getContext("2d")
        ctx.clearRect(0, 0, width, height)
        ctx.fillStyle = "#FFFFFF"
        for (var row = 0; row * cell < height; row++)
            for (var col = row % 2; col * cell < width; col += 2)
                ctx.fillRect(col * cell, row * cell, cell, cell)
    }
}
