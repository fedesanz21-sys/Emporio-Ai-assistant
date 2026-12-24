# Emporio

Your personal AI assistant for your Mac (Windows works too). Walk in, say **"Yo Emporio, I'm back"**, and he answers out loud. He opens and closes apps, plays music, reads your Gmail, tracks your Classroom homework, shows the weather, charts your investments, keeps your projects organized and checks on your Mac. Choose between four looks, including a live star map of the sky over Madrid and an animated red and black one. His brain runs on Google's free Gemini, so it costs nothing.

## What he can do

| Say something like | What happens |
|---|---|
| "Hey Emporio, I'm back." | He greets you by name. |
| "Yo Emporio, I'm back. Turn on Spotify and let's get to work." | He greets you, opens Spotify and starts the music. |
| "Emporio, what new messages do I have?" | He sums up your unread Gmail. |
| "Emporio, read me the one from my teacher." | He reads that email. |
| "Emporio, do I have any homework today?" | He checks Google Classroom and says what's due. |
| "Emporio, check my Classroom." | He reads your Classroom (4º ESO classes) and fills in the Classroom drop: how much is left and what's next. |
| "Emporio, what did my teacher post?" | He reads the latest posts in your Classroom class streams. |
| "Emporio, email Ana that I'll be late." | He writes it, shows it on screen and reads it back. Say "send it" and it goes from your Gmail. Nothing is sent before you say so. |
| "Emporio, connect my Gmail." | He sets up Gmail and Classroom, or signs you in again. |
| "Emporio, open Discord." / "open YouTube" | He opens the app, or the website. |
| "Emporio, next song." / "turn it down" / "pause" | He controls the music and the volume. |
| "Emporio, what's playing?" | He tells you the song. |
| "Emporio, close Discord." | He closes it (politely, so nothing unsaved is lost). |
| "Emporio, play Blinding Lights." | He plays it (needs Spotify Premium setup, see below). |
| "Emporio, what's the weather like?" / "¿Va a llover mañana?" | Weather now and the next days. |
| "Emporio, how are my investments doing?" | A page with live price charts pops up, and he sums it up. |
| "Emporio, I own 0.1 Bitcoin." / "Watch Tesla for me." | He saves it to your investments list. |
| "Emporio, show me Ethereum over the last year." | Charts for anything, saved or not. |
| "Emporio, what should I work on today?" | He opens your projects board and suggests the next step. |
| "Emporio, add a project: history essay, due Friday." | He adds it to your board. |
| "Emporio, how's my Mac doing?" | CPU, memory, disk, battery and what's using the most. |
| "Emporio, switch to space mode." / "silver mode" / "music mode" | Changes the theme. |
| "Emporio, show the lyrics." / "hide the lyrics" / "screensaver" | Music theme: lyrics on or off, or just the song. |
| "Emporio, concentrate mode." / "modo concentración" | Switches to the Midnight theme and plays your **Lock In** playlist on Spotify. |
| "Emporio, close that." | Closes the investments or projects page. |
| "Emporio, play Passionfruit by Drake." / "ponme Tusa" | Finds the song and starts playing it on Spotify (no Premium needed). |
| **"Emporio, come back."** | After a Google search or another app, his window jumps back to the front in full screen. Also: "back to Emporio", "full screen", "vuelve". |
| "Emporio, remember I have football on Tuesdays." | He remembers it for future conversations. |

**Instant commands.** Simple things happen right away, without waiting for the AI: "open Spotify", "close Discord", "next song", "pause", "turn it up", "play some music", "play Passionfruit by Drake", "come back", "space mode", "concentrate mode", and the same in Spanish ("abre Chrome", "siguiente canción", "baja el volumen", "pon música", "modo espacio"). Everything else goes to Gemini. With music playing it also listens to your actual recording, so lyrics don't confuse him.

**Fast replies.** What you say is already being written down while you finish, and he starts talking after the first sentence of the answer instead of waiting for all of it. If the AI hasn't started answering after about two seconds, he asks a second one at the same time and goes with whoever answers first: a free Groq key (`GROQ_API_KEY`) makes that second one much faster. `run_debug.command` shows the timings (lines with "SPEED").

