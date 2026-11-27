#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""LibTV 生成链路：上传参考素材 -> 建视频节点 -> 生成 -> 下载到本地。

只依赖 Python 标准库和已登录的 `libtv` CLI。

    python libtv_gen.py --prompt-file shot01.txt --image white.jpg --image scene.jpg \
        --model "Seedance 2.5" --ratio 9:16 --duration 5 --canvas "WB-保温杯" \
        --name shot01 --out ./clips

    python libtv_gen.py ... --dry-run     # 只建画布/节点，不上生成（不花钱）

约定：
- 画布按名字复用：同名画布已存在就不再新建；没有就建一个。
- 节点名自动带 run id，避免重名；下载按节点名解析，不依赖返回 JSON 的字段名。
- 所有命令都显式带 `-p <canvas>`，不依赖当前目录的 .libtv/project.json。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

IS_WIN = os.name == "nt"
DEFAULT_LIBTV = Path.home() / ".libtv" / ("libtv.exe" if IS_WIN else "libtv")
UUID_RE = re.compile(r"^[0-9a-f]{16,40}$", re.I)


def log(*args: object) -> None:
    print(*args, file=sys.stderr, flush=True)


def die(msg: str, code: int = 2) -> "NoReturn":  # type: ignore[valid-type]
    print(json.dumps({"ok": False, "error": msg}, ensure_ascii=False, indent=2))
    sys.exit(code)


def find_libtv(explicit: str | None) -> str:
    cands: list[str] = []
    if explicit:
        cands.append(explicit)
    found = shutil.which("libtv")
    if found:
        cands.append(found)
    cands.append(str(DEFAULT_LIBTV))
    for c in cands:
        p = Path(c)
        if p.exists():
            return str(p.resolve())
    die("找不到 libtv CLI。装好后重试，或用 --libtv 指定路径（默认 ~/.libtv/libtv.exe）。")


