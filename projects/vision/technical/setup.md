# 随身视觉实验 · 到货联调手册

以下命令均从[产品目录](../)开始。先在手机上验证相机和耳机，再把画面来源切换到 ESP32-S3-CAM。全程使用模拟物品，取得现场人员同意。测试版保持前台亮屏，离开页面自动停止。网关不保存录音或画面，真实模型的数据处理遵循供应商的政策。开发板通电后会独立采集，停止 App 无法断开板端摄像头。

## 1　现在可以做的手机自检

安装 Vision-debug.apk 或 Vision-0.5-cloud-debug.apk（Android 8.0 及以上，调试签名）。只从可信来源安装。连接耳机，首次把音量调低，确认周围安静。

1. 保持「使用 ESP32 外接摄像头」关闭。点「仅预览」，允许相机权限，确认后置相机画面随手移动且帧数增长。点停止。
2. 点「本机自检」，允许录音。开始录音后说「一二三」，约两秒后听回放。两步都无需网关和模型账号。
3. 先确认声音确实来自耳机，手机放远再对着耳机说话，判断收音是否切到耳机。Android 12 及以上会尝试选择可用蓝牙通话设备，其他情况使用系统路由。App 没有强制保证选用耳机麦克风。失败时先断开蓝牙复测。

## 2　让手机接上网关

首次建议在自己的电脑上运行网关，可用 Android 11+ 的无线调试，无需手机连接开发板。需要 Python 3.11 或 3.12 和 Android SDK Platform Tools。以下从本目录开始，在 Bash 运行。

```bash
cd gateway
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python run.py
```

Windows 可使用 `.venv\Scripts\python.exe` 代替激活后的 python。启动时会生成随机配对口令，在网关进程存续期间有效。只在本机终端查看并输入自己的手机。关闭进程重新启动后要重填。

在可信 Wi-Fi 下，在开发者选项打开无线调试，使用「使用配对码配对设备」显示的地址配对。连接端口取自无线调试主页，通常和配对端口不同。另开终端运行以下命令，替换示例 IP 和端口。已通过 USB 调试授权的手机可直接执行第三行。

```bash
adb pair 192.168.1.10:37001
adb connect 192.168.1.10:37002
adb reverse tcp:8766 tcp:8766
```

本地联调把手机网关设为 ws://127.0.0.1:8766，填配对口令，点击「回声」。按提示说「一二三」，网关回放两秒录音一次，播放完毕自动结束。停止测试后用 `adb reverse --remove tcp:8766`，关闭无线调试。此模式不调用 AI。遇到连接失败先检查电脑上 `curl http://127.0.0.1:8766/health`、`adb devices` 和 `adb reverse --list`。

### 真实视觉对话

在电脑上关闭旧网关，再在同一虚拟环境中启动。仅在自己电脑上输入阿里云百炼北京地域的 API Key，确保已开通 qwen3.5-omni-flash-realtime 且有可用额度。从控制台 API Host 复制第一个点之前的完整业务空间 ID。网关需能通过 WSS 访问该北京业务空间。如果使用旧网关的虚拟环境，先重新执行 python -m pip install -r requirements.txt。

```bash
read -r -p "DashScope workspace ID: " DASHSCOPE_WORKSPACE_ID
export DASHSCOPE_WORKSPACE_ID
read -rs -p "DashScope API key: " DASHSCOPE_API_KEY
VISION_PROVIDER=qwen VISION_MODEL=qwen3.5-omni-flash-realtime DASHSCOPE_API_KEY="$DASHSCOPE_API_KEY" python run.py
unset DASHSCOPE_API_KEY DASHSCOPE_WORKSPACE_ID
```

在 App 输入新的网关口令，点击「AI 对话」。对准卡片等取图后再开口。会持续上传音频和低频图片到自己的网关，网关在检测到说话时向模型附一张最近的图。每次测试后及时停止，真实对话产生费用。先用手机后摄通过下方换卡测试，再更换画面来源。

### 个人云环境的浏览器联调

