---
name: viral-video-clone
description: "爆款带货视频复刻（LibTV 引擎）：拆解抖音/TikTok 爆款或参考视频的钩子与分镜，改写成本商品可拍的镜头提示词，用 LibTV 画布链路逐镜生成商品视频 / UGC 口播 / 演示测评 / OOTD，再拼接、超分、下载成片。也支持只有商品图时的「商品转视频」、LibTV 生图、视频续写与风格编辑。Use when the user says 复刻爆款, 对标这条视频, 仿拍, 爆款拆解, 商品转视频, 图生视频, 带货视频, UGC 口播视频, 用 LibTV 生成视频, seedance, 可灵, 即梦, clipcat 同款, replicate a TikTok/Douyin selling video, product photo to video."
user-invocable: true
---

# 爆款带货视频复刻 · LibTV 版

> Skill 目录：`~/.workbuddy/skills/viral-video-clone`（Windows：`C://Users//<你>//.workbuddy//skills//viral-video-clone`），下文 `<skill>` 均指此目录。

一条爆款（或一个商品）→ **拆解** → **改写镜头提示词** → **LibTV 逐镜生成** → **拼接成片**。

这是 Clipcat 那套「找爆款 → 拆解 → 改写 → 生成 → 交付」流程的本地复刻：流程与硬规则保留，**生成视频那一段换成 LibTV 画布**（`libtv` CLI，模型含 Seedance 2.5 / Kling 4.0 / Wan 3.0 / Hailuo / Vidu），素材与成片都落在本地，不依赖 Clipcat 云端。

> 本文件只写「决策与顺序」。具体命令参数见 `references/libtv-cli.md`，模型选型见 `references/model-routing.md`，提示词配方见 `references/prompt-recipes.md`。

## 0. 能力边界（先看，别承诺做不到的事）

| 能力 | 本 skill | 走什么 |
|---|---|---|
| 拆解参考视频（镜头/节奏/口播） | ✅ | `scripts/analyze_ref.py` + 关键帧看图 + 音频转写 |
| 视频生成（文生 / 图生 / 参考 / 首尾帧） | ✅ | LibTV 画布，`scripts/libtv_gen.py` |
| 商品图 / 场景图生成 | ✅ | LibTV 图片模型（Seedream 5.5 / Lib Image 2.6 Pro / Kling Image 4.0） |
| 逐镜拼接、统一画幅、补静音轨 | ✅ | `scripts/assemble_clips.py` |
| 配音 / 字幕 / 花字 / BGM | ✅ | 姊妹 skill：`ai-voiceover-edge-tts`、`subtitles-and-text-effects`、`ffmpeg-auto-assemble` |
| 超分 / 样片转正片 | ✅ | `libtv video hd`、`libtv video final` |
| 爆款榜单、GMV/销量、3 万条提示词库 | ❌ | 需 Clipcat API；本 skill **不编造数据**。要榜单就装 `clipcat` 并用 `clipcat video rank` / `prompt search` |
| TikTok 一键发布 | ❌ | 需 Clipcat 的账号授权；本 skill 只交付可上传的成片 |

**两条硬规则（贯穿全程）**

1. **花钱前先给方案**：参数（模型 / 画幅 / 时长 / 镜数 / 分辨率）、每镜提示词全文、总秒数、预计积分（LibTV 没有提交前报价接口，积分以画布账单为准），等用户明确说「可以 / 跑」再提交。默认先出 **1 镜试片**。
2. **不虚构卖点**：源视频里的销量、奖项、前后对比、疗效数字一律不搬。只用用户确认过的卖点，其余删掉或改成可演示的动作。

## 1. 开工自检（每个新会话一次）

```bash
python "<skill>/scripts/libtv_doctor.py"
```

输出 JSON：`ok` / `checks[]` / `next[]`。`ok:false` 时先按 `next` 修，别急着生成。

