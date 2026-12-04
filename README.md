# 抖音王者荣耀「暃」皮肤直播监控

监控最多 10 个抖音直播间，在 5v5 加载画面出现以下 4 款暃皮肤时报警：

| 皮肤 | 内部名 |
|---|---|
| 碧珀绯影 | `bipo_feiyin` |
| 星界游侠 | `xingjie_youxia` |
| 埋骨钱 | `maigu_qian` |
| 朽木白哉 | `xiujie_baizai` |

己方、敌方都报警。当前版本只识别标准 5v5 的 5×2 加载卡片，不识别 1v1/3v3、竖屏或小窗多路画面。

## 可视化界面（推荐）

双击 `启动界面.bat`，或者：

```powershell
.\.venv\Scripts\python.exe app.py
```

浏览器会自动打开 `http://127.0.0.1:8765`（端口被占用时自动顺延）。

界面功能：

- 每个直播间的状态、门控分、最佳匹配、inliers、最近命中；
- 点「进入直播间 ↗」直接打开抖音直播间；
- 直接增删改房间配置，保存后自动重启监控；
- 「验证码 / 刷新 Cookie」：在界面里拖动抖音滑块，完成验证后自动保存 Cookie 并重启监控；
- 最近命中缩略图、运行日志、启动/停止按钮；
- 断流/验证码会主动弹 Windows Toast，并在界面顶部显示黄色横幅，不用等发现不报警。
- 界面使用 **Tabler + Chart.js**，支持暗/亮主题切换；前端资源已放在 `static/vendor/`，离线可用。

验证码页面由 Playwright 驱动真实 Chrome：界面里显示实时截图，鼠标拖动会转发到浏览器；也可以直接在弹出的 Chrome 窗口里完成。

`启动界面.bat` 默认不自动拉流：先点「验证码 / 刷新 Cookie」过验证，再点「启动监控」。直接运行 `app.py` 时默认会自动启动监控。

## 快速开始

```powershell
cd <项目目录>
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 首次使用：复制一份房间配置
copy config\rooms.example.json config\rooms.json

# 先检查房间是否在线
.\.venv\Scripts\python.exe scripts\run_monitor.py --check

# 可视化界面
.\.venv\Scripts\python.exe app.py

# 或者命令行（托盘 + 声音）
.\.venv\Scripts\python.exe scripts\run_monitor.py
```

也可以直接双击 `启动界面.bat`；命令行监控用 `启动监控.bat`，检查房间用 `检查房间.bat`。

无托盘、控制台调试：

```powershell
.\.venv\Scripts\python.exe scripts\run_monitor.py --no-tray --no-sound --minutes 5 --status-interval 30
```

`--minutes 0`（默认）表示一直运行。排查误检时加 `--save-gate`，门控通过的帧会存到 `outputs/gate/`。

第一次部署建议先测通知和声音：

```powershell
.\.venv\Scripts\python.exe scripts\run_monitor.py --test-alert
```

## 房间配置

可以在可视化界面里直接编辑，也可以编辑 `config/rooms.json`（首次从 `config/rooms.example.json` 复制）：

```json
{
  "rooms": [
    { "name": "小国暃", "url": "https://live.douyin.com/862492571987", "enabled": true },
    { "name": "另一个房间", "url": "https://live.douyin.com/123456789", "enabled": false }
  ]
}
```

- `url` 也可以直接填房间号。
- `enabled: false` 的房间会被跳过。
- 最多 10 个启用房间；重复房间号会自动跳过。
- 改完配置后需要重启监控进程。

## 运行方式

每个房间一个线程：

1. 抓取直播间网页，解析带签名的 FLV 地址。
2. ffmpeg 解码，输出 1 fps、1280×720 的 BGR 帧。
3. 检测 5×2 卡片网格 → 卡片边框门控 → 绿色游戏画面过滤。
4. 门控通过后，对 10 张卡做 SIFT 匹配，连续 2 帧命中同一张卡才报警。
5. 如果 5×2 加载界面连续 3 帧门控通过但没检测到暃，也会进入冷却（只记日志、不报警），不再继续 1 fps 看完整局。
6. 报警后立刻关闭该房间的流，保存告警图，弹托盘通知并播放提示音。
7. 冷却期每 50 秒抓 1 帧，用「绿色 / 钱袋 / 右上角时间+FPS」三信号判断是否还在游戏内；连续 2 次三信号都为假才恢复 1 fps，避免死亡/商店/战绩面板造成误恢复。

连接或重连后，先跑一次三信号判断：**在游戏内就直接进入 50 秒冷却**，不再用 1 fps 看整局；不在游戏内才保持 1 fps 等 5×2 加载画面。

网格检测同时返回拟合的 16:9 游戏区域 `GridDetection.game_rect`（优先用下排卡片拟合），之后做游戏内检测可以直接复用；当前报警只用 10 张卡的裁剪。