[手机测试页](../preview/)仅限环境所有者。HTTP Previews 只添加 3000，网关在回环地址 8766 上运行。用拥有环境的账号在浏览器新标签页打开平台返回的 HTTPS 地址，按「检查连接」「回声测试」「AI 对话」依次测试。预览登录不适用于原生 APK。此方式依赖平台转发 WebSocket、浏览器媒体权限及环境处于运行状态。环境休眠后可能需要重新启动两个进程。

在安装了网关依赖的 Bash 环境下，配置个人变量 DASHSCOPE_API_KEY 和 DASHSCOPE_WORKSPACE_ID。将 VISION_PREVIEW_ORIGIN 设为平台发放的精确 HTTPS 源，不带末尾斜杠或路径。运行 `./preview/start.sh`，在同样配置源的另一终端运行 `python3 preview/smoke.py`。不设置源时只在本机 127.0.0.1:3000 开放。不要把测试页部署到公网服务器，访问控制依赖私人预览的账号认证。

网页在同源 POST 中获得一次性票据，30 秒失效，网关口令由桥接服务持有。每次仅限一个会话，最长 5 分钟，切后台停止采集。AI 对话将音视频发送至云环境和百炼，并产生用量。请使用模拟物品，取得现场人员同意。

### 远程部署（可选，免 adb）

新目标见[腾讯云东京迁移手册](tencent.md)。旧版[北京 ECS 安装与发布](ecs.md)仅供维护参考。东京通过验收前不要切换域名。

在 android 目录运行 `./gradlew -PvisionCloud=true assembleDebug` 会预填 `wss://vision.wingtao.com`。普通构建仍预填本机地址。两种构建都能手动编辑网关地址，均不包含配对口令。

#### 云端版手机配对

1. 通过腾讯云轻量实例的网页终端登录东京服务器。运行 `whoami`。若为有 sudo 权限的 ubuntu 账号，只在私有终端执行下方命令读取东京的新口令。不要把命令粘贴到 TAT 执行记录中，不要分享输出、截图或整份环境文件。

   ```bash
   sudo -u vision sed -n 's/^VISION_TOKEN=//p' /home/vision/.local/state/vision/gateway.env
   ```

   若已经是 vision 用户，直接使用下方命令，不需要 sudo。

   ```bash
   sed -n 's/^VISION_TOKEN=//p' ~/.local/state/vision/gateway.env
   ```

2. 在 App 确认网关为 `wss://vision.wingtao.com`，粘贴口令，点「检查连接」。先检查 HTTPS，再用回声端点验证 WSS，不开启相机、麦克风或模型。看到「已配对并保存口令」即可。0.3 升级后需输入一次。0.4 以后再打开时口令框留空即可使用已保存的配对。系统密钥不可用时会提示重新输入。需要修改时直接填入新口令并验证，或点「忘记口令」。未配对且留空时仅检查预设地址的 HTTPS。
3. 保持 ESP32 开关关闭，连接耳机并调低通话音量。可直接点「AI 对话」。以下为推荐验证顺序。

   - 点「回声」，看到「现在说」就说「一二三」。录音两秒，听到自己的声音后自动结束。没有 AI 回答是正常的。若提示几乎无声，请靠近麦克风或断开蓝牙复测。若看到「正在回放」却没听见，请按提示的耳机、听筒或扬声器确认播放位置，播放时调节通话音量。
   - 点「AI 对话」，等「AI 已就绪」，对准一件物品问「我面前是什么？」。关注麦克风音量、是否看到「AI 听到了」及「AI 正在回答」。说完稍停，听到回答后可以继续追问。可直接切换模式，旧会话会停止。实际模型用量按百炼计费。
   - 点「停止采集」，确认画面、录音与播放停止。退出并重开，确认可免输口令。分别在连接、录音、回放和 AI 回答中停止，重复切换模式验证不闪退。切后台应停止，返回后不自动采集。

4. 连接失败时，在同一手机浏览器打开 https://vision.wingtao.com/ ，应看到「Vision HTTPS 已连接」。这是静态提示，不能证明口令或回声可用。/health 仍返回 404。网页不需要口令。

