#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把逐镜生成的片段拼成一条成片：统一画幅/帧率/音频后无损拼接。

    python assemble_clips.py ./clips --out ./out/final.mp4 --size 1080x1920
    python assemble_clips.py a.mp4 b.mp4 --out final.mp4 --bgm bgm.mp3 --bgm-volume 0.25

输入可以是目录（按文件名自然排序）、通配符或一串文件。没有音轨的片段自动补静音轨。
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

VIDEO_EXT = {".mp4", ".mov", ".m4v", ".webm", ".mkv"}


def log(*a: object) -> None:
    print(*a, file=sys.stderr, flush=True)


def sh(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        [str(c) for c in cmd], capture_output=True, text=True, encoding="utf-8", errors="replace"
    )


def natural_key(p: Path):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", p.name)]


def collect(inputs: list[str]) -> list[Path]:
    files: list[Path] = []
    for raw in inputs:
        p = Path(raw)
        if p.is_dir():
            files += [x for x in p.iterdir() if x.suffix.lower() in VIDEO_EXT]
        elif any(ch in raw for ch in "*?["):
            files += [x for x in Path().glob(raw) if x.suffix.lower() in VIDEO_EXT]
        elif p.exists():
            files.append(p)
        else:
            raise SystemExit(f"输入不存在：{raw}")
    files = sorted({f.resolve() for f in files}, key=natural_key)
    if not files:
        raise SystemExit("没找到视频片段")
    return files


def probe(path: Path) -> dict:
    p = sh(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)])
    if p.returncode != 0:
        raise SystemExit(f"ffprobe 失败：{path} {p.stderr[-400:]}")
    d = json.loads(p.stdout or "{}")
    v = next((s for s in d.get("streams", []) if s.get("codec_type") == "video"), {})
    return {
        "duration": float(d.get("format", {}).get("duration") or 0),
        "width": int(v.get("width") or 0),
        "height": int(v.get("height") or 0),
        "has_audio": any(s.get("codec_type") == "audio" for s in d.get("streams", [])),
    }


def norm_clip(src: Path, dst: Path, size: str, fps: int, crf: int) -> None:
    meta = probe(src)
    w, h = size.split("x")
    vf = (
        f"scale={w}:{h}:force_original_aspect_ratio=decrease,"
        f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1,fps={fps}"
    )
    base = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(src),
    ]
    if meta["has_audio"]:
        cmd = base + [
            "-filter_complex", f"[0:v]{vf}[v]",
            "-map", "[v]", "-map", "0:a",
            "-c:v", "libx264", "-crf", str(crf), "-preset", "medium", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-ar", "48000", "-ac", "2",
            "-shortest", str(dst),
        ]
    else:
        dur = max(0.2, meta["duration"])
        cmd = base + [
            "-f", "lavfi", "-t", f"{dur:.3f}", "-i", "anullsrc=r=48000:cl=stereo",
            "-filter_complex", f"[0:v]{vf}[v]",
            "-map", "[v]", "-map", "1:a",
            "-c:v", "libx264", "-crf", str(crf), "-preset", "medium", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-ar", "48000", "-ac", "2",
            "-shortest", str(dst),
        ]
    p = sh(cmd)
    if p.returncode != 0 or not dst.exists():
        raise SystemExit(f"规范化失败：{src.name}\n{p.stderr[-800:]}")


def mix_audio(video: Path, out: Path, bgm: Path | None, bgm_vol: float, voice: Path | None) -> None:
    inputs = ["-i", str(video)]
    chains = []
    labels = ["[0:a]"]
    idx = 1
    if voice:
        inputs += ["-i", str(voice)]
        chains.append(f"[{idx}:a]aresample=48000,volume=1.0[voc]")
        labels.append("[voc]")
        idx += 1
    if bgm:
        inputs += ["-stream_loop", "-1", "-i", str(bgm)]
        chains.append(f"[{idx}:a]aresample=48000,volume={bgm_vol}[bg]")
        labels.append("[bg]")
        idx += 1
    chains.append("".join(labels) + f"amix=inputs={len(labels)}:duration=first:dropout_transition=0,alimiter=limit=0.95[a]")
    cmd = (
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"]
        + inputs
        + ["-filter_complex", ";".join(chains), "-map", "0:v", "-map", "[a]",
           "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", str(out)]
    )
    p = sh(cmd)
    if p.returncode != 0 or not out.exists():
        raise SystemExit(f"混音失败\n{p.stderr[-800:]}")


def main() -> None:
    ap = argparse.ArgumentParser(description="逐镜片段拼接成片")
    ap.add_argument("inputs", nargs="+", help="目录 / 通配符 / 多个文件")
    ap.add_argument("--out", default="./out/final.mp4")
    ap.add_argument("--size", default="1080x1920", help="输出画幅，默认 1080x1920（9:16）")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--crf", type=int, default=18)
    ap.add_argument("--bgm", default=None, help="背景音乐（会循环并按音量混入）")
    ap.add_argument("--bgm-volume", type=float, default=0.18, help="BGM 音量，默认 0.18")
    ap.add_argument("--voice", default=None, help="整片配音（可选）")
    ap.add_argument("--keep-temp", action="store_true")
    args = ap.parse_args()

    clips = collect(args.inputs)
    out = Path(args.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    log(f"[assemble] {len(clips)} 个片段 -> {out}")

    tmp = Path(tempfile.mkdtemp(prefix="assemble_", dir=str(out.parent)))
    try:
        normalized = []
        for i, c in enumerate(clips, 1):
            dst = tmp / f"{i:03d}.mp4"
            log(f"  [{i}/{len(clips)}] {c.name}")
            norm_clip(c, dst, args.size, args.fps, args.crf)
            normalized.append(dst)

        list_file = tmp / "list.txt"
        list_file.write_text(
            "".join(f"file '{p.as_posix()}'\n" for p in normalized), encoding="utf-8"
        )
        joined = tmp / "joined.mp4"
        p = sh(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0",
                "-i", str(list_file), "-c", "copy", str(joined)])
        if p.returncode != 0 or not joined.exists():
            raise SystemExit(f"拼接失败\n{p.stderr[-800:]}")

        if args.bgm or args.voice:
            mix_audio(
                joined,
                out,
                Path(args.bgm).resolve() if args.bgm else None,
                args.bgm_volume,
                Path(args.voice).resolve() if args.voice else None,
            )
        else:
            shutil.copyfile(joined, out)

        meta = probe(out)
        print(
            json.dumps(
                {
                    "ok": True,
                    "out": str(out),
                    "clips": len(clips),
                    "duration": round(meta["duration"], 2),
                    "size": args.size,
                    "fps": args.fps,
                    "sources": [str(c) for c in clips],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    finally:
        if not args.keep_temp:
            shutil.rmtree(tmp, ignore_errors=True)
        else:
            log(f"[assemble] 临时目录保留：{tmp}")


if __name__ == "__main__":
    main()