托盘菜单可以打开告警目录、打开配置、退出。托盘气泡被系统屏蔽时，会自动改用 Windows Toast；声音使用 `winsound`。

## 输出

- 告警图：`outputs/alerts/时间_房间_皮肤_inliers.jpg`，红框标出命中的卡片。
- 命中记录：`outputs/alerts/hits.jsonl`，每行一个 JSON（房间、URL、时间、皮肤、卡位、inliers、截图路径）。
- 控制台会打印 `loading grid`、`HIT`、`cooldown`、`watching` 等状态。
- 每个房间的 `requests.Session` 会复用 Cookie，减少重复抓页触发的风控。

## 阈值与调参

| 参数 | 位置 | 默认 | 说明 |
|---|---|---|---|
| `BORDER_GATE` | `src/gate.py` | 70 | 卡片左右边框 Sobel 中位数；低于 70 直接跳过 SIFT |
| `MAX_GREEN` | `src/gate.py` | 0.08 | 绿色占比超过则视为游戏内 |
| `min_inliers` | `src/pipeline.py` | 30 | SIFT 内点数下限 |
| `min_margin` | `src/pipeline.py` | 3.0 | 正确皮肤需≥第二名的 3 倍 |
| `confirm_frames` | `src/pipeline.py` | 2 | 连续确认帧数 |
| `BAG_THRESHOLD` | `src/phase.py` | 0.60 | 钱袋边缘模板命中阈值（左侧或右上角） |
| `HUD_THRESHOLD` | `src/phase.py` | 0.55 | 右上角时间+FPS 模板命中阈值 |
| 冷却探针尺寸 | `src/monitor.py` | 1280×720 | 保证右上角小字有钱袋/文字足够像素 |
| 低信号确认 | `src/monitor.py` | 2 | 连续 2 次三信号全假才恢复 1 fps |
| `--recheck` | `scripts/run_monitor.py` | 50 | 冷却期检查间隔（秒） |

门控 70 是实流调过的：英雄选择/阵容确认页的大立绘能到 52–57 分，含暃加载画面最低 78 分，真实直播命中帧 91–180 分。

真实流漏报时，优先按这个顺序调：

1. 用 `--quality FULL_HD1` 换 1080p 源。
2. 把 `min_inliers` 降到 20（先确认非暃加载画面仍不误报）。
3. 检查主播贴片是否遮住了卡片；遮住时任何视觉方案都没法恢复。

## 性能与 10 房间

- HD1 是 1280×720 / 6 Mbps，单房间 ffmpeg 限制 2 线程。
- 检测：网格约 50–70 ms，门控 1–14 ms，10 卡 SIFT 约 0.7–0.9 s（仅门控通过时执行）。
- 默认 `--workers 4`，最多 4 个房间同时做 SIFT；其余房间等待，但读取线程只保留最新帧，不会积压旧帧。
- 解码实测（60 s 的 720p60 6 Mbps 直播片段，`scripts/bench_decode.py`）：

  | 并发流 | 墙钟 | 总 CPU | 平均每流 |
  |---:|---:|---:|---:|
  | 1 | 10.2 s | 2.9 s | 0.29 核 |
  | 4 | 10.1 s | 8.7 s | 0.22 核 |
  | 10 | 10.2 s | 41.9 s | 0.42 核 |

  10 路解码约 4.1 核；加上每房间 1 fps 的网格/门控约 0.5 核，稳态约 4.6–5 核。i7-10870H（8 核 16 线程）可跑，SIFT 突发由 `--workers 4` 限流。
- **尚未做 10 路真实流同时加载的端到端压测**；以上是解码 + 单帧检测的实测/估算。如果 CPU 吃紧，先降低 `--workers` 到 3，或只监控重点房间。
- 如果 10 路同时加载时仍要求严格每房间 1 fps，8 核 CPU 会比较紧；这时才考虑单类 YOLO 卡片检测器。皮肤分类仍建议保留 SIFT，不需要为精度训练 YOLO。

## 游戏内判断（冷却探针）

命中后停流，每 50 秒用 SD1 临时流只读 1 帧（1280×720，只解关键帧），然后立即关流。判断是否还在游戏内用三个信号 OR：

```text
in_game = 绿色占比 > 0.08
          OR 钱袋模板命中（左侧 or 右上角）
          OR 右上角时间+FPS 模板命中
```

- 绿色：地图主体是绿色；商店/战绩/紫色基地会失效。
- 钱袋：不同主播可能在左侧或右上角，两个 ROI 都搜；多尺度边缘模板。
- 右上角时间+FPS：目前最稳，死亡/商店/战绩面板都还在；直播顶部横幅不影响（只要 ROI 在游戏画面内）。
- 只有连续 2 次探针三个信号全假，才恢复 1 fps；单次死亡/切屏不会提前恢复。
- 加载阶段门控 >=70 时才保存 `game_rect`；游戏内的假网格 `game_rect` 不会覆盖它。
- 模板在 `data/templates/`，每个房间的 `PhaseDetector` 会记住首次命中的尺度和位置。

