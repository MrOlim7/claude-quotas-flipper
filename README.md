# Claude Quotas for Flipper Zero

See what is left of your Claude plan on a Flipper Zero: the current **5-hour session**, the **weekly limit**, and the time until each one resets. It works over **USB**, or over **Wi-Fi** with the official Devboard and a relay hosted on your own server.

[Guide complet en français](LISEZ-MOI.md)

| Remaining | Used | Time to reset |
| --- | --- | --- |
| ![Remaining](flipper/catalog/quotas.png) | ![Used](flipper/catalog/used.png) | ![Reset](flipper/catalog/reset.png) |

Unofficial community app, not affiliated with or endorsed by Anthropic.

## How it works

```
Claude Code  ->  relay (your computer or server)  ->  USB cable            ->  Flipper Zero
                                                  ->  HTTPS, Devboard, GPIO ->
```

The relay starts the `claude` program installed on your machine and asks it for the data behind its own `/usage` screen. No prompt is sent, so reading costs none of your allowance. Claude Code signs in and talks to Anthropic by itself: the relay never opens your credentials, and the Flipper and the Devboard only receive percentages and delays.

- You need a Claude plan with usage limits (Pro, Max, Team...) and a recent [Claude Code](https://code.claude.com/docs/en/setup). An API key has no such limits.
- Nothing is read unless a display asks. Readings are at least two minutes apart and shared by all displays.
- Anthropic marks this Claude Code request (`get_usage`) as experimental. If a future version changes it, the Flipper shows "Claude offline" rather than a wrong value, and the relay will need an update.

## Controls

| Button | Action |
| --- | --- |
| Left / Right | Remaining or used percentage |
| OK | Time until reset |
| Hold OK | English / French |
| Up | USB / Wi-Fi |
| Down | Ask again now. The relay may repeat a reading less than two minutes old |
| Back | Exit |

Language, percentage and USB/Wi-Fi are kept between launches. When something breaks, the last values stay on screen with **their age** and the cause.

## USB

1. Install the app from the Flipper Apps Catalog once it is published there. Until then, copy `claude_quotas.fap` to `SD Card/apps/Tools` with qFlipper: on **Momentum mntm-012**, take the ready-made [momentum/claude_quotas.fap](momentum/claude_quotas.fap); on the official firmware, build it (see below).
2. On the computer, sign in with `claude auth login`, then run in the `relay` folder:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python relay.py check       # prints your limits, no Flipper needed
.venv/bin/python relay.py usb         # add --demo for sample values
```

3. Close qFlipper, open **Apps > Tools > Claude Quotas** and plug in the cable.

On Linux, your user may need the `dialout` group: `sudo usermod -aG dialout "$USER"`, then log out and in. On Windows, use `.venv\Scripts\python`. The USB relay is tested on Linux. macOS and Windows use the same code but have not been tried.

## Wi-Fi with a home server

### 1. Relay

Give the server a fixed address and, if you can, a local DNS name such as `quota.home.arpa`. **Never forward the relay port to the internet.** A separate sign-in on the server is simpler and safer than copying credentials from your computer.

**Docker**, in `relay`:

```sh
cp .env.example .env                  # set RELAY_BIND to the address of the server
docker compose build
docker compose run --rm relay init --host quota.home.arpa
docker compose run --rm --entrypoint claude relay auth login
docker compose run --rm relay check
docker compose up -d
docker compose cp relay:/data/.config/claude-quotas/ca.crt .
docker compose cp relay:/data/.config/claude-quotas/token .
```

**Without Docker**, with this repository cloned to `~/claude-quotas`, Python 3.9+, OpenSSL and Claude Code:

```sh
cd ~/claude-quotas/relay
claude auth login
python3 relay.py init --host quota.home.arpa
echo "RELAY_BIND=192.168.1.20" > ~/.config/claude-quotas/network.env
mkdir -p ~/.config/systemd/user && cp claude-quotas.service ~/.config/systemd/user/
systemctl --user daemon-reload && systemctl --user enable --now claude-quotas
sudo loginctl enable-linger "$USER"   # start at boot
```

`--host` is the name or address the Devboard will use. The port is 8766, so it can run beside a Codex Quotas relay (8765). `https://<server>:8766/healthz` answers `ok` for your monitoring, without any account data.

### 2. Devboard

This firmware also serves [**Codex Quotas**](https://github.com/MrOlim7/codex-quotas-flipper): a board already set up for it keeps working with both apps, without setting it up again.

Get the four `.bin` files from the `claude-quotas-devboard` artifact of the [Build workflow](https://github.com/MrOlim7/claude-quotas-flipper/actions/workflows/build.yml), or build them. Unplug the board from the Flipper, connect it to the computer, hold **BOOT**, press **RESET**, release **BOOT**, then:

```sh
.venv/bin/python -m pip install 'esptool>=5,<6'
.venv/bin/python -m esptool --chip esp32s2 --port /dev/ttyACM0 --before no-reset --after no-reset write-flash \
  0x1000 bootloader.bin 0x8000 partitions.bin 0xe000 boot_app0.bin 0x10000 firmware.bin
```

If the board already runs Codex Quotas, write only `0x10000 firmware.bin` to keep its settings.

Copy `ca.crt` and `token` from the server to the computer (never `server.key`), press **RESET** and set the board up. The port may have changed.

```sh
.venv/bin/python relay.py doctor --url https://quota.home.arpa:8766/v1/quotas --ca ca.crt --token-file token
.venv/bin/python relay.py provision --port /dev/ttyACM0 \
  --url https://quota.home.arpa:8766/v1/quotas --ca ca.crt --token-file token
```

`doctor` tells DNS, certificate, token and Claude problems apart.

### 3. Flipper

With the Flipper **off**, plug in the Devboard. Turn it on, open Claude Quotas and press **Up**. The first connection can take about twenty seconds. The board turns its radio off two minutes after the app closes.

| LED | Meaning |
| --- | --- |
| Blue | Started |
| Cyan | Joined Wi-Fi |
| Green | Reading sent to the Flipper |
| Red | Wi-Fi lost or not found |
| Orange | Relay or clock problem |

## Messages

| On screen | What to do |
| --- | --- |
| Close qFlipper | Another program holds the USB port |
| Start PC relay | Run `relay.py usb` and check the cable |
| No Devboard | Check the board and its firmware |
| GPIO busy | Close whatever uses the serial pins |
| Set up Devboard | Run `relay.py provision` |
| No Wi-Fi | Check the network name, password and 2.4 GHz coverage |
| No network time | The board needs a time server: see `provision --ntp` |
| Relay offline | Check the server with `relay.py doctor` |
| Token refused | Run `provision` again with the current token |
| Sign in to Claude | Run `claude auth login` where the relay runs. A `claude setup-token` token is not enough |
| Claude offline | See the relay log. It tries again by itself |
| No plan limits | Your plan has no 5-hour or weekly limit |
| Checking | The reset time has passed, a new reading is coming |

## Build and test

```sh
cd flipper && ufbt                                   # dist/claude_quotas.fap
pio run -d devboard                                  # Devboard firmware
python -m unittest discover -s tests -v              # needs pyserial and a C/C++ compiler
```

For Momentum, load its SDK once before running `ufbt`. If the Flipper says "App too new", the app was built for another firmware version: use the SDK of yours.

```sh
ufbt update --hw-target=f7 --url=https://github.com/Next-Flip/Momentum-Firmware/releases/download/mntm-012/flipper-z-f7-sdk-mntm-012.zip
```

The tests run the app's own loop, parser and screen logic on a computer, with a simulated Flipper, a fake `claude`, a virtual serial port and real local HTTPS. `tools/render_screens.py` draws the screens above and checks that no text overlaps in any state.

To publish the app: [PUBLIER.md](PUBLIER.md) (French). License: [GPL-3.0](LICENSE).
