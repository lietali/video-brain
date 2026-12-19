# Video brain: vault rules

This folder is a second brain for saved videos. An AI agent writes it; you read it (any markdown app works, Obsidian is a good one).

## Layout
- `raw/inbox.md`: every saved link, one line each. `[ ]` waiting, `[x]` done, `[!]` failed.
- `raw/videos/<slug>/report.md`: what `brain.py capture` pulled (metadata, transcript, frame list). Never rewritten after capture, except the agent filling the frame lines.
- `raw/videos/<slug>/frames/` and `sheets/`: still frames and 4x3 contact sheets. The video file itself is deleted.
- `raw/notes/`: your own notes and results.
- `wiki/topics/<topic>/<topic>.md`: topic hub with a short brief and the list of sources.
- `wiki/topics/<topic>/<slug>.md`: one page per video, filed under its ONE main topic.
- `wiki/concepts/`: ideas that show up in 2+ videos.
- `index.md`: one line per wiki page. `log.md`: what the agent did, append-only.

## Topics
Topics come from the videos, not a fixed list. Pick the one area the video mainly teaches. Reuse an existing topic when it fits; create a new one only when none does. Use `also:` for 0-3 other topics where it is useful too. Every ~20 videos, merge topics that overlap.

Slugs are lowercase-with-hyphens, e.g. `marketing`, `cooking`, `ai-tools`.

## Your preferences
(Edit this section. The agent reads it before every write.)
- Language of the wiki: English
- What I care about / my projects: (e.g. "launching a Shopify store", "learning Rust")