- LibTV 未登录的典型报错：`API 业务失败 [10001]: 用户未授权`。**这不是参数问题，是 token 过期**。
  登录：`libtv login web`（浏览器回调）或 `libtv login phone -p -m <手机号>` → `libtv login phone -c <验证码>`。
- 登录过期时不要反复重试生成；先把登录链接/验证码流程交给用户。
- 没有 `libtv` CLI 时，才退到 OpenAPI 会话链路（需 `LIBTV_ACCESS_KEY`，见 `references/libtv-cli.md` 末节）。

## 2. 选链路

| 用户给的东西 | 链路 | 典型时长 | 产出 |
|---|---|---|---|
| 一条爆款链接 / 本地参考视频 + 商品图 | **A 爆款复刻** | 15–30s | 同结构、换商品的成片 |
| 只有商品图 + 一句卖点 | **B 商品转视频** | 8–20s | 原创结构带货片 |
| 已有成片，要改画面 / 续写 / 超分 | **C 编辑与续写** | 按原片 | 修改版成片 |

参考视频拿不到文件时（链接打不开、平台限制），让用户贴口播文案或口述节拍；**不要假装看过视频**。

## 3. 链路 A：爆款复刻

### Step 1 收料（缺一项就问，别猜）

| 字段 | 说明 |
|---|---|
| 参考视频 | 本地文件优先；没有就用 `yt-dlp` 或用户手动下载。只要链接时先确认能取到文件 |
| 目标商品 | 品名、品类、目标人群、使用场景 |
| 真实卖点 | 用户确认过的 3–5 条；带数字的必须能证明 |
| 商品素材 | 白底图 + 场景图 + 细节图（越多角度，一致性越好） |
| 平台与画幅 | 抖音/TikTok `9:16`；亚马逊/独立站 `16:9` 或 `1:1` |
| 语言 | 口播/字幕语言；没有口播就写「无口播，仅音效+BGM」 |

### Step 2 拆解（先看结构，再谈画面）

```bash
python "<skill>/scripts/analyze_ref.py" "参考视频.mp4" --out "./work/ref"
```

产出 `shots.json`（时长、分辨率、镜头切点、每镜关键帧）+ `audio.mp3`。

然后**必须真的看**，不能只看 JSON：

1. 用 ViewImage 逐张看 `keyframes/`：第一帧有什么、商品第几秒入画、有没有真人、景别与机位、花字位置。
2. 音轨用 AudioTranscribe 转写，拿到口播原文与时间点（判断语速、停顿、CTA 位置）。
3. 填 8 维拆解表（模板见 `references/prompt-recipes.md`）：钩子类型 / 前 3 秒画面 / 节拍时间轴 / 情绪温度 / 花字节奏 / 证明方式 / CTA / 可复用 vs 不可复用。

**可复用**：节拍、镜头顺序、景别变化、证明方式、情绪弧线。
**不可复用**：原片画面与配乐、原台词、品牌梗、未证实数据、他人肖像。

### Step 3 改写成镜头表（shot list）

把拆解映射到你的商品，一镜一行：

| # | 时间 | 景别/机位 | 画面（主体+动作） | 口播/花字 | 参考素材 |
|---|---|---|---|---|---|
| 1 | 0–3s | 手持近景 | 冰水倒进杯子，杯壁结霜 | 「出门半天，冰全化了？」 | 白底图 + 场景图 |

规则：
- **一镜一个动作**。5 秒塞 4 个动作必崩。
- 单镜时长 ≤ 所选模型上限（Seedance 2.5 可 30s，多数模型 5–10s 更稳）；超过就拆镜。
- 商品在前 1 秒必须入画（带货片的硬要求，不是审美）。
- 口播台词写进 prompt 的引号里；不要让模型自由发挥。

### Step 4 生成（先试片，再放量）

