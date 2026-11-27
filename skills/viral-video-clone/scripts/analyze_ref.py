#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""拆解参考视频：镜头切点 + 每镜关键帧 + 音轨。

    python analyze_ref.py ref.mp4 --out ./work/ref

产出：
    work/ref/shots.json      时长/分辨率/镜头区间/关键帧路径/音轨路径
    work/ref/keyframes/*.jpg 每个镜头的第一帧（+ 最后一帧）
    work/ref/audio.mp3       16k 单声道，供转写

只看 JSON 不够：接着用 ViewImage 逐张看关键帧，用 AudioTranscribe 转写 audio.mp3。
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path


def log(*a: object) -> None:
    print(*a, file=sys.stderr, flush=True)


def sh(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        [str(c) for c in cmd], capture_output=True, text=True, encoding="utf-8", errors="replace"
    )


def probe(path: Path) -> dict:
    p = sh(
        [
            "ffprobe",
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(path),
        ]
    )
    if p.returncode != 0:
        raise SystemExit(f"ffprobe 失败：{p.stderr[-600:]}")
    data = json.loads(p.stdout or "{}")
    v = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), {})
    a = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None)

    def f(x, default=0.0):
        try:
            return float(x)
        except Exception:
            return default

    num, _, den = (v.get("avg_frame_rate") or "0/1").partition("/")
    fps = f(num) / f(den, 1.0) if f(den, 1.0) else 0.0
    return {
        "duration": round(f(data.get("format", {}).get("duration")), 3),
        "width": int(v.get("width") or 0),
        "height": int(v.get("height") or 0),
        "fps": round(fps, 2),
        "has_audio": a is not None,
        "size_mb": round(f(data.get("format", {}).get("size")) / 1048576, 2),
    }


def scene_cuts(path: Path, threshold: float) -> list[float]:
    p = sh(
        [
            "ffmpeg",
            "-hide_banner",
            "-nostats",
            "-i",
            str(path),
            "-filter:v",
            f"select='gt(scene,{threshold})',showinfo",
            "-an",
            "-f",
            "null",
            "-",
        ]
    )
    cuts = [float(x) for x in re.findall(r"pts_time:\s*([0-9]+(?:\.[0-9]+)?)", p.stderr or "")]
    return sorted({round(c, 2) for c in cuts})


def uniform_cuts(duration: float, n: int) -> list[float]:
    if duration <= 0:
        return []
    step = duration / n
    return [round(step * i, 2) for i in range(1, n)]


def merge_cuts(cuts: list[float], min_shot: float, duration: float) -> list[float]:
    kept: list[float] = []
    for c in cuts:
        if c <= 0.3 or c >= duration - 0.2:
            continue
        if not kept or c - kept[-1] >= min_shot:
            kept.append(c)
    return kept


def grab_frame(path: Path, t: float, out: Path) -> bool:
    out.parent.mkdir(parents=True, exist_ok=True)
    p = sh(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{t:.2f}", "-i", str(path),
         "-frames:v", "1", "-q:v", "2", str(out)]
    )
    return p.returncode == 0 and out.exists() and out.stat().st_size > 0


def main() -> None:
    ap = argparse.ArgumentParser(description="参考视频拆解：镜头切点 + 关键帧 + 音轨")
    ap.add_argument("video")
    ap.add_argument("--out", default="./ref")
    ap.add_argument("--threshold", type=float, default=0.32, help="场景变化阈值，默认 0.32；切得不够碎就调低")
    ap.add_argument("--min-shot", type=float, default=1.0, help="最短镜头（秒），默认 1.0")
    ap.add_argument("--max-shots", type=int, default=12, help="无切点时最多均分几段，默认 12")
    args = ap.parse_args()

    src = Path(args.video).resolve()
    if not src.exists():
        raise SystemExit(f"视频不存在：{src}")
    out = Path(args.out).resolve()
    kf = out / "keyframes"
    kf.mkdir(parents=True, exist_ok=True)

    meta = probe(src)
    duration = meta["duration"]
    cuts = merge_cuts(scene_cuts(src, args.threshold), args.min_shot, duration)
    mode = "scene"
    if not cuts:
        cuts = uniform_cuts(duration, min(args.max_shots, 6))
        mode = "uniform"

    bounds = [0.0] + cuts + [duration]
    shots = []
    for i in range(len(bounds) - 1):
        start, end = bounds[i], bounds[i + 1]
        if end - start < 0.2:
            continue
        frame = kf / f"shot_{len(shots) + 1:02d}.jpg"
        ok = grab_frame(src, start + min(0.15, (end - start) / 4), frame)
        shots.append(
            {
                "index": len(shots) + 1,
                "start": round(start, 2),
                "end": round(end, 2),
                "duration": round(end - start, 2),
                "keyframe": str(frame) if ok else None,
            }
        )

    tail = kf / f"shot_{len(shots):02d}_end.jpg"
    grab_frame(src, max(0.0, duration - 0.2), tail)

    audio_path = None
    if meta["has_audio"]:
        audio_path = out / "audio.mp3"
        p = sh(
            ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src),
             "-vn", "-ac", "1", "-ar", "16000", "-b:a", "64k", str(audio_path)]
        )
        if p.returncode != 0 or not audio_path.exists():
            audio_path = None

    result = {
        "source": str(src),
        "mode": mode,
        "duration": meta["duration"],
        "width": meta["width"],
        "height": meta["height"],
        "fps": meta["fps"],
        "ratio": (
            f"{meta['width']}:{meta['height']}" if meta["width"] and meta["height"] else None
        ),
        "shots": shots,
        "end_frame": str(tail) if tail.exists() else None,
        "audio": str(audio_path) if audio_path else None,
        "next": [
            "用 ViewImage 逐张看 shots[].keyframe，记录景别/机位/商品入画时间/花字位置",
            "有音轨就用 AudioTranscribe 转写 audio，拿口播原文与时间点",
            "按 references/prompt-recipes.md 填 8 维拆解表，再改写成本商品 shot list",
        ],
    }
    (out / "shots.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
