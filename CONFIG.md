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
Den viser energi levert fra Blue Smart-utgang 1.

## Pushvarsel hvis Willing Hub blir borte

Opprett en sjekk kalt «Willing Hub» i [Healthchecks.io](https://healthchecks.io/). Sett **Period** til 2 minutter og **Grace Time** til 8 minutter. Koble til [Telegram-integrasjonen](https://healthchecks.io/integrations/telegram/) som privat melding, og aktiver den for denne sjekken. Mobilen må ha Telegram-varsler slått på.

På Pi-en oppretter du en curl-konfigurasjon som kun root kan lese. Legg inn sjekkens Ping URL fra Healthchecks.io. URL-en fungerer som en nøkkel og skal ligge utenfor Git.

```bash
sudo install -m 600 /dev/null /etc/willinghub-healthchecks.conf
sudoedit /etc/willinghub-healthchecks.conf
```

Filen skal inneholde én linje. Bytt ut eksempeladressen med din egen Ping URL.

```ini
url = "https://hc-ping.com/DIN-PING-ID"
```

Fra repoet på Pi-en installerer og starter du timeren.

```bash
sudo install -m 644 systemd/willinghub-heartbeat.{service,timer} /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now willinghub-heartbeat.timer
sudo systemctl start willinghub-heartbeat.service
systemctl list-timers willinghub-heartbeat.timer
```

Sjekk at siste ping vises i Healthchecks.io. Timeren sender bare livstegn når det lokale Victron-endepunktet svarer. Den vil derfor varsle ved bortfall av strøm eller internett og når Willing Hub ikke svarer lokalt. En feil som kun rammer Tailscale, eller manglende Bluetooth-målinger mens appen svarer, kan passere sjekken.

For å teste hele varslingskjeden kan du stoppe timeren med `sudo systemctl stop willinghub-heartbeat.timer` og vente på Telegram-varselet, omtrent ti minutter fra siste ping. Start deretter timeren igjen med `sudo systemctl start willinghub-heartbeat.timer` og sjekk at du får beskjed når huben er tilbake. Testen krever ingen restart av Willing Hub.
