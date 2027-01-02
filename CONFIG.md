# Administrasjon av Willing Hub

Config laster inn siden på nytt uten å restarte Pi-en eller gjøre en Git-oppdatering.
Admin-knappene krever en separat lokal tjeneste. Willing Hub trenger ingen nye rettigheter.

## På Pi-en

1. Kjør `tailscale serve status` og `tailscale funnel status`. Hvis Funnel er aktiv for Willing Hub, slå av den aktuelle Funnel-lytteren før du publiserer admin. Hvis den eneste Funnel-konfigurasjonen på maskinen tilhører Willing Hub, kan du bruke `sudo tailscale funnel reset`. Behold eventuelle andre konfigurasjoner.
2. Start privat tilgang til huben med `sudo tailscale serve --bg http://127.0.0.1:5000`, eller behold det private oppsettet hvis det allerede finnes. Tilpass porten hvis Willing Hub bruker en annen.
3. Opprett `/etc/willinghub-admin.env` med eier root og modus 0600. Fyll ut `WILLING_ADMIN_LOGIN` med Tailscale-innloggingen, `WILLING_ADMIN_ORIGIN` med HTTPS-adressen fra Serve uten avsluttende skråstrek og `WILLING_ADMIN_PASSWORD` med et sterkt, unikt passord. Hold filen utenfor Git.
4. Opprett `/etc/systemd/system/willinghub-admin.service`. Bytt ut bruker, repo-sti og Python-sti med verdiene på Pi-en. Python-miljøet må ha Flask.

```ini
[Unit]
Description=Willing Hub admin API
After=network.target

[Service]
User=PI_USER
WorkingDirectory=/absolute/path/to/willinghub
EnvironmentFile=/etc/willinghub-admin.env
ExecStart=/absolute/path/to/venv/bin/python /absolute/path/to/willinghub/config_admin.py
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

5. Bruk `sudo visudo -f /etc/sudoers.d/willinghub-admin`. Erstatt `PI_USER` med samme konto som i tjenesten. Gi kun disse tre kommandoene:

```sudoers
PI_USER ALL=(root) NOPASSWD: /usr/bin/systemctl --no-block restart willinghub.service, /usr/bin/systemctl --no-block reboot, /usr/bin/systemctl --no-block poweroff
```

6. Kjør `sudo systemctl daemon-reload` og `sudo systemctl enable --now willinghub-admin.service`.
7. Legg til privat proxy med `sudo tailscale serve --bg --set-path=/admin http://127.0.0.1:5001`. Bekreft begge rutene med `tailscale serve status` og sjekk at Funnel er av for lytteren. Åpne HTTPS-adressen fra en enhet i tailnettet og prøv å låse opp Config.

API-et binder kun til loopback. Det krever identitet fra Tailscale Serve, konfigurert HTTPS-origin og admin-passord ved hver forespørsel. Tjenesten støtter både med og uten at proxyen videresender prefikset `/admin`. Kommandoer for omstart og avslåing av Pi krever en ekstra bekreftelse i grensesnittet.

## Victron Bluetooth

Legg MAC-adresser og Instant Readout-nøkler i `/etc/willinghub-victron.env`.
Opprett filen med `sudoedit` og sett eier til root og tilgang til 600.
Oppgi disse variablene for enhetene som er i bruk:

```ini
SMARTSHUNT_ADDRESS=
SMARTSHUNT_KEY=
SMARTSOLAR_ADDRESS=
SMARTSOLAR_KEY=
BLUE_SMART_ADDRESS=
BLUE_SMART_KEY=
```

Legg inn følgende med `sudo systemctl edit willinghub.service`:

```ini
[Service]
EnvironmentFile=/etc/willinghub-victron.env
```

Kjør `sudo systemctl restart willinghub.service` etter at konfigurasjonen er på plass.
Sjekk målingene med `curl -fsS http://127.0.0.1:5000/api/victron`.
Energihistorikken starter ved installasjon og lagres i `data/willing.db`.

### Robust BLE-mottak

