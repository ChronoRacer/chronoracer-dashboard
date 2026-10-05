# Ekran kierowcy: opis EDID

Panel w aucie (Waveshare 7,9", 1280×400, złącze HDMI-A-1) ma zawodną linię hotplug/DDC, więc przy
starcie Raspberry nie zawsze podawał swój opis (EDID). Opis jest dlatego wpisany na stałe w system:

- `/boot/firmware/cmdline.txt` → `drm.edid_firmware=HDMI-A-1:edid/cardash.bin video=HDMI-A-1:e`
- `/lib/firmware/edid/cardash.bin` = **`cardash-edid-fixed.bin`** z tego katalogu (128 B, sprawdzone `cmp`)

| plik | co |
|---|---|
| `cardash-edid.bin` | oryginał odczytany z panelu (256 B) |
| `cardash-edid-fixed.bin` | poprawiona wersja wgrana do `/lib/firmware/edid/cardash.bin` |
| `capture-hdmi1-edid.sh` | jednorazowy skrypt, który zapisał oryginał, gdy panel się zgłosił |

Te pliki to kopia źródłowa: system czyta wyłącznie `/lib/firmware/edid/cardash.bin`. Na nowej karcie SD
trzeba skopiować `cardash-edid-fixed.bin` w to miejsce i dopisać parametry do `cmdline.txt`.
