#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""开工自检：libtv CLI / 登录态 / ffmpeg / Python / 备用 OpenAPI Key。

    python libtv_doctor.py

退出码 0 = 可开工；1 = 有硬性缺失（看 next）。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

IS_WIN = os.name == "nt"
DEFAULT_LIBTV = Path.home() / ".libtv" / ("libtv.exe" if IS_WIN else "libtv")


def sh(cmd: list[str], timeout: int = 40) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            [str(c) for c in cmd],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except Exception as exc:  # noqa: BLE001
        return subprocess.CompletedProcess([str(c) for c in cmd], 1, "", str(exc))


def find_libtv() -> str | None:
    w = shutil.which("libtv")
    if w:
        return w
    if DEFAULT_LIBTV.exists():
        return str(DEFAULT_LIBTV)
    return None


def main() -> None:
    checks: list[dict] = []
    nxt: list[str] = []
    hard_fail = False

    ok_py = sys.version_info >= (3, 9)
    checks.append({"name": "python", "ok": ok_py, "detail": sys.version.split()[0]})
    if not ok_py:
        hard_fail = True
        nxt.append("升级 Python 到 3.9+")

    ff = shutil.which("ffmpeg")
    fp = shutil.which("ffprobe")
    checks.append({"name": "ffmpeg", "ok": bool(ff), "detail": ff or "未找到"})
    checks.append({"name": "ffprobe", "ok": bool(fp), "detail": fp or "未找到"})
    if not (ff and fp):
        hard_fail = True
        nxt.append("安装 ffmpeg 并加入 PATH（需要 ffmpeg + ffprobe）")

    libtv = find_libtv()
    version = None
    if libtv:
        p = sh([libtv, "--version"])
        version = (p.stdout or p.stderr).strip().splitlines()[0] if (p.stdout or p.stderr) else None
    checks.append({"name": "libtv", "ok": bool(libtv), "detail": libtv or "未找到", "version": version})
    if not libtv:
        hard_fail = True
        nxt.append("安装 LibTV CLI（或直接用 canvas 网页导出素材），装好后确认 `libtv --version` 可跑")

    auth_ok = False
    auth_detail = "未检查"
    if libtv:
        # project list 在未授权时会静默返回空列表，不能用来判登录；
        # workspace list 会把 10001/401 打出来，才是有效的探针。
        p = sh([libtv, "workspace", "list", "--team-id", "0"])
        blob = f"{p.stdout}\n{p.stderr}"
        if re.search(r"未授权|未登录|10001|401|unauthorized", blob, re.I):
            auth_detail = "画布接口拒绝授权（登录过期，或该账号在当前空间没有画布权限）"
        elif p.returncode == 0:
            auth_ok = True
            auth_detail = "画布接口可访问"
        else:
            auth_detail = (p.stderr or p.stdout).strip()[:200] or f"exit {p.returncode}"
        checks.append({"name": "libtv_auth", "ok": auth_ok, "detail": auth_detail})
        if not auth_ok:
            hard_fail = True
            nxt.append("重新登录：`libtv login web`，或 `libtv login phone -p -m <手机号>` 再 `-c <验证码>`")
            nxt.append("若重新登录后仍报 10001：用 `libtv account use <个人账户>` 切个人空间，或到网页端确认该账号能建画布")

    key = os.environ.get("LIBTV_ACCESS_KEY")
    checks.append(
        {
            "name": "openapi_fallback",
            "ok": bool(key),
            "detail": "LIBTV_ACCESS_KEY 已设置" if key else "未设置（仅在没有 libtv CLI 时才需要）",
        }
    )

    binding = None
    state = Path.cwd() / ".libtv" / "project.json"
    if state.exists():
        try:
            binding = json.loads(state.read_text(encoding="utf-8")).get("projectUuid")
        except Exception:
            binding = "解析失败"
    checks.append({"name": "canvas_binding", "ok": True, "detail": binding or "当前目录未绑定画布（脚本会按名字自动建/复用）"})

    if not nxt:
        nxt.append("可以开工：先跑 `libtv model search -t video` 确认模型名，再走 SKILL.md 的链路")

    print(
        json.dumps(
            {"ok": not hard_fail, "checks": checks, "next": nxt},
            ensure_ascii=False,
            indent=2,
        )
    )
    sys.exit(0 if not hard_fail else 1)


if __name__ == "__main__":
    main()