Victron og Shelly deler én Bleak-skanner. Nøklene brukes lokalt i Python
og sendes ikke som kommandolinjeargumenter. Ved skannerfeil forsøker Willing Hub
på nytt med 3–60 sekunders ventetid; 180 sekunder uten nye målinger fra noen
av de konfigurerte enhetene utløser ny skanning. En enkelt forventet sensor uten data i fem minutter utløser ett begrenset
skannerforsøk per utfall, med minst ti minutter mellom slike forsøk. Gjentatte Victron-pakker fornyer ikke datatidspunktet.
Ved SIGTERM (systemd-restart) avsluttes skanneren kontrollert før neste oppstart.

`curl -fsS http://127.0.0.1:5000/api/ble | python3 -m json.tool` viser tilstand,
oppstartsforsøk, alder og eventuelle feil per enhet uten adresser eller nøkler.
Hvis Bluetooth selv er fastlåst, sjekk `systemctl status bluetooth.service`
og `bluetoothctl show`. Selve appen restarter ikke den globale Bluetooth-tjenesten. Den uavhengige
driftsvakten har valgfri, begrenset BlueZ-gjenoppretting, se Robust drift.

Valgfri systemd-drop-in `systemd/willinghub-ble-recovery.conf` sørger for
oppstartsrekkefølge med Bluetooth og nok tid til kontrollert avslutning.
Installer med:

```bash
sudo install -D -m 644 systemd/willinghub-ble-recovery.conf /etc/systemd/system/willinghub.service.d/ble-recovery.conf
sudo systemctl daemon-reload
```

Den viser energi levert fra Blue Smart-utgang 1.

## Pushvarsler i Discord

