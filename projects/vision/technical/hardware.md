# 摄像头选型与接线边界

## GOOUUU ESP32-S3-CAM V1.5

到货照片可辨认版本、TTL 与 OTG 双 USB-C、BOOT、RST 和已安装的摄像头排线。按照片中 USB 口朝上的方向，左 TTL，右 OTG。卖家标注 ESP32-S3-WROOM-1-N16R8，16 MB Flash 和 8 MB PSRAM。订单选项为 OV5640，照片不能独立确认传感器型号。先用 USB 供电，声音仍由安卓和耳机负责。

下表来自 [V1.5 社区示例](https://github.com/xunilatus/esp32s3-cam-quicklet/blob/df28e4de74f03e64018d73175e64be6111e7bb34/esp32-cam-http-stream.ino)和 [GOOUUU 引脚图](https://github.com/zhuhai-esp/ESP32-S3-Goouuu-Cam/blob/3ffc1e909a60c17d43b9b6d3e3a7355e903eea89/Documents/ESP32S3CAM-Pin.jpg)，与[另一份相机配置](https://github.com/zhuhai-esp/ESP32-S3-Goouuu-Cam/blob/3ffc1e909a60c17d43b9b6d3e3a7355e903eea89/Goouuu-CAM-RTSP/src/config.h)一致。卖家网盘与[教程](https://blog.csdn.net/m0_60853221/article/details/148496362)本次未能读取。板载排线已接好时不需要按表另接杜邦线。

| 信号顺序 | GPIO |
| --- | --- |
| D0…D7（Y2…Y9） | 11、9、8、10、12、18、17、16 |
| XCLK、PCLK、VSYNC、HREF | 15、13、6、7 |
| SCCB SDA、SCL | 4、5 |
| PWDN、RESET | 均为 -1，无独立控制脚 |

[专用配置](../firmware/vision_cam/goouuu_v15.h)采用 20 MHz XCLK，VGA JPEG，OPI PSRAM，UART0 115200。仅在明确选择 V1.5 时启用。操作见[Mac 联调步骤](setup.md#mac-v15)。

## 早期独立音频方案备查

以下方案只用于比较集成收音和播放的成本，当前无需追加采购。

| 方案 | 候选零件 | 验证要点 |
| --- | --- | --- |
| 视觉助理 | 带 OV2640 和 PSRAM 的 ESP32-S3 摄像头板 1 块，MAX98357A 功放 1 块，匹配功放的 4 Ω 3 W 喇叭 1 个 | 优先选有摄像头示例且引出足够音频 GPIO 的板替换桌面主控。先测 JPEG 与录音并行，再低音量播放。喇叭跨接功放正负输出，两端均不接地 |