**Only his name wakes him.** A small detector that knows a single word, "Emporio", listens all the time; nothing else you, your friends or a song says does anything. Say it any time, even while he's talking: he stops and listens. He understands English and Spanish and answers in the language you spoke. Say just "Emporio" and take your time: he waits up to 15 seconds for your question (8 with music on), and a sentence that stops halfway ("what's the...") waits for the rest. The one time you don't need his name is a "yes" or "no" right after he asks whether to send an email.

**Music playing?** The moment he hears his name, Spotify (or Music) turns down to a whisper, so the song's lyrics don't get mixed into what you say, and it comes back when he's done answering. `DUCK_MUSIC=false` switches this off.

**He doesn't hear the Mac's own music.** Whatever this Mac plays (Spotify, YouTube, his own voice) is taken out of what the microphone picks up, so he hears "Emporio" over a loud song and lyrics don't wake him. It needs macOS 14.2 or newer, and the first time macOS asks to let Terminal record this Mac's audio: click **Allow**. The sound is only compared with the microphone's and forgotten; nothing is saved or sent. If you missed the question, turn Terminal on in System Settings > Privacy & Security > Screen & System Audio Recording, under **System Audio Recording Only**, and start him again; `check.command` tells you whether it works. Music from a phone, a TV or another speaker he can't take out.

When new homework shows up in Classroom or a new important email arrives, it shows on screen and he stays quiet. `SPEAK_ALERTS=true` makes him say it out loud too (never between 23:00 and 8:00).

