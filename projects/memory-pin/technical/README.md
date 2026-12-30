# Memory Pin · 技术架构与选型

[装配和测试手册](setup.md) · [采购依据](BUY.md) · [社区方案](COMMUNITY.md) · [进度](../progress/README.md)

1. [XIAO ESP32S3 Sense 固件](../pin/pin.ino)复用板载 PDM 麦克风。D0 低电平触发，录制状态灯提示。先 USB 供电，以免电池和外壳影响排查。开关仅触发软件停采。
2. 一段 3 秒的单声道 16 kHz、16 位小端 PCM 为 96,000 字节。通过 Wi-Fi 校时后用 HTTPS POST /clip 上传，验证根证书并携带 Bearer 令牌。失败不重发。
3. Caddy 终止 TLS，同机转发至 [Python 标准库接收端](../gateway.py) 127.0.0.1:8765。只接受固定长度，每次成功覆盖上一段 WAV，无归档和定时删除。
4. 在产品目录运行 [check.py](../check.py) 验证模拟上传。先用[参数化占位块](../fit.scad)验证尺寸，再考虑电池、天线和壳体布局。
