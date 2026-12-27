import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path


import edge_tts
import requests


VOICE = os.environ.get("TTS_VOICE", "en-US-EmmaMultilingualNeural")
WIDTH = 1080
HEIGHT = 1920
FPS = 30
WORK_DIR = Path("work")
WORK_DIR.mkdir(exist_ok=True)




def load_payload() -> dict:
    event_name = os.environ.get("EVENT_NAME", "workflow_dispatch")
    if event_name == "repository_dispatch":
        raw = os.environ.get("DISPATCH_PAYLOAD", "").strip()
        if not raw:
            raise SystemExit("DISPATCH_PAYLOAD is empty.")
        return json.loads(raw)


    # Built-in sample payload for 1-click manual testing via GitHub Actions
    return {
        "webhook_url": "",
        "caption": os.environ.get("TEST_CAPTION") or "Free zero-cost Reel test! #viral #news",
        "scenes": [
            {
                "text": "Breaking update! Your free zero-cost Instagram Reels renderer is officially live.",
                "image": "https://images.unsplash.com/photo-1504711434969-e33886168f5c?w=1080",
            },
            {
                "text": "Powered by Python, Microsoft neural voiceover, and FFmpeg running free on GitHub Actions.",
                "image": "https://images.unsplash.com/photo-1518770660439-4636190af475?w=1080",
            },
            {
                "text": "Follow now for daily trending updates delivered automatically!",
                "image": "https://images.unsplash.com/photo-1526374965328-7f61d4dc18c5?w=1080",
            },
        ],
    }




def run_cmd(cmd: list[str]) -> None:
    print("Running:", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True)




def get_audio_duration(audio_path: Path) -> float:
    out = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(audio_path),
        ],
        text=True,
    ).strip()
    return max(float(out), 1.5)




async def synth_scene(text: str, mp3_path: Path) -> list[dict]:
    """Generate MP3 voiceover and word-level timestamps using Microsoft edge-tts."""
    communicate = edge_tts.Communicate(text, voice=VOICE, boundary="WordBoundary")
    words: list[dict] = []
    sentences: list[dict] = []


    with open(mp3_path, "wb") as f:
        async for chunk in communicate.stream():
            ctype = chunk.get("type")
            if ctype == "audio":
                f.write(chunk["data"])
            elif ctype == "WordBoundary":
                words.append(
                    {
                        "text": chunk["text"].strip(),
                        "start": chunk["offset"] / 10_000_000.0,
                        "end": (chunk["offset"] + chunk["duration"]) / 10_000_000.0,
                    }
                )
            elif ctype == "SentenceBoundary":
                sentences.append(
                    {
                        "text": chunk["text"].strip(),
                        "start": chunk["offset"] / 10_000_000.0,
                        "end": (chunk["offset"] + chunk["duration"]) / 10_000_000.0,
                    }
                )


    if words:
        return words


    # Fallback if edge-tts returns only sentence boundaries
    dur = get_audio_duration(mp3_path)
    fallback_words: list[dict] = []
    if sentences:
        for s in sentences:
            tokens = [t for t in s["text"].split() if t]
            if not tokens:
                continue
            step = max((s["end"] - s["start"]) / len(tokens), 0.12)
            for idx, tok in enumerate(tokens):
                fallback_words.append(
                    {
                        "text": tok,
                        "start": s["start"] + idx * step,
                        "end": s["start"] + (idx + 1) * step,
                    }
                )
    else:
        tokens = [t for t in text.split() if t]
        step = max(dur / max(len(tokens), 1), 0.12)
        for idx, tok in enumerate(tokens):
            fallback_words.append(
                {
                    "text": tok,
                    "start": idx * step,
                    "end": (idx + 1) * step,
                }
            )
    return fallback_words




def format_ass_time(seconds: float) -> str:
    seconds = max(0.0, seconds)
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    cs = int(round((seconds - int(seconds)) * 100))
    if cs >= 100:
        cs = 99
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"




def escape_ass(text: str) -> str:
    return (
        text.replace("\\", r"\\")
        .replace("{", r"\{")
        .replace("}", r"\}")
        .replace("\n", " ")
    )




