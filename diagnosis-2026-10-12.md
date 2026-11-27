# Analiza awarii z 12 października 2026

Czas lokalny: Europe/Berlin (UTC+02). Analiza wykonana około 15:05.

## Wniosek

Główny proces keepalive nie zakończył się błędem w analizowanym okresie.
Wyjście Nubert zniknęło po błędzie otwarcia urządzenia ALSA przez PipeWire.
Pomocnicze procesy keepalive od tego momentu odmawiają odtwarzania, ponieważ
nie znajdują zweryfikowanego wyjścia. Nie wybierają innego urządzenia.

## Kolejność zdarzeń

| Czas | Zdarzenie |
| --- | --- |
| 08:35–12:06 | Kolejne próby WAV zakończone komunikatem `WAV playback completed`. |
| 12:06:32 | Brak uprawnionej odblokowanej sesji; keepalive wstrzymuje sygnały. |
| 13:32:48 | Sesja znów aktywna; rozpoczęcie opóźnienia 30 s. |
| 13:33–14:29 | Kolejne próby WAV kończą się poprawnie. |
| 14:29:20–14:29:25 | Ostatni poprawnie zakończony sygnał; serial wyjścia 1421. |
| 14:36:53 | PipeWire: `'front:0': playback open failed: Device or resource busy`; Nubert przechodzi z `suspended` do `error`. |
| 14:36:53 | WirePlumber trzykrotnie raportuje `wp_properties_get: assertion 'self != NULL' failed`; Plasma traci obiekty wyjścia i monitora Nubert. |
| 14:36:54 | WirePlumber: `Failed to create ALSA node ... PipeWire proxy destroyed`. |
| 14:43:20 | Następna zaplanowana próba keepalive odmawia odtwarzania: `Verified sink absent or ambiguous`. |
| 14:43–15:04 | Główny proces nadal pracuje i uruchamia kolejne nieudane próby mniej więcej co 36 s. |

Awaria zaczęła się **7 min 28 s po zakończeniu sygnału**, a następna zaplanowana
próba nastąpiła **6 min 27 s po awarii**. W momencie pierwszego błędu brak
w dzienniku próby keepalive. Nie ma dowodu, że jego odtwarzanie bezpośrednio
spowodowało błąd; wpływu pośredniego nie można wykluczyć.

To ten sam rodzaj błędu co 11 października o 15:41, przy wcześniejszej metodzie
odtwarzania. Zmiana z surowego PCM na WAV przez paplay nie wyeliminowała tej
awarii. Silniejszy lub dłuższy sygnał nie przywróci brakującego wyjścia.

## Stan i ograniczenia obserwacji

- Zainstalowany skrypt jest identyczny z wersją projektu. Zainstalowana usługa
  używa `--watch-session` i ma symlink w `graphical-session.target.wants`.
- Nubert nadal figuruje w `/proc/asound/cards` jako karta 0; USB jest obecne.
  W oknie 14:28–14:45 nie znaleziono wpisu jądra o odłączeniu/resetowaniu
  Nubert ani o uśpieniu komputera. Nie dowodzi to prawidłowego stanu sprzętu.
- USB `power/control=on`, `runtime_status=active` w chwili odczytu.
- `/proc/asound/card0/stream0` raportuje playback Running; parametry PCM:
  S32_LE, stereo, 48 kHz. Nie potwierdza to wybudzenia wzmacniacza ani
  obecności wyjścia w PipeWire.
- Odczyt statusu PCM pokazuje `owner_pid: 0`, `appl_ptr: 0` i duże ujemne
  opóźnienie. Sandbox nie pokazuje procesów hosta ani `/dev/snd`; z tych
  odczytów nie można wiarygodnie ustalić właściciela urządzenia ani uznać,
  że nie istnieje proces, który je zajmuje.
- `systemctl --user`, `pactl` i sprawdzenie właścicieli przez `fuser` są
  zablokowane/ograniczone w sandboxie. Aktualny graf wymaga odczytu w terminalu
  desktopowym. Zachowany `pw-dump.json` pochodzi z 11 października o 18:42,
  więc nie jest dowodem aktualnego stanu.
- Dziennik nie wskazuje, kto lub co spowodowało zajęcie PCM. W badanym okresie
  występowała aktywność VirtualBox, ale brak dowodu łączącego ją z audio.

## Następny krok

