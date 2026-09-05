# Diagnoza OBD — 2026-09-03 — ubogie mieszanie / misfire

Auto: 2007 Mazda MX-5 NC (2.0 LF-VE). Dane z OBD (ELM327 vLinker, monitor + poll).

## Objawy (zgłoszone przez kierowcę)
- Silnik „chodzi jak na 3 gary" (nierówna praca).
- **Gaśnie na wolnych obrotach**, trzyma się tylko na gazie.
- Wystąpiło pod koniec sesji (~15:00), po kilku godzinach jazdy.

## Kody błędów (DTC)
- **Brak** kodów zapisanych (Mode 03) i oczekujących (Mode 07). MIL **zgaszona**.
- (NC często nie zapala MIL od razu; monitor misfire potrzebuje kilku cykli.)

## Kluczowe ustalenie: narastające ubogie mieszanie przez całą sesję
Trend korekt paliwa (30-min okna), z `fuel_trim_extract.csv`:

    okno    STFT(śr/max)   LTFT(śr/max)   rpm_max  STFT_w_limicie(+25%)
    09:00    -0.6/ +2.3    +7.8/+10.2    4630   0
    09:30    -0.4/ +2.3    +9.9/+11.7    4268   0
    10:00    +0.3/ +7.8   +11.7/+14.1    7101   0
    10:30    +0.0/ +7.8   +12.7/+18.0    7114   0
    11:00    +0.4/+16.4   +12.8/+18.8    7252   0
    11:30    +0.7/ +5.5   +13.0/+18.0    6829   0
    12:00    +0.3/+14.1   +15.7/+18.0    7250   0
    12:30    +0.6/+13.3   +14.5/+20.3    6980   0
    13:00    +0.2/+25.0   +13.3/+20.3    7188   3
    13:30    +0.2/+25.0    +9.2/+18.0    6786   3
    14:00    +0.0/ +0.8    +8.4/+18.0    6644   0
    14:30    +0.0/ +0.0    +7.1/+18.0    6718   0
    15:00   +17.7/+25.0    +0.0/ +0.0    3441   8   <-- awaria

Sesja: STFT min −7.8 / max +25.0 / śr +0.7. LTFT min 0 / max +20.3 / **śr +11.4**.

### Odczyt na żywo w trakcie awarii (~15:24, silnik na ~3000 rpm podgazowywany)
- **STFT +20.3% … +25% (limit)** — ECU dolewa maksimum paliwa.
- LTFT 0.0 (zresetowana), lam_cmd 0.996, lam_o2 0.948, MAF 7.7 g/s, MAP 65 kPa, load 14%.
- **rpm nie przekracza ~3400** — praca na (prawdopodobnie) 3 cylindrach.

## Interpretacja
Przez ~4 h ECU kompensowało **coraz uboższą mieszankę** (LTFT +8 → +16%), aż
zabrakło zapasu (STFT wbity w +25%) i silnik wpadł w **ubogi misfire**. To wzorzec
**progresywnego niedoboru paliwa lub nadmiaru fałszywego powietrza** — nie nagła
awaria pojedynczej cewki.

### Prawdopodobne przyczyny (od najbardziej pasującej do trendu)
1. **Zasilanie paliwem nie nadąża** — słabnąca pompa / zapchany filtr / spadające
   ciśnienie / regulator. Najlepiej pasuje do wielogodzinnego narastania. → **zmierzyć ciśnienie paliwa.**
2. **Zapychające się wtryskiwacze** (progresywnie mniejsza dawka).
3. **Narastająca nieszczelność ssania/podciśnienia** (fałszywe powietrze).
4. **Dryf MAF** (zaniża powietrze).

Mało prawdopodobne: nagła awaria zapłonu (brak 4-godzinnego narastania).

## Rekomendacja
Zacząć od **pomiaru ciśnienia paliwa** (pompa/filtr/regulator). Równolegle:
kontrola węży podciśnienia, test wtryskiwaczy, czyszczenie/kontrola MAF.
Przy następnym odpaleniu — złapać STFT/LTFT/lambdę/ciśnienie paliwa na żywo.

## Pliki w tym folderze
- `obd_full_log_2026-09-03.csv` — pełny log sesji (wszystkie kanały, 5 s).
- `fuel_trim_extract.csv` — wyciąg: czas + rpm/MAP/MAF/load/throttle/STFT/LTFT/lambda/temp/napięcie (tylko próbki z korektami).
- Skrypty odczytu: `~/read_fuel.py` (live paliwo), DTC przez python-obd Mode 03/07.
