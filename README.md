# Claude Quotas for Flipper Zero

See what is left of your Claude plan on a Flipper Zero: the current **5-hour session**, the **weekly limit**, the **weekly limits of single models** when your plan has them, and the time until each one resets. It works over **USB**, or over **Wi-Fi** with the official Devboard and a relay hosted on your own server.

[Guide complet en français](LISEZ-MOI.md) · [Changelog](CHANGELOG.md)

| Remaining | Models | Used | Time to reset |
| --- | --- | --- | --- |
| ![Remaining](flipper/catalog/quotas.png) | ![Models](flipper/catalog/models.png) | ![Used](flipper/catalog/used.png) | ![Reset](flipper/catalog/reset.png) |

**[Download the latest release](https://github.com/MrOlim7/claude-quotas-flipper/releases/latest)**: apps, Devboard firmware and checksums.

**Works with [Codex Quotas](https://github.com/MrOlim7/codex-quotas-flipper)**, the same kind of app for ChatGPT and Codex. One Devboard with this firmware serves both apps, each with its own relay and settings: switch between them without flashing the board again.

Unofficial community app, not affiliated with or endorsed by Anthropic.

## How it works

```
Claude Code  ->  relay (your computer or server)  ->  USB cable            ->  Flipper Zero
                                                  ->  HTTPS, Devboard, GPIO ->
```

The relay starts the `claude` program installed on your machine and asks it for the data behind its own `/usage` screen. No prompt is sent, so reading costs none of your allowance. Claude Code signs in and talks to Anthropic by itself: the relay never opens your credentials, and the Flipper and the Devboard only receive percentages, delays and model names.

- You need a Claude plan with usage limits (Pro, Max, Team...) and a recent [Claude Code](https://code.claude.com/docs/en/setup). An API key has no such limits.
- Nothing is read unless a display asks. Readings are at least two minutes apart and shared by all displays.
- The app shows the limits Claude lists for your plan, and only those. A value that Claude does not give is shown as "No data", never as a guess.
- Anthropic marks this Claude Code request (`get_usage`) as experimental. If a future version changes it, the Flipper shows "Claude offline" rather than a wrong value, and the relay will need an update.

## Controls

| Button | Action |
| --- | --- |
| Left / Right | Change page. With a single page: remaining or used percentage |
| OK | Remaining, used, then time until reset |
| Hold OK | English / French |
| Up | USB / Wi-Fi |
| Down | Ask again now. The relay may repeat a reading less than two minutes old |
| Back | Exit |

Language, percentage and USB/Wi-Fi are kept between launches. When something breaks, the last values stay on screen in grey, with **their age** and the cause. At the bottom left, a full square means live, an empty one waiting, and an exclamation mark a problem.

## USB

1. Install the app from the Flipper Apps Catalog once it is published there. Until then, copy `claude_quotas.fap` to `SD Card/apps/Tools` with qFlipper: on **Momentum mntm-012**, take the ready-made [momentum/claude_quotas.fap](momentum/claude_quotas.fap); on the official firmware, take `claude_quotas-official.fap` from the [latest release](https://github.com/MrOlim7/claude-quotas-flipper/releases/latest), rename it to `claude_quotas.fap`, or build it (see below).
2. On the computer, run in the `relay` folder:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python relay.py account login   # once
.venv/bin/python relay.py check           # prints your limits, no Flipper needed
.venv/bin/python relay.py usb             # add --demo for sample values
```

3. Close qFlipper, open **Apps > Tools > Claude Quotas** and plug in the cable.

On Linux, your user may need the `dialout` group: `sudo usermod -aG dialout "$USER"`, then log out and in. On Windows, use `.venv\Scripts\python`. The USB relay is tested on Linux. macOS and Windows use the same code but have not been tried.

## Wi-Fi with a home server

### 1. Relay

**Never forward the relay port to the internet.** A separate sign-in on the server is simpler and safer than copying credentials from your computer.

**With Docker** (Linux, Docker with the Compose plugin):

```sh
git clone https://github.com/MrOlim7/claude-quotas-flipper && cd claude-quotas-flipper
./install.sh
```

It checks the dependencies and the port, proposes the addresses of the server, builds the image, creates the certificate, guides the sign-in, starts the relay, checks it the way the Devboard connects, and writes `relay/devboard-setup/` with the three files needed by the next step. Run it again at any time: it finishes what is missing and replaces nothing. It never touches the Codex Quotas relay.

| Command | Use |
| --- | --- |
| `./install.sh status` | Relay, certificate, account, then a full check |
| `./install.sh account login` | Sign in again. Also `status`, `switch` to another account and `logout` |
| `./install.sh update` | Rebuild from this folder and restart. Goes back by itself if the new version does not start |
| `./install.sh rollback` | Go back to the image used before the last update |
| `./install.sh backup`, `restore FILE` | Settings, certificate and token. The Claude sign-in is not in the backup |
| `./install.sh renew` | New certificate and token. `--token-only` keeps the certificate, `--undo` goes back |
| `./install.sh export` | Write `devboard-setup/` again |

Without questions: `./install.sh --yes --address 192.168.1.20 [--name quota.home.arpa] [--port 8766] [--no-login] [--demo]`. The settings are in `relay/.env`, see [.env.example](relay/.env.example).

<details><summary>By hand, without install.sh</summary>

```sh
cd relay
cp .env.example .env                  # set RELAY_BIND to the address of the server
docker compose build
docker compose run --rm relay init --host 192.168.1.20
docker compose run --rm relay account login
docker compose up -d
docker compose cp relay:/data/.config/claude-quotas/ca.crt .
docker compose cp relay:/data/.config/claude-quotas/token .
```

</details>

**Without Docker**, with this repository cloned to `~/claude-quotas`, Python 3.9+, OpenSSL and Claude Code:

```sh
cd ~/claude-quotas/relay
python3 relay.py account login
python3 relay.py init --host 192.168.1.20
echo "RELAY_BIND=192.168.1.20" > ~/.config/claude-quotas/network.env
mkdir -p ~/.config/systemd/user && cp claude-quotas.service ~/.config/systemd/user/
systemctl --user daemon-reload && systemctl --user enable --now claude-quotas
sudo loginctl enable-linger "$USER"   # start at boot
```

`https://<server>:8766/healthz` answers `ok` for your monitoring, without any account data. Codex Quotas uses port 8765, so both relays can run side by side.

#### Address or name?

| Used by the Devboard | Certificate made by 1.0 | Certificate made by 1.1 |
| --- | --- | --- |
| IPv4 address, firmware 1.1 | Works | Works |
| IPv4 address, firmware 1.0 | Fails: "Relay offline" | Works |
| Name of your DNS server, such as `quota.home.arpa` | Works | Works |
| Name in `/etc/hosts` of a computer | Fails: the Devboard cannot see it | Fails |
| `.local` name | Depends on the network, not tested | Depends on the network, not tested |
| IPv6 address | Not supported | Not supported |

A DNS name has been tried on a real Devboard. The IPv4 rows are verified with the same network libraries on a computer, not yet on a board.

The simplest is the IPv4 address with a fixed lease in your router. `init --host` can be repeated to allow several addresses and names in one certificate.

### 2. Devboard

This firmware also serves [**Codex Quotas**](https://github.com/MrOlim7/codex-quotas-flipper). Each app has its own settings on the board: flashing keeps the Codex ones, and Claude Quotas still needs its own `provision` below.

Get the four `.bin` files from the [latest release](https://github.com/MrOlim7/claude-quotas-flipper/releases/latest), or build them. Unplug the board from the Flipper, connect it to the computer, hold **BOOT**, press **RESET**, release **BOOT**, then:

```sh
.venv/bin/python -m pip install 'esptool>=5,<6'
.venv/bin/python -m esptool --chip esp32s2 --port /dev/ttyACM0 --before no-reset --after no-reset write-flash \
  0x1000 bootloader.bin 0x8000 partitions.bin 0xe000 boot_app0.bin 0x10000 firmware.bin
```

If the board already runs Codex Quotas or Claude Quotas, write only `0x10000 firmware.bin` to keep its settings.

Copy `devboard-setup` from the server into the `relay` folder of this computer, press **RESET** and set the board up:

```sh
.venv/bin/python relay.py doctor --setup devboard-setup      # can this computer reach the relay?
.venv/bin/python relay.py provision --setup devboard-setup   # finds the board, asks for the Wi-Fi, tests it
```

Without that folder, give `--url https://192.168.1.20:8766/v1/quotas --ca ca.crt --token-file token`. `provision` checks the board before it asks anything private, and never changes the Codex settings. Delete `devboard-setup` from the computer when everything works.

### 3. Flipper

With the Flipper **off**, plug in the Devboard. Turn it on, open Claude Quotas and press **Up**. The first connection can take about twenty seconds. The board turns its radio off two minutes after the app closes.

| LED | Meaning |
| --- | --- |
| Blue | Started |
| Cyan | Joined Wi-Fi |
| Green | Reading sent to the Flipper |
| Red | Wi-Fi lost or not found |
| Orange | Relay or clock problem |

## Troubleshooting

Start with `./install.sh status` on the server, then `relay.py board test` with the Devboard plugged into a computer: the board tries Wi-Fi, clock, DNS, certificate, token and Claude, and names the step that fails.

| On screen | What to do |
| --- | --- |
| Close qFlipper | Another program holds the USB port |
| Start PC relay | Run `relay.py usb` and check the cable |
| No Devboard | Check the board and its firmware |
| GPIO busy | Close whatever uses the serial pins |
| Set up Devboard | Run `relay.py provision` |
| No Wi-Fi | Check the network name, password and 2.4 GHz coverage |
| No network time | The board needs a time server: see `provision --ntp` |
| DNS error | The Wi-Fi network does not know the name of the relay. Use the address |
| Relay offline | The server does not answer: address, firewall, guest Wi-Fi |
| Bad certificate | Wrong address or old `ca.crt`. Copy `devboard-setup` again and run `provision` |
| Not a relay | Something else answers at this address and port |
| Token refused | Run `provision` again with the current token |
| Sign in to Claude | Signed out or expired: `./install.sh account login`, or `relay.py account login`. A `claude setup-token` token is not enough |
| Claude offline | See the relay log. It tries again by itself |
| No plan limits | Your plan has no 5-hour or weekly limit |
| Checking | The reset time has passed, a new reading is coming |
| App too new | The app was built for another firmware version, see "Build and test" |

- **The Devboard is not found**: use a data cable and press RESET without BOOT. The port number often changes after a flash or a reset: leave `--port` out to let the relay find it.
- **`doctor` works but the Devboard does not**: your computer may use another DNS server or network than the board. `relay.py board test` tells.
- **Logs**: `docker compose logs relay` in `relay`, or `journalctl --user -u claude-quotas`.

## Certificates and tokens

The certificate lasts ten years. Renew it when the address changes (`./install.sh renew --address 192.168.1.21`), and renew at least the token when a board or a `devboard-setup` folder is lost: the old ones stop working at once.

```sh
./install.sh renew                    # or --token-only
python3 relay.py renew                # without Docker, then restart the service
```

Then run `provision` again for each Devboard. `--undo` takes the previous certificate and token back. To delete the previous ones for good, remove the folder `claude-quotas.previous` next to the relay settings.

## Updating Claude Code

The image contains one tested version of Claude Code, now **2.1.358**, and never updates itself. To try another one, set `RELAY_CLAUDE_VERSION` in `relay/.env`, then:

```sh
./install.sh update
docker compose --project-directory relay exec relay python3 /app/relay.py check
```

If `check` fails, remove the line and run `./install.sh rollback`. In the project, change the version in `relay/Dockerfile`, `relay/compose.yaml` and `relay/.env.example`: the Docker tests check the real program without an account, and a real `check` must still be done by hand.

## Updating from 1.0

Nothing is lost: the certificate, the token, the sign-in and the board settings keep their format. The parts can be updated in any order.

1. **Relay with Docker**: `git pull`, then `./install.sh update`. It recognises a relay installed by hand with version 1.0, saves its settings, and keeps its address, token and sign-in. Way back: `./install.sh rollback`.
   **Without Docker**: `git pull`, then `systemctl --user restart claude-quotas`.
2. **Devboard**: write only `0x10000 firmware.bin`. Claude and Codex settings stay. No `provision` is needed.
3. **App**: replace `claude_quotas.fap`. Language, percentage and mode are kept.

If you moved to a DNS name because of "Relay offline", it keeps working. To go back to the address: `./install.sh renew --address 192.168.1.20`, or `relay.py renew --host 192.168.1.20` without Docker, then `provision`.

## Security

- TLS verification is always on. The Devboard only trusts the private authority created with your relay, whose key is not kept.
- The container runs as an ordinary user, with a read-only system, no capability, and limits on memory and processes.
- Logs hold percentages, addresses of refused clients and nothing else: no token, password or account data.
- The settings of the Devboard are stored unencrypted in its flash, like those of most ESP32 boards. Someone who holds the board can read the Wi-Fi password and the relay token: renew the token if you lose it.

## Build and test

```sh
cd flipper && ufbt                                   # dist/claude_quotas.fap
pio run -d devboard                                  # Devboard firmware
python -m unittest discover -s tests -v              # needs pyserial and a C/C++ compiler
DOCKER_TESTS=1 python -m unittest discover -s tests -p test_docker.py -v
```

For Momentum, load its SDK once before running `ufbt`. If the Flipper says "App too new", the app was built for another firmware version: use the SDK of yours.

```sh
ufbt update --hw-target=f7 --url=https://github.com/Next-Flip/Momentum-Firmware/releases/download/mntm-012/flipper-z-f7-sdk-mntm-012.zip
```

The tests run the app and the Devboard firmware on a computer, with a simulated Flipper, a fake `claude`, virtual serial ports and real local HTTPS. No account is used. `tools/render_screens.py` draws the screens and checks that nothing overlaps in any state. The Docker and Mbed TLS tests are skipped unless asked for: their files say how to run them.

To publish the app: [PUBLIER.md](PUBLIER.md) (French). License: [GPL-3.0](LICENSE).