状态表的「最佳候选」只是 SIFT 最高分：`inliers < 30` 时会标「候选」，不会报警。22:43 斌斌的 `gate=82.3, inliers=8` 是一个真实的 5×2 加载页（没有暃），按新逻辑进入了冷却，不是误报。

## 验证结果

截图集（去重 165 张）：

- 5×2 网格召回 58/58 = 100%。
- 非加载画面 0/107 报警。
- 非暃加载画面 0/28 报警。
- 含暃加载画面 30/30 报警。
- 4 张人工确认帧的卡号 + 皮肤 4/4 正确。

截图集里的 BP 页与实流中的英雄选择大立绘页不是同一种画面：后者在旧阈值 48 下误报过 2 次（52–57 分），阈值 70 后已过滤；30 张含暃加载画面最低 78 分，仍全部保留。

真实抖音流（2026-12-02，房间 `862492571987`）：

- 05:40 捕获真实加载画面，碧珀绯影，下排第 2 张，283 inliers（1080p）；
- 05:56 第二局再次命中碧珀绯影，上排第 2 张，148 inliers（720p HD1），生产脚本命中后正常进入冷却；
- 06:12 比赛结束恢复 1 fps，06:13 下一局加载画面再次命中碧珀绯影（上排第 2 张，148 inliers），完整验证了「命中 → 停流 → 50 s 检查 → 恢复」状态机；
- 06:29/06:30 在英雄选择/阵容确认页出现两次误报：中央大立绘 + 左右各 5 个人头像让门控拿到 52–57 分，埋骨钱立绘匹配到 58/76 inliers。已把 `BORDER_GATE` 从 48 提到 70；真实暃加载帧门控 91–180，仍全部保留；
- 门控 70 复测：06:29 误报帧 57.4 不报警，06:31 真加载帧 149.2 仍命中埋骨钱 169 inliers；
- 06:48 修复后 25 分钟验证再次命中埋骨钱（上排第 2 张，139 inliers，门控 92.4）；期间没有再出现选择页误报；
- 同一帧 720p 复测 154 inliers，阈值余量充足；
- 游戏内帧中心区域绿色占比 0.3–0.6，加载帧 0.003–0.030，绿色过滤有效；
- 告警图：`outputs/live_monitor2/ALERT_0290_bipo_feiyin_283.jpg`、`outputs/alerts/20261202_055646_room_bipo_feiyin_148.jpg`、`outputs/alerts/20261202_061328_room_bipo_feiyin_148.jpg`、`outputs/alerts/20261202_064811_小国暃_maigu_qian_139.jpg`（早期验证进程的房间名占位为 `room`；新版本会保留中文房间名）。

完整指标见 `outputs/opencv_eval.md`。

## 已知限制

- 抖音没有公开 API，网页结构和签名策略可能变化；解析失败时 `--check` 会显示 OFFLINE。
- 只支持标准 5v5 的 5×2 加载网格；其他模式、竖屏、多路小窗不保证。
- 主播贴片/摄像头/广告遮住卡片时可能漏报。
- 加载画面必须持续至少约 2 秒（2 帧确认）；极短的加载可能错过。
- 不区分己方/敌方；当前按需求双方都报。
- 截图集里同一加载画面可能有近似重复，30/30 是文件级统计，不是独立场景数。
- 旧 `_说明.txt` / `_索引.csv` 的标签不是真值；例如 `LD-NEG-01` 实际含敌方暃，按新目标属于真阳性。

## 故障排查

| 现象 | 处理 |
|---|---|
| `--check` 显示 OFFLINE | 主播下播、房间号错误，或抖音返回了验证页 |
| 有日志但托盘没气泡 | 检查 Windows 通知设置 / 专注助手；`--no-tray` 会走 Toast |
| 没有声音 | 检查系统音量；提示音是 `winsound.Beep`，不依赖媒体播放器 |
| 一直不报警 | 先看日志是否出现 `loading grid`；没有则是网格/门控问题，有则是 `inliers` 不够 |
| 中文路径读写失败 | 代码已用 `src/io_utils.py`；自己写脚本时不要直接用 `cv2.imread` |
| ffmpeg 找不到 | `imageio-ffmpeg` 自带 ffmpeg，重新安装 requirements 即可 |

## 测试

```powershell
.\.venv\Scripts\python.exe scripts\test_pipeline.py
.\.venv\Scripts\python.exe scripts\test_monitor.py
```

`test_monitor.py` 用真实加载帧和游戏内帧模拟「命中 → 冷却 → 比赛结束 → 下一次命中」，不需要联网。
