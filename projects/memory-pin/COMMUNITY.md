# Memory Pin 社区方案核查

按同板、同采集方式、同传输路径和实物证据筛选。下列结论来自公开源码与作者文档，未烧录第三方固件。短版本号用于定位本次查阅的快照。

## 首选两项

### [putu-studio/AI_Pin](https://github.com/putu-studio/AI_Pin) · 886f25d

[引脚](https://github.com/putu-studio/AI_Pin/blob/886f25d/firmware/main/board.h)与[录音任务](https://github.com/putu-studio/AI_Pin/blob/886f25d/firmware/main/app_mic.c)使用同款 Sense 扩展板，GPIO42 时钟、GPIO41 数据，16 kHz 单声道 16 位 PDM 输入。[上传代码](https://github.com/putu-studio/AI_Pin/blob/886f25d/firmware/main/app_relay.c)经 HTTPS POST 发送音频。可以对照调试，但路径、鉴权、字节序和返回内容须逐项核对，不能直接替换本项目固件。

[硬件目录](https://github.com/putu-studio/AI_Pin/tree/886f25d/hardware)含 KiCad、Gerber、BOM。其屏幕模块已达 30 × 47 mm，载板采用额外充电芯片。保留我们的无屏方案，不照单采购。按键录音无法证明全天连续工作。

### [OwlAIProject/Owl](https://github.com/OwlAIProject/Owl) · 9192265

[装配指南与实物照片](https://github.com/OwlAIProject/Owl/blob/9192265/docs/xiao_esp32s3_sense_setup.md)展示天线、扩展板、可拆电池和串联断电开关。作者列出 EEMB 540 mAh 约 4 小时、1200 mAh 约 8 小时以上。未提供统一测量曲线。[同板固件](https://github.com/OwlAIProject/Owl/blob/9192265/clients/xiao-esp32s3-sense/firmware/src/main.cpp)用 BLE 传给手机，不能推算 Wi-Fi 直传续航。示例借用树莓派外壳，并无同尺寸领夹壳。硬断电还需考虑 USB 供电旁路和 SD 写入中断。

## 后续参考

| 项目 | 借鉴点 | 限制 |
|---|---|---|
| [halo-esp](https://github.com/sigmund-killian/halo-esp/tree/b1b1e5a/src) | 同板 PDM 音频管线、Opus、WebSocket 二进制发送 | 未看到明确仓库许可证，先只参考架构 |
| [esp32-birdnet-mic](https://github.com/Sukecz/esp32-birdnet-mic/tree/702a18d) | 麦克风增益、网络传输、SD 录音配置 | 作者明确标注 Sense 为实验性支持，应用是鸟声监测 |
| [pocket-recorder](https://github.com/thebrosdn/pocket-recorder) | WAV 分段保存、转写笔记 | 外接 MAX9814，先录后下载，不是实时上传 |

## 采购影响

维持一套 Sense 加 USB 数据线的最小配置。首轮用现有网关回放 3 秒语音，比较胸前与衣领位置。随后对同一板分别测连续采集、Wi-Fi 空闲、Wi-Fi 持续上传的电池侧平均电流与温升。按实际负载选择电芯，最后定板壳。尚无证据表明含夹 20 g、连续 5–6 小时和 Wi-Fi 直传能在同一整机上同时满足。