Opprett en privat tekstkanal, for eksempel `#willing-hub-varsler`, og gi bare ønskede medlemmer tilgang. Opprett to [webhooker i kanalen](https://support.discord.com/hc/en-us/articles/228383668-Intro-to-Webhooks), én for Pi-en og én for Healthchecks.io. Hold adressene utenfor Git. På mobilen velger du [Alle meldinger for kanalen](https://support.discord.com/hc/en-us/articles/215253258-Notifications-Settings-101).

### Varsel hvis Willing Hub blir borte

1. Opprett en sjekk kalt «Willing Hub» i [Healthchecks.io](https://healthchecks.io/). Bruk **Period** på 2 minutter og **Grace Time** på 8 minutter.
2. Opprett en Webhook-integrasjon og koble den til sjekken. Bruk Healthchecks-webhookens Discord-adresse for både ned- og oppvarselet, metoden POST og headeren `Content-Type: application/json`. Bruk disse meldingene som JSON-body for de respektive hendelsene:

```json
{"content":"Willing Hub er utilgjengelig. Siste livstegn kom for omtrent 10 minutter siden.","allowed_mentions":{"parse":[]}}
```

```json
{"content":"Willing Hub er tilgjengelig igjen.","allowed_mentions":{"parse":[]}}
```

3. Opprett en lokal curl-konfigurasjon på Pi-en ved første oppsett med `sudo install -m 600 /dev/null /etc/willinghub-healthchecks.conf`. Åpne den med `sudoedit /etc/willinghub-healthchecks.conf` og legg inn sjekkens Ping URL fra Healthchecks.io:

```ini
url = "https://hc-ping.com/DIN-PING-ID"
```

4. Installer og start timeren fra repoet på Pi-en:

```bash
sudo install -m 644 systemd/willinghub-heartbeat.{service,timer} /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now willinghub-heartbeat.timer
sudo systemctl start willinghub-heartbeat.service
```

Sjekk at Ping-loggen oppdateres. For å teste begge varslene kan du stoppe timeren med `sudo systemctl stop willinghub-heartbeat.timer`, vente på varslet og starte den igjen med `sudo systemctl start willinghub-heartbeat.timer`. Timeren sjekker Willing Hub lokalt, så en feil kun i Tailscale kan passere sjekken.

### Batteri, dagsoppsummering og temperatur

1. Opprett konfigurasjonsfila på Pi-en ved første oppsett med `sudo install -m 600 /dev/null /etc/willinghub-discord.json`. Kjør `sudoedit /etc/willinghub-discord.json` og fyll inn Discord-webhooken for Pi-en:

```json
{
  "discord_webhook": "https://discord.com/api/webhooks/DIN-ID/DITT-TOKEN",
  "battery_limit": 30,
  "summary_hour": 8
}
```

2. Installer og start timeren fra repoet på Pi-en:

```bash
sudo install -m 644 systemd/willinghub-notifications.{service,timer} /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now willinghub-notifications.timer
sudo systemctl start willinghub-notifications.service
journalctl -u willinghub-notifications.service -n 20 --no-pager
```

Batterivarselet bruker ferske SmartShunt-målinger. Med standardgrensen kommer det én melding ved 30 % eller lavere, og én når nivået er tilbake på minst 35 %. Oppsummeringen sendes etter kl. 08 norsk tid. Den viser energi levert fra batteriet, netto inn eller ut av batteriet og solproduksjon for foregående kalenderdøgn, med måledekning. SmartShunt alene måler ikke alt forbruk som dekkes direkte av en ladekilde. Eldre historikk uten ferskhetsmarkering regnes ikke med.

Temperaturvarslet trenger en lokal kilde som returnerer JSON med `temperature_c` og `fresh`. Legg til `"temperature_url": "http://ADRESSE/sti"` og eventuelt `"temperature_limit": 5` i samme JSON-fil når en slik kilde er tilgjengelig. Sett bare `fresh` til `true` for en gyldig, nylig måling. Varslet sendes ved grensen og oppheves når temperaturen har steget to grader over den. Se Shelly BLU H&T-oppsettet nedenfor.


## Shelly BLU H&T

Legg sensoradressene i en lokal systemd-drop-in for Willing Hub (ikke i Git):

```ini
[Service]
Environment="SHELLY_FOREPEAK_ADDRESS=MAC_FORPIGG"
Environment="SHELLY_SALOON_ADDRESS=MAC_SALONG"
```

Bruk `sudo systemctl edit willinghub.service` og restart tjenesten. Sensorene bruker BTHome v2 uten kryptering. Ingen paring kreves. Se `/api/climate` for liveverdier og `/api/climate/forepeak/history?hours=24` for historikk. Klimadata lagres i samme SQLite-database som Victron, omtrent hvert femte minutt, og beholdes opptil ett år. Status viser advarsel ved 5 °C eller lavere og kritisk ved 0 °C eller lavere. Tre minutter uten en ny måling markeres som utdatert.

For valgfritt Discord-varsel fra eksisterende temperaturvarsler, sett `temperature_url` til `http://127.0.0.1:5000/api/climate/saloon` i den lokale Discord-konfigurasjonen. Dette overvåker kun salongen.


## Shelly smartplugg for batteriladeren

Legg inn en separat lokal systemd-drop-in (f.eks. `charger-plug.conf`) med:

```ini
[Service]
Environment="SHELLY_CHARGER_ADDRESS=PLUGGENS_IPV4"
Environment="SHELLY_CHARGER_ID=ENHETENS_ID_FRA_SHELLY"
```

Bruk en DHCP-reservasjon. Integrasjonen bruker lokal HTTP (Shelly Gen2/3 RPC) uten autentisering, og kontrollerer enhetens ID før styring. Hold pluggen på et betrodd nett, og Willing Hub privat. Sjekk laderens inngangs-/innkoblingsstrøm mot pluggens spesifikasjoner, og monter bare tørt og egnet. Ingen kommando sendes ved oppstart, bare ved eksplisitt trykk på knappen. `GET /api/charger-plug` viser status. Pluggens energiteller vises i kWh (fra enhetens teller i Wh), ikke som historikk over døgnet. Victron-historikken er uendret.


## Landstrøm – tre separate smartplugger

Landstrøm er uavhengig av batteriladerens smartplugg. Konfigurer hver plass lokalt i en egen systemd-drop-in, f.eks. `shore-power.conf`. Første plass er Julelys; to andre plasser kan stå ukonfigurert.

```ini
[Service]
Environment="SHELLY_SHORE_1_ADDRESS=PLUGGENS_IPV4"
Environment="SHELLY_SHORE_1_ID=ENHETENS_ID_FRA_SHELLY"
# Environment="SHELLY_SHORE_2_ADDRESS=..."
# Environment="SHELLY_SHORE_2_ID=..."
# Environment="SHELLY_SHORE_3_ADDRESS=..."
# Environment="SHELLY_SHORE_3_ID=..."
```

Bruk `curl http://PLUGGENS_IPV4/shelly` for å lese ID og generasjon (Gen2/3). Gi hver plugg en DHCP-reservasjon. Ikke bruk batteriladerens ID eller adresse på Landstrøm. Navn og energiteller lagres i `data/willing.db`. Nullstilling er lokal i Willing Hub og endrer ikke Shellys egen energiteller; den krever en fersk måling fra pluggen. Før første nullstilling vises pluggens rapporterte totale energi. Hvis pluggen selv nullstiller telleren, videreføres sist registrerte forbruk; eventuelt forbruk mellom siste avlesning og fysisk nullstilling kan ikke gjenskapes. API: `GET /api/shore-power/1`.


## eeese Otto – lokal Tuya-integrasjon

Installer TinyTuya i Willing Hub sitt eksisterende venv (`venv/bin/pip install tinytuya==1.22.0`). Bruk en lokal, root-beskyttet EnvironmentFile med `OTTO_ADDRESS`, `OTTO_DEVICE_ID` og `OTTO_LOCAL_KEY`; aldri legg nøkkelen i Git eller logger. Bruk en DHCP-reservasjon. Otto bruker Tuya 3.3. API `GET /api/otto` viser status og `POST /api/otto` tar én verifisert innstilling per JSON-objekt. DP 1 av/på; 2 ønsket RH (25–80 % i steg 5); 6 målt RH; 8 spjeld; 16 barnesikring; 17 timer (cancel/1h/2h/3h); 19 feil. DP 5 vises uten styring, og DP 10 (ionisering) endres ikke. Ingen automatiske startkommandoer sendes. Sørg for at bruk og plassering om bord er i samsvar med apparatets bruksanvisning, inkludert krav til romstørrelse, ventilasjon og kuldemedium.

## Værmelding

Status-kortet henter punktvarsel fra MET Locationforecast 2.0 via Pi-en
(`GET /api/weather`). Det bruker den felles GPS-tjenesten, enten fersk GPS-fiks
eller siste kjente posisjon i minnet dersom Garmin er slått av. Hvis ingen
GPS-fiks er mottatt siden Willing Hub startet, brukes Aker Brygge Marina.
Reserveposisjonen er kun til værmelding og brukes ikke til ankeralarm eller navigasjon.

Valgfrie miljøvariabler i systemd-konfigurasjonen:
- `WEATHER_LAT` og `WEATHER_LON`: desimalgrader for en annen reserveposisjon.
- `WEATHER_LOCATION`: navn på reserveposisjonen.
- `WEATHER_USER_AGENT`: identifiserende User-Agent med prosjekt-URL eller kontakt.

Pi-en sender avrundede posisjonskoordinater til MET når værkortet brukes.
Den mellomlagrer varselet i minnet, overholder Expires og bruker
If-Modified-Since for samme posisjon. Normalt går det minst 30 minutter mellom
vellykkede oppslag; ved vesentlig posisjonsendring kan den hente nytt varsel
etter denne perioden. Ved nettfeil vises eventuelle gamle data med advarsel.
Mellomlageret overlever ikke omstart. Oppdater-knappen leser serverens cache
og overstyrer ikke METs intervall. Vindretning er retningen vinden kommer fra;
vindkast er bare tilgjengelig når MET leverer verdien. Nedbør vises per time
og er ukjent hvis MET ikke leverer timesoppløsning.

Værdata © Meteorologisk institutt (CC BY 4.0). Se
https://docs.api.met.no/doc/TermsOfService.html.
Punktvarselet er ikke et sjøvarsel og erstatter ikke offisielle farevarsler.

### Maritim værside

Velg **Vær** i hovednavigasjonen (Status, Hjem, Vær, Config), eller Mer vær på Status. Status henter fortsatt bare en liten
24-timers værmelding. Vær-siden henter 7 døgn fra samme MET-cache, og
har selvstendige cachede oppslag:

| Kilde | Data | Minste intervall |
| --- | --- | --- |
| MET Locationforecast | Temperatur, vind, kast, trykk, tåke, skyer, nedbør | 30 min |
| MET Oceanforecast | Signifikant bølgehøyde, retning fra, strømretning mot, sjøtemperatur | 30 min |
| MET Nowcast | Nedbørsintensitet neste to timer | 5 min |
| MET MetAlerts | Aktive farevarsler som dekker posisjonen, ikke en rute | 10 min |
| MET Radar | Radar i PNG eller 3-timers GIF | 5 min per område/format |
| MET Sunrise | Soloppgang/-nedgang | 1 time |
| Kartverket | Vannstand, prognose og astronomisk tidevann over sjøkartnull | 30 min |
| Open-Meteo Marine | Separat bølgemodell med periode og dønning (privat, ikke-kommersiell bruk) | 1 time |
| NOAA Ocean Prediction Center | Østlige Nord-Atlanteren, overflateanalyse med isobarer/fronter | 1 time |

Ekstra API-er: `GET /api/weather?days=7`, `GET /api/marine/<name>`
(`ocean`, `nowcast`, `waves`, `tide`, `alerts`, `sun`),
`GET /api/marine/chart/image`, `/api/marine/chart/animation`
(valgfritt `area` fra hvitelisten), og `/api/marine/chart/pressure`.

Ingen nye Python-avhengigheter. Alle oppslag gjøres server-side, med
tidsavbrudd, størrelsesgrenser og cache. METs Expires/Last-Modified respekteres.
Radar og trykkart lastes kun når brukeren åpner dem. GPS/reserveposisjonen
sendes til de posisjonsbaserte datakildene. Alle grafene er lokal JavaScript,
og manglende verdier vises som ukjent, ikke null. Farevarsler er ikke en
bakgrunnstjeneste eller pushvarsel; de kontrolleres når Vær-siden vises.

Trykkgrafen er en **prognose**, ikke et lokalt barometer. Trykkartet er
en separat NOAA-analyse for østlige Nord-Atlanteren; lenker åpner offisielle
prognosekart fra Met Office og NOAA. Radaranimasjonen er historisk GIF, ikke
en prognose eller en styrbar tidslinje. For norske kyststrekninger er det
også lenke til BarentsWatch Bølgevarsel. MET- og Open-Meteo-bølgemodellene
kan bruke ulike rutenett og være unøyaktige nær land. Bølgeperioden kommer fra
Open-Meteo, ikke MET. Kartverkets høyeste/laveste verdi beregnes fra
tilgjengelige timepunkter og er ikke nøyaktig tidevannsekstrem.

Test: `python -m unittest discover -s tests -p 'test_*weather.py'`.
Kilder: https://docs.api.met.no/doc/TermsOfService.html,
https://www.kartverket.no/api-og-data/tidevann-og-vannstandsdata,
https://open-meteo.com/en/docs/marine-weather-api,
https://ocean.weather.gov/Atl_tab.php.


## Garmin GPSMAP 723 via GPSD

GPSD eier adapteren og lytter lokalt på 127.0.0.1:2947. Bruk NMEA Standard
(4800 baud, 8N1). Bekreftet kobling for Waveshare-adapteren: Garmin blå til RB,
grå til RA; utgangene TA/TB er ubrukte. GPSD er konfigurert separat.
Ingen ekstra Python-pakker eller tilgang til serieport i Willing Hub.

`GET /api/gps` viser siste gyldige posisjon og tidspunkt, `fresh` og
`status` (connected <=5 s, delayed <=15 s, lost >15 s, searching ved
manglende fiks eller unavailable før første måling). Duplikater av samme
GPS-tid oppdaterer ikke alderen; fersk GPS-tid krever riktig systemklokke.
Siste kjente posisjon ligger i RAM, ikke på disk. Fart og kurs vises bare
for ferske data; kurs skjules under ca. 0,5 knop. Kartet lastes kun ved
trykk på Vis posisjon og er et manuelt øyeblikksbilde (OpenStreetMap mottar
koordinatene ved trykk). Ankeralarmen på denne branchen er fortsatt en demo.

## Robust drift (Willing Hub, Raspberry Pi)

Installer på båten etter å ha kontrollert at Pi faktisk kjører denne branchen.
Ikke aktiver WiFi- eller hardware-recovery over SSH uten alternativ tilgang.
Den eksterne Discord-heartbeat-timeren beholdes uendret.

### Først: samle diagnose før omstart

```bash
uptime
last -x | head -20
free -h
df -h /
vcgencmd get_throttled
systemctl status willinghub tailscaled bluetooth --no-pager
sudo journalctl -b -u willinghub -u tailscaled -u bluetooth --since '12 hours ago' --no-pager
sudo journalctl -b -k -p warning --no-pager
nmcli device status
nmcli connection show --active
```

Hvis Pi har startet på nytt og journalen er persistent, bruk også
`sudo journalctl -b -1 -k --no-pager`. Fjern eventuelle private opplysninger
før loggene deles. Strømbrudd, underspenning, tap av WiFi og faktisk appfeil
er forskjellige problemer.

### Installer driftsvakt, logg og tjenestegjenoppretting

Kjør fra repoet. Driftsvakten bruker systemets Python, ikke venv, og kjøres
som root fra en root-eid kopi utenfor repoet. Ingen nye Python-pakker trengs.

```bash
python3 -m unittest discover -s tests -p test_runtime_watchdog.py -v
sudo install -D -o root -g root -m 755 willinghub_watchdog.py /usr/local/lib/willinghub/watchdog.py
sudo install -D -m 644 systemd/willinghub-runtime-recovery.conf /etc/systemd/system/willinghub.service.d/runtime-recovery.conf
sudo install -D -m 644 systemd/willinghub-ble-recovery.conf /etc/systemd/system/willinghub.service.d/ble-recovery.conf
sudo install -D -m 644 systemd/willinghub-journal.conf /etc/systemd/journald.conf.d/willinghub.conf
sudo install -m 644 systemd/willinghub-watchdog.{service,timer} /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl restart systemd-journald
sudo journalctl --flush
sudo systemctl restart willinghub
curl -fsS http://127.0.0.1:5000/api/healthz | python3 -m json.tool
sudo systemctl enable --now willinghub-watchdog.timer
sudo systemctl start willinghub-watchdog.service
sudo journalctl -u willinghub-watchdog.service -n 30 --no-pager
```

Ikke overskriv en eksisterende /etc/willinghub-watchdog.env. Ved første
installasjon kan den opprettes med:

```bash
sudo install -m 600 systemd/willinghub-watchdog.env.example /etc/willinghub-watchdog.env
sudoedit /etc/willinghub-watchdog.env
```

- Driftsvakten kjører uavhengig av Flask omtrent hvert minutt, og logger
  statusendringer for app, internett, WiFi, Tailscale og Bluetooth.
- Systemd starter Willing Hub igjen 60 sekunder etter uventet prosessavslutning.
  Manuelt `systemctl stop willinghub` respekteres.
- Tre sammenhengende mislykkede lokale helsesjekker før en aktiv, men fastlåst,
  tjeneste restartes. Varig SQLite-feil logges i helsestatus uten restartsløyfe.
- Tailscale restartes etter tre feil bare når HTTPS-forbindelse til minst ett av
  de eksterne testmålene fungerer. Utlogging eller bevisst stopp overstyres ikke.
- WiFi er som standard kun overvåket gjennom internettsjekken. Sett
  `WILLINGHUB_WIFI_UUID` til korrekt aktiv NetworkManager-profil (fra
  `nmcli -f NAME,UUID,DEVICE connection show`) og oppgi grensesnitt.
  Etter fem feil forsøkes aktivering hvis valgt profil ikke er aktiv.
  En annen aktiv WiFi-profil erstattes aldri. Marinaens internettfeil med
  aktiv profil fører ikke til WiFi-reaktivering med mindre
  `WILLINGHUB_WIFI_RECONNECT_UPSTREAM=yes` er aktivert lokalt.
  Dette krever NetworkManager, og kan ikke reparere marinaens ruter/ISP.
- BLE-skanneren resirkuleres etter 180 sekunder uten nye målinger fra alle;
  én forventet sensor som er borte i fem minutter utløser ett forsøk per utfall,
  tidligst ti minutter mellom delvise forsøk. Blue Smart regnes ikke som
  kontinuerlig forventet fordi landstrøm kan være avslått.
- Valgfritt `WILLINGHUB_BLUETOOTH_RECOVERY=yes` lar systemvakten restarte BlueZ
  når ingen forventede sensorer har ferske data og adapteren er feilende
  eller tidligere fungerende målinger har vært borte i minst ti minutter
  til tross for skannerforsøk. Dette påvirker alle Bluetooth-programmer.
- Automatiske handlinger fra systemvakten har minst 15 minutters sperre per type,
  også dersom handlingen feiler. Systemds ordinære prosessrestart har separat
  60-sekunders forsinkelse. Alle kontrollkommandoer har tidsgrenser.
- Journalen lagres over omstarter med 100 MB målgrense, 500 MB reserveplass og
  14 dagers maksimal oppbevaring. Logglagring gir litt ekstra SD-kortskriving.

Kontroller status med:

```bash
systemctl list-timers willinghub-watchdog.timer
curl -fsS http://127.0.0.1:5000/api/healthz | python3 -m json.tool
curl -fsS http://127.0.0.1:5000/api/ble | python3 -m json.tool
sudo journalctl -u willinghub-watchdog.service --since today --no-pager
```

### Valgfritt: maskinvare-watchdog

Aktiver bare med fysisk tilgang og etter å ha kontrollert at ingen annen
watchdog allerede bruker enheten. Sjekk `ls -l /dev/watchdog*` og
`systemctl show -p RuntimeWatchdogUSec`. Hvis ingen watchdog-enhet finnes,
må årsaken undersøkes før aktivering. En maskinvare-watchdog kan restarte
hele Pi ved OS-heng (ikke ved vanlig manglende internett). Ikke test ved å
tvinge frem OS-heng på en fjernstyrt eller produksjonskritisk Pi.

```bash
sudo install -D -m 644 systemd/willinghub-hardware-watchdog.conf /etc/systemd/system.conf.d/willinghub-watchdog.conf
sudo systemctl daemon-reexec
systemctl show -p RuntimeWatchdogUSec
sudo journalctl -b -g watchdog --no-pager
```

Tilbakerulling (beholder database og vanlige innstillinger):

```bash
sudo systemctl disable --now willinghub-watchdog.timer
sudo systemctl stop willinghub-watchdog.service
sudo rm -f /etc/systemd/system/willinghub.service.d/runtime-recovery.conf
sudo rm -f /etc/systemd/system.conf.d/willinghub-watchdog.conf
sudo systemctl daemon-reload
sudo systemctl daemon-reexec
sudo systemctl restart willinghub
```

Hvis ønskelig kan journal-drop-in fjernes separat og journald restartes.
Et fysisk strømbrudd eller feil i strømforsyningen kan ikke løses med disse
watchdogene. Test kontrollert omstart og WiFi-gjenoppkobling lokalt før
fjernstyrt drift, og kontroller at Pi-en ikke har underspenning.

## Willing AI: klima

AI-chatten leser samme lokale `ClimateMonitor.snapshot()` som klimakortene.
Den bruker bare Shelly-data som er konfigurert, ferske og innenfor gyldig
måleområde. Gamle eller manglende målinger vises ikke som aktuelle verdier.

Eksempler på spørsmål:
- Hva er temperaturen i salongen?
- Hvor høy er luftfuktigheten i forpiggen?
- Temperatur og luftfuktighet i salongen og forpiggen.
- Hvor kaldt er det i båten? (begge rom)
- Status på båten (både temperatur og luftfuktighet i begge rom).

Spørsmål med eksplisitte klimaord rutes lokalt med en enkel regel
(`routing=climate_rule`); andre spørsmål går fortsatt gjennom encoder_v1.
`humidity_status` og `climate_status` er regelbaserte intensjoner, ikke nye
utgangsklasser i den trente modellen. Klimasvar formateres direkte fra
målingen uten decoder_v2. Ingen enheter styres.
Tilbakemeldinger lagres som før, med målingene og rutingmetoden inkludert.
Ved senere modelltrening må disse regelbaserte intensjonene behandles
særskilt, ikke brukes som eksisterende encoder-klasser uten ny trening.

Kontroller med:

```bash
python -m unittest willing_ai.test_climate_ai -v
python -m unittest willing_ai.test_ai -v
curl -fsS http://127.0.0.1:5000/api/ai/chat -H 'Content-Type: application/json' -d '{"question":"Temperatur og luftfuktighet i salongen"}'
```

Endringene trenger ikke nye modellfiler eller Python-avhengigheter.

## Raymarine ST2000+ – WillingAutopilot (ESP32)

Erstatter demokortet i Navigasjon med ekte SeaTalk-status fra firmware 0.1.
ESP32 og Pi må være på samme betrodde lokalnett; gi ESP32 DHCP-reservasjon.
Ingen portvideresending/Funnel og ingen direkte internettilgang til ESP32.
Bridge-HTTP er ukryptert på lokalnettet. Hold API-nøkkelen privat.

Opprett filen første gang (ikke overskriv eksisterende konfigurasjon):

```bash
sudo install -m 600 /dev/null /etc/willinghub-autopilot.env
sudoedit /etc/willinghub-autopilot.env
```

Fyll ut (samme API-nøkkel som i ESP32; login og HTTPS-origin som i
Willing Hub-adminoppsettet, uten avsluttende skråstrek):

```ini
WILLING_AUTOPILOT_HOST=ESP32_PRIVAT_IPV4
WILLING_AUTOPILOT_API_KEY=ESP32_API_KEY
WILLING_AUTOPILOT_LOGIN=DIN_TAILSCALE_LOGIN
WILLING_AUTOPILOT_ORIGIN=https://DIN_HUB.ts.net
```

```bash
sudo install -D -m 644 systemd/willinghub-autopilot.conf /etc/systemd/system/willinghub.service.d/autopilot.conf
sudo systemctl daemon-reload
sudo systemctl restart willinghub
curl -fsS http://127.0.0.1:5000/api/autopilot | python3 -m json.tool
```

API: GET /api/autopilot leser ESP32-status og viser ukjente verdier ved
manglende/forsinkede data. POST /api/autopilot/command krever privat
Tailscale Serve, identisk konfigurert login, HTTPS-origin og JSON. Kun
standby og lamp0–lamp3 støttes, og kun når SeaTalk-status er fersk.
Ingen automatisk sending eller gjentakelse, ingen AI-styring.
Kommando-ID og SeaTalk-ekko er ikke en bekreftelse fra autopiloten.
AUTO, TRACK og kursendringer er sperret både i Hub og firmware.
STANDBY kan koble ut automatisk styring; prøv kun på benken med fysisk
tilgang, ikke under navigasjon. Ved nettbrudd sendes ingen kommando.
Den fysiske Raymarine-betjeningen er fortsatt nødvendig.

Test uten hardware: `venv/bin/python -m unittest discover -s tests -p test_autopilot.py -v`.