def run(cmd: list[str], timeout: float | None = None) -> subprocess.CompletedProcess:
    log("+ " + " ".join(shlex.quote(str(x)) for x in cmd))
    try:
        p = subprocess.run(
            [str(x) for x in cmd],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        die(f"命令超时（{timeout}s）。用 --timeout 调大，或用后台任务重跑。")
    if p.stdout:
        log(p.stdout.rstrip()[:6000])
    if p.stderr:
        log(p.stderr.rstrip()[:6000])
    return p


def run_stream(cmd: list[str], timeout: float | None = None) -> tuple[int, str]:
    """流式执行（生成会阻塞很久，需要边跑边看）。"""
    log("+ " + " ".join(shlex.quote(str(x)) for x in cmd))
    p = subprocess.Popen(
        [str(x) for x in cmd],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )
    tail: list[str] = []
    assert p.stdout is not None
    started = time.time()
    for line in p.stdout:
        line = line.rstrip("\n")
        log(line)
        tail.append(line)
        if len(tail) > 4000:
            del tail[:2000]
        if timeout and time.time() - started > timeout:
            p.kill()
            die(f"生成超时（{timeout}s 未到终态）。节点已保留，可稍后用 `libtv node <名字> -r` 续跑。")
    p.wait()
    return p.returncode, "\n".join(tail)


def extract_json(text: str) -> object | None:
    """从混着日志的输出里捞出第一个完整的 JSON 对象/数组。"""
    if not text:
        return None
    stripped = text.strip()
    try:
        return json.loads(stripped)
    except Exception:
        pass
    for start, ch in enumerate(text):
        if ch not in "{[":
            continue
        close = "}" if ch == "{" else "]"
        depth = 0
        in_str = False
        esc = False
        for i in range(start, len(text)):
            c = text[i]
            if in_str:
                if esc:
                    esc = False
                elif c == "\\":
                    esc = True
                elif c == '"':
                    in_str = False
                continue
            if c == '"':
                in_str = True
            elif c == ch:
                depth += 1
            elif c == close:
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(text[start : i + 1])
                    except Exception:
                        break
    return None


def walk_dicts(obj: object):
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from walk_dicts(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from walk_dicts(v)


def pick_canvas_uuid(data: object, name: str | None) -> str | None:
    """在 project list / create 的返回里找画布 uuid，优先同名条目。"""
    if not data:
        return None
    best: tuple[int, str] | None = None
    for d in walk_dicts(data):
        uuid_val = None
        name_val = None
        for k, v in d.items():
            lk = k.lower()
            if isinstance(v, str):
                if uuid_val is None and UUID_RE.match(v) and ("uuid" in lk or lk in ("id", "projectid")):
                    uuid_val = v
                if name_val is None and ("name" in lk or "title" in lk):
                    name_val = v
        if not uuid_val:
            continue
        score = 0
        if name and name_val == name:
            score = 2
        elif name and name_val and name in name_val:
            score = 1
        if best is None or score > best[0]:
            best = (score, uuid_val)
    return best[1] if best else None


def list_canvas(libtv: str, name: str | None) -> str | None:
    cmd = [libtv, "project", "list", "-s", "50"]
    if name:
        cmd += ["--name", name]
    p = run(cmd)
    return pick_canvas_uuid(extract_json(p.stdout), name)


def ensure_canvas(libtv: str, canvas_name: str | None, canvas_id: str | None, reuse: bool) -> tuple[str, str]:
    if canvas_id:
        return canvas_id, canvas_name or canvas_id
    name = canvas_name or f"WB-{time.strftime('%Y%m%d')}"
    existing = list_canvas(libtv, name)
    if existing and reuse:
        log(f"[canvas] 复用 {name} -> {existing}")
        return existing, name
    p = run([libtv, "project", "create", name])
    if p.returncode != 0:
        die(f"建画布失败：{name}。检查登录态，或直接传 --canvas-id <已有画布UUID>。")
    uuid_val = pick_canvas_uuid(extract_json(p.stdout), name) or list_canvas(libtv, name)
    if not uuid_val:
        die(
            f"画布已创建但拿不到 UUID（返回字段不认识）。到画布列表里复制 UUID，用 --canvas-id 传入：{name}"
        )
    log(f"[canvas] 新建 {name} -> {uuid_val}")
    return uuid_val, name


def upload(libtv: str, path: Path, node_name: str, canvas_id: str) -> str:
    if not path.exists():
        die(f"素材不存在：{path}")
    p = run([libtv, "upload", node_name, "--resource", str(path.resolve()), "-p", canvas_id])
    if p.returncode != 0:
        die(f"上传失败：{path}")
    return node_name


def check_model(libtv: str, model: str) -> None:
    p = run([libtv, "model", model])
    if p.returncode == 0 and (extract_json(p.stdout) or p.stdout.strip()):
        return
    p2 = run([libtv, "model", "search", "-t", "video"])
    data = extract_json(p2.stdout)
    names = []
    if isinstance(data, dict):
        for m in data.get("matches") or []:
            if isinstance(m, dict):
                n = m.get("modelName")
                if isinstance(n, str):
                    names.append(n)
    if names and model not in names:
        import difflib

        close = difflib.get_close_matches(model, names, n=5, cutoff=0.3)
        die(f"模型名不匹配：{model}。可用相近项：{close or names[:12]}（必须用 modelName，不是 modelKey）")
    log(f"[model] 用 {model}")


def snapshot(out_dir: Path) -> set[str]:
    if not out_dir.exists():
        return set()
    return {str(p) for p in out_dir.rglob("*") if p.is_file()}


def main() -> None:
    ap = argparse.ArgumentParser(description="LibTV 生成链路（上传 -> 建节点 -> 生成 -> 下载）")
    ap.add_argument("--prompt", help="提示词；与 --prompt-file 二选一")
    ap.add_argument("--prompt-file", help="提示词文件（UTF-8）")
    ap.add_argument("--image", action="append", default=[], help="参考图，可重复，顺序即参考顺序")
    ap.add_argument("--video", action="append", default=[], help="参考视频，可重复")
    ap.add_argument("--audio", action="append", default=[], help="参考音频，可重复")
    ap.add_argument("--model", default="Seedance 2.5", help="模型 modelName（默认 Seedance 2.5）")
    ap.add_argument("--ratio", default=None, help="画幅，如 9:16 / 16:9 / 1:1；不传用模型默认")
    ap.add_argument("--duration", type=float, default=None, help="单镜时长（秒）")
    ap.add_argument("--resolution", default=None, help="清晰度，如 480p / 720p / 1080p；不传用模型默认")
    ap.add_argument("--sound", choices=["on", "off"], default=None, help="是否生成音频")
    ap.add_argument("--count", type=int, default=None, help="一次出几条（默认 1）")
    ap.add_argument("--set", action="append", default=[], metavar="KEY=VALUE", help="额外模型参数，透传")
    ap.add_argument("--canvas", default=None, help="画布名（会复用同名画布）")
    ap.add_argument("--canvas-id", default=None, help="已有画布 UUID；传了就完全不动画布")
    ap.add_argument("--name", default="shot", help="节点名前缀")
    ap.add_argument("--out", default="./out", help="下载目录（默认 ./out）")
    ap.add_argument("--dry-run", action="store_true", help="只建画布与节点，不上生成")
    ap.add_argument("--bind", action="store_true", help="把当前目录绑定到该画布（写 .libtv/project.json），后续可省 -p")
    ap.add_argument("--timeout", type=float, default=3600, help="生成等待上限（秒）")
    ap.add_argument("--libtv", default=None, help="libtv 可执行文件路径")
    ap.add_argument("--skip-model-check", action="store_true", help="跳过模型名校验（离线时用）")
    args = ap.parse_args()

    if bool(args.prompt) == bool(args.prompt_file):
        die("--prompt 与 --prompt-file 必须二选一")
    if args.prompt_file:
        prompt = Path(args.prompt_file).read_text(encoding="utf-8").strip()
    else:
        prompt = (args.prompt or "").strip()
    if not prompt:
        die("提示词为空")

    libtv = find_libtv(args.libtv)
    log(f"[libtv] {libtv}")
    if not args.skip_model_check:
        check_model(libtv, args.model)

    canvas_id, canvas_name = ensure_canvas(libtv, args.canvas, args.canvas_id, reuse=not args.canvas_id)
    if args.bind:
        run([libtv, "project", "use", canvas_id])

    run_id = f"{time.strftime('%m%d%H%M')}_{os.urandom(2).hex()}"
    refs: list[str] = []
    for i, p in enumerate(args.image, 1):
        refs.append(upload(libtv, Path(p), f"wb_{run_id}_img{i}", canvas_id))
    for i, p in enumerate(args.video, 1):
        refs.append(upload(libtv, Path(p), f"wb_{run_id}_vid{i}", canvas_id))
    for i, p in enumerate(args.audio, 1):
        refs.append(upload(libtv, Path(p), f"wb_{run_id}_aud{i}", canvas_id))

    node = f"wb_{run_id}_{args.name}"

    params: list[tuple[str, object]] = [("model", args.model)]
    if args.ratio:
        params.append(("ratio", args.ratio))
    if args.duration is not None:
        params.append(("duration", int(args.duration) if float(args.duration).is_integer() else args.duration))
    if args.resolution:
        params.append(("resolution", args.resolution))
    if args.sound:
        params.append(("enableSound", args.sound))
    if args.count:
        params.append(("count", args.count))
    for pair in args.set:
        if "=" not in pair:
            die(f"--set 需要 KEY=VALUE：{pair}")
        k, v = pair.split("=", 1)
        params.append((k.strip(), v.strip()))

    cmd = [libtv, "node", "create", node, "-t", "video", "-p", canvas_id, "--prompt", prompt]
    for k, v in params:
        cmd += ["-s", f"{k}={v}"]
    if refs:
        cmd += ["--left", refs[0]]
        for r in refs[1:]:
            cmd += ["--left-add", r]
    if not args.dry_run:
        cmd.append("-r")

    log(f"[prompt] {len(prompt)} chars")
    if args.dry_run:
        p = run(cmd, timeout=300)
        rc, out = p.returncode, (p.stdout or "") + (p.stderr or "")
    else:
        rc, out = run_stream(cmd, timeout=args.timeout)
    if rc != 0:
        die(f"建节点/生成失败（exit {rc}）。节点名 {node}；排错后可用 `libtv node {node} -r` 续跑。")

    result: dict[str, object] = {
        "ok": True,
        "canvas": {"id": canvas_id, "name": canvas_name},
        "node": node,
        "model": args.model,
        "params": {k: v for k, v in params},
        "refs": refs,
        "prompt_chars": len(prompt),
        "dry_run": args.dry_run,
    }

    if not args.dry_run:
        out_dir = Path(args.out).resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
        before = snapshot(out_dir)
        wm_used = None
        last_err = ""
        for wm in ("false", "true"):
            p = run(
                [libtv, "download", "-n", node, "--watermark", wm, "-o", str(out_dir), "-p", canvas_id],
                timeout=900,
            )
            if p.returncode == 0:
                wm_used = wm
                break
            last_err = (p.stderr or "") + (p.stdout or "")
        if wm_used is None:
            die(f"下载失败：{last_err[-800:]}（节点 {node} 已在画布上，可手动下载）")
        after = snapshot(out_dir)
        files = sorted(after - before) or sorted(after)
        result["download"] = {"dir": str(out_dir), "watermark": wm_used, "files": files}

    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
