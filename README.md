# video-brain

An AI agent skill that watches the videos you save so you don't have to rewatch them.

Send your agent a link (YouTube, TikTok, Instagram, X, Facebook, Vimeo and [~1,800 other sites](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md)). It:

1. downloads the video (yt-dlp)
2. gets the transcript: the video's captions, or free Whisper on Groq when there are none
3. pulls a frame at every scene change (ffmpeg) and **reads them**, so it catches the prices, steps, code and lists that are shown but never said
4. writes a summary page with the full steps, filed by topic, in a plain markdown folder
5. answers later: "what was that video about pricing?", or uses what you saved when you plan something

Everything stays on your computer as markdown files. Open the folder in Obsidian (or any editor) to browse it.

It's an [Agent Skill](https://agentskills.io) (a `SKILL.md` folder), so it works in Claude Code, Hermes Agent, OpenClaw, Codex, Cursor and other agents that support skills.

## 1. Install the tools (once)

| | yt-dlp | ffmpeg |
|---|---|---|
| macOS | `brew install yt-dlp` | `brew install ffmpeg` |
| Windows | `winget install yt-dlp` | `winget install ffmpeg` |
| Linux | `pipx install yt-dlp` (or `uv tool install yt-dlp`) | `sudo apt install ffmpeg` |

Plus Python 3.9+. Keep yt-dlp updated (`yt-dlp -U` or your package manager): platforms change often and old versions break.

**Groq key (free, recommended).** Most reels and TikToks have no captions, so the skill transcribes the audio with Whisper on Groq. Get a key at [console.groq.com/keys](https://console.groq.com/keys) and save it to a file:
```bash
mkdir -p ~/.config/video-brain && printf '%s' 'gsk_YOUR_KEY' > ~/.config/video-brain/groq_key && chmod 600 ~/.config/video-brain/groq_key
```
Windows (PowerShell): `mkdir $HOME\.config\video-brain -Force; Set-Content $HOME\.config\video-brain\groq_key 'gsk_YOUR_KEY'`

A file instead of an environment variable because some agents (Hermes, for one) remove API keys from the commands they run, as a safety measure. `GROQ_API_KEY` in your environment also works where the agent passes it through. Only the audio is sent to Groq.

## 2. Install the skill

**One line (any agent, via the skills CLI):**
```bash
npx skills add lietali/video-brain
```

**Or by hand**, copy the `video-brain/` folder into your agent's skills folder:

| Agent | Folder |
|---|---|
| Claude Code | `~/.claude/skills/video-brain/` |
| Hermes Agent | `~/.hermes/skills/video-brain/` (or `hermes skills install lietali/video-brain/video-brain`) |
| OpenClaw | `~/.openclaw/skills/video-brain/` |
| Codex, Cursor, Gemini CLI, OpenCode and most others | `~/.agents/skills/video-brain/` |

```bash
git clone https://github.com/lietali/video-brain
cp -r video-brain/video-brain ~/.claude/skills/      # change the path for your agent
```

Restart the agent (or start a new session) so it sees the skill.

## 3. Use it

Just send a link:
> https://www.tiktok.com/@someone/video/123  save the pricing part

The first time, the agent creates your vault at `~/video-brain` (change with `VIDEO_BRAIN_DIR`). Open `~/video-brain/RULES.md` and write a line about your projects and interests under "Your preferences": the agent uses it to say why each video matters to *you*.

Then ask anything:
- "what did I save about cold email?"
- "I'm launching a newsletter, what do my saved videos say?"
- "process my inbox" (when you saved a batch of links with "just save")
- "show my topics"

### How links get to your agent

| Agent | How |
|---|---|
| Hermes Agent | Built in: connect Telegram (or WhatsApp, Discord...) with `hermes gateway setup`, then share a video from any app to your bot. Works from your phone. |
| OpenClaw | Same idea: share to the chat app it is connected to. |
| Claude Code, Codex, Cursor | Paste the link in the chat. To save from your phone, share links to a notes app and paste a batch later with "save these and process them". |

## What you get

```
~/video-brain/
  RULES.md                       how the vault works + your preferences
  index.md                       every page, one line each
  raw/inbox.md                   every link you saved, with status
  raw/videos/<video>/            transcript, frames, contact sheets (video file is deleted)
  wiki/topics/<topic>/<topic>.md topic hub: what your videos agree on, best steps
  wiki/topics/<topic>/<video>.md one page per video: TL;DR, full steps, what was on screen
```

Topics come from your videos, not a fixed list. A cooking reel creates `cooking`, the next one goes in the same folder.

## Settings

| Variable | Default | |
|---|---|---|
| `VIDEO_BRAIN_DIR` | `~/video-brain` | where the vault lives |
| `~/.config/video-brain/groq_key` (file) or `GROQ_API_KEY` | none | Whisper for videos without captions |
| `VIDEO_BRAIN_COOKIES` | none | path to a `cookies.txt` for sites that need login |
| `VIDEO_BRAIN_MAX_FRAMES` | 40 | frames per video |
| `VIDEO_BRAIN_MAX_MINUTES` | 20 | long videos: frames and Whisper cover the first N minutes (captions cover all) |

## Troubleshooting

Run `python3 <skill folder>/scripts/brain.py doctor`.

- **"LOGIN_REQUIRED" / "confirm you're not a bot"** (Instagram, some YouTube): the site blocks anonymous downloads from your IP. Export cookies from your browser with a "Get cookies.txt" extension, save the file, set `VIDEO_BRAIN_COOKIES=/path/cookies.txt`. Use a spare account if you can: platforms can flag accounts that download a lot.
- **"RATE_LIMITED"**: the platform is throttling you. The link stays in the inbox; say "process my inbox" in an hour.
- **Download errors after it used to work**: update yt-dlp.
- **Photo posts, carousels, articles**: there is no video. The agent reads the page text or asks you for screenshots.
- **Servers / VPS**: YouTube and Instagram block most datacenter IPs. Run it on your own computer, or route yt-dlp through a home connection.

## Costs and privacy

- Groq's free tier covers a lot of short videos per day. Check current limits at [console.groq.com/settings/limits](https://console.groq.com/settings/limits).
- Your agent does the reading and writing, so each video uses its normal model budget. In our test, one 75-second reel took Claude Code (Sonnet) about 25 steps, which was about $2.60 at pay-per-token API prices. On a Claude subscription it comes out of your plan's usage instead.
- Only download videos you have the right to keep a personal copy of, and follow each platform's terms.

## License

MIT
