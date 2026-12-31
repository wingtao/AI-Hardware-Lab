# 随身视觉 AI 助手 · 进度

**当前阶段：Android 0.11 与东京服务已接入 Hermes、DeepSeek Flash 图文决策和百炼实时语音。直接对话，权限一次设置、可撤销。自述记忆与自主建议已有[合成媒体及真实接口记录](voice-0.11.md)，实物待验证。** [需求](../requirements/README.md) · [联调手册](../technical/setup.md) · [十轮换卡验收表](acceptance.csv)

| 模块 | 有证据的进展 | 还缺什么 |
| --- | --- | --- |
| ESP32-S3-CAM + OV5640 | 实物丝印 V1.5，卖家标注 N16R8。自检确认 OV5640、内存和 JPEG 正常，[连续流固件](../technical/setup.md#mac-v15)已编译 | 热点下持续预览、断流处理和图像质量 |
| Android | 0.11 以 AI 对话为日常入口，设置可管理授权和记忆，保留热点、TTS 和播放回执 | 重开免输、反复停止、回声和耳机路由仍待逐项确认 |
| 网关 | 本地 Kotlin 客户端与 Python 网关回声联调通过。北京专属业务空间已接通。Qwen 对蓝色测试图正确回答并返回语音 | 真机打断、实景问答同步、耳机首音延迟和账单 |
| 服务器 | 东京轻量实例已完成隔离部署、[TAT 发布](../technical/tencent.md)、DNS 切换和 TLS 验证，合成媒体已通过 WSS，助理重启后保留更正及删除结果 | 整机重启和移动网络恢复 |
| 个人助理 | [语音助理](../technical/voice.md)已在东京运行，开放目标委托、多主题记忆、场景建议可用 | 真机 TTS、回执、误报与延迟，后续扩展任务和记忆范围 |
| 产品体验 | 有验收标准和空表 | 换卡 10 轮，连续运行 30 分钟。锁屏和外壳推迟 |

## 下一步

覆盖安装 Android 0.11，先在手机验证语音和耳机，再用开发板实测。重点记录普通问答是否误触发、主动建议是否有用、语音打断、热点断线和重新连接、半小时的发热与费用。用无隐私的示例验收。

## 记录

- 2026-12-31 · 0.10 至 0.11 将调试面板收进设置，授权后由自然语音直接管理任务和记忆。切换独立的 DeepSeek Flash，保留 Qwen 实时服务和 0.9 回滚入口。新增关键帧建议、倒排索引、跨会话查询、冷却去重和权限撤回。119 项自动化测试通过。东京真实接口五组模拟联调通过，三次换图至提醒分别用时 4.98、4.97 和 3.25 秒。核查两份服务配置权限和运行时注入结果，详见[东京验收、问题及限制](voice-0.11.md)。实机与实际账单待核对。

- 2026-12-31 · 0.9 部署东京。保留原网关和 0.8 回滚版本，授权后使用百炼最终用户转写、异步提炼、按设备隔离的 SQLite 及官方 Hermes MemoryStore。自述内容不再限于猫狗。APK 签名与 0.8 相同。91 项测试通过，另有[真实 API 和重启记录](memory-0.9.md)。仅模拟设备，待验收实际耳机、噪声、耗电和费用。

- 2026-12-31 · 0.8 双通路进入东京实测。当前环境未挂载交接压缩包，基于官方 Hermes AIAgent、MCP 和 MemoryStore 直接集成。现有百炼配置下 qwen-vl-plus 与 qwen3-vl-flash 返回 model_not_found，改用实测可用的 qwen3.5-flash。助理使用专属本机服务及现有 443 入口，原网关保持运行。19 项助理、10 项网关、31 项 Kotlin 测试通过，APK 签名与 0.7 相同。详见[验收证据](hermes-0.8.md)及[回滚步骤](../technical/personal-agent-hermes.md#部署和回滚)。实机摄像头、播放完成和实际耳机体验未验证。

- 2026-12-31 · 确认长期目标 C「个人助理型」。保存当前基线，包含 Android 0.7、GOOUUU V1.5 固件及配网工具、东京网关和 Agent 提案。基础链路由用户确认，主动观察、任务管理、个性化记忆尚未开发。复测通过网关 10 项、Android 30 项（含本地回声）、部署 11 项及安装器 3 项，APK 构建通过。只读核对东京私有配置文件权限、网关运行时变量存在性和本机健康检查，详见[凭据管理](../technical/tencent.md#凭据放在哪里)。扩充忽略规则并检查待推送历史中的凭据风险。未更换密钥或重新部署。

- 2026-12-31 · 用户反馈基本链路已通，交代“看到灯提醒我”后无主动提醒，记忆不足。用模拟客户端和 Qwen 适配器复测 Session，四帧中只有第一和第四帧伴随说话事件，模型端仅收到这两帧，中间的灯未送达。此项验证的是网关转发逻辑，未测真实识别。已更新需求及架构提案，未修改应用、固件或线上服务。观察任务、模型选型、费用及实物验收待开展。

- 2026-12-31 · 反馈重开 App 要反复填写 IP。Android 0.7 仅在首帧成功后记住来源、最近三个局域网 IP 和各自的热点兼容设置，可手动选择或清除。新分配的 IP 仍需输入一次。运行 `python3 -m unittest -v` 和 `gradle --offline -PvisionCloud=true testDebugUnitTest assembleDebug --rerun-tasks`，10 项 Python 和 30 项 Kotlin 测试通过，覆盖恢复、去重、切换手机后摄和非法记录。apksigner 验证 APK 与 0.5、0.6 签名一致。尚未在真机验证退出重开、记录清除和热点连续预览。

- 2026-12-31 · 实物反馈已连上安卓热点，App 仅预览短暂出现画面后停止，同机浏览器刷新 /capture 三次均有新图。尚不能确定中断原因。Android 0.6 新增可选低频单帧模式，外接仅预览断图时清除旧图并重试，约 8 秒仍无新画面才停止，收音模式仍为 3 秒。运行 `python3 -m unittest -v` 和 `gradle --offline -PvisionCloud=true testDebugUnitTest assembleDebug --rerun-tasks`，10 项 Python 和 26 项 Kotlin 测试通过，含本机网关回声、模拟板首图后多次 503 恢复、连续流停滞回退、取消重试及兼容模式。用 apksigner 核对 APK 与 0.5 签名相同，aapt2 确认默认网关。待真机验证稳定性。

- 2026-12-31 · 用户确认使用安卓手机开热点，发送配置后约 25 秒内手机始终显示 0 台。尚无证据确认具体失败原因。补充 Mac 对照步骤，待核对接入情况和频段。未进入 App 取图或网关测试。

- 2026-12-31 · 用户截图显示 OV5640、内存自检通过、JPEG 正常和连接超时。核对 V1.5 的 `poll` 和 `online`，约 25 秒未联网触发通用超时，不能据此判定密码错误。两个版本的 Mac 工具均已用 Playwright 模拟串口验证超时后可原页重新输入密码、发送并显示新 IP。实际热点连接仍待确认。

- 2026-12-31 · 确定先用运行 Vision 的安卓手机开热点。核对固件配网与保存逻辑，用 Playwright 模拟串口测试单帧版和连续流版 Mac 工具，均能从已有 IP 重新发起配网、清除旧地址并显示新地址。未实测热点访问、蜂窝网络问答或断电重连。

- 2026-12-31 · 用户反馈画面约 9 帧/秒，未区分单帧或连续流，也未分别测量预览与对话。已核对 V1.5 固件启动时读取保存的 Wi-Fi 配置并尝试连接，无需等待电脑串口。充电宝供电、重启联网与续航待实测。

- 2026-12-31 · 真机反馈外接预览明显卡顿、语音尚可。0.4 每次下载解码后额外等 500 ms，刷新上限低于 2 帧/秒。0.5 改为串行工作线程和单张待显示帧，兼容原 /capture，可自动切换 MJPEG 并回退，公网图像间隔仍至少 500 ms。未更改网关和语音协议。10 项 Python 测试、21 项 Kotlin 测试通过，含本地模拟板单帧、连续 24 帧后回退、读阻塞取消和回声。APK 签名与 0.4 一致。
- 2026-12-31 · Arduino ESP32 3.2.0 通用及 V1.5 固件编译通过，esptool 核对 V1.5 镜像校验值。主机模拟套接字验证 MJPEG 格式、节流、断连、慢读超时与帧归还。烧录工具 3 项测试及模拟串口通过，ZIP 校验正常。未连接用户硬件，10 和约 12 帧/秒为单帧和连续流各自的设计上限，未实测。

- 2026-12-31 · 用户反馈第四步连接完成。记录为安卓 App 已连接开发板，尚未单独确认动态画面来源和外接摄像头的 AI 回答。

- 2026-12-31 · 到货照片确认 GOOUUU ESP32-S3-CAM V1.5 双 USB-C。卖家提供 N16R8 规格，网盘与教程无法访问，使用两份社区资料核对 GPIO。Arduino ESP32 3.2.0 通用和专用构建均成功。CLI 缺少索引和设备发现工具，使用已有编译器，未探测实物。esptool image_info 核对启动程序和应用均为 ESP32-S3、16 MB，校验通过。
- 2026-12-31 · 生成 Mac 离线烧录包，ZIP 完整性通过。node --test test.mjs 全部 3 项通过，覆盖离线加载、目标检查、取消和写入失败。云端 Chromium 禁止直接访问 file URL，改为加载相同 HTML 内容并模拟串口，验证中文 SSID、IP 展示与断开，未观察到页面网络请求。Mac Chrome、真实 TTL、备份、写入、内存、传感器与 App 取图尚待验证。

- 2026-12-31 · Android 0.4 交付后，用户反馈“通了，可以了”，记录为手机基础联调成功。未逐项确认口令持久化、回声、停止闪退和 AI 回答质量，未进行开发板实测。

- 2026-12-31 · 0.3 真机反馈连接不再重置，重入口令丢失、停止采集闪退、回声有图像但不清楚下一步、点 AI 对话无反应。代码确认旧版不保存口令，收帧覆盖提示，单次回声后会话继续占用按钮。缺少真机崩溃堆栈，不能确认闪退根因。
- 2026-12-31 · 0.4 在 WSS 确认后加密保存配对，加入忘记口令、单次回声播完自动退出、直接切换、麦克风和播放路径、模型听到提问与回答状态。改用非阻塞音频读写，停止与读写互斥、清理分步保护。执行 `python3 -B -m unittest -v` 通过 10 项网关测试；在独立回环端口 18766 启动临时网关，`gradle --offline -PvisionCloud=true testDebugUnitTest assembleDebug --rerun-tasks` 通过 16 项 Kotlin 测试，含并发关闭、加密绑定、静音、打断、超时及 96,000 字节回声，无跳过。apksigner 和 aapt2 核对签名与 0.3 一致、版本 4 / 0.4、预设东京域名。未接安卓设备，Android Keystore、相机、物理音频和停止闪退仍待实机验收。未改线上网关。

- 2026-12-31 · 初次切换发现 A 记录末位缺失，暂停签发，用户修正后两台权威 DNS 均指向东京且无 AAAA。TTL 600 秒，验收时部分递归缓存仍返回旧地址。已启用 Caddy 并取得 Let's Encrypt 证书。云开发环境按域名访问根路径 HTTP/1.1 和 HTTP/2 均 200，/health 为 404。东京容器固定目标公网 IP 并校验证书与域名，WSS 无授权头返回 404，错误口令返回 403，有效口令连接回声和实时会话均返回 101 与 ready。合成图像获 frame:1，96,000 字节回声一致，实时会话返回 69,120 字节语音。未测手机网络与回答质量。部署工具 11 项离线测试、仓库相对链接检查通过。
- 2026-12-31 · 第二版 CAM 策略已验证，读回原预检结果，Ubuntu 24.04 x86_64、443 与 8766 空闲。创建隔离用户、Rootless Docker 及资源上限，已验证私有引擎自启、容器只读、384 MiB 限制及仅回环映射。Caddy 配置校验通过，DNS 切换前未启用。Ubuntu 提示 dbus 更新需重启，未重启主机。
- 2026-12-31 · 东京实例内网合成测试，/ws/echo 与 /ws/live 均 101 并收到 ready，回声确认 frame:1 及 96,000 字节一致，百炼北京业务空间检测到提问并返回 76,800 字节语音。未测真机或回答正确性。`python deploy/tencent_tat.py check` 和 `publish` 通过，包括 10 项本地网关测试、真实远程发布与切换后自检。

- 2026-12-31 · 关联东京部署策略后，再次预检已经获得 RunCommand 执行活动 ID，随后 DescribeInvocationTasks 被拒绝。按实例过滤的只读查询也要求东京 TAT 的 command/* 资源。已生成第二版策略，保持 RunCommand 仅指向原实例。等授权后查询已有预检结果，不重复下发。尚未安装服务或切换域名。

- 2026-12-31 · `python deploy/tencent_tat.py status` 实际确认东京目标实例助手在线。只读预检的 RunCommand 和按实例过滤的 DescribeInvocationTasks 均返回 UnauthorizedOperation，主机未执行命令。已根据返回的资源路径生成并核验独立 CAM 策略，命令执行限制到指定实例，任务查询覆盖本账号东京轻量服务器。等待关联后复测，尚未修改 DNS 或主机。预检会核对运行身份，并在 ss 查询失败时停止以免误报端口空闲。`python -B -m unittest test_tencent_tat test_publish` 通过 11 项离线检查。

- 2026-12-31 · 开发环境第 9 版两个腾讯云变量均转为 ready，未手动重启。SDK 默认 CA 校验失败，改用环境提供的信任链后已收到腾讯云的真实 API 响应。`python deploy/tencent_tat.py status` 返回 UnauthorizedOperation，缺少东京轻量实例的 DescribeAutomationAgentStatus 权限。已按响应生成单独只读策略文件，未在 CAM 中创建或关联。未下发远程命令，未变更服务器或 DNS。运行 `python -B -m unittest test_tencent_tat test_publish` 通过 10 项离线测试。下一步验证子用户策略生效情况。

- 2026-12-31 · 当前对话云环境配置从第 8 版变更至第 9 版。两个腾讯云个人变量名已绑定，新进程运行 `python deploy/tencent_tat.py status` 仍提示两项变量缺失，请求尚未发往腾讯云。调整 CLI 只列出实际缺项，不输出变量值。`python -B -m unittest test_tencent_tat test_publish` 通过 9 项离线测试，未改动服务器、CAM 或 DNS。下一步在运行环境刷新后验证实际授权。

- 2026-12-31 · 用户提供东京轻量实例资料，确认是空机。开发环境尝试 SSH 连接被拒绝，无法据此判断具体防火墙层。当前 DNS 仍解析到北京。腾讯云 TAT API 域名可达，尚无腾讯云个人凭据，未对真实实例执行命令或改动 DNS。已实现东京助手状态查询、预检、既有网关检查和按需发布。使用独立 Python 环境运行 `python -m unittest test_tencent_tat test_publish` 通过 8 项离线测试，网关 10 项通过。部署权限及东京到百炼的连通性待实测。

- 2026-12-30 · 当前云环境部署了网关与[私人手机测试页](../technical/setup.md#个人云环境的浏览器联调)。在云环境本机运行 10 项网关测试、`deploy/smoke.py` 和 `preview/smoke.py` 通过。Chromium 模拟设备验证无采集连接检查、两秒回声与停止释放设备。合成提问通过桥接到真实 Qwen，收到 65,280 字节 PCM。外部未登录访问为 401，用户反馈跳转登录页。私人入口不能直接供 APK 使用，未验证手机登录后外网端到端链路。启动脚本在独立测试端口通过，环境重启后可能需手动恢复。

- 2026-12-30 · 用户提供阿里云「查询已备案域名」结果，wingtao.com 显示「未备案」，更正早前据口头信息记录的状态。该结果明确了公网接入的前置问题，不能单独证明谁发出了 RST。本次仅更新需求、操作手册和进度，未提交备案，未改动 DNS、ECS 或 App。待核验备案主体与资源资格。

- 2026-12-30 · 手机报告 0.3 的 HTTP/1.1 与默认协议检查均在 TLS 握手时被重置，WSS 也失败。临时对照 ECS 公网 TCP 443 收发元数据，未保留原始报文或地址。北京时间 23:29:48 同一出口连续三条连接首批数据均为 517 字节，约 0.1 至 0.2 毫秒后即收到首个入向 RST，实例未发出 TLS 响应。23:29:52 同一出口的浏览器无痕访问成功。23:29:55 云开发环境通过代理复测，首批 277 字节后出现相似重置，代理返回 503。仅凭时序无法归因到具体网络设备、备案或防护策略。
- 2026-12-30 · 实例上 Caddy 为 active，通过正式域名校验证书、主机名和 HTTP/1.1 成功。`~/vision/deploy.sh check` 的健康、鉴权、帧及 PCM 回声均通过。临时观测已结束，Workbench 会话已关闭，未改服务器、证书、安全组或客户端。已准备脱敏工单草稿，未对外发送。

- 2026-12-30 · 用户关闭 VPN 和代理，用 4G/5G 刷新页面正常，随后 App 检查仍报重置。临时脱敏 Caddy 日志在这段时间仅见 23:21:02 的 200 和 90 字节响应，未见对应的 WebSocket 升级请求。日志已关闭并删除，恢复原站点配置，核对摘要、服务状态与本机 HTTPS 200。ECS 自身通过域名验证 TLS 1.2、1.3 各自协商 HTTP/1.1 和 h2 均正常。仍不能确定手机链路的重置来源。
- 2026-12-30 · Android 0.3 对预设域名先匿名验证 HTTPS 提示页，失败时增加默认协议对照，填入口令才检查 WSS。执行 `ORG_GRADLE_PROJECT_visionCloud=true GRADLE=gradle ./check.sh`，10 项 Python、9 项 Kotlin 通过，含本地回声。apksigner、aapt2 核验签名、版本和预设地址。用编译后的检查代码测试本机模拟 TLS 握手重置，阶段提示正确。云开发环境经代理的 HTTP/1.1 和 h2 均为 503，不能推断手机也收到 503。待真机复测。

- 2026-12-30 · 用户反馈安卓开启 VPN 或代理，地址正确，点回声等待几秒后失败。开发环境经代理复测 /ws/echo 和 /ws/live 均收到 503，ECS 端观察到 TCP 握手后首批数据到达，随即收到 RST。服务器内 TLS 主机名及信任链校验通过。ECS 容器使用正式域名，错误口令返回 403，正确口令收到 101 和 ready，96,000 字节回声一致。目前无法确定重置来源，也未确认手机与开发环境是否同一原因。
- 2026-12-30 · Caddy 已热加载静态根页面，实例内验证 / 返回 200，/health 与无授权 /ws/echo 仍返回 404。0.2 新增无采集的网关连接检查。运行 `ORG_GRADLE_PROJECT_visionCloud=true GRADLE=gradle ./check.sh`，10 项 Python 和 6 项 Kotlin 用例通过，aapt2 核实地址与版本，apksigner 验证签名一致。待手机对照测试。

- 2026-12-30 · Workbench 的 whoami 确认为 vision。已修正配对手册，去掉多余的 sudo。用临时目录和模拟配置验证命令只输出配对口令，未读取真实凭据。待手机回声与对话验收。

- 2026-12-30 · 用户添加 TCP 443 入站规则后，确认 Caddy 目前仅服务 Vision，重启该代理触发 TLS-ALPN-01 复验通过。Let’s Encrypt 已为 vision.wingtao.com 签发证书，首次证书有效至 2027-03-30 14:00:12 UTC。OpenSSL 使用 SNI 和主机名验证得到 TLS 1.3、Verify return code 0。Caddy 为 enabled、active，网关仍只映射到 127.0.0.1:8766。
- 2026-12-30 · 从 ECS 外的云开发环境连接公网域名。/health 与无凭据的 /ws/echo 返回 404，错误口令访问两个会话路径均为 403。正确配对后 /ws/echo 和 /ws/live 均为 101 并收到 ready。发送蓝色 JPEG 及合成提问，回声确认 frame:1，96,000 字节 PCM 逐字节相同。模型会话收到 interrupt 和 76,800 字节 PCM。本轮核验传输与语音返回，未判断回答内容或实测手机延时。

- 2026-12-30 · 两台阿里云权威 DNS 和公共递归 DNS 的 A 记录均与北京 ECS 公网 IPv4 一致，无冲突的 AAAA。核对三个 Caddy 配置文件与仓库一致后启用自启，443 已监听，8766 仍仅回环。ACME TLS-ALPN-01 连接超时，开发环境外部请求收到代理 503。UFW inactive、iptables INPUT ACCEPT。RAM 角色查询安全组详情返回 Forbidden.RAM，未改安全组，实际拦截点待核实。
- 2026-12-30 · `ORG_GRADLE_PROJECT_visionCloud=true GRADLE=gradle ./check.sh` 通过 10 项 Python 和 4 项 Kotlin 测试，包含本机 WebSocket 回声。已构建 Vision-0.1-cloud-debug.apk，通过 apksigner v2 验证。aapt2 分别核对云端版和常规版的地址资源为 wss://vision.wingtao.com 和 ws://127.0.0.1:8766。未做手机真机验收。

- 2026-12-30 · 当时按用户反馈记录为已备案或接入，后由同日查询结果更正为未备案。阿里云权威 DNS 查询 vision.wingtao.com 返回 NXDOMAIN。部署角色未获 alidns:DescribeDomainRecords 和 ecs:DescribeSecurityGroupAttribute 权限，未修改 DNS 或安全组。已安装 Caddy，校验配置通过。使用临时证书在 127.0.0.1:18443 验证 TLS 1.3。健康页和无凭据请求 404，错误口令 403，带正确口令的 echo 和 live 均 101 并收到 ready。临时入口已关闭，正式服务尚未启用。
- 2026-12-30 · 已按北京业务空间 Host 配置 Realtime，Workbench 临时加密传递百炼密钥，清除传输文件，服务端配置 0600。模型返回 session.created 和 session.updated 后，首轮真实音视频请求发现 Chelsie 不受支持。省略 voice 后，以合成语音询问蓝色 JPEG 的颜色，模型回答“这张图是蓝色的。”并返回 72,960 字节 PCM。10 项网关单测通过，修复经 deploy/publish.py 发布后，运行中的 /ws/live 收到 interrupt 和 69,120 字节 PCM。该数值是音频数据量，不代表首音延迟。尚未用手机或板卡验收。

- 2026-12-30 · 北京 ECS 部署完成。临时客户端无可关闭会话，容量恢复后复用 Workbench 通道，无需强制中断他人连接。源码包在实例上通过 SHA-256 校验，阿里云镜像预下载的 15 个 wheel 通过锁文件校验，构建约 141 MB 本机镜像。用户级 Docker 29.1.3 为 rootless，使用 systemd 和 overlay2。账号限 0.9 核、800 MiB、384 个任务，容器只读，限 384 MiB 和 96 个任务。空闲时 docker stats 单次约 43 MiB，未测并发或长时间推流。
- 2026-12-30 · 运行 `python deploy/publish.py "$INSTANCE_ID"`，vision 账号真实发布成功，远端版本指纹吻合。重复执行同样内容容器 ID 未变。重启 vision-docker.service 后同一容器恢复，`~/vision/deploy.sh check` 再次通过健康、拒绝未授权访问、合成图像帧和 96,000 字节 PCM 回声。用户服务 enabled，Linger=yes，未重启 ECS。仅监听 127.0.0.1:8766，80、443 空闲。容器与 dashscope.aliyuncs.com TLS 1.3 握手成功，/ws/live 在缺密钥时返回 no_key。未请求真实模型，未完成外网手机联调。后续配置域名和密钥后复测。

- 2026-12-30 · 用户确认 ECS 将承载多个服务。已建 vision 普通账号，启用 linger，安装 RootlessKit 等依赖并私有解包 Ubuntu 引擎。Workbench 上传通道无法连接，后续 exec 暂遇 Forbidden.ResourceSessionLimit。准备独立引擎单元、用户资源上限、签名包和哈希锁定的构建路径。开发环境运行 `python -m unittest test_gateway` 8 项和 `python -m unittest test_publish` 3 项通过。开发环境 Rootless Docker 实测回声、重复发布、依赖变化拦截、故障回退与保留当前镜像的 reload。后续远端复测结果见上。

- 2026-12-30 · 管理员补充 VisionAssumeDeploy 授权后，STS AssumeRole 成功。DescribeInstances 确认北京实例 Running、2 vCPU、2048 MiB，DescribeCloudAssistantStatus 返回在线。两次独立运行 `python3 deploy/ram_workbench.py exec`，核对目标实例，退出码均为 0。远端 whoami 返回 root，uname -m 返回 x86_64。Ubuntu 24.04.5 LTS、Python 3.12.3，根分区可用约 36 GiB，Git 与 curl 可用。未找到 Docker、Podman 或 vision 用户，TCP 8766 暂无监听。只执行了只读命令，未核验 Workbench 是否自动添加内网安全组规则。

- 2026-12-30 · 已获首次登录和 Workbench 内网规则授权。配置检查通过，STS GetCallerIdentity 确认 RAM 用户及角色所属账号匹配。官方 SDK 与 Workbench exec 均在 sts:AssumeRole 阶段返回 NoPermission。诊断为 AccountLevelIdentityBasedPolicy / ImplicitDeny。用户无权查看策略列表。请管理员检查用户的账号级授权和角色 ARN 后复测。没有登录或修改实例。

- 2026-12-30 · 用户无法使用云桌面终端。已改[配置助手第五步](../technical/ram.html)，新增个人变量方式和临时配置脚本。用模拟值运行 `python3 deploy/ram_workbench.py`，Workbench v1.0.6 能加载配置。没有实际凭证，未验证云端授权，未改变服务器。后续先检查个人变量，再确认首次登录和安全组影响。

- 2026-12-30 · 为北京单实例准备专用用户、角色信任及操作权限生成页。用 Playwright 在 Chromium 中载入模板和交付页，测试模拟 UID、实例范围、拒绝通配符、桌面与手机宽度。用隔离临时目录和虚构输入核对 CLI v1.0.6 的 RamRoleArn 配置提示。未创建云端身份或验证真实授权，待用户确认安全组影响及授权后验证远程身份和架构。

- 2026-12-30 · 更新网络后，官方安装脚本和文档均返回 HTTP 200。安装包 SHA-256 校验通过，运行 workbench version 确认 v1.0.6。北京目标实例的 workbench exec 在本地返回 code 4，缺少配置文件，未执行远程命令。已打开临时 STS 配置提示。下一步由用户在终端输入受限的临时凭证，确认首次连接的安全组影响后再试。

- 2026-12-30 · 尝试从云开发环境使用 [Workbench CLI](../technical/ecs.md)。curl 访问官方安装脚本和使用指南时，代理在建立 HTTPS 隧道时返回 403，沙箱外复测结果相同。已在环境草稿追加安装源和帮助域名，当前实例尚未应用。未执行安装、登录或远程命令。待应用后重新检查下载与授权。

- 2026-12-30 · 新增 deploy 下的离线包、更新脚本和用户定时器。本地 Rootless Docker 执行 install、sync、check，使用临时 Git 仓库验证回声、正常升级、重复同步、启动异常回滚、跳过同一失败提交及依赖变化拦截。8 项网关单测通过。访问 ECS 控制台时代理返回 403，需先通过 Workbench 核查实际系统与权限。

- 2026-12-30 · 迁移产品需求、技术和验收资料，按讨论确定 Qwen3.5 Omni Flash Realtime。完成适配、24 → 16 kHz 重采样及打断处理。产品目录运行 `GRADLE=gradle ./check.sh`，8 项 Python、4 项 Kotlin 测试通过，APK 构建成功，Docker 镜像构建及默认适配器加载通过。模型端为模拟连接，环境未配置百炼密钥。
- 2026-12-30 · 初版 `cccd8e1` 包含 Android、网关和 ESP32 固件。验证过 APK 签名、容器回声和固件编译，未做实物测量。
