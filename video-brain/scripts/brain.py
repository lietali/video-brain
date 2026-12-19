#!/usr/bin/env python3
"""video-brain: turn saved video links into a searchable markdown wiki.

Vault: $VIDEO_BRAIN_DIR, default ~/video-brain. Needs yt-dlp and ffmpeg on PATH.
Optional: GROQ_API_KEY (free at console.groq.com) for Whisper when a video has no captions.

Commands:
  brain.py init                      create the vault (safe to re-run)
  brain.py doctor                    check yt-dlp, ffmpeg, Groq key, vault
  brain.py save <url> [note...]      add a link to the inbox (dedup by URL)
  brain.py pending                   list unprocessed inbox lines with line numbers
  brain.py capture <lineno|url>      metadata + transcript + frames + contact sheets
  brain.py mark <lineno> done|fail [reason...]
  brain.py topics                    list topics (folders under wiki/topics/)
  brain.py hubs                      rebuild the source list in every topic hub
  brain.py check <slug>              quality gate before `mark done`
  brain.py find <words...>           search the wiki
  brain.py lint                      broken links, pages missing from index, secrets

Deterministic on purpose: the agent decides what to write, this script guards how.
Standard library only.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

VAULT = Path(os.environ.get("VIDEO_BRAIN_DIR", "~/video-brain")).expanduser()
INBOX = VAULT / "raw/inbox.md"
RAW = VAULT / "raw/videos"
WIKI = VAULT / "wiki"
TOPICS = WIKI / "topics"
INDEX = VAULT / "index.md"
LOG = VAULT / "log.md"
TEMPLATES = Path(__file__).resolve().parent.parent / "templates"

MAX_FRAMES = int(os.environ.get("VIDEO_BRAIN_MAX_FRAMES", "40"))
MAX_MINUTES = int(os.environ.get("VIDEO_BRAIN_MAX_MINUTES", "20"))
GROQ_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
GROQ_MODEL = os.environ.get("VIDEO_BRAIN_WHISPER_MODEL", "whisper-large-v3-turbo")
PENDING = "<!-- agent: fill -->"

PLATFORMS = {
    "youtube": ("youtube.com", "youtu.be"),
    "tiktok": ("tiktok.com",),
    "instagram": ("instagram.com",),
    "facebook": ("facebook.com", "fb.watch"),
    "x": ("x.com", "twitter.com"),
    "reddit": ("reddit.com", "redd.it"),
    "linkedin": ("linkedin.com",),
    "vimeo": ("vimeo.com",),
}
TRACKING = {"si", "feature", "igsh", "igshid", "utm_source", "utm_medium", "utm_campaign",
            "utm_content", "utm_term", "mibextid", "rdid", "s", "t", "fbclid"}
SECRET_PATTERNS = [
    (r"\bgh[pousr]_[A-Za-z0-9]{30,}", "GitHub token"),
    (r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_-]{20,}", "OpenAI/Anthropic key"),
    (r"\bgsk_[A-Za-z0-9]{30,}", "Groq key"),
    (r"\bAIza[0-9A-Za-z_-]{30,}", "Google key"),
    (r"\bxox[baprs]-[A-Za-z0-9-]{10,}", "Slack token"),
    (r"\b\d{8,10}:AA[A-Za-z0-9_-]{30,}", "Telegram bot token"),
    (r"-----BEGIN [A-Z ]*PRIVATE KEY-----", "private key"),
]


# ---------- helpers ----------

def today() -> str:
    return dt.date.today().isoformat()


def slugify(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-") or "untitled"


def platform_of(url: str) -> str:
    host = (urlparse(url).netloc or "").lower().removeprefix("www.").removeprefix("m.")
    for name, hosts in PLATFORMS.items():
        if any(host == h or host.endswith("." + h) for h in hosts):
            return name
    return "web"


def normalize(url: str) -> str:
    p = urlparse(url.strip())
    if platform_of(url) in ("instagram", "tiktok"):
        return f"{p.scheme}://{p.netloc}{p.path}"
    keep = [q for q in (p.query or "").split("&") if q and q.split("=", 1)[0] not in TRACKING]
    return f"{p.scheme}://{p.netloc}{p.path}" + ("?" + "&".join(keep) if keep else "")


def need_vault() -> None:
    if not INBOX.exists():
        sys.exit(f"No vault at {VAULT}. Run: brain.py init")


def inbox_lines() -> list[str]:
    return INBOX.read_text(encoding="utf-8").splitlines()


def frontmatter(text: str) -> dict[str, str]:
    if not text.startswith("---\n"):
        return {}
    end = text.find("\n---", 4)
    out = {}
    for line in text[4:end if end > 0 else 0].splitlines():
        if ":" in line and not line.startswith(" "):
            k, v = line.split(":", 1)
            out[k.strip()] = v.strip()
    return out


def log(msg: str) -> None:
    with LOG.open("a", encoding="utf-8") as f:
        f.write(f"- {today()} {msg}\n")


def run(cmd: list[str], timeout: int) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def mmss(sec: float) -> str:
    s = int(sec)
    return f"{s // 60:02d}:{s % 60:02d}"


# ---------- init / doctor ----------

def cmd_init(_: list[str]) -> int:
    for d in (RAW, VAULT / "raw/notes", TOPICS, WIKI / "concepts", VAULT / "templates"):
        d.mkdir(parents=True, exist_ok=True)
    files = {
        INBOX: "# Inbox\n\nOne line per link: `- [ ] date | platform | url | note`. "
               "`[x]` = done, `[!]` = failed.\n\n",
        INDEX: "# Index\n\n## Topics\n\n## Sources\n\n## Concepts\n",
        LOG: "# Log\n\n",
    }
    for path, body in files.items():
        if not path.exists():
            path.write_text(body, encoding="utf-8")
    for t in TEMPLATES.glob("*.md"):
        dst = VAULT / "templates" / t.name
        if t.name == "RULES.md":
            dst = VAULT / "RULES.md"
        if not dst.exists():
            shutil.copy(t, dst)
    print(f"VAULT={VAULT}\nOK")
    return 0


def cmd_doctor(_: list[str]) -> int:
    ok = True
    for tool in ("yt-dlp", "ffmpeg", "ffprobe"):
        found = shutil.which(tool)
        print(f"{'OK  ' if found else 'MISS'} {tool}" + ("" if found else "  (install it, see README)"))
        ok &= bool(found)
    key = bool(groq_key())
    print(f"{'OK  ' if key else 'WARN'} Groq key" + ("" if key else
          f"  (needed for videos without captions, e.g. most reels: save a free key from "
          f"console.groq.com/keys in {KEY_FILE})"))
    print(f"{'OK  ' if INBOX.exists() else 'MISS'} vault {VAULT}" + ("" if INBOX.exists() else "  (run init)"))
    return 0 if ok else 1


# ---------- inbox ----------

def cmd_save(args: list[str]) -> int:
    need_vault()
    if not args or not urlparse(args[0]).scheme.startswith("http"):
        print("usage: save <url> [note]")
        return 2
    url = normalize(args[0])
    note = " ".join(args[1:]).replace("|", "/").strip()
    for i, line in enumerate(inbox_lines(), 1):
        if f"| {url} |" in line or line.rstrip().endswith(f"| {url}"):
            print(f"ALREADY_SAVED line {i}: {line}")
            return 0
    line = f"- [ ] {today()} | {platform_of(url)} | {url} | {note}"
    with INBOX.open("a", encoding="utf-8") as f:
        f.write(line + "\n")
    print(f"SAVED line {len(inbox_lines())}: {line}")
    return 0


def cmd_pending(_: list[str]) -> int:
    need_vault()
    n = 0
    for i, line in enumerate(inbox_lines(), 1):
        if line.startswith("- [ ]"):
            print(f"{i}: {line}")
            n += 1
    print(f"pending: {n}")
    return 0


def cmd_mark(args: list[str]) -> int:
    need_vault()
    if len(args) < 2 or args[1] not in ("done", "fail") or not args[0].isdigit():
        print("usage: mark <lineno> done|fail [reason]")
        return 2
    lines, i = inbox_lines(), int(args[0]) - 1
    if not (0 <= i < len(lines)) or not lines[i].startswith("- [ ]"):
        print(f"line {i + 1} is not a pending item")
        return 2
    if args[1] == "done":
        lines[i] = lines[i].replace("- [ ]", "- [x]", 1)
    else:
        reason = " ".join(args[2:]).replace("|", "/") or "unknown"
        lines[i] = lines[i].replace("- [ ]", "- [!]", 1) + f" | FAILED {today()}: {reason}"
    INBOX.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(lines[i])
    return 0


# ---------- capture ----------

def vtt_to_lines(path: Path, every: int = 20) -> list[str]:
    """Auto-captions repeat each line 2-3 times: dedupe and group into ~20 s lines."""
    out, buf, last, start, cue = [], [], None, None, 0

    def secs(ts: str) -> int:
        h, m, s = (["0"] + ts.split(":"))[-3:]
        return int(h) * 3600 + int(m) * 60 + int(float(s))

    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if "-->" in raw:
            cue = secs(raw.split("-->")[0].strip())
            continue
        text = re.sub(r"<[^>]+>", "", html.unescape(raw)).strip()
        if not text or text == "WEBVTT" or text.startswith(("Kind:", "Language:", "NOTE")) or text == last:
            continue
        last = text
        start = cue if start is None else start
        buf.append(text)
        if cue - start >= every:
            out.append(f"[{mmss(start)}] " + " ".join(buf))
            buf, start = [], None
    if buf:
        out.append(f"[{mmss(start or 0)}] " + " ".join(buf))
    return out


KEY_FILE = Path("~/.config/video-brain/groq_key").expanduser()


def groq_key() -> str:
    """Key file first: some agents (Hermes) strip GROQ_API_KEY from shell commands on purpose."""
    if KEY_FILE.exists():
        k = KEY_FILE.read_text(encoding="utf-8").strip()
        if k:
            return k
    return os.environ.get("VIDEO_BRAIN_GROQ_KEY") or os.environ.get("GROQ_API_KEY") or ""


def groq_whisper(audio: Path) -> list[str]:
    """Multipart POST with the standard library. Returns [mm:ss] lines or raises."""
    key = groq_key()
    if not key:
        raise RuntimeError(f"no Groq key (put it in {KEY_FILE})")
    if audio.stat().st_size > 24 * 1024 * 1024:
        raise RuntimeError("audio over Groq's 25 MB limit")
    boundary = "----videobrain" + os.urandom(8).hex()
    parts = []
    for name, val in (("model", GROQ_MODEL), ("response_format", "verbose_json")):
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{val}\r\n'.encode())
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="audio.mp3"\r\n'
                 f"Content-Type: audio/mpeg\r\n\r\n".encode() + audio.read_bytes() + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    req = urllib.request.Request(GROQ_URL, data=b"".join(parts), method="POST", headers={
        "Authorization": f"Bearer {key}", "Content-Type": f"multipart/form-data; boundary={boundary}",
        "User-Agent": "video-brain/1.0"})
    with urllib.request.urlopen(req, timeout=300) as r:
        data = json.loads(r.read())
    segs = data.get("segments") or []
    if not segs:
        return [f"[00:00] {data.get('text', '').strip()}"] if data.get("text") else []
    out, buf, start = [], [], None
    for s in segs:
        start = s["start"] if start is None else start
        buf.append(s["text"].strip())
        if s["end"] - start >= 20:
            out.append(f"[{mmss(start)}] " + " ".join(buf))
            buf, start = [], None
    if buf:
        out.append(f"[{mmss(start or 0)}] " + " ".join(buf))
    return out


def extract_frames(video: Path, out: Path, duration: float) -> list[tuple[float, Path]]:
    """One frame per scene change (threshold 0.3), first 3 s always kept; uniform fallback."""
    out.mkdir(parents=True, exist_ok=True)
    r = run(["ffmpeg", "-hide_banner", "-i", str(video), "-vf",
             "select='eq(n,0)+gt(scene,0.3)',showinfo,scale=720:-2", "-fps_mode", "vfr",
             "-q:v", "4", str(out / "f_%04d.jpg")], timeout=600)
    times = [float(t) for t in re.findall(r"pts_time:([\d.]+)", r.stderr)]
    files = sorted(out.glob("f_*.jpg"))
    # Few cuts (talking head, screen recording): sample evenly instead, ~1 frame per 5 s.
    if duration > 0 and len(files) < min(MAX_FRAMES, max(4, int(duration // 15))):
        for f in files:
            f.unlink()
        n = max(4, min(MAX_FRAMES, int(duration // 5)))
        fps = n / duration
        run(["ffmpeg", "-hide_banner", "-i", str(video), "-vf", f"fps={fps:.5f},scale=720:-2",
             "-q:v", "4", str(out / "f_%04d.jpg")], timeout=600)
        files = sorted(out.glob("f_*.jpg"))
        times = [i / fps for i in range(len(files))]
    pairs = list(zip(times, files))
    if len(pairs) > MAX_FRAMES:  # keep an even spread
        step = len(pairs) / MAX_FRAMES
        keep = {int(i * step) for i in range(MAX_FRAMES)}
        for i, (_, f) in enumerate(pairs):
            if i not in keep:
                f.unlink()
        pairs = [p for i, p in enumerate(pairs) if i in keep]
    final = []
    for k, (t, f) in enumerate(pairs, 1):
        dst = out / f"frame_{k:03d}_{mmss(t).replace(':', 'm')}s.jpg"
        f.rename(dst)
        final.append((t, dst))
    return final


def contact_sheets(frames_dir: Path, sheets: Path) -> list[Path]:
    sheets.mkdir(exist_ok=True)
    files = sorted(frames_dir.glob("frame_*.jpg"))
    tmp = sheets / "_seq"
    tmp.mkdir(exist_ok=True)
    for i, f in enumerate(files, 1):
        shutil.copy(f, tmp / f"{i:04d}.jpg")
    run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-start_number", "1", "-i",
         str(tmp / "%04d.jpg"), "-vf", "scale=360:-2,tile=4x3:padding=4", str(sheets / "sheet_%02d.jpg")],
        timeout=300)
    shutil.rmtree(tmp, ignore_errors=True)
    return sorted(sheets.glob("sheet_*.jpg"))


def classify_error(text: str) -> tuple[int, str]:
    if re.search(r"\b429\b|Too Many Requests|rate.?limit", text, re.I):
        return 3, "RATE_LIMITED: platform is blocking for now; leave pending, retry later"
    if re.search(r"login|sign in|cookies|private|confirm you.?re not a bot", text, re.I):
        return 3, "LOGIN_REQUIRED: platform wants a logged-in session (see README: cookies)"
    if re.search(r"Unsupported URL|no video|There is no video", text, re.I):
        return 4, "NOT_A_VIDEO: use web_extract / paste text / screenshots instead"
    return 1, "CAPTURE_FAILED"


def cmd_capture(args: list[str]) -> int:
    """Writes raw/videos/<slug>/: report.md, frames/, sheets/. Deletes video + audio afterwards."""
    need_vault()
    if not args:
        print("usage: capture <lineno|url>")
        return 2
    saved, note = today(), ""
    if args[0].isdigit():
        lines, i = inbox_lines(), int(args[0]) - 1
        if not (0 <= i < len(lines)) or not lines[i].startswith("- [ "):
            print(f"line {i + 1} is not an inbox item")
            return 2
        parts = [p.strip() for p in lines[i][6:].split("|")]
        saved, url = parts[0], parts[2]
        note = parts[3] if len(parts) > 3 else ""
    else:
        url = normalize(args[0])
    platform = platform_of(url)
    cookies = os.environ.get("VIDEO_BRAIN_COOKIES")
    base = ["yt-dlp", "--no-playlist", "--no-warnings"] + (["--cookies", cookies] if cookies else [])

    r = run(base + ["-J", "--", url], timeout=180)
    if r.returncode != 0 or not r.stdout.strip():
        code, msg = classify_error(r.stderr)
        last = (r.stderr.strip().splitlines() or ["no output"])[-1]
        print(f"{msg}\nDETAIL={last[:300]}")
        return code
    info = json.loads(r.stdout)
    if info.get("_type") == "playlist" and info.get("entries"):
        info = info["entries"][0] or info
    title = info.get("title") or "untitled"
    slug = f"{platform}-{slugify(title)[:50].strip('-')}-{slugify(info.get('id') or '')[:20]}"
    dest = RAW / slug
    if (dest / "report.md").exists():
        print(f"SLUG={slug}\nALREADY_CAPTURED\nREPORT={dest.relative_to(VAULT)}/report.md")
        return 0
    duration = float(info.get("duration") or 0)
    tmp = dest / "_tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)

    # 1. captions (manual first, then auto), any of en/fr/es/ar/de/pt
    run(base + ["--skip-download", "--write-subs", "--write-auto-subs", "--sub-langs",
                r"(en|fr|es|ar|de|pt)(-[A-Za-z]+)?", "--sub-format", "vtt", "--convert-subs", "vtt",
                "--ignore-errors", "-o", str(tmp / "src.%(ext)s"), "--", url], timeout=180)
    vtts = sorted(tmp.glob("src.*.vtt"), key=lambda p: ("orig" in p.name, ".en" not in p.name))
    transcript, source = (vtt_to_lines(vtts[0]), f"captions ({vtts[0].name.split('.')[1]})") if vtts else ([], "")

    # 2. video (frames) - long videos: first MAX_MINUTES only
    section = []
    if duration > MAX_MINUTES * 60:
        section = ["--download-sections", f"*0-{MAX_MINUTES * 60}"]
    r = run(base + ["-S", "res:720,ext:mp4", "--merge-output-format", "mp4", *section,
                    "-o", str(tmp / "video.%(ext)s"), "--", url], timeout=900)
    video = next(iter(sorted(tmp.glob("video.*"))), None)
    frames, notes = [], []
    if video is None:
        code, msg = classify_error(r.stderr)
        notes.append(f"video download failed ({msg.split(':')[0]}): no frames")
    else:
        if not duration:  # Instagram and others often omit duration in metadata
            pr = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                      str(video)], timeout=60)
            try:
                duration = float(pr.stdout.strip())
            except ValueError:
                pass
        frames = extract_frames(video, dest / "frames", duration)
        if section:
            notes.append(f"long video: frames cover the first {MAX_MINUTES} min only")
        # 3. Whisper if no captions
        if not transcript:
            audio = tmp / "audio.mp3"
            run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(video), "-vn", "-ac", "1",
                 "-ar", "16000", "-b:a", "48k", str(audio)], timeout=600)
            if audio.exists() and audio.stat().st_size > 1000:
                try:
                    transcript, source = groq_whisper(audio), f"whisper ({GROQ_MODEL})"
                except Exception as e:  # noqa: BLE001 - report, don't crash
                    notes.append(f"no captions and Whisper failed: {str(e)[:150]}")
            else:
                notes.append("video has no audio track")
    sheets = contact_sheets(dest / "frames", dest / "sheets") if frames else []
    shutil.rmtree(tmp, ignore_errors=True)

    q = chr(34)
    desc = (info.get("description") or "").strip()
    report = [
        "---",
        f"url: {url}",
        f"platform: {platform}",
        f'title: "{title.replace(q, chr(39))}"',
        f'author: "{(info.get("uploader") or info.get("channel") or "").replace(q, chr(39))}"',
        f"duration: {mmss(duration)}",
        f"upload_date: {info.get('upload_date') or ''}",
        f"saved: {saved}",
        f'note: "{note.replace(q, chr(39))}"',
        f"captured: {today()}",
        f"transcript_source: {source or 'none'}",
        f"frames: {len(frames)}",
        "---",
        "",
        f"# {title}",
        "",
        *([f"> {n}" for n in notes] + [""] if notes else []),
        "## Description",
        desc[:3000] or "(none)",
        "",
        "## Transcript",
        "\n".join(transcript) if transcript else "(none)",
        "",
        "## Frames (what is on screen)",
        "Agent: open every contact sheet, then any frame with text, slides, code or numbers at full size.",
        "Write one line per frame: what is shown that the audio does not say.",
        "",
        *[f"- [{mmss(t)}] {f.name}: {PENDING}" for t, f in frames],
        "",
    ]
    (dest / "report.md").write_text("\n".join(report), encoding="utf-8")
    rel = dest.relative_to(VAULT)
    print(f"SLUG={slug}\nREPORT={rel}/report.md\nTRANSCRIPT={source or 'none'} ({len(transcript)} lines)"
          f"\nFRAMES={len(frames)}")
    for s in sheets:
        print(f"SHEET={s.relative_to(VAULT)}")
    for n in notes:
        print(f"NOTE={n}")
    print("NEXT=read every sheet, fill every frame line in report.md, then write the wiki page")
    return 0


# ---------- wiki ----------

def topics() -> list[str]:
    return sorted(p.name for p in TOPICS.iterdir() if p.is_dir()) if TOPICS.exists() else []


def source_pages() -> list[Path]:
    return [p for p in sorted(TOPICS.glob("*/*.md")) if p.stem != p.parent.name]


def cmd_topics(_: list[str]) -> int:
    need_vault()
    for t in topics():
        hub = TOPICS / t / f"{t}.md"
        line = ""
        if hub.exists():
            body = hub.read_text(encoding="utf-8").split("\n---", 1)[-1]
            line = next((ln for ln in body.splitlines() if ln and not ln.startswith(("#", "---"))), "")
        print(f"{t} | {len(list((TOPICS / t).glob('*.md'))) - hub.exists()} sources | {line[:100]}")
    print(f"topics: {len(topics())}")
    return 0


def cmd_hubs(_: list[str]) -> int:
    need_vault()
    pages = [(p, frontmatter(p.read_text(encoding="utf-8"))) for p in source_pages()]

    def line(p: Path, fm: dict[str, str]) -> str:
        return f"- [[{p.stem}]] — {fm.get('title', '').strip(q)} ({fm.get('platform', '')}, saved {fm.get('saved', '')})"

    q = '"'
    for t in topics():
        hub = TOPICS / t / f"{t}.md"
        if not hub.exists():
            tpl = VAULT / "templates/hub.md"
            hub.write_text((tpl.read_text(encoding="utf-8") if tpl.exists() else "# {{topic}}\n")
                           .replace("{{topic}}", t).replace("{{date}}", today()), encoding="utf-8")
            print(f"created hub {hub.relative_to(VAULT)}")
        main = [line(p, fm) for p, fm in pages if p.parent.name == t]
        also = [line(p, fm) for p, fm in pages if p.parent.name != t and t in re.findall(r"[\w-]+", fm.get("also", ""))]
        block = "\n".join(["<!-- sources:start (generated by brain.py hubs) -->", f"### Main ({len(main)})",
                           *(main or ["- (none yet)"]), "", f"### Also relevant ({len(also)})",
                           *(also or ["- (none yet)"]), "<!-- sources:end -->"])
        text = hub.read_text(encoding="utf-8")
        if "<!-- sources:start" in text:
            new = re.sub(r"<!-- sources:start.*?<!-- sources:end -->", lambda _m: block, text, flags=re.S)
        else:
            new = text.rstrip() + "\n\n## Sources\n" + block + "\n"
        if new != text:
            hub.write_text(new, encoding="utf-8")
        print(f"{t}: {len(main)} main, {len(also)} also")
    return 0


def check_page(page: Path) -> list[str]:
    slug, text = page.stem, page.read_text(encoding="utf-8")
    fm, probs = frontmatter(text), []
    if page.parent.parent != TOPICS:
        probs.append("page is not in wiki/topics/<topic>/")
    elif fm.get("topic") != page.parent.name:
        probs.append(f"topic: '{fm.get('topic', '')}' but folder is {page.parent.name}")
    for a in re.findall(r"[\w-]+", fm.get("also", "")):
        if a not in topics():
            probs.append(f"unknown also-topic '{a}'")
    for sec in ("**TL;DR**", "## Steps", "## On screen", "## Why it matters"):
        if sec not in text:
            probs.append(f"missing section '{sec}'")
    if "{{" in text:
        probs.append("template placeholders left ({{...}})")
    links = {ln.strip().split("/")[-1].removesuffix(".md") for ln in re.findall(r"\[\[([^\]|#]+)", text)}
    links.discard(slug)  # self-links don't count
    if page.parent.name not in links:
        probs.append(f"no link to its topic hub [[{page.parent.name}]]")
    existing = {p.stem for p in WIKI.rglob("*.md")}
    for ln in sorted(links - existing):
        probs.append(f"broken link [[{ln}]]: create that page or remove the link")
    rep = RAW / slug / "report.md"
    if not rep.exists():
        probs.append(f"no raw/videos/{slug}/report.md (capture first; page slug must equal the capture slug)")
    else:
        rtext = rep.read_text(encoding="utf-8")
        n = rtext.count(PENDING)
        if n:
            probs.append(f"{n} frame lines not filled in report.md (frames not read)")
        frame_lines = re.findall(r"^- \[\d\d:\d\d\] frame_\S+: (.*)$", rtext, re.M)
        read = [f for f in frame_lines if f.strip() and "UNREADABLE" not in f and PENDING not in f]
        no_text = re.search(r"^transcript_source: none", rtext, re.M)
        if no_text and frame_lines and not read:
            probs.append("NOTHING_READ: no transcript and no frame was read. Fix the cause (GROQ_API_KEY, "
                         "image viewing) and leave the item pending; don't mark it done")
    if not INDEX.exists() or f"[[{slug}]]" not in INDEX.read_text(encoding="utf-8"):
        probs.append("not in index.md")
    hub = page.parent / f"{page.parent.name}.md"
    if not hub.exists() or f"[[{slug}]]" not in hub.read_text(encoding="utf-8"):
        probs.append("not in its topic hub (run brain.py hubs)")
    elif not re.search(r"## Brief \(updated (\d{4}-\d{2}-\d{2})", hub.read_text(encoding="utf-8")):
        probs.append("topic hub has no '## Brief (updated YYYY-MM-DD)' section")
    return probs


def cmd_check(args: list[str]) -> int:
    need_vault()
    if not args:
        print("usage: check <slug> | check --all")
        return 2
    pages = source_pages() if args[0] == "--all" else list(TOPICS.glob(f"*/{args[0]}.md"))
    if not pages:
        print(f"FAIL: no page wiki/topics/*/{args[0]}.md")
        return 1
    bad = 0
    for p in pages:
        probs = check_page(p)
        bad += bool(probs)
        for pr in probs:
            print(f"FAIL {p.stem}: {pr}")
    print("OK" if not bad else f"{bad} page(s) failing: fix before `mark done`")
    return 1 if bad else 0


def cmd_find(args: list[str]) -> int:
    need_vault()
    words = [w.lower() for w in args]
    hits = []
    for p in WIKI.rglob("*.md"):
        text = p.read_text(encoding="utf-8").lower()
        if words and all(w in text for w in words):
            hits.append((sum(text.count(w) for w in words), p))
    for _, p in sorted(hits, reverse=True)[:15]:
        fm = frontmatter(p.read_text(encoding="utf-8"))
        print(f"{p.relative_to(VAULT)} | {fm.get('title', '')} | {fm.get('url', '')}")
    print(f"hits: {len(hits)}")
    if not hits:
        print("TIP: also check raw/inbox.md for links not processed yet")
    return 0


def cmd_lint(_: list[str]) -> int:
    need_vault()
    issues: dict[str, list[str]] = {"SECRETS": [], "broken links": [], "not in index": [], "missing frontmatter": []}
    for f in VAULT.rglob("*.md"):
        text = f.read_text(encoding="utf-8", errors="replace")
        for pat, label in SECRET_PATTERNS:
            if re.search(pat, text):
                issues["SECRETS"].append(f"{f.relative_to(VAULT)}: {label}")
    pages = {p.stem: p for p in WIKI.rglob("*.md")}
    index = INDEX.read_text(encoding="utf-8") if INDEX.exists() else ""
    for name, p in pages.items():
        text = p.read_text(encoding="utf-8")
        missing = [k for k in ("title", "type", "created", "updated") if k not in frontmatter(text)]
        if missing:
            issues["missing frontmatter"].append(f"{name}: {', '.join(missing)}")
        for link in re.findall(r"\[\[([^\]|#]+)", text):
            if link.strip().split("/")[-1].removesuffix(".md") not in pages:
                issues["broken links"].append(f"{name} -> [[{link}]]")
        if f"[[{name}]]" not in index:
            issues["not in index"].append(name)
    total = 0
    for k, v in issues.items():
        if v:
            total += len(v)
            print(f"## {k} ({len(v)})\n" + "\n".join(f"- {x}" for x in v[:50]))
    print(f"pages: {len(pages)} | issues: {total}")
    return 1 if issues["SECRETS"] else 0


if __name__ == "__main__":
    CMDS = {"init": cmd_init, "doctor": cmd_doctor, "save": cmd_save, "pending": cmd_pending,
            "capture": cmd_capture, "mark": cmd_mark, "topics": cmd_topics, "hubs": cmd_hubs,
            "check": cmd_check, "find": cmd_find, "lint": cmd_lint}
    if len(sys.argv) < 2 or sys.argv[1] not in CMDS:
        print(__doc__)
        sys.exit(2)
    sys.exit(CMDS[sys.argv[1]](sys.argv[2:]))