Przed odłączeniem USB lub inną próbą naprawy zapisać aktualny graf i sprawdzić
właściciela PCM w zwykłym terminalu. Te polecenia nie wysyłają audio:

```sh
cd ~/Projects/nubert-keepalive
pactl list short sinks
fuser -v /dev/snd/*
cat /proc/asound/card0/pcm0p/sub0/status
pw-dump > pw-dump.json
```

Jeżeli `fuser` wskaże właściciela playback PCM, należy sprawdzić ten konkretny
proces przed podejmowaniem zmian. Nie zatrzymano żadnej aplikacji ani demona
audio; nie zmieniono głośności, domyślnego wyjścia, profilu ani konfiguracji USB.

Osobną wadą obecnego skryptu jest ponawianie prób przy nieobecnym urządzeniu
co około 36 s. Powoduje to nadmiar wpisów i procesów pomocniczych; w tej
analizie nie wprowadzano zmian kodu. Rzadsze ponawianie i rozróżnienie
nieobecnego urządzenia od anulowania przez sesję poprawią diagnostykę, lecz
nie usuną przyczyny błędu ALSA.

## Aktualizacja po zrzucie z 19:57:55

Nowy `pw-dump.json` potwierdza, że problem nadal trwa:

- Nubert jest obecny jako `PipeWire:Interface:Device`, id 43, serial 1417,
  z poprawnym identyfikatorem USB i aktywnym profilem 3
  `output:analog-stereo`. Nie został przełączony na profil `off`.
- Nie ma żadnego węzła Audio/Sink Nubert. Jedynym Audio/Sink jest wirtualny
  `auto_null`, id 95, serial 2332. Id 95 nie oznacza już dawnego fizycznego
  wyjścia; numery id są ponownie wykorzystywane.
- Firefox ma dwa aktywne połączenia do `auto_null`. Brak innych strumieni
  odtwarzania w tej migawce. To obraz zastany, nie wynik przekierowania
  wykonanego przez analizującego agenta.
- Główny proces keepalive (PID z dziennika 1813563) nadal ponawia próby i
  odmawia odtwarzania na niewłaściwe urządzenie.
- Odczyt `/proc/asound/card0/pcm0p/sub0/status` około 19:58 zwraca `closed`,
  podczas gdy około 15:05 raportował `RUNNING`. Stan PCM zmienił się, ale
  wyjście PipeWire nie zostało odtworzone. Brak nowego wpisu o jego udanej
  rekonstrukcji w odczytanym dzienniku.

Nie otrzymano wyniku desktopowego `fuser`; nie jest on częścią `pw-dump`.
Zrzut nie identyfikuje procesu, który mógł zająć PCM o 14:36:53, i aktualny
stan `closed` nie pozwala odtworzyć wcześniejszego właściciela. Dowody zawężają
problem do nieudanego otwarcia i odtworzenia wyjścia ALSA/PipeWire, lecz nie
ustalają pierwotnej przyczyny. Restart samego keepalive ani zwiększenie sygnału
nie odtworzą tego wyjścia. Nie zmieniono kodu ani działających usług.

## Po fizycznym włączeniu głośnika — zrzut 21:36:02

Użytkownik włączył głośnik fizycznie i zapisał kolejny zrzut. Nadal obecna jest
karta Nubert id 43 / serial 1417 z profilem `output:analog-stereo`, ale brak
jej węzła Audio/Sink. Jedynym wyjściem pozostaje `auto_null` id 95 / serial
2332, do którego prowadzą dwa aktywne połączenia Firefoksa.

PCM playback karty 0 nadal ma stan `closed`; USB jest `active`, z
`power/control=on`. W odczytanych dziennikach jądra i usług audio od 19:55
nie ma nowych wpisów. Nie widać ponownej enumeracji USB ani próby odtworzenia
wyjścia po fizycznym włączeniu głośnika. Brak dowodu na utrzymującą się
blokadę przez konkretny proces; znany błąd zajętości pochodzi z 14:36:53.

Włączenie wzmacniacza nie przywróciło utraconego wyjścia PipeWire. Następny
test może polegać na ponownym podłączeniu tylko kabla USB Nubert, co wcześniej
przywróciło wyjście. Nie wykonano resetu USB, przełączenia profilu ani restartu
usług audio.

## Po ponownym podłączeniu USB — zrzut 21:38:46

