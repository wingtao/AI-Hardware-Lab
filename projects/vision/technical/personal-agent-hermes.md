# 个人助理实验版 · Android 0.9

> 0.9 历史说明，现行界面和部署请查阅 [0.11 语音助理](voice.md)。

2026-12-31 已部署至东京。第一项可执行的任务为“当看到宠物后提醒我”，本轮只识别猫和狗。无须重刷开发板。[验收证据](../progress/hermes-0.8.md)区分了真实模型、模拟手机与待测的真机环节。

## 怎么用

1. 覆盖安装 0.9。先确认系统有可用的离线中文 TTS 语音、耳机已连接。选择原来的摄像头，打开「个人助理 · 实验版」，点「AI 对话」。助理开关默认关闭。
2. 在「助理已连接」且语音已就绪后，点「说任务」，看到收音提示后在 4 秒内说“当看到宠物后提醒我”。也可以点「提交」发送预填文字。普通问答默认不会建任务。以「正在留意猫或狗」为准。
3. 先对着空桌，再让猫或狗持续清晰入镜，等待耳机主动提醒。一次任务至多 5 分钟，包含离线时间。两次识别同类才触发，快速扫过可能漏掉。不适合安全预警。
4. 可查询或取消。停采、退后台和断线都会阻止继续取图。重开并进入助理后，暂停的任务必须手动恢复。已识别但未确认播放的提醒可按「恢复」核对，已开始但无法确认结束时不会自动重播。
5. 自动记忆须在连接前单独勾选。0.8 的两句偏好及原有查询、清除命令仍可用。普通语音和文字可提炼多种主题，详见[对话记忆](memory.md)。

## 两条路径

- 默认路径完全保留。没有助理标记的 `/ws/live` 和 `/ws/echo` 继续直达原网关。启用后，[Android](../android/src/main/java/lab/vision/Assistant.kt) 在现有 WSS 加入 `X-Vision-PA: 1` 和按网关隔离的随机设备标识。[Caddy](../deploy/vision.caddy) 在同一站点、同一端口将该请求交给本机 8767。它再次检查 Bearer 和设备格式，关闭自动记忆时内部连接原有的 127.0.0.1:8766/ws/live。未新增公网端口。单用户 PoC 同时只接受一个助理会话，设备标识用于分区，不能取代用户身份认证。
- [旁路服务](../personal_agent/server.py)对音频和 JPEG 二进制包沿用原协议。仅「说任务」将接下来的 4 秒已有音频转给同一百炼工作空间的 qwen3-asr-flash，并给实时模型等长静音。识别后恢复对话。任务确认、识别与决策异步处理。没有任务不调用视觉模型。只在已授权的活动期取最新 JPEG，起点间隔至少 2 秒，约最多 150 次/任务，按百炼账单计费。只向 qwen3.5-flash 发送该帧，不将画面、音频或图片链接交给 Hermes。
- [Hermes](../personal_agent/hermes_api.py) 使用 NousResearch 官方 Python AIAgent、MemoryStore、stdio MCP。文本决策为 qwen-flash。按步骤只暴露 [watch_pet 或 remind_pet](../personal_agent/mcp_tools.py)，需检查关联的实际工具结果才提交状态。匹配须在 10 秒内有两张不同时间戳的新帧连续给出相同 CAT 或 DOG。负例不唤醒 Hermes。只有用户指令或已匹配事件启动模型决策。无需额外开放 Hermes HTTP、webhook 或常驻定时调度器。官方运行时通过独立进程启动，保留隔离性，有明显冷启动开销。
- [SQLite](../personal_agent/bridge.py) 在 `~/.local/state/vision-pa/vision.sqlite` 保存每设备任务、事件、生成的短提醒和回执时间。数据库不存原始媒体。Hermes 偏好存在同目录下按设备隔离的私有配置中。任务记录现阶段无自动清理策略，适用于个人试验。服务不向 Android 返回密钥或原始模型错误。
- 控制帧使用文本前缀 `pa:` 加 JSON。请求为 command、listen、status、resume、cancel、ack 或 pause。记忆回执使用 memory 和 paused。任务状态由 idle 进入 active，断线或重启转 paused。确认目标后 matched，Hermes 成功生成提醒后 pending。只有同设备、同任务及同事件 ACK 能转 delivered。超时或取消后丢弃迟到结果。任务请求 ID 唯一，每个设备至多一条未结束任务。
- 手机先等对话播放空闲，再使用离线中文语音。播报期间上传静音，避免回声。发声前持久化 started，Android TTS 的 onDone 后才保存 done 并发 ACK。连接丢失时重新核对已完成的回执。失败、中断和 ACK 丢失均不凭发送成功标记送达。该协议相信已认证客户端的播放回执，无法证明人已听到。

## 部署和回滚

- Ubuntu 24.04 amd64，沿用 vision 用户和现有权限 0600 的 gateway.env。增加的用户服务 [vision-pa](../personal_agent/vision-pa.service) 限内存 384 MiB、CPU 55%、64 个任务。没有更换网关容器或修改其他站点。应用密钥通过本机环境文件注入，Hermes 调用所需的模型密钥通过匿名管道传入，不写入工具配置。不要直接打印环境。
- 运行时固定为 [NousResearch/hermes-agent v2026.7.20](https://github.com/NousResearch/hermes-agent/releases/tag/v2026.7.20)，对应提交 3ef6bbd201263d354fd83ec55b3c306ded2eb72a。用官方 PyPI uv 0.9.28、校验过的源码和 uv.lock 安装。仅在尚未安装的主机运行 [install-runtime.sh](../personal_agent/install-runtime.sh)。后续将审核过的 personal_agent 目录上传到独立暂存目录，执行 [release.sh](../personal_agent/release.sh)，保留 previous 路径。运行前确认无人使用助理。普通网关的 publish 不更新本组件。
- 首次接入只改 Vision 站点。管理员先备份 `/etc/caddy/sites-enabled/vision.caddy`，校验 Caddyfile，再平滑重载。当前备份为 `/etc/caddy/vision.before-pa`。勿在共享机器重启整个 Docker 或覆盖全局 Caddyfile。
- 仅回滚助理代码时，将 ~/pa/current 链接指回已验证的上一版本，同时恢复对应 service 文件，执行 `systemctl --user daemon-reload` 和 `systemctl --user restart vision-pa`。数据库与运行目录分开，回滚前备份私有状态并确认表结构兼容。
- 完全撤回时先关闭客户端助理开关。管理员确认站点未被其他人更新后恢复上述单站点备份，执行 `sudo caddy validate --config /etc/caddy/Caddyfile`，成功后执行 `sudo systemctl reload caddy`。再由 vision 运行 `systemctl --user disable --now vision-pa`。核对 8766 健康和原站点 /ws/echo、/ws/live。不要删除用户记忆或网关配置。
