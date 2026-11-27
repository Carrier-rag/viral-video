# LibTV CLI 速查（v1.2）

生成链路的唯一权威是 `libtv -h` / `libtv <子命令> -h` / `libtv model "<模型名>"`。本文是常用部分的浓缩版。

## 1. 登录与状态

```bash
libtv status                     # 登录态、当前账户/团队、当前目录绑定的画布
libtv login web                  # 浏览器回调，把 token 写进 ~/.libtv/credentials.json
libtv login phone -p -m 138xxxx  # 发验证码
libtv login phone -c 123456      # 完成登录
libtv account list               # 个人 / 团队账户
libtv account use <id|名称>       # 切换生效账户（团队没权限时切个人）
```

**识别登录问题**：`API 业务失败 [10001]: 用户未授权` 或 `401 未登录` → 重新登录，不要重试生成。

⚠️ `libtv project list` 在未授权时会**静默返回空列表**（`total: 0`，退出码 0），不能拿它判断登录。
`libtv workspace list --team-id 0` 会把 10001 打出来，才是有效探针（`scripts/libtv_doctor.py` 用的就是它）。

## 2. 画布（project）

```bash
libtv project create "<画布名>" [-d 简介] [--team-id 0]
libtv project list --name "<关键字>" -s 20
libtv project use <uuid>          # 把当前目录绑定到画布（写 .libtv/project.json）
libtv project unuse
```

画布 = canvas，节点都挂在画布上；`libtv_gen.py` 会按名字复用同名画布，所有命令显式带 `-p <uuid>`，不依赖当前目录绑定。
脚本默认**不写** `.libtv/project.json`；想让后续命令省掉 `-p`，生成时加 `--bind`。

## 3. 上传素材

```bash
libtv upload <节点名> --resource "<本地路径>" [-t image|video|audio] -p <uuid>
```

- 类型可省略，按扩展名推断。
- 上传后是一个**资源节点**，用节点名把它接到生成节点上。

## 4. 建节点 / 生成

```bash
libtv node create <节点名> -t video -p <uuid> \
  --prompt "提示词" \
  -s model="Seedance 2.5" -s ratio=9:16 -s duration=5 -s resolution=720p -s enableSound=on \
  --left <参考图节点> [--left-add <第二张参考图>] \
  -r
```

- `-t`：`video` / `image` / `text` / `audio` / `script` / `group` / `video-clip`。
- `-s`：生成参数，键来自 `libtv model "<模型名>"` 的 `schema.properties`。`model` 只认 **modelName**（如 `Seedance 2.5`），传 modelKey 会报错。
- `--prompt`：提示词；用 Python `subprocess` 以 argv 传，不要过 shell，避免引号/中文被吞。
- `--left` / `--left-add`：上游节点（图片=参考图/首帧，视频=参考视频，音频=参考音频）。第一张用 `--left`，其余 `--left-add`。
- `-r`：主流程成功后触发生成，**阻塞到终态**再退出并打印 JSON。不要自己加轮询；长任务放后台跑。
- 已有节点改参数：`libtv node <节点名> --prompt "…" -s duration=8`，再 `libtv node <节点名> -r`。
- 查看：`libtv node list -p <uuid>`；删除：`libtv node delete <节点名>`。

### 常用参数

| 键 | 取值 | 说明 |
|---|---|---|
| `model` | `Seedance 2.5` / `Kling 4.0` / `Wan 3.0` … | 必须 modelName |
| `ratio` | `9:16` `16:9` `1:1` `4:3` `3:4` `21:9` `adaptive` | 以模型 schema 为准 |
| `duration` | 数字（秒） | 上限各模型不同：Seedance 2.5 到 30s，多数 5–10s |
| `resolution` | `480p` `720p` `1080p` `4k`（部分 `768P`/`2K`） | 不传用模型默认 |
| `enableSound` | `on` / `off` | 音画同步模型才有 |
| `count` | `1` `2` `4` | 一次出几条，费用翻倍 |

**首尾帧**没有独立参数：把两张图都接到视频节点（`--left` + `--left-add`），顺序即首帧/尾帧；模型是否支持看 `libtv model "<名>"` 的 schema 与画布上的实际表现。

## 5. 下载

```bash
libtv download -n <节点名> -o "<目录>" --watermark false -p <uuid>
```

- `--watermark` **必填**，是「本次下载物是否带社区水印」的断言：会员传 `false`，非会员传 `true`；与服务端会员态不一致会直接报错。
- 图片/视频/音频单节点存成文件；分组/多文件会打 ZIP。
- `libtv_gen.py` 先试 `false`，失败自动改 `true`。

## 6. 后期

```bash
libtv video hd list                                   # 可用超分模型
libtv video hd -n <视频节点> -p <uuid> [--model <名>]
libtv video final -n <样片节点> -p <uuid>              # Seedance 2.5 样片(480P) -> 1080P 正片，7 天有效
```

## 7. 模型检索

```bash
libtv model search -t video        # 所有视频模型（modelName / modelKey / 是否 VIP / 预计耗时）
libtv model search -t image
libtv model "<模型名>"              # 完整 tool_spec：比例、时长、分辨率、音频、参考素材上限
```

## 8. 常见错误

| 报错 | 含义 | 处理 |
|---|---|---|
| `[10001] 用户未授权` | 登录过期或该空间无权限 | 重新登录；仍报就 `libtv account use` 切个人 |
| `[401] 未登录` | token 不被该接口接受 | 重新登录 |
| `水印断言失败` | `--watermark` 与会员态不符 | 换另一个值 |
| `模型不存在` / 参数被拒 | 名字或参数不被该模型支持 | `libtv model "<名>"` 看 schema |
| 画布不存在 | `-p` 传错或没权限 | `libtv project list` 找正确 uuid |
| 生成长时间无响应 | 排队/高峰期 | 后台跑；`libtv node list` 查状态，别重复提交 |

## 9. 备用链路：OpenAPI 会话（没有 CLI 时）

官方 `libtv-skills` 仓库走的是 agent-im 会话接口，适合「一句话生成」，但不能指定模型参数。

- Base：`https://im.liblib.tv`
- 鉴权：`Authorization: Bearer $LIBTV_ACCESS_KEY`
- `POST /openapi/session` `{sessionId?, message}` → `{sessionId, projectUuid}`
- `GET /openapi/session/:sessionId?afterSeq=N` → 消息列表
- `POST /openapi/file/upload` multipart `file` → OSS URL
- `POST /openapi/session/change-project` → 新项目 uuid

用法：先 `upload` 拿 URL，把 URL 和中文指令一起放进 `message`，轮询 `GET` 直到出现视频 URL，再下载。
优点：不需要本地 CLI；缺点：模型/比例/时长由后端 Agent 决定，不适合精确分镜。

参考实现：`github.com/libtv-labs/libtv-skills`（`skills/libtv-skill/scripts/*.py`，纯标准库）。