Dziennik jądra potwierdza odłączenie USB o 21:38:31 i ponowne wykrycie tego
samego modelu/VID/PID o 21:38:33. Powstały nowa karta PipeWire id 92 / serial
2928 oraz prawidłowe wyjście Nubert id 69 / serial 2929, w stanie `running`,
bez błędu. Firefox ma dwa aktywne połączenia do Nubert; `auto_null` nie ma
już w zrzucie.

Sprawdzenie funkcjami `resolve` i `sink_busy` z rzeczywistego skryptu na
zapisanej migawce potwierdziło target serial 2929 i brak aktywnego strumienia
spoza Firefoksa. Nie wykonywano odtwarzania w ramach tego sprawdzenia.

Główny proces keepalive pozostał ten sam (PID 1813563 według dziennika).
Sam rozpoznał nowe wyjście: o 21:38:37 rozpoczął próbę WAV na serial 2929,
a o 21:38:43 zapisał `WAV playback completed`. Nie był potrzebny restart
keepalive ani usług audio. Odczyt PCM pokazuje RUNNING z aktualizowanymi
wskaźnikami sprzętu/aplikacji i dodatnim opóźnieniem.

Test potwierdza przywrócenie wyjścia i zakończenie odtwarzania po ponownym
podłączeniu USB. Nie potwierdza stanu LED/wzmacniacza ani usunięcia przyczyny
pierwotnego błędu `Device or resource busy`. Awaria dotyczyła utraty wyjścia,
a mechanizm ponownego wyszukania Nubert przez keepalive zadziałał poprawnie.

## Audyt zasilania USB i możliwość naprawy

Odczyty wykonano po ponownym podłączeniu USB, gdy wyjście działało. Nie są
zapisem ustawień dokładnie w momencie awarii o 14:36:53.

| Element | Ustawienie i stan | Wniosek |
| --- | --- | --- |
| Nubert `1-4.4`, `2fc6:f801` | `power/control=on`, `runtime_status=active`, `authorized=1`, czas runtime suspend 0 ms od podłączenia | Autosuspend tego urządzenia wyłączony. |
| Interfejsy `1-4.4:1.0`, `:1.1`, `:1.2` | Autoryzowane, klasa USB Audio | Brak nieautoryzowanego interfejsu. |
| Port huba `1-4-port4` | `pm_qos_no_power_off=1`, `runtime_status=active` | Port nie jest obecnie wyłączony przez runtime PM. |
| Hub `1-4`, `05e3:0608` | `control=auto`, `runtime_status=active`, suspend 2660 ms od startu | Ma politykę autosuspend, ale brak dowodu jego zawieszenia podczas awarii. |
| Root hub `usb1` i kontroler `0000:00:14.0` | Aktywne | To tor Nubert. |
| Kontroler `0000:3d:00.0`, `usb3`/`usb4` | Błąd wznowienia o 08:08:02, obecnie suspended | Inny kontroler niż tor Nubert; nie przypisano mu awarii Nubert. |

