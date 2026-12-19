---
name: video-brain
description: Second brain for saved videos. ALWAYS use when the user sends a video, reel or post URL (YouTube, TikTok, Instagram, X, Facebook, Vimeo...), including a bare link with no other text; do not just fetch the page. Downloads it, gets the transcript (captions or Groq Whisper), reads the frames, and files a summary by topic in a local markdown wiki. Also use for "what did I save about X", "that video about Y", "process my inbox", and when the user plans something their saved videos may cover.
license: MIT
compatibility: Needs python3 (3.9+), yt-dlp and ffmpeg on PATH, shell access, and an agent that can view images. Free Groq key recommended for videos without captions.
metadata:
  version: "1.0.0"
  author: lietali
---

# Video brain

Turns saved video links into a wiki the agent reads before answering. You (the agent) decide what to write. `scripts/brain.py` does the downloads, transcript, frames and checks.

## Setup (first use only)
- `BRAIN` = `python3 <this skill's folder>/scripts/brain.py`. Use the absolute path of the folder this SKILL.md is in.
- Vault = `$VIDEO_BRAIN_DIR`, default `~/video-brain`.
- Run `BRAIN doctor`. Missing yt-dlp or ffmpeg: tell the user the install line from README.md and stop. Missing Groq key: tell the user once that reels without captions will have no transcript until they save a free key from console.groq.com/keys to `~/.config/video-brain/groq_key`. If they paste a key in chat, write it to that file (`chmod 600`), never into the vault, and don't repeat it back.
- You must be able to view images (Read on a .jpg, or an image/vision tool). If image viewing fails, stop and tell the user; don't write a page from the transcript alone and call it done.
- Files this skill ships (keep them together): `scripts/brain.py`, `templates/RULES.md`, `templates/source.md`, `templates/hub.md`.
- No vault: `BRAIN init`, then tell the user where it is and that they can write their projects and interests in `RULES.md` under "Your preferences".
- Read `<vault>/RULES.md` before any write. The user's preferences there override defaults in this file.

## What the user does → what you do

| User | You |
|---|---|
| Sends a link (with or without a note) | `BRAIN save "<url>" <note>`, then process it now (below) unless the user said "just save" or sent many links (then save all and ask "process now?"). |
| "process inbox" / "sweep" | `BRAIN pending`, then process each line, one at a time, in order. |
| "what did I save about X", "that video about Y" | `BRAIN find <words>`, read `index.md`, open the best pages. Answer with title, platform, link, saved date, 2-line summary. Nothing found: say so, and check `raw/inbox.md` for unprocessed links. |
| Asks how to do something, or plans something, in an area that has a topic | Read that topic hub's `## Brief` first, then the source pages it cites. Name the videos you used. Say where they disagree. |
| "note: ..." or "I tried X, it worked / didn't" | Save it verbatim to `raw/notes/YYYY-MM-DD-<slug>.md`, then add it under the matching page's `## Why it matters`. The user's own results outrank a video's claims. |
| "show my topics" | `BRAIN topics`. |

## Processing one link
1. `BRAIN capture <lineno>` (or `<url>`). Read the printed `SLUG=`, `REPORT=`, `SHEET=` lines.
   - Exit 3 `RATE_LIMITED` / `LOGIN_REQUIRED`: leave it pending, tell the user (README "Cookies" fixes most login cases). Never mark it failed for this.
   - Exit 4 `NOT_A_VIDEO` (article, photo post, text post): fetch the page text with your web tool, or ask the user to paste it or send screenshots. Write the page from that; set `confidence: low` if you only got a caption.
   - Exit 1: `BRAIN mark <lineno> fail <reason>` and tell the user the reason in one line.
   - `ALREADY_CAPTURED`: skip to step 2, do not capture again.
2. **Read the frames. This is the point of the skill**: videos show prices, steps, code, settings and lists that are never spoken.
   - Open every `sheets/sheet_NN.jpg` (12 frames each, left to right, top to bottom, same order as the frame lines).
   - Open at full size every frame that shows text, a slide, a UI, code or numbers. Transcribe that text exactly.
   - In `report.md`, replace each `<!-- agent: fill -->` with one short line: what is on screen. Talking head with nothing new: write `talking head`.
   - Text you can't read reliably (small, blurry, non-Latin script): write `UNREADABLE` rather than guessing.
3. Pick the topic: run `BRAIN topics`. Reuse a topic that fits. If none does, choose a short new slug (create the folder `wiki/topics/<slug>/`). Don't stretch a topic, and don't make a near-duplicate.
4. Write `wiki/topics/<topic>/<SLUG>.md` from `templates/source.md`. File name = the capture SLUG exactly.
   - TL;DR max 5 lines. `## Steps` = the full method, not a summary: if someone reads only this page they can do it.
   - `## On screen` = what the frames showed that the transcript didn't.
   - `## Why it matters` = link to the user's projects from RULES.md if relevant, plus the hub `[[<topic>]]`.
   - `## To check` = claims (numbers, health, money, legal) you couldn't verify. Don't state them as fact elsewhere.
   - At least 2 `[[links]]`: the hub and a related page or concept.
   - Replace every `{{...}}` placeholder. Delete a section's bullet rather than leave a placeholder.
5. `BRAIN hubs` (creates the hub if new, lists the page). Then rewrite the hub's `## Brief` with what this video adds and bump its date. Rewrite it, don't just append.
6. Add one line to `index.md` under `## Sources`: `- [[<SLUG>]] — <title> (<topic>)`. New hub: add `- [[<topic>]]` under `## Topics`. Append one line to `log.md`.
7. `BRAIN check <SLUG>`. Fix every FAIL line and re-run until it prints `OK`. Only then `BRAIN mark <lineno> done`.
8. Reply to the user in 3-5 lines: title, topic, the key steps, and one thing the frames showed that the audio didn't. Don't paste the whole page.

Finish one link completely (check = OK) before starting the next.

## Rules
- Never write API keys, tokens or passwords into the vault. `BRAIN lint` scans for them; exit 1 = remove it now.
- Don't invent content. If the transcript is missing and frames are few, say so on the page and lower `confidence`.
- Never watch the same video twice: capture is idempotent, and an existing page gets updated, not duplicated.
- Concept pages (`wiki/concepts/`) only when an idea appears in 2+ videos.
- Run `BRAIN lint` after a sweep and fix broken links or index gaps you caused.

## Settings
- Groq key: file `~/.config/video-brain/groq_key` only (environment variables are not read)
- `VIDEO_BRAIN_DIR` vault path · `VIDEO_BRAIN_COOKIES` a cookies.txt for yt-dlp (logged-in platforms)
- `VIDEO_BRAIN_MAX_FRAMES` (default 40) · `VIDEO_BRAIN_MAX_MINUTES` (default 20; longer videos: frames + Whisper cover the first N minutes, captions cover all)