def build_ass_subtitles(all_words: list[dict], ass_path: Path) -> None:
    """Create bold Reels-style captions with #FF2E63 pink highlight on the active word."""
    # ASS colors use &HAABBGGRR: #FF2E63 -> BB=63, GG=2E, RR=FF -> &H00632EFF
    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2
ScaledBorderAndShadow: yes


[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,DejaVu Sans,68,&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,-1,0,0,0,100,100,0,0,1,6,2,2,70,70,420,1


[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]
    chunk_size = 4
    groups = [all_words[i : i + chunk_size] for i in range(0, len(all_words), chunk_size)]


    for group in groups:
        for active_idx, active_word in enumerate(group):
            start_t = active_word["start"]
            if active_idx + 1 < len(group):
                end_t = max(active_word["end"], group[active_idx + 1]["start"])
            else:
                end_t = active_word["end"] + 0.08
            if end_t <= start_t:
                end_t = start_t + 0.15


            rendered_tokens = []
            for j, w in enumerate(group):
                tok = escape_ass(w["text"].upper())
                if j == active_idx:
                    rendered_tokens.append(
                        r"{\c&H00632EFF&\3c&H00FFFFFF&\bord7\fscx108\fscy108}"
                        + tok
                        + r"{\r}"
                    )
                else:
                    rendered_tokens.append(tok)


            dialogue = (
                f"Dialogue: 0,{format_ass_time(start_t)},{format_ass_time(end_t)},"
                f"Default,,0,0,0,,{' '.join(rendered_tokens)}\n"
            )
            lines.append(dialogue)


    ass_path.write_text("".join(lines), encoding="utf-8")




def download_image(url: str, dest: Path) -> bool:
    if not url or not url.strip().startswith("http"):
        return False
    try:
        resp = requests.get(
            url.strip(),
            timeout=25,
            headers={"User-Agent": "Mozilla/5.0 (compatible; ReelRenderer/1.0)"},
        )
        resp.raise_for_status()
        dest.write_bytes(resp.content)
        return True
    except Exception as exc:
        print(f"Warning: failed to download image {url}: {exc}", flush=True)
        return False




def render_scene_clip(image_path: Path | None, duration: float, scene_idx: int, out_mp4: Path) -> None:
    """Render one vertical 1080x1920 clip with smooth Ken Burns zoom/pan motion."""
    frames = max(int(round(duration * FPS)), FPS)


    if scene_idx % 3 == 0:
        zp = (
            f"zoompan=z='min(zoom+0.0008,1.15)':"
            f"x='iw/2-(iw/zoom/2)':"
            f"y='(ih-ih/zoom)*(1-on/{frames})':"
            f"d={frames}:s={WIDTH}x{HEIGHT}:fps={FPS}"
        )
    elif scene_idx % 3 == 1:
        zp = (
            f"zoompan=z='min(zoom+0.0008,1.15)':"
            f"x='(iw-iw/zoom)*(on/{frames})':"
            f"y='ih/2-(ih/zoom/2)':"
            f"d={frames}:s={WIDTH}x{HEIGHT}:fps={FPS}"
        )
    else:
        zp = (
            f"zoompan=z='min(zoom+0.0008,1.15)':"
            f"x='iw/2-(iw/zoom/2)':"
            f"y='(ih-ih/zoom)*(on/{frames})':"
            f"d={frames}:s={WIDTH}x{HEIGHT}:fps={FPS}"
        )


    if image_path and image_path.exists():
        vf = (
            f"scale=1620:2880:force_original_aspect_ratio=increase,"
            f"crop=1620:2880,{zp},"
            f"drawbox=x=0:y=1280:w=1080:h=640:color=black@0.35:t=fill,"
            f"format=yuv420p"
        )
        run_cmd(
            [
                "ffmpeg",
                "-y",
                "-loop",
                "1",
                "-i",
                str(image_path),
                "-vf",
                vf,
                "-t",
                f"{duration:.3f}",
                "-r",
                str(FPS),
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "22",
                "-pix_fmt",
                "yuv420p",
                str(out_mp4),
            ]
        )
    else:
        run_cmd(
            [
                "ffmpeg",
                "-y",
                "-f",
                "lavfi",
                "-i",
                f"color=c=#121826:s={WIDTH}x{HEIGHT}:r={FPS}:d={duration:.3f}",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-pix_fmt",
                "yuv420p",
                str(out_mp4),
            ]
        )




async def render_video() -> None:
    payload = load_payload()
    scenes = payload.get("scenes") or []
    if not scenes:
        raise SystemExit("No scenes provided in payload.")


    audio_files: list[Path] = []
    video_clips: list[Path] = []
    all_words: list[dict] = []
    elapsed = 0.0


    for idx, scene in enumerate(scenes):
        text = (scene.get("text") or "").strip()
        if not text:
            continue


        mp3_path = WORK_DIR / f"scene_{idx}.mp3"
        scene_words = await synth_scene(text, mp3_path)
        dur = get_audio_duration(mp3_path) + 0.25


        for w in scene_words:
            all_words.append(
                {
                    "text": w["text"],
                    "start": w["start"] + elapsed,
                    "end": w["end"] + elapsed,
                }
            )


        padded_wav = WORK_DIR / f"scene_{idx}.wav"
        run_cmd(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(mp3_path),
                "-af",
                "apad=pad_dur=0.25",
                "-t",
                f"{dur:.3f}",
                "-ar",
                "48000",
                "-ac",
                "2",
                str(padded_wav),
            ]
        )
        audio_files.append(padded_wav)


        img_path = WORK_DIR / f"scene_{idx}.jpg"
        has_img = download_image(scene.get("image") or "", img_path)
        clip_path = WORK_DIR / f"scene_{idx}.mp4"
        render_scene_clip(img_path if has_img else None, dur, idx, clip_path)
        video_clips.append(clip_path)
        elapsed += dur


    if not video_clips:
        raise SystemExit("All scenes had empty text; nothing to render.")


    vid_list = WORK_DIR / "videos.txt"
    vid_list.write_text(
        "".join(f"file '{p.resolve()}'\n" for p in video_clips), encoding="utf-8"
    )
    aud_list = WORK_DIR / "audios.txt"
    aud_list.write_text(
        "".join(f"file '{p.resolve()}'\n" for p in audio_files), encoding="utf-8"
    )


    merged_video = WORK_DIR / "merged_video.mp4"
    merged_audio = WORK_DIR / "merged_audio.wav"
    run_cmd(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(vid_list), "-c", "copy", str(merged_video)])
    run_cmd(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(aud_list), "-c", "copy", str(merged_audio)])


    ass_path = WORK_DIR / "captions.ass"
    build_ass_subtitles(all_words, ass_path)


    final_mp4 = Path("final_reel.mp4")
    run_cmd(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(merged_video),
            "-i",
            str(merged_audio),
            "-vf",
            f"ass={ass_path.as_posix()}",
            "-c:v",
            "libx264",
            "-profile:v",
            "high",
            "-level",
            "4.1",
            "-preset",
            "medium",
            "-crf",
            "21",
            "-pix_fmt",
            "yuv420p",
            "-r",
            str(FPS),
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-movflags",
            "+faststart",
            "-shortest",
            str(final_mp4),
        ]
    )
    print(f"Rendered {final_mp4} ({final_mp4.stat().st_size} bytes)", flush=True)




def notify_make() -> None:
    payload = load_payload()
    webhook_url = (payload.get("webhook_url") or "").strip()
    caption = payload.get("caption") or ""
    video_url = (os.environ.get("VIDEO_URL") or "").strip()


    if not webhook_url:
        print("No webhook_url provided; skipping Make.com notification.")
        return


    resp = requests.post(
        webhook_url,
        json={"video_url": video_url, "caption": caption},
        timeout=30,
    )
    resp.raise_for_status()
    print(f"Notified Make.com webhook ({resp.status_code}) with {video_url}", flush=True)




if __name__ == "__main__":
    if "--notify" in sys.argv:
        notify_make()
    else:
        asyncio.run(render_video())