| 现象 | 下一步 |
| --- | --- |
| 根页面打不开、连接重置或超时 | 在自己有权调整的网络上比较 Wi-Fi、移动数据和 VPN 开关两种状态。一次只改变一项。多个独立网络都失败时，由服务器账户核对云端接入与网络策略 |
| 浏览器正常，App 在 DNS 或 TCP 阶段中断 | 记下两行结果，核实 App 的移动数据权限、域名解析和服务器端口 |
| 两次 HTTPS 检查均显示「TLS 握手 · 连接被重置或提前关闭」 | 「TLS 握手」是最后进入的阶段。此时尚未收到 HTTP 响应，匿名检查不使用口令。请按 [TLS 重置排查](ecs.md#tls-握手时连接重置) 核对服务器侧时序 |
| HTTP/1.1 显示 HTTPS 正常，WSS 未连接 | 把 WSS 提示与同一时间服务器的升级响应对照。若连状态码也没有，不能断定是口令或升级被拒绝 |
| 页面不匹配 | 核实域名、证书和网络登录页。匿名检查不会跟随重定向 |
| HTTP 403 | 核对口令是否复制完整。若服务端没有收到请求，检查是否由代理返回 403 |
| TLS 证书验证失败 | 核对手机自动时间、主机名和证书链，不要关闭证书校验 |

反馈时只提供错误提示、网络类型和测试时间。不要发送口令或终端截图。

#### 其他服务器部署

网关也支持部署到自己的服务器。准备仅管理员可读的环境文件，放在仓库外，设置 VISION_TOKEN 为至少 24 位随机 ASCII 字符，DASHSCOPE_API_KEY 按需配置。切勿在网关口令框填写供应商密钥。

```bash
cd gateway
docker build -t vision-gateway:poc .
docker run --rm -p 127.0.0.1:8766:8766 --env-file "$HOME/vision.env" vision-gateway:poc
```

在服务器现有 HTTPS 反代配置可信证书与 WebSocket 升级。北京实例的 [Caddy 配置与验收](ecs.md#公网入口) 只转发两个会话路径。公网证书签发、外网测试通过后，在 App 网关栏填 `wss://vision.wingtao.com`，无需附加路径。使用服务器生成的 Vision 配对口令，先做「回声」，再做「AI 对话」。勿公开 8766。该版本仅用于个人受控测试。

## 3　开发板到货

<a id="mac-v15"></a>
### Mac 上安装 GOOUUU V1.5 固件

1. 解压 Vision-Camera-V15-Stream-Mac.zip，用桌面版 Chrome 打开 Vision-Camera-Stream.html。文件内含固件与乐鑫串口库，不需要 Arduino IDE 或云端账号。只接标有 TTL 的 USB-C 数据口，按到货照片方向是左边。请勿带电插拔排线。若镜头上有红色拉片的保护膜，试拍前只揭保护膜。
2. 点击「检测开发板」，选择刚插入的 USB 串口。若没有串口，先检查 macOS 的配件授权和数据线。若有端口但检测超时，关闭串口工具，按住 BOOT，轻按再松开 RST，松开 BOOT，再检测。只有检测到 ESP32-S3 和 16 MB Flash 且保护状态符合要求才允许继续，板型仍需人工核对。
3. 建议先「备份 Flash」，确认 16 MB 文件已下载，保留在本机。点击「写入并校验」并确认会覆盖原程序及分区表。写入过程中不可断电。工具不会全片擦除。固件会检查 PSRAM、读取摄像头 PID 和检查首张 JPEG。看到 OV5640 即确认传感器。若状态读取失败，点按 RST，或重新连接后选「已烧录，直接读取状态」。
4. 在页面输入可信的 2.4 GHz Wi-Fi 名称和密码，点「发送到开发板」。名称 1 至 32 字节，密码 8 至 63 字节。通过 USB 发送，连通后保存在板子未加密的 NVS 中。不要分享密码、串口原始记录或 Flash 备份。更换网络可重新配网，转交前先清除记录。断开串口不会断电。
5. 用同一局域网的 Android 0.5 打开「使用 ESP32 外接摄像头」，只填页面显示的 IP。先「仅预览」，遮住手机后摄并移动板子，确认画面来自板子。再选「AI 对话」。板子的 HTTP /capture 和 /stream 均无鉴权，限可信局域网短时使用，禁止公网映射。用完切断板子电源。

<a id="android-hotspot"></a>
### 用运行 Vision 的安卓手机开热点

1. 停止采集。关闭手机 Wi-Fi，打开移动数据和个人热点。选择 2.4 GHz，优先 WPA2 个人版，临时关闭无设备时自动关闭热点。使用独立名称和强密码，仅让可信设备加入。App 保持前台。
2. 已烧录的板子用数据线接 Mac 和 TTL 口。Mac 无需加入热点。Chrome 打开原来的 Vision-Camera.html 或 Vision-Camera-Stream.html，点「已烧录，直接读取状态」，选 USB Serial。第 3 步填手机的热点名称和密码，点「发送到开发板」。无需清除记录或写入固件。等约 25 秒，以发送后「已联网」显示的 IP 为准，在手机热点列表确认设备已加入。板上只保留最后成功保存的一组配置，切回家庭网络时重复这一步。
3. 在开热点的手机浏览器打开 `http://开发板IP/capture`，将开发板 IP 换成实际数字。移动板子后刷新一次，两张照片应有变化。若打不开，先核对地址、VPN 和热点隔离设置。部分机型限制访问热点客户端，可用另一台手机开 2.4 GHz 热点，让安卓和板子都加入做对照。
4. Vision 勾选「使用 ESP32 外接摄像头」，只填开发板 IP。保持网关和口令不变，点「仅预览」验证画面，再点「AI 对话」换物追问。若预览正常而对话失败，检查移动数据和网关连接。云端问答会消耗移动流量。
5. 停止采集，保持热点开启，断开 Mac，改用 5 V USB 充电宝接 TTL。确认设备重新加入，再测预览和问答。以后先开热点再给板子通电。若连接超时，热点开启后按一下 RST。地址可能变化，可在热点设备详情查看或接回 Mac 读取状态。板端 HTTP 未鉴权，用完断电并关闭热点。

### 已装旧固件时排查画面卡顿

1. 先覆盖安装 Android 0.5，保持原固件、IP 和 Wi-Fi 不变。用「仅预览」移动镜头 10 秒，记下画面下方的模式与帧率，再用「AI 对话」重复。单帧模式下请求间隔下限为 100 ms，实际速度还受网络和解码影响。
2. 若仍不够流畅，可停止采集后按上方 Mac 步骤备份并写入连续流版。写入会覆盖原程序和分区表，默认保留配网记录。重新核对板子显示的 IP，开始预览后应从「单帧」切到「连续流」。连续流上限约 12 帧/秒，实际结果以手机显示为准。停止后再开始可重新尝试连续流。
3. 保持同样距离、光照和网络，比较两种模式的帧率、画面滞后和语音打断。若都偏慢，可让板子靠近路由器再测。连续流增加局域网流量，留意耗电和发热。不要同时用浏览器打开 /stream，以免替代 App 的连接。

### 其他板型或手工配置

1. 对照实物正反面丝印与卖家资料，核实供电、数据口、PSRAM 类型和 OV5640 的完整 GPIO 表。请勿照搬 XIAO 引脚。用可传数据的 USB 线连接电脑，断电时安装摄像头并检查排线方向。暂不接锂电池。
2. 卖家若提供能在端口 80 使用 GET /capture 返回 JPEG 的例程，先烧录它，设置 VGA 640×480，直接到第 4 步。
3. 使用本项目固件时，在 Arduino IDE 安装 Espressif esp32 3.2.0。打开 firmware/vision_cam/vision_cam.ino，将同目录 config.example.h 复制为 config.h。按板卡资料替换所有 -99，D0 至 D7 对应 Y2 至 Y9。仅未接的 PWDN 和 RESET 可填 -1。填写私有 2.4 GHz Wi-Fi 名称和口令。选择厂商要求的板型和串口。仅在确认 N16R8 且为 OPI PSRAM 时参考 ESP32S3 Dev Module、16MB Flash、OPI PSRAM。原生 USB 口使用串口日志时注意 USB CDC On Boot。缺少配置时固件会停止初始化。禁止分享 config.h 和含 Wi-Fi 口令的烧录镜像。
4. 打开 115200 串口监视器，复位并查看地址。在同一可信网络的手机浏览器访问示例 http://192.168.1.25/capture （换成实际地址），刷新两次确认画面更新。连不上先检查 AP 客户端隔离和 IP。手机热点可能限制手机访问客户端，首轮建议用同一路由器。图传使用未加密、无鉴权的 HTTP，仅在隔离的私有网络短时试验，禁止端口映射。
5. App 开启外接摄像头，只填 IP 数字。依次测「仅预览」「本机自检」「回声」「AI 对话」。先盖住手机后摄，确认画面仍来自板子。最后拔掉板子电源，检查 App 提示并停止采集。

## 4　验收

用两张颜色和数字不同的卡片，问「这张写着几」，说完立即切换，再问「现在呢」。随机重复 10 轮，记录两问都正确的轮数，目标至少 9 轮。测说完到首次听见回答的中位延迟，目标 2 秒内。回答中说「停」验证打断，遮挡镜头测试是否承认看不清。最后做 30 分钟前台运行测试并记录温升、耗电和断流。实测结果留空，见[验收记录](../progress/acceptance.csv)。

本版不支持锁屏、自动重连、Agent、主动提醒和长期记忆。手机后摄约每 500 ms 抽一张图，外接预览与上传独立，网关最多每秒接收约两张。长问题中途转头可能沿用开口时的画面。打断依赖服务端 VAD 和本机清空播放队列，尚未实现对已播放位置的模型历史截断。

## 5　重新构建与测试

- Android 工程位于 android，使用 JDK 17 或 21，Android SDK 35、Build Tools 35.0.0。Android Studio 打开该目录，或执行 `cd android && ./gradlew assembleDebug lintDebug`。APK 在 build/outputs/apk/debug/。首次构建需联网。不同环境调试签名不同，无法覆盖时先卸载旧测试版。
- 在项目 vision 目录，激活上述 Python 环境后运行 `./check.sh`。需本机 8766 空闲。脚本跑 Python 用例，启动临时网关，运行 Kotlin 协议和回声桥接测试并打包。单独运行 Gradle 单测时，未设置测试口令会跳过跨进程用例。测试使用合成字节及模拟模型，不检验真实摄像头、声学或 AI 效果。
- Arduino CLI 参考编译命令为 `arduino-cli compile -b esp32:esp32:esp32s3:PSRAM=opi,FlashSize=16M firmware/vision_cam`。只能说明该目标可编译。
- /ws/echo 和 /ws/live 使用 Bearer 认证。上行二进制包括一字节 A 或 J、8 字节大端单调毫秒时间戳、24 kHz 16 位单声道小端 PCM 或 JPEG。下行二进制为同格式 PCM，文本为状态。网关等待 session.updated 后才通知 App 上传媒体。图片大小上限 512 KiB，宽高不超过 1280。每次会话最多 35 分钟。


### 重建 V1.5 离线烧录页

在产品目录执行，使用 Arduino ESP32 3.2.0、Node.js 22 以上。仅专用构建使用串口配网，忽略 config.h。构建工具从合并镜像核对启动程序、分区表、OTA 初始数据和应用的偏移，只打包这四段。

```bash
arduino-cli compile -b esp32:esp32:esp32s3:PSRAM=opi,FlashSize=16M,CDCOnBoot=default,PartitionScheme=huge_app --build-property compiler.cpp.extra_flags=-DVISION_GOOUUU_V15=1 --output-dir "$PWD/build/v15" firmware/vision_cam
cd firmware/installer
npm ci
node --test test.mjs
node build.mjs ../../build/v15 ../../build/Vision-Camera-Stream.html
```
