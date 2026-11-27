#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""libtv CLI 桩：只用于验证 libtv_gen.py 的参数拼装与输出解析。"""
import json
import os
import sys
from pathlib import Path

argv = sys.argv[1:]
log = Path(os.environ.get("STUB_LOG", "stub.log"))
with log.open("a", encoding="utf-8") as f:
    f.write(json.dumps(argv, ensure_ascii=False) + "\n")

CANVAS = "aabbccddeeff00112233445566778899"


def out(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=2))


if not argv:
    out({"usage": "stub"})
elif argv[0] == "--version":
    print("9.9.9")
elif argv[0] == "model" and len(argv) > 1 and argv[1] == "search":
    out({"matches": [{"modelName": "Seedance 2.5"}, {"modelName": "Kling 4.0"}]})
elif argv[0] == "model":
    if argv[1] not in ("Seedance 2.5", "Kling 4.0", "Wan 3.0"):
        print(f"模型不存在：{argv[1]}", file=sys.stderr)
        sys.exit(2)
    out({"modelName": argv[1], "schema": {"properties": {"ratio": {}, "duration": {}}}})
elif argv[0] == "project" and argv[1] == "list":
    name = "WB-test"
    if "--name" in argv:
        name = argv[argv.index("--name") + 1]
    out({"projectMetaList": [{"projectUuid": CANVAS, "name": name}], "total": 1})
elif argv[0] == "project" and argv[1] == "create":
    out({"data": {"projectUuid": CANVAS, "name": argv[2]}})
elif argv[0] == "project" and argv[1] == "use":
    out({"ok": True})
elif argv[0] == "upload":
    out({"data": {"nodeId": "node-" + argv[1], "name": argv[1]}})
elif argv[0] == "node" and argv[1] == "create":
    print("queued...")
    print("progress 50%")
    out({"data": {"nodeId": "node-" + argv[2], "name": argv[2], "status": "completed",
                  "videoUrl": "https://example.invalid/fake.mp4"}})
elif argv[0] == "download":
    wm = argv[argv.index("--watermark") + 1] if "--watermark" in argv else None
    outdir = Path(argv[argv.index("-o") + 1] if "-o" in argv else ".")
    if wm == "false":
        print("水印断言失败：会员态不符", file=sys.stderr)
        sys.exit(3)
    outdir.mkdir(parents=True, exist_ok=True)
    node = argv[argv.index("-n") + 1]
    (outdir / f"{node}.mp4").write_bytes(b"fake-video")
    out({"downloaded": [str(outdir / f"{node}.mp4")]})
else:
    print("unknown: " + " ".join(argv), file=sys.stderr)
    sys.exit(2)