## Themes
Everything on screen is a drop of the orb's metal, in the color of the theme: **Gmail** and **Classroom** with their count, the weather, and **Chat** with the last thing said (click it for the whole conversation). Click the half-moon in the typing bar to change the theme (or ask him):
- **Music** (the default): the song playing on Spotify becomes the theme. The background is the cover itself, very soft and slowly turning, and the orb, the drops and the clock take its colors. Back, pause and next are drops on the right of the cover, next to the song's name and the line being sung. Two small buttons pick the model: **Vinyl** (the cover as a spinning record with the orb in its middle) and **Album** (the cover melting into the background with the orb under it).
  - **Lyrics**: the button next to those two. The record steps aside and all the words fill the right side, with the line being sung lit up. Click a line to jump to it. You can also say "show the lyrics" or "hide the lyrics".
  - **Screensaver**: the big drop on the left leaves only the song. It has two styles, and the button in its bottom left corner switches between them: **Album cover** (cover, orb, clock and player) and **Big clock** (the hour across the whole screen, filled with the cover's own picture). Both can show the lyrics. It also starts by itself after a minute without using Emporio while a song is on. Say "Emporio" or click the background to come back. The pin in the corner keeps it on while he answers.
  - Click or drag the bar under the cover to move through the song. With `connect_spotify` done, the next song's cover and lyrics are loaded ahead of time, so skipping changes the screen right away.
  - It reads the Spotify app on your Mac directly (no sign-in needed). Lyrics come from LRCLIB, a free lyrics library, so a few songs may have none.
- **Midnight**: all black with a blue orb.
- **Silver**: all black, with a galaxy and a silver orb.
- **Space**: the real sky over your city right now, with stars, constellations, the Moon and planets in their true positions. It updates as the night goes on. Hover over a star, planet or constellation line to see its name, what kind of star it is, how far away it is, and a fun fact. Stars are drawn even in daytime, as if the sky were dark.

**Privacy:** the microphone is processed on your Mac. Nothing is sent anywhere unless you say "Emporio" (or answer yes or no when he asks about sending an email). The **Mic** button in the app turns the microphone off completely.

## Setup on your Mac (about 15 minutes, once)

### 1. Install Python
Go to https://www.python.org/downloads/macos/, download the **macOS 64-bit universal2 installer** for the newest **Python 3.13**, and install it (just keep clicking Continue). If you use Homebrew, `brew install python@3.13` works too.

### 2. Unzip Emporio and let your Mac open it
1. Unzip the download and move the `emporio` folder somewhere it can stay, for example your home folder (`/Users/<you>/emporio`). Don't run it from inside the zip.
2. macOS blocks scripts downloaded from the internet the first time. The easiest fix: open **Terminal** (Cmd+Space, type Terminal), then paste this and press Enter (change the path if you put the folder elsewhere):
   ```
   cd ~/emporio && xattr -dr com.apple.quarantine . && ./setup.command
   ```
   That unblocks the folder and starts the setup in one go.
   Without Terminal: right-click **`setup.command`** → **Open** → **Open**. If macOS only offers "Move to Trash", go to **System Settings → Privacy & Security**, scroll down and click **Open Anyway** next to setup.command.

### 3. Install Emporio
`setup.command` installs everything and downloads the speech model. The first time takes a few minutes.
At the end it asks for Emporio's **free brain key** (Google Gemini). Your browser opens Google AI Studio: sign in with your Google account, click **Create API key**, click the copy button, go back to the Terminal window, press **Cmd+V** and **Enter**. It's free, no card needed. You can run **`set_ai_key.command`** any time to change the key.

Finder hides files whose names start with a dot, so you won't see `.env` in the folder. Double-click **`edit_settings.command`** whenever you want to change a setting (or press **Cmd+Shift+.** in Finder to show hidden files).

### 4. Connect Gmail and Classroom
Say **"Emporio, connect my Gmail"** (or double-click **`connect_google.command`**). A window opens that walks you through it one page at a time, about five minutes, only once:

1. It opens each Google Cloud page in your browser and tells you exactly what to click: make a project called Emporio, turn on Gmail and Classroom, give the app a name, publish it, and make a **Desktop app** key. It's all free.
2. When you click **Download JSON**, it finds the file in Downloads by itself and saves it as `credentials.json`. (If it can't, drag the file into the window.)
3. Google's sign-in opens. Pick your Gmail account. Google says it hasn't verified the app: click **Advanced**, then **Go to Emporio**. It's your own app, so that's expected. Tick every box.
4. It checks that it works ("Gmail works: 4 unread emails", "Classroom works: 6 classes") and Emporio says "Gmail and Classroom are connected."

Then ask: "Emporio, check my email", "any homework this week?", "what did my Math teacher post?". If the sign-in ever expires, just say "Emporio, connect my Gmail" again.

#### Classroom on a school account
**Easiest: "Emporio, check my Classroom"** (or just "Emporio, Classroom"). The first time, a Chrome window opens on Classroom: sign in with your school account there, once. Then say it again. From then on Emporio reads Classroom in that Chrome without showing it (no window), takes only your classes whose name has **4º ESO** in it, and fills in the Classroom drop: the task, the class, when it's due. Click a task to open it in Classroom. He also says what's due, and refreshes the card by himself every 45 minutes or so. It needs Google Chrome. To read other classes, set `CLASSROOM_CLASSES` in `.env` (for example `CLASSROOM_CLASSES=1º Bachillerato`, or empty for all).

**Or, if your school lets you forward email:**
Most schools block outside apps from Classroom's API ("Acceso bloqueado: el administrador de tu institución debe revisar Emporio", error `access_not_configured`). No problem: Classroom emails every new assignment, post and reminder to your school Gmail. Send those to your personal Gmail and Emporio reads your homework from them.

In your **school** Gmail, on a computer:
1. Gear icon (top right) → **See all settings** → **Forwarding and POP/IMAP** → **Add a forwarding address**. Type your personal Gmail → **Next** → **Proceed** → **OK**.
2. Open your **personal** Gmail: there's an email from Google with a confirmation link. Click it.
3. Back in the school Gmail, type `from:classroom.google.com` in the search box, click the sliders icon at its right end → **Create filter** → tick **Forward it to** and pick your personal Gmail → **Create filter**. (Only Classroom's emails get sent, not the rest of your school mail.)
4. In Classroom (classroom.google.com → ☰ → **Settings**), check that **Email notifications** are on.

From then on, "Emporio, any homework?" and "what did my teacher post?" work from those emails. He can't see what you've already turned in (the emails don't say), but he skips work the teacher has returned. If **Add a forwarding address** isn't there or is greyed out, your school blocks forwarding too, and Classroom can't reach Emporio.

Set `CLASSROOM_SOURCE=email` in `.env` to always use the emails (by default he tries Classroom itself first).

**If Google makes you sign in again every week:** the app is still in "Testing" mode. In **Google Auth Platform → Audience**, click **Publish app**. You'll still see the "unverified" warning when you sign in, which is fine for your own use.

### 5. (Optional) A better voice
On a Mac, Emporio talks with your Mac's own voice, which starts speaking instantly because nothing goes over the internet. It picks the best English and Spanish voices you have installed.

For a much nicer one, download a free Premium or Enhanced voice: **System Settings → Accessibility → Spoken Content → System voice → Manage Voices…**, pick English (for example "Evan (Enhanced)" or "Zoe (Premium)") and Spanish ("Jorge (Enhanced)" or "Mónica (Enhanced)"), and download them. Then double-click `choose_voice.command`: it plays every voice you have, numbered, and saves the one you type (English, and Spanish if you want). Emporio restarts with it. You can also set `MAC_VOICE` (and `MAC_VOICE_ES`) in `.env` yourself.

**A real human voice (recommended):** double-click **`set_voice_key.command`**, make a free ElevenLabs account in the page that opens, copy your API key and paste it. He then talks as "Brian", a deep, warm American man, using ElevenLabs' fastest model so he still starts talking right away. When the free monthly allowance runs out he uses the Mac voice until it refills. Another ElevenLabs voice: put its ID after `ELEVENLABS_VOICE_ID=` in `.env`.

For the online Microsoft voice he used before, set `VOICE_ENGINE=edge` (it sounds good but takes a few seconds to start each answer).

### 6. (Optional) Play any song by voice
You don't need this any more to play a song: "play Passionfruit by Drake" finds the song and tells the Spotify app to play it, with a free or Premium account. (The first time, macOS asks whether Emporio may control Spotify: click **OK**.) Connecting Spotify below is still useful for your own playlists by name ("play my playlist Chill"). It needs **Spotify Premium** (Spotify's rule) and a free Spotify developer app:
1. Go to https://developer.spotify.com/dashboard, sign in, and click **Create app**.
2. Name: `Emporio`. Description: `My assistant`. **Redirect URI**: `http://127.0.0.1:8888/callback` (click **Add**). Under APIs, tick **Web API**. Accept the terms and **Save**.
3. Open the app's **Settings**, copy the **Client ID**, and paste it after `SPOTIFY_CLIENT_ID=` in `.env` (use `edit_settings.command`).
4. Double-click **`connect_spotify.command`** and click **Agree**.

### 7. Concentrate mode playlist
"Emporio, concentrate mode" plays your **Lock In** playlist. The simplest way to point him at it: double-click **`set_focus_playlist.command`**, then in Spotify open Lock In, click the three dots under its name, **Share → Copy link to playlist**, and paste the link. This works with free Spotify. (If you did step 6, he can also find the playlist by its name; run `connect_spotify.command` once more so he's allowed to see your playlists.)

### 8. Start him
- Double-click **`run.command`**. A Terminal window flashes up (you can close it), the Emporio window opens and he says hello.
- **Allow the microphone** when macOS asks ("Terminal would like to access the microphone"). Emporio is started from Terminal, so the permission is listed under Terminal. If you clicked Don't Allow, turn it on in **System Settings → Privacy & Security → Microphone → Terminal**, then start Emporio again. He also tells you on screen if the Mac is blocking the mic.
- The first time he controls Spotify, Music or quits an app, macOS asks **"Terminal wants to control …"**. Click **OK**. These are listed under **Privacy & Security → Automation** if you change your mind.
- To have him start every time you log in, double-click **`start_at_login.command`** once (macOS asks to let Terminal control System Events: click OK). To undo, run `stop_at_login.command`.
- Run **`check.command`** any time to see if everything is connected and which microphone he's using.

### Updating
Double-click **`update.command`**. It downloads the newest version from GitHub and keeps your settings (your AI key), sign-ins and memory. If Emporio was open, it starts him again.

If your Emporio folder doesn't have `update.command` yet, paste this in Terminal once:
```
cd ~/emporio && curl -fsSL https://raw.githubusercontent.com/fedesanz21-sys/Emporio-Ai-assistant/main/update.command -o update.command && chmod +x update.command && ./update.command
```

### Windows
Emporio still runs on Windows too: the same steps, with the scripts in the **`windows`** folder (`setup.bat`, `run.bat`, `update.bat`, `connect_google.bat`, `start_with_windows.bat` and so on). Install Python from https://www.python.org/downloads/windows/ and tick **"Add python.exe to PATH"**.

## Using the app
- **Mic on / Mic off**: turns listening on or off.
- **Theme**: Music, Midnight, Silver or Space.
- **Stop** (or the Esc key): makes him stop talking.
- Type in the box if you don't want to talk.
- **Green dot** (or F11): full screen. The red and yellow dots at the top left close and minimize, like any Mac app.
- The top right shows whether the mic, his brain and Google are connected. Hover over **Brain** to see which AI he's using.

## Tuning (in `.env`)
| Setting | What it does |
|---|---|
| `MIC_DEVICE` | Pick a specific microphone by its number from `check.command`. |
| `SPEECH_MODEL` | `auto` uses Parakeet, a very accurate model for English and Spanish that runs on your Mac (setup downloads it once, 490 MB). If your computer is too slow for it, he uses Whisper. `parakeet` or `whisper` forces one. |
| `WHISPER_MODEL` | The size of the stand-in Whisper: `tiny`, `base` or `small`. |
| `WHISPER_LANGUAGE` | Only for Whisper: `en` (the default) is fastest, `auto` guesses the language each time. |
| `VOICE_ENGINE` | `auto` uses the Mac's instant voice. `edge` uses the online Microsoft voice. |
| `MAC_VOICE`, `MAC_VOICE_ES` | The Mac voice for English and Spanish replies, like `Evan (Enhanced)`. Empty picks the best one installed. |
| `EMPORIO_LANGUAGE` | `auto` (English and Spanish), or `en` / `es` to lock one. |
| `CLAUDE_EFFORT` | `low` replies fastest. `medium` thinks harder. |
| `EDGE_TTS_VOICE` | The online voice (with `VOICE_ENGINE=edge`). Try `en-GB-RyanNeural` (British) or `es-AR-TomasNeural` (Argentine Spanish). |
| `FOLLOW_UP_SECONDS` | Seconds after he talks where anything you say counts without his name. `0` (the default): only his name wakes him. |
| `EDGE_TTS_VOICE_ES` | The online voice for Spanish replies. |
| `EMPORIO_CITY`, `EMPORIO_LATITUDE`, `EMPORIO_LONGITUDE` | Your location, for the weather and the sky. Madrid by default. |
| `EMPORIO_CURRENCY` | Currency for crypto prices (EUR by default). |
| `ANNOUNCE_HOMEWORK`, `ANNOUNCE_EMAIL` | Set to `false` if you don't want those alerts at all. |
| `SPEAK_ALERTS` | `true` makes him say alerts out loud. Off by default. |
| `QUIET_HOURS` | When he stays silent about alerts, like `23-8`. |
| `FOCUS_PLAYLIST`, `FOCUS_THEME` | What concentrate mode plays and switches to (`Lock In` and `midnight`). |
| `ACK_SOUND` | The short sound when he hears his name. `false` turns it off. |
| `CANCEL_MUSIC` | Take what this Mac plays out of what he hears (`true`). |
| `DUCK_MUSIC`, `DUCK_LEVEL` | Music turns down while he listens (`true`), to 15% of its volume (`0.15`). |
| `EXTRA_WORDS` | Names he might misspell, like `Drake, Bad Bunny, Travis Scott`. The AI is told to expect them. |
| `ELEVENLABS_VOICE_ID` | Another ElevenLabs voice. Empty is Brian (deep male). |

## Good to know
- **Spotify:** "turn on Spotify" opens it and presses play. For a specific song or artist, he opens Spotify's search for it, and you tap the result. Spotify only lets apps start a specific song through its Premium API, which can be added later.
- **Email** is read-only. He can't send or delete anything.
- **Your Claude projects:** claude.ai doesn't let other apps read your projects, so Emporio keeps his own Projects board that you manage by voice. You can link each one to its claude.ai page ("Emporio, link my essay project to …"), and "open my essay project" opens it.
- **Investments:** prices come from Yahoo Finance's public data, with CoinGecko as a backup for crypto. No account needed. They can be a few minutes delayed, and he shows numbers but never gives buy or sell advice. Your list is saved in `data/investments.json`.
- **Weather** comes from Open-Meteo, free with no account.
- **Closing apps:** he quits the app like pressing Cmd+Q, so apps can ask you to save. Only music and chat apps (Spotify, Discord, Steam) are force-quit if they don't listen. He never quits Finder or Terminal.
- **His brain is free:** Emporio thinks with Google's Gemini on its free tier. Free means limits: if you talk to him nonstop he may say he's hit his free limit, and a minute later he's back. Daily limits reset every morning (around 9:00 in Spain). On the free tier Google may use what you say to improve its products, so don't tell him passwords.
- **More free brain power (optional):** add a free Groq key too (https://console.groq.com/keys, paste it after `GROQ_API_KEY=` with `edit_settings.command`). When Gemini is busy, Groq answers instead.
- **If Google says its free tier isn't available in your country:** Google's terms say people in the EU may only use the paid Gemini service, and Google could start blocking the free one there. If that happens, Emporio tells you, and the free Groq key above keeps him working.
- **Claude (paid, optional):** set `BRAIN_PROVIDER=claude` and put a Claude key with credit in `ANTHROPIC_API_KEY`. Usually a few cents a day.
- **Problems?** Run `run_debug.command` to see live logs, or open `data/emporio.log`. After each answer it prints a SPEED line that shows where the time went: waiting for you to finish, transcribing, Gemini's first words and the voice.
- **Quit Emporio:** click the red dot, or press Cmd+Q in his window.

## Files
- `emporio/ears.py`: always-on listening and wake word
- `emporio/brain.py`: his personality, his tools, and the Claude brain
- `emporio/free_brain.py`: the free Gemini / Groq brain
- `emporio/voice.py`: text to speech
- `emporio/mac_control.py`: Mac apps, Spotify, Music and volume (AppleScript)
- `emporio/pc_control.py`: Windows apps and media keys, PC status, websites
- `emporio/google_services.py`: Gmail and Classroom
- `emporio/google_setup.py`: the step-by-step Gmail and Classroom setup
- `emporio/classroom_browser.py`: "check my Classroom", read through Emporio's own Chrome
- `emporio/classroom_mail.py`: homework from Classroom's notification emails (for schools that block Classroom)
- `emporio/weather.py`, `emporio/investments.py`, `emporio/projects.py`, `emporio/spotify.py`: the v2 features
- `emporio/quick.py`: instant commands; `emporio/focus.py`: concentrate mode
- `emporio/ui/sky.js`: the live sky (star data from the d3-celestial project, BSD license, see `ui/SKY-DATA-LICENSE.txt`)
- `emporio/ui/`: the app's design
- `data/`: your sign-ins, memory and logs (private, stays on your Mac)

## Emporio on your phone
`web/` is Emporio as a phone app (a web app you add to your Home Screen), and `api/chat.js` is its brain, which runs on Vercel. Tap the orb and talk, or type. He answers out loud, with the Midnight and Space themes. On the phone he can chat, check the weather, open Spotify (Lock In included), switch themes and remember things. Opening apps on your Mac, Gmail and Classroom stay in the Mac version.

**Put it online (once):**
1. On vercel.com: **Add New → Project**, import this repo, click **Deploy**.
2. In the project: **Settings → Environment Variables**, add:
   - `GEMINI_API_KEY`: your free key from https://aistudio.google.com/apikey
   - `EMPORIO_PASSCODE`: a passcode you choose (stops strangers from using your key)
   - optional: `FOCUS_PLAYLIST_LINK` (your Lock In playlist link), `EMPORIO_USER_NAME`, `EMPORIO_CITY`, `EMPORIO_LATITUDE`, `EMPORIO_LONGITUDE`
3. **Deployments → ⋯ → Redeploy**, so the new settings are used.
4. On the phone, open your Vercel link (like `emporio-ai-assistant.vercel.app`), enter the passcode, then Safari's **Share → Add to Home Screen** (Android Chrome: **⋮ → Install app**).

Tests for the phone brain: `node --test tests_web/*.test.js`.