```bash
python "<skill>/scripts/libtv_gen.py" \
  --prompt-file "./work/shot01.txt" \
  --image "./assets/white.jpg" --image "./assets/scene.jpg" \
  --model "Seedance 2.5" --ratio 9:16 --duration 5 --resolution 720p --sound on \
  --canvas "WB-<项目名>" --name shot01 --out "./work/clips"
```

- 第一次只跑 **1 镜**，让用户看人脸、商品形状、文字有没有崩。
- 通过后再跑其余镜；同一角色/商品跨镜时，**每镜都带同一组参考图**。
- 想看参数不花钱：加 `--dry-run`，只建画布和节点、不上生成。
- 生成会阻塞到终态，可能 1–5 分钟：用后台任务跑，不要在前台死等。
- 便宜试片：`Seedance 2.5（样片模式）` 出 480P，满意后 `libtv video final` 转 1080P 正片。

### Step 5 拼接与收尾

```bash
python "<skill>/scripts/assemble_clips.py" "./work/clips" --out "./out/final.mp4" --size 1080x1920
```

要配音/字幕/花字时，把成片交给 `ffmpeg-auto-assemble` 或 `subtitles-and-text-effects`；要更清晰用 `libtv video hd`。

### Step 6 验收（交付前自查）

- [ ] 前 1 秒有钩子，商品已入画
- [ ] 没有崩脸、多手指、商品变形、乱码文字
- [ ] 口播与字幕一致，没有编造的销量/功效
- [ ] 画幅、帧率、响度统一（-14 LUFS 左右）
- [ ] 成片 + 分镜表 + prompt 存档一起交付

## 4. 链路 B：商品图 → 视频

没有参考视频时，用固定结构，别每次现编：

1. **体检素材**：主图是否白底、有无多角度、分辨率是否 ≥1000px。缺场景图就用 LibTV 图片模型补（保持商品形状）。
2. **选结构**（三选一，见 `references/prompt-recipes.md`）：
   - `UGC 口播`：真人手持讲痛点 → 演示 → CTA（转化最好，最依赖人脸一致性）
   - `静物演示`：无真人，特写+倒/拧/擦等动作（最稳，适合食品、家居、清洁）
   - `对比测评`：前后对比 / 旧方案失败（需要两个画面，分两镜生成）
3. **写 4–6 镜**，先跑第 1 镜试片。
4. 通过后批量，再拼接。

只有一张图也能跑：单图 + 运动提示词（推、拉、环绕、手入画），但**不要**让模型「想象商品背面」——它会改结构。

## 5. 链路 C：编辑、续写、超分

| 需求 | 做法 |
|---|---|
| 把 A 换成 B、去掉路人、换背景 | 用编辑模型（Kling O3 / Wan 2.7）建视频节点，原片作为上游节点，prompt 写「把 X 换成 Y」 |
| 接着往下演 | 支持 `supportVideoContinuation` 的模型（Seedance 2.5 / Wan 3.0）续写；参考视频时长计入计费 |
| 480P 样片转 1080P | `libtv video final -n <样片节点> -p <画布UUID>`（样片 7 天有效） |
| 成片超分 | `libtv video hd -n <视频节点> -p <画布UUID>` |

## 6. 提示词写法（最重要的一段）

单镜公式，按顺序写满，缺项就会被模型自由发挥：

```
主体 + 动作 + 镜头（景别/机位/运动）+ 光线 + 材质与风格 + 声音
```

示例（静物演示，5s）：

```
白色哑光保温杯放在浅木色台面，一只手从右侧入画拧开杯盖，杯口冒出冷气；
近景，微微俯拍，镜头缓慢推近；清晨窗边侧逆光，冷调；
真实商业广告质感，浅景深，杯身无水渍；
只有环境音与拧盖声，无口播。
```

硬规则：
- **一镜一动作**，动作写「谁、用哪只手、从哪入画、做什么、结果」。
- 有口播就把台词放引号里，并写明语气/语速；不需要口播就写「无口播」。
- 画幅写在 prompt 里也写在参数里（`--ratio`），两边一致。
- 每次改一个变量（模型/时长/参考图），否则不知道是哪一项起的作用。
- 禁用词：明星同款、第一、最、治疗、100% 等无法证明或违规表述。

