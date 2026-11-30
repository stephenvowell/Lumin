# Lumin

A personable voice assistant for Windows. Speak naturally, get spoken answers, and look things up on the web when needed.

![Lumin desktop launcher](docs/lumin.png)

Lumin uses **Groq** for speech-to-text and chat, **Edge TTS** for voice output, and **DuckDuckGo** for live web search — no extra search API key required.

## Features

- **Voice loop** — listen, transcribe, think, speak (streaming responses)
- **Web search** — `web_search` and `fetch_webpage` tools for current events, weather, news, and facts
- **Personality presets** — witty co-pilot (default), casual friend, calm butler, or Stephen (answers the way Stephen Vowell would)
- **Session memory** — remembers your name, preferences, and recent topics across runs
- **Home Assistant** — control lights and check device states by voice (optional, see below)
- **Wake word** — optional "hey lumin" transcript-based wake word, off by default
- **Desktop app** — dark Tkinter launcher and one-click Windows `.exe` build

## Quick start

### 1. Install dependencies

Requires **Python 3.10+** on Windows.

```powershell
pip install -r requirements.txt
```

Copy `.env.example` to `.env` and add your [Groq API key](https://console.groq.com/):

```env
GROQ_API_KEY=your_key_here
```

### 2. Run from source

**Desktop launcher (recommended):**

```powershell
python lumin_launcher.py
```

**CLI only:**

```powershell
python lumin.py
```

List microphones:

```powershell
python lumin.py --list-mics
```

### 3. Build a standalone `.exe`

```powershell
.\build_exe.ps1
```

Output: `dist\Lumin.exe` plus a desktop shortcut. Edit `dist\.env` with your API key before first run.

## Configuration

All settings live in `.env`. See `.env.example` for the full list.

| Variable | Default | Description |
|----------|---------|-------------|
| `LUMIN_PERSONALITY` | `witty_co_pilot` | `casual_friend`, `calm_butler`, `witty_co_pilot`, or `stephen` |
| `LUMIN_USER_NAME` | `Stephen` | Name Lumin uses in conversation |
| `MEMORY_ENABLED` | `true` | Persist profile to `data/user_profile.json` |
| `LLM_MODEL` | `openai/gpt-oss-120b` | Groq chat model |
| `STT_MODEL` | `whisper-large-v3-turbo` | Groq transcription model |
| `TTS_VOICE` | *(personality default)* | Edge TTS voice name |
| `TIMEZONE` | `America/Phoenix` | Used for greetings and context |
| `WAKE_WORD_ENABLED` | `false` | Only answer when a wake word is heard |
| `WAKE_WORDS` | `hey lumin,lumin` | Comma-separated wake-word phrases |
| `HA_ENABLED` | `false` | Enable Home Assistant tools |
| `HA_URL` | `http://homeassistant.local:8123` | Home Assistant base URL |
| `HA_TOKEN` | *(empty)* | Home Assistant long-lived access token |

Say things like **"call me Steph"** or **"remember that I like short answers"** — Lumin picks those up over time. Say **"forget that I like short answers"** to have it drop a note or preference it remembered.

### Wake word

With `WAKE_WORD_ENABLED=true`, Lumin stays silent until it hears one of the `WAKE_WORDS` phrases in what you say (for example, "hey lumin, what's the weather"). The wake word is stripped before the request is processed, and Lumin stays engaged until you say goodbye or go quiet for a while. It is transcript-based — no separate wake-word engine — and it is off by default.

## Phone (server mode)

Lumin on your phone — no app store, no new account. The phone is the mic and speaker; the brain stays on the machine running the server (a Pi that is always on is ideal).

Run it:

```
python lumin_server.py
```

Then open the phone page at the server's address, port `8100` by default, and add it to the home screen — it behaves like an app. Hold the button, talk, let go, and Lumin answers in your ear. You can also type. The page is `lumin_phone.html`, served by the same process; the loop is the desktop loop (Groq Whisper hears, the configured model and personality answer, Edge TTS speaks).

**The one thing to know: the microphone needs HTTPS.** A phone browser will not hand over the mic over plain `http://` to a LAN address. The clean fix is Tailscale: the Pi is already on your tailnet, so issue its cert and serve over it:

```
tailscale cert <machine>.<tailnet>.ts.net
```

then set in `.env` (or pass `--tls-cert` / `--tls-key`):

```
LUMIN_SERVER_TLS_CERT=/var/lib/tailscale/certs/<machine>.<tailnet>.ts.net.crt
LUMIN_SERVER_TLS_KEY=/var/lib/tailscale/certs/<machine>.<tailnet>.ts.net.key
```

and open `https://<machine>.<tailnet>.ts.net:8100/` on the phone (with Tailscale running on the phone). That works anywhere, not just at home.

**What it is and is not:** one endpoint, `POST /api/talk`, takes audio (or `{"text": "..."}`) and returns `{"heard", "reply", "audio_b64"}`. It is plain chat on purpose — no tools, so nothing on the server can act (no web search, no Home Assistant). The conversation is shared across turns, like talking to one Lumin. Optional lock: set `LUMIN_SERVER_TOKEN` in `.env` and put the same token in the page's Settings field (saved on the phone); without a token the server trusts the local network / tailnet. There is no wake word on the phone — browsers cannot listen in the background — it is hold-to-talk.

## Home Assistant

Lumin can talk to Home Assistant over its REST API: turn lights on, off, or toggle them, check any device's state, and list the lights. Say things like "turn on the living room lamp" or "are the kitchen lights on?" — Lumin matches the friendly name you use to the right entity.

Set these in `.env`:

| Variable | What it is |
|----------|------------|
| `HA_ENABLED` | `true` to turn the tools on |
| `HA_URL` | Your Home Assistant address, e.g. `http://homeassistant.local:8123` (if that name does not resolve, use the machine's IP, e.g. `http://192.168.1.100:8123`) |
| `HA_TOKEN` | A long-lived access token (see below) |

**Create the token:** in Home Assistant, click your profile picture (bottom left) → **Long-Lived Access Tokens** → **Create Token**. Give it a name like `Lumin`, copy the token, and paste it into `.env` as `HA_TOKEN`. **Never commit `.env`** — it is gitignored for exactly this reason. If the token is ever shared or leaked, delete it in Home Assistant and create a new one.

**Where it runs:** Lumin on the Windows PC talks to Home Assistant over the network, so Home Assistant can run on another machine — for example a Raspberry Pi — and no microphone or speaker is needed on that end. That PC-to-Pi route is the primary way to use it.

## Project layout

```
lumin.py              Voice assistant core
lumin_server.py       Server mode — Lumin on your phone (hold-to-talk page + /api/talk)
lumin_phone.html      Phone page (served by lumin_server.py)
lumin_launcher.py     Desktop GUI (Tkinter)
lumin_config.py       Environment config
lumin_personality.py  Personality presets and fillers
lumin_memory.py       Cross-session user profile
lumin_web.py          DuckDuckGo search tools
lumin_ha.py           Home Assistant REST API tools
lumin_tools.py        Tool router
lumin_theme.py        UI color palette
build_exe.ps1         PyInstaller build + desktop shortcut
```

## Requirements

- Windows for the `.exe` build and the listen chime (uses `winsound`)
- Microphone
- Groq API key
- Internet for STT, LLM, TTS, and web search

**Linux:** Lumin runs from source on Linux (including a Raspberry Pi) — the `winsound` import is guarded, so the missing chime is simply skipped. The `.exe` build is Windows-only. Voice on a Pi uses hardware you already own: plug in a USB microphone and pick it with `MIC_INDEX` (find its index with `python lumin.py --list-mics`), and pair your Bluetooth speaker to the Pi (`bluetoothctl`) and set it as the default audio sink — no new hardware to buy. The Home Assistant integration does not need Pi audio — run Lumin on the Windows PC and let it talk to Home Assistant on the Pi over the network.

## License

MIT
