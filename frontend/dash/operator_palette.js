.pragma library

// Colours of the operator's flags and messages by type
// (backend/dash/operator_messages.py TYPES). A flag is recognised by its
// colour alone, so these are the flag's real colours; the three message
// kinds get calm, dark fields.

var BACKGROUND = {
    "yellow":    "#FFD700",
    "safety":    "#FFF200",
    "red":       "#B03020",
    "green":     "#1A6B35",
    "blue":      "#1A4A80",
    "checkered": "#111111",
    "box":       "#7A3008",
    "pace":      "#1A2744",
    "msg":       "#1A1A2E"
}

function background(type) {
    return BACKGROUND[type] || "#1A1A2E"
}

function foreground(type) {
    return (type === "yellow" || type === "safety") ? "#111111" : "#FFFFFF"
}