Globalny parametr `usbcore.autosuspend=2` ustawia domyślne opóźnienie; nie
znosi lokalnego `power/control=on`. Zgodnie z
[dokumentacją USB PM jądra](https://cdn.kernel.org/doc/html/latest/driver-api/usb/power-management.html)
`on` wznawia urządzenie i blokuje jego autosuspend, a hub nie jest uznawany za
bezczynny, dopóki nie zostaną zawieszone jego urządzenia podrzędne. Nie zmieniano
parametru globalnego, ustawień huba ani kontrolera.

### Znalezione ustawienia użytkownika/systemu

- `/etc/systemd/system/disable-xhci-wakeup.service` zapisuje `XHCI` do
  `/proc/acpi/wakeup` przy starcie. Dziennik potwierdza jednorazowe wykonanie
  11 października o 13:20:43; aktualny stan XHCI to disabled. Dotyczy możliwości
  wybudzenia całego systemu przez XHCI. Nie znaleziono dowodu, że odcina Nubert
  w trakcie aktywnej sesji. Nie zmieniano tej usługi.
- Konfiguracja KDE: `AutoSuspendAction=0` na AC, wygaszenie ekranu po 1800 s
  lub 300 s przy blokadzie. Samo wygaszenie ekranu nie jest w tym odczycie
  poleceniem wyłączenia USB Nubert.
- Jedyny znaleziony plik użytkownika WirePlumber, `00-plasma-pa.conf`, zmienia
  nazwy/opisy wyjścia Nubert. Nie ustawia wyłączenia urządzenia ani suspend.
- W przeszukanych konfiguracjach nie znaleziono niestandardowej reguły
  autosuspend dla `2fc6:f801`, Nubert ani `snd_usb_audio`. TLP i powertop nie
  figurują jako zainstalowane pakiety; power-profiles-daemon jest zainstalowany.
- Zrzut Nubert: `node.pause-on-idle=false`, brak jawnej właściwości
  `session.suspend-timeout-seconds`. Zgodnie z
  [dokumentacją WirePlumber 0.5.18](https://pipewire.pages.freedesktop.org/wireplumber/daemon/configuration/alsa.html)
  standardowy timeout suspend wynosi 5 s. Obydwie awarie faktycznie zaczynały
  się przy próbie otwarcia węzła ze stanu suspended. To trop do dalszego testu,
  nie dowód przyczyny. Wartość 0 wyłącza suspend i zajmuje ALSA na stałe;
  nie zastosowano jej ani globalnie, ani na Nubert.

### Polecenie wakeup a brak wyjścia

`power/wakeup` służy do sterowania zdarzeniami wybudzenia wysyłanymi przez
urządzenie do komputera; nie jest poleceniem włączenia wzmacniacza. Nubert
nie udostępnia tego pliku w odczytanym sysfs. Zapis `on` do `power/control`
nie powinien być traktowany jako naprawa tej awarii: urządzenie już miało
wartość `on`, a utracony został węzeł PipeWire. Nie wykazano dostępności
udokumentowanego, specyficznego polecenia USB włączającego wzmacniacz.

### Przygotowany skrypt `nubert-usb-recover.py`

Domyślny tryb jest tylko odczytem. Rozpoznaje dokładnie jedno urządzenie
`2fc6:f801`, weryfikuje jego kartę w świeżym grafie PipeWire, drukuje stan
USB, węzłów i wszystkich PCM tej karty. Nie korzysta z zapisanej migawki do
podejmowania decyzji o naprawie.

```sh
cd ~/Projects/nubert-keepalive
python3 nubert-usb-recover.py
```

Opcjonalny, jawnie wywołany tryb naprawy:

```sh
sudo python3 nubert-usb-recover.py --recover
```

Wymaga odblokowanej aktywnej sesji desktopowej użytkownika wywołującego sudo,
obecnej i już autoryzowanej karty Nubert, profilu `output:analog-stereo`, braku
wszystkich jej węzłów i stanu `closed` wszystkich PCM (także capture).
Kontrolę powtarza po 3 s i sprawdza tożsamość USB przed zapisem.

Operacja zapisuje 0, a następnie 1 do `authorized` tylko tego urządzenia:
logicznie odłącza i ponownie udostępnia jego interfejsy. Jest to mechanizm
[autoryzacji USB jądra](https://cdn.kernel.org/doc/html/latest/usb/authorization.html),
**nie elektryczny restart portu ani dokładny odpowiednik wypięcia kabla**.
Ponowne utworzenie wyjścia nie jest gwarantowane. Skrypt czeka do 10 s na
powrót zweryfikowanego wyjścia i nie ponawia resetu w pętli.

Przy zwykłym wyjątku, Ctrl+C lub SIGTERM próbuje przywrócić autoryzację w
`finally`. SIGKILL, awaria kernela lub zniknięcie urządzenia mogą uniemożliwić
przywrócenie. Kontrole zmniejszają ryzyko, ale nie mogą atomowo zablokować
innej aplikacji przed otwarciem ALSA między sprawdzeniem a operacją. Dlatego
skrypt nie jest automatycznie uruchamianą usługą i odmawia operacji na
istniejącym wyjściu, nawet gdy ma ono stan suspended.

Skrypt nie restartuje PipeWire/WirePlumber, nie zapisuje reguł systemowych,
nie wywołuje zmiany głośności/default output i nie wysyła sygnału audio.
Po ponownym pojawieniu się wyjścia dotychczasowy keepalive może je sam
rozpoznać. Nieznana przyczyna blokady nadal wymaga obserwacji.

### Walidacja i granice

Pięć nowych testów offline sprawdza brak/duplikację urządzenia, niewłaściwy
profil, istniejące wyjście, zajęty PCM, brak sesji, zmianę tożsamości USB,
przywrócenie autoryzacji po przerwaniu i oczekiwanie na powrót wyjścia.
Używają katalogów tymczasowych i mocków; nie dotykają USB komputera.
Łącznie 19 testów projektu przechodzi. Próba rzeczywistego odczytu przez
skrypt została zablokowana na połączeniu `pw-dump` przez sandbox.
Nie wykonano logicznego odłączenia ani testu naprawy podczas rzeczywistej
awarii. Nie zainstalowano ani nie uruchomiono automatycznej naprawy.

## Silniejszy trop: VirtualBox otwierający domyślne ALSA

Dalszy audyt wykazał potencjalny konflikt aplikacji z PipeWire:

- Wszystkie trzy zarejestrowane VM mają `AudioAdapter driver=ALSA`, wyjście
  audio włączone. Nie zmieniano plików VM i nie zatrzymywano maszyn.
- Log aktywnej tego dnia VM: `ALSA: Using output device "default"` o
  **14:30:43**, przed błędem PipeWire o **14:36:53**. Kolejna próba `default`
  o 14:43:35. Czasy przeliczone z czasu otwarcia logu UTC i offsetów wpisów;
  dokładność około 1 s.
- Log z 11 października pokazuje wcześniejsze błędy zajętości po stronie VM,
  a następnie wpis `Using output device "default"` o **15:38:53** bez
  sąsiadującego błędu otwarcia. PipeWire zgłasza zajętość o **15:41:17**.
- ALSA `defaults.pcm.card=0`; card0 to Nubert. Nie ma `/etc/asound.conf`,
  `~/.asoundrc` ani `~/.config/alsa/asoundrc`. W aktywnym katalogu
  `/etc/alsa/conf.d` są definicje nazwanych wtyczek PipeWire/PulseAudio,
  ale **nie ma** `99-pipewire-default.conf` ani `99-pulseaudio-default.conf`
  zastępujących `pcm.!default`. Pliki te istnieją w `/usr/share`, ale nie
  są włączone w odczytanej konfiguracji. Pakiet pipewire-alsa nie jest
  zainstalowany.
- Standardowy `pcm/default.conf` kieruje do definicji karty; USB-Audio
  korzysta z urządzenia sprzętowego/dmix, nie z serwera PipeWire. Tym samym
  backend ALSA `default` VM może konkurować z otwarciem sprzętu przez PipeWire.
  Nie przeprowadzano próby otwarcia ALSA w trakcie muzyki.

Wpis VirtualBox `The ALSAAudio plugin for pulse audio is being used (pulse)`
może wprowadzać w błąd: w
[kodzie backendu VirtualBox](https://raw.githubusercontent.com/VirtualBox/virtualbox/main/src/VBox/Devices/Audio/DrvHostAudioAlsa.cpp)
jest emitowany podczas enumeracji nazwanych wtyczek PCM. Potwierdza wykrycie
wtyczki `pulse`, a nie przekierowanie używanego przez VM `default` do niej.

**Najsilniejsza obecnie hipoteza:** VM przejmuje ALSA Nubert w chwili, gdy
PipeWire zwolnił je po suspend. Przy następnej próbie otwarcia PipeWire dostaje
EBUSY, a WirePlumber traci węzeł i nie odtwarza go po późniejszym zwolnieniu
PCM. Wyjaśnia to aktywne USB, zajętość zamiast odłączenia i przejście do
`auto_null`. To wniosek z konfiguracji i korelacji czasowej — brak bezpośredniego
zapisu właściciela PCM o 14:36:53, więc nie uznano przyczyny za udowodnioną.

Preferowany test zapobiegawczy: po normalnym wyłączeniu konkretnej VM ustawić
w jej ustawieniach Audio **Host Audio Driver = PulseAudio**, następnie
powtórzyć scenariusz z uruchomioną VM i keepalive. Zmiana dotyczy tylko VM,
bez zmiany globalnego `default` ALSA, instalowania pipewire-alsa ani blokowania
suspend dla wszystkich kart. VirtualBox dokumentuje wybór ALSA/PulseAudio
na Linuksie w [ustawieniach audio](https://docs.oracle.com/en/virtualization/virtualbox/6.0/user/settings-audio.html).
Nie wykonano tej zmiany. Próba odczytu `VBoxManage modifyvm --help` nie
zakończyła się w sandboxie; przerwano tylko tę uruchomioną komendę.

Skrypt naprawczy pozostaje planem awaryjnym do jawnego testu. Usunięcie
konfliktu backendu VM ma wyższy priorytet niż automatyczny reset USB, który
mógłby maskować przyczynę i przy zajętym ALSA i tak musi odmówić działania.
