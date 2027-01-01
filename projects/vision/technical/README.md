# 随身视觉 AI 助手 · 技术架构与选型

[Android 0.19](android-0.19.md)说明外接相机的首帧等待、故障分类、断图停麦和重新连接。

[Android 0.18](android-0.18.md)说明授权、旧版升级、私密问答和截图保护。

[0.18.1 查询执行结果](progress-queries.md)说明只读范围、歧义、授权和播放回执。

[0.18 语音改期和视觉执行](semantics.md)包含安全边界、手机验收、复跑与回退。

[0.17 多轮语音及离线提醒](boundaries.md)说明分项核对、校正截止时间和省流场景复检。

[安装与联调手册](setup.md) · [硬件选型](hardware.md) · [需求](../requirements/README.md) · [进度](../progress/README.md)

[0.16 手机定时提醒与响应提速](follow.md)在已有前台会话中下发私人事项，后续由 Android 本机调度。东京没有新增常驻采集、轮询任务或通知供应商。

[0.15 私人时间线](timeline.md)统一读取按设备隔离的记忆、归档纪要与已授权的委托记录，通过 Hermes 做语义筛选。Android 0.18 将前台主动建议纳入个人助理授权，仍可单独关闭。[产品对照与复用决策](benchmark-0.15.md) · [部署环境与运行时密钥](tencent.md#凭据放在哪里)

## 当前数据流

```text
手机后摄 ───────────────────────────────┐
ESP32-S3-CAM + OV5640 ─ Wi-Fi JPEG ────┤ 两选一
                                       ▼
耳机 ⇄ Android 前台应用 ⇄ WebSocket 网关 ⇄ WSS 百炼 Qwen
       取图、录放、停止     配对、重采样、抽帧     语音与视觉问答
                          └─ 授权的助理会话 → Hermes + DeepSeek Flash
                                               记忆、限时观察和主动建议
```

| 部分 | 选型与理由 |
| --- | --- |
| [板端](../firmware/vision_cam/) | Arduino ESP32 3.2.0，VGA JPEG，GET /capture 和可选 /stream。[GOOUUU V1.5](hardware.md) 支持[离线烧录与 USB 配网](setup.md#mac-v15)，其他板型保留手动配置。图传接口没有鉴权，仅限隔离局域网 |
| [手机](../android/) | Kotlin 原生界面、Camera、AudioRecord、AudioTrack、OkHttp。手机统一取图、收音、播放和处理停止。只输入网关口令 |
| [网关](../gateway/app.py) | Python 3.11/3.12、FastAPI、WebSocket。每连接独立保存最近一帧，服务端持有供应商密钥。断开即释放会话 |
| [模型适配](../gateway/providers.py) | 默认北京地域 Qwen3.5 Omni Flash Realtime。选择依据是中文交互、国内接入和官方摄像头示例，准确率、延迟与单位费用仍需对账 |

### 手机配对和采集生命周期

- 云开发环境和东京服务器各自管理变量。部署账号凭据留在部署端。服务启动时从服务账号私有的 gateway.env 读取百炼密钥和配对口令，助理另从 text.env 读取 DeepSeek 密钥。文件权限为 0600，文件内容为明文，应限制备份和读取权限。更改云开发环境不会自动更新运行中服务。轮换密钥时先更新服务器对应配置，重建或重启受影响服务并验证，再停用旧密钥。禁止将密钥打包进客户端或提交仓库。
- [配对存储](../android/src/main/java/lab/vision/Pairing.kt)只在 WSS 收到 ready 后保存一组配对。Android Keystore 生成 AES 密钥，GCM 每次使用新随机 IV，并以去掉首尾空白、末尾斜杠的网关地址作为认证附加数据。私有偏好文件保存地址、IV 和密文，禁止系统备份。输入框不回填口令，地址不匹配不读取，忘记时清除记录和密钥。本机临时 ws 口令不落盘。
- [会话](../android/src/main/java/lab/vision/MainActivity.kt)按次创建独立 Handler，切模式先停止上一会话，迟到的回调按会话丢弃。[音频](../android/src/main/java/lab/vision/Media.kt)用非阻塞读写，原生设备访问和释放互斥，单个设备清理异常不会中断后续清理。上传维持每包 40 ms，播放中断后丢弃旧队列。
- [操作提示](../android/src/main/java/lab/vision/Feedback.kt)把网关收帧计数与主提示分开。单次测试录满 96,000 字节便停麦，根据播放进度自动结束，并设置超时。对话区分模型 ready、说话检测 interrupt、收到回答音频和继续提问。本地音量指示只统计短时 PCM 峰值，不能证明模型听懂了提问。

### 会话与媒体

- [摄像头设置](../android/src/main/java/lab/vision/CameraHistory.kt)在首帧通过解码和时效检查后写入本机独立的 cameras 偏好文件。按最近使用顺序保留三个不同的私网 IPv4 和各自的兼容模式。手机后摄成功取图只切换默认来源，保留地址。重开时校验并回填，用户点击采集才发起请求。IP 可能被复用，换网后先用仅预览确认镜头。
- [Android 外接预览](../android/src/main/java/lab/vision/Board.kt)先请求 /capture。旧板在一个工作线程上串行取图和解码，相邻请求起点至少相隔 100 ms，扣除已用时间。若响应头 X-Vision-Stream 为 mjpeg-v1，则同地址改用 /stream。流中断或解析失败后，本次会话退回 /capture。停止时取消正在读取的请求，主线程最多留一张待显示图片。帧率按交给 ImageView 的帧数和实际间隔计算，不代表传感器曝光频率。
- 热点兼容模式默认关闭，开启后只请求 /capture，相邻请求起点最少间隔 350 ms。取图失败时首次等待 250 ms，随后每次等 500 ms，成功后重置。外接相机静默等图约 1.5 秒后提示重试，约 14 秒无有效画面时停止。手机后摄首帧限 8 秒。收音过程中执行 2 秒图像时效检查，手动停止和离开页面会取消当前请求。
- [连续流固件](../firmware/vision_cam/preview.h)在端口 80 提供 multipart/x-mixed-replace，边界 visionframe，逐帧携带 Content-Length，JPEG 不超过 512 KiB。每次仅服务一个流客户端，新连接替代旧连接。取帧间隔至少 84 ms，慢客户端单帧写入预算 800 ms，失败后释放帧和连接。两种接口均只用于可信局域网。
- App 用手机端单调时钟标记音视频。外接时间戳取请求开始或流帧头开始读取的时间，无法给出真实曝光时间。网关图像发送间隔至少 500 ms，队列已有 64,000 字节时跳过本帧。上行消息含 A 或 J、8 字节大端毫秒时间戳、PCM 或 JPEG。模型会话走 /ws/live，本地网关回放走 /ws/echo。两者均要求 Bearer 认证。公网会话只使用 WSS。Android 的「检查连接」不请求媒体权限。对预设公网域名先用 HTTP/1.1 匿名访问根路径，不跟随重定向，每次限时 5 秒。若未验证到提示页，再用默认协议对照。OkHttp 的 WebSocket 不提供普通 HTTP 请求的阶段回调，因此 HTTPS 探测的 DNS、TCP 和 TLS 阶段仅代表该次探测。填入口令后独立检查 /ws/echo 的 ready。其他网关直接检查回声端点。连接异常按 HTTP 状态、DNS、证书、TLS、超时与断连分类，界面不显示原始异常或请求头。
- 手机收发 24 kHz 单声道有符号 16 位小端 PCM。网关通过 soxr 连续重采样到 16 kHz 供百炼输入，接收 24 kHz 音频直接转发。Qwen 会话使用 server_vad，省略 voice 使用模型默认音色。实测 Chelsie 在生成语音时返回 InvalidParameter，单看 session.updated 无法发现。
- 收到 speech_started 时先通知手机停止播放，再发送最近的 JPEG。检查网关收到帧的时间及手机音画时间差，超过 2 秒关闭会话。Qwen 使用 input_image_buffer.append 和纯 Base64。当前每次发问取一帧，节省图像用量，代价是长问题中途移动可能漏看。
- [工作旁听](minutes.md)只走流式转写、Hermes 纪要和私有归档。此会话独立于个人记忆和实时问答。[环境声音](acoustic.md)使用同一业务空间。
- [0.14 多项委托](delegation.md)使用 Hermes 的原生函数调用。已授权的多项任务共享取图，按事件和个人上下文分别决定记录、待办、提醒、汇总或延迟复查，断线休眠，按设备保存执行结果。
- [0.13 语音助理](voice.md)在同一入口分流。Hermes 和 DeepSeek Flash 处理转写、相关记忆及授权关键帧，Bridge 管理观察、回执和暂停。实时语音仍用 Qwen。主动建议需要额外授权。后颈主板到耳侧摄像头的信号完整性待验证。

### 共享服务器

[腾讯云东京轻量服务器](tencent.md)使用 2 核、2 GB 内存、40 GB 磁盘。网关和音频重采样在东京运行，实时感知调用百炼北京业务空间，助理语义决策及纪要调用 DeepSeek Flash。东京实例已用合成图像与提问收到模型语音。真机延迟、识别质量和数据处理要求待评估。Vision 使用专用 Linux 账号和独立 Rootless Docker。容器以非 root 身份运行，只读文件系统，不挂载宿主机目录。仅在本机回环地址提供服务，由共享 HTTPS 反向代理按域名接入。发布见[腾讯云操作手册](tencent.md)，资源限制与回滚沿用 [ECS 操作手册](ecs.md)。具体实测状态见 [进度](../progress/README.md)。

### 选择供应商

默认 `VISION_PROVIDER=qwen`、`DASHSCOPE_API_KEY`、`qwen3.5-omni-flash-realtime`。只在有需要时显式设置 `VISION_PROVIDER=openai` 并配置 `OPENAI_API_KEY` 做对照，默认对照型号为 `gpt-realtime-2.1-mini`。不会自动跨平台重试。可用 `VISION_MODEL` 指定同协议的兼容版本，切换供应商前清除旧值。

网关按 [百炼实时多模态文档](https://help.aliyun.com/zh/model-studio/realtime) 使用北京业务空间地址。配置 DASHSCOPE_WORKSPACE_ID 时只填控制台 API Host 第一段，网关拼接 `wss://<工作空间 ID>.cn-beijing.maas.aliyuncs.com/api-ws/v1/realtime` 和 model 查询参数。若未设置此变量，保留原有北京通用地址兼容旧部署。不要填 HTTP Base URL，也不要把密钥或专属工作空间写进客户端。

参考 [百炼官方摄像头示例](https://github.com/aliyun/alibabacloud-bailian-speech-demo/tree/main/samples/conversation/omni/python)中的时序。现场对照时固定网络、卡片、提问顺序和耳机，分别记录首音、中断、错帧和实际账单。此前价格估算未经控制台验证，不能当作实测单价。
