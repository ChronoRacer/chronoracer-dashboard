# Ekran kierowcy: opis EDID

Panel w aucie (Waveshare 7,9", 1280×400, złącze HDMI-A-1) ma zawodną linię hotplug/DDC, więc przy
starcie Raspberry nie zawsze podawał swój opis (EDID). Opis jest dlatego wpisany na stałe w system:

- `/boot/firmware/cmdline.txt` → `drm.edid_firmware=HDMI-A-1:edid/cardash.bin video=HDMI-A-1:e`
- `/lib/firmware/edid/cardash.bin` = **`cardash-edid-fixed.bin`** z tego katalogu (128 B, sprawdzone `cmp`)

Ten plik to kopia źródłowa: system czyta wyłącznie `/lib/firmware/edid/cardash.bin`. Na nowej karcie SD
trzeba skopiować `cardash-edid-fixed.bin` w to miejsce i dopisać parametry do `cmdline.txt`.

Gdyby trzeba było odczytać EDID z panelu jeszcze raz (gdy się zgłosi, bo nie zawsze się zgłasza):

    cat /sys/class/drm/card1-HDMI-A-1/edid > cardash-edid.bin
