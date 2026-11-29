# Driver screen: EDID description

The panel in the car (Waveshare 7.9", 1280×400, HDMI-A-1 connector) has an unreliable hotplug/DDC line, so at
Raspberry boot it did not always provide its description (EDID). The description is therefore hard-wired into the system:

- `/boot/firmware/cmdline.txt` → `drm.edid_firmware=HDMI-A-1:edid/cardash.bin video=HDMI-A-1:e`
- `/lib/firmware/edid/cardash.bin` = **`cardash-edid-fixed.bin`** from this directory (128 B, checked with `cmp`)

This file is the source copy: the system reads only `/lib/firmware/edid/cardash.bin`. On a new SD card
`cardash-edid-fixed.bin` has to be copied to that location and the parameters added to `cmdline.txt`.

If the EDID ever has to be read from the panel again (when it responds, because it does not always respond):

    cat /sys/class/drm/card1-HDMI-A-1/edid > cardash-edid.bin
