# viral-video

爆款带货视频复刻 skill（LibTV 引擎）——给 AI Agent 用的「拆解 → 改写 → 逐镜生成 → 拼成片」流水线。

> 流程参考 [Clipcat](https://github.com/Clipcat-ai/clipcat-skill) 的公开 skill 设计，**生成视频那一段换成 [LibTV](https://www.liblib.tv) 画布 CLI**，素材与成片全部落在本地，不依赖 Clipcat 云端。本项目与 Clipcat 官方无关。

## 它解决什么

一条爆款视频或一个商品，通常要走这些步骤：看懂它为什么卖得动、把结构换成自己的商品、写出模型能执行的镜头提示词、一条条生成、拼起来、检查有没有崩。

这个 skill 把这些步骤固定下来：

| 能力 | 实现 |
|---|---|
| 拆解参考视频（镜头切点 / 关键帧 / 口播） | `scripts/analyze_ref.py`（ffmpeg） |
| 逐镜提示词与镜头表 | `references/prompt-recipes.md`（UGC / 静物 / 对比 / OOTD / 开箱） |
| 视频生成 | LibTV 画布：Seedance 2.5 / Kling 4.0 / Wan 3.0 / Hailuo / Vidu … |
| 生成编排（上传→建节点→生成→下载） | `scripts/libtv_gen.py` |
| 拼接、统一画幅、补静音轨、混 BGM | `scripts/assemble_clips.py` |
| 环境自检 | `scripts/libtv_doctor.py` |

**不做**：TikTok 一键发布、GMV 榜单、提示词库检索——这些依赖平台账号与数据服务，skill 里明确写了边界，不编造数据。

## 依赖

- Python 3.9+（脚本只用标准库）
- `ffmpeg` / `ffprobe` 在 PATH 里
- [LibTV CLI](https://www.liblib.tv)（默认 `~/.libtv/libtv.exe`），并已登录：
  ```bash
  libtv login web
  # 或
  libtv login phone -p -m <手机号> && libtv login phone -c <验证码>
  ```

没有 CLI 时，可退到 LibTV OpenAPI 会话链路（需要 `LIBTV_ACCESS_KEY`），见 `references/libtv-cli.md` 末节。

## 安装

把 `skills/viral-video-clone` 整个目录拷到你的 Agent skills 目录：

```bash
git clone https://github.com/Carrier-rag/viral-video.git

# WorkBuddy / Claude Code / Codex 等通用做法
cp -r skills/viral-video-clone ~/.workbuddy/skills/      # WorkBuddy
cp -r skills/viral-video-clone ~/.claude/skills/         # Claude Code
```

或使用 skills CLI：

```bash
npx skills add Carrier-rag/viral-video --skill viral-video-clone
```

## 快速开始

```bash
# 0) 自检（CLI / 登录 / ffmpeg）
python scripts/libtv_doctor.py

# 1) 拆解参考视频
python scripts/analyze_ref.py ref.mp4 --out ./work/ref

# 2) 生成一镜（先试片）
python scripts/libtv_gen.py \
  --prompt-file ./work/shot01.txt \
  --image ./assets/white.jpg \
  --model "Seedance 2.5" --ratio 9:16 --duration 5 \
  --canvas "WB-my-product" --name shot01 --out ./work/clips

# 3) 拼接
python scripts/assemble_clips.py ./work/clips --out ./out/final.mp4 --size 1080x1920
```

完整流程（三条链路、8 维拆解表、确认协议、失败处理）见 `SKILL.md`。

## 目录结构

```
skills/viral-video-clone/
├── SKILL.md                       # 主流程
├── references/
│   ├── libtv-cli.md               # LibTV CLI 命令与错误处理
│   ├── model-routing.md           # 模型选型与成本控制
│   └── prompt-recipes.md          # 拆解表 + 五套提示词配方
├── scripts/
│   ├── libtv_doctor.py
│   ├── libtv_gen.py
│   ├── analyze_ref.py
│   └── assemble_clips.py
└── tests/
    ├── stub_libtv.py              # 模拟 libtv 的桩，用于离线验证
    └── stub_libtv.bat
```

## 设计取舍

- **为什么用 CLI 而不是直接调 API**：LibTV 的模型参数（比例、时长、分辨率、参考图、音频）都在画布节点上，CLI 是官方暴露的稳定入口；直接打内部接口会在版本升级时碎掉。
- **为什么逐镜生成再拼**：单次生成 5 秒、一个动作，成功率最高；长片靠拼接，而不是让模型一次生成 30 秒还保持商品不变形。
- **为什么规则里反复强调「先试 1 镜」**：人脸、商品形状、文字是三类高频翻车点，先花一条的钱确认，比批量返工便宜。

## 验证情况

- 参数拼装、中文提示词透传、模型名纠错、下载水印回退：用 `tests/stub_libtv.py` 验证。
- 镜头切分、关键帧抽取、音轨提取、多分辨率拼接、BGM 混音：用真实 ffmpeg 验证。
- 端到端生成：需要有效的 LibTV 登录态；token 过期时会报 `[10001] 用户未授权`，先重新登录。

## License

MIT，见 [LICENSE](LICENSE)。