完整配方（UGC / 静物 / 对比 / OOTD / 开箱）见 `references/prompt-recipes.md`。

## 7. 模型路由（记不住就查表）

| 场景 | 首选 | 备选 |
|---|---|---|
| 试片（省钱） | Seedance 2.5（样片模式） | H3-Highspeed |
| 成片（质量优先） | Seedance 2.5 | Kling 4.0 / Wan 3.0 |
| 多镜头叙事 | Kling 4.0 / Kling O3 | Seedance 2.5 |
| 商品细节 + 文档/网页参考 | Wan 3.0 | Wan 3.0 Prime |
| 数字人口播 | OmniHuman 1.5 | Minimax H3 |
| 快速迭代 | Wan 3.0 Prime / H3-Highspeed | Seedance 2.5 Flash |
| 商品图生图 | Seedream 5.5 / Lib Image 2.6 Pro | Kling Image 4.0 |

细节、时长/分辨率上限、计费口径见 `references/model-routing.md`。**模型名要和 `libtv model search` 完全一致**（如 `Seedance 2.5`），脚本会校验。

## 8. 交付模板

```markdown
## 成片
- 文件：out/final.mp4（1080×1920，18s）
- 画布：https://www.liblib.tv/canvas?projectId=…（可二次编辑）

## 分镜表
| # | 时间 | 画面 | 口播 | 模型 | 状态 |

## 复现
- 每镜 prompt：work/prompts/shot01.txt …
- 生成命令：work/run.sh（或本文件「Step 4」命令）
```

## 9. WorkBuddy 运行约定

- **长任务放后台**：`libtv_gen.py` 会阻塞到生成结束（1–5 分钟，排队更久）。用后台任务跑，再用输出取结果；不要在前台死等，也不要重复提交。
- **看画面用 ViewImage**：`shots.json` 里的关键帧、生成后的首帧，都要真的看，不要凭 prompt 猜。
- **听口播用 AudioTranscribe**：`analyze_ref.py` 已经把音轨抽成 16k 单声道 mp3。
- **交付用 present_files**：成片 `final.mp4`、分镜表、prompt 存档一起给；预览优先给成片。
- **路径**：一律绝对路径；中文路径和空格都没问题（脚本用 argv 传参，不过 shell）。
- **目录**：素材放用户工作目录，不要写进 `.workbuddy/`；画布节点名由脚本自动生成，不用手管。
- **不要替用户点发布**：成片交付即止，上传/发布由用户决定。

## 10. 失败处理

| 现象 | 原因 | 动作 |
|---|---|---|
| `10001 用户未授权` / `401 未登录` | token 过期 | 重新 `libtv login`，别重试生成 |
| `水印断言失败` | 会员态与 `--watermark` 不符 | 脚本会自动改 `--watermark true`；仍失败就查会员状态 |
| 模型名报错 | 传了 modelKey 或旧名 | `libtv model search -t video`，用 `modelName` |
| 参数被拒 | 该模型不支持此比例/时长/分辨率 | `libtv model "<模型名>"` 看 schema，换参数 |
| 排队久 / 超时 | 高峰期 | 后台任务 + `libtv node list` 查状态，别重复提交 |
| 崩脸 / 商品变形 | 参考图不足或动作太大 | 加正面清晰图、减动作、换 Kling 4.0 |
| 画面出现乱码文字 | 模型生成文字能力弱 | prompt 明确「无文字、无字幕」，文字后期加 |

## 11. 合规

- 只复刻**结构**，不搬运原片画面/配乐/台词；不复刻他人肖像与品牌标识。
- 商品功效、数据、认证只用用户提供的证明材料。
- 生成内容如涉及真人形象，需用户确认已获得授权。
- 平台要求的 AI 生成标识（AIGC 标签）在发布环节加上。
