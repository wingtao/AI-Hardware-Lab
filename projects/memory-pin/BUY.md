# Memory Pin 采购核查

本轮只采购 USB 供电、采集 3 秒、Wi-Fi 上传的验证件。尚未下单。使用现有 2.4 GHz 网络及电脑。

| 优先级 | 搜索词 / 数量 | 用途与验货条件 |
|---|---|---|
| 必需 | [Seeed Studio XIAO ESP32S3 Sense](https://www.seeedstudio.com/XIAO-ESP32S3-Sense-p-5639.html) ×1 套 | 厂商教程指向的商品。选未焊排针，含主板、带麦克风的 Sense 扩展板、配套 U.FL 天线。普通版、Plus 单板和单独摄像头均不能直接替代 |
| 缺才买 | USB-C 数据线 ×1 | 供电兼烧录，不能是纯充电线 |
| 推荐 | 微型两档保持式 SPDT 拨动开关 ×1，绝缘软线两根，热缩管少量 | 公共端与一个外端接 D0 和 GND，低电平触发。仅触发软件采集。已有跳线可先短接测试 |
| 试戴 | 轻质塑料领夹 ×1 | 先配样块，测薄衣下坠。暂不锁定安装孔位 |

## 采购依据

- [Seeed 规格及安装](https://wiki.seeedstudio.com/xiao_esp32s3_getting_started/)说明套装天线安装、D0 对应 GPIO1、2.4 GHz Wi-Fi 和 Sense 扩展板尺寸。带板 21 × 17.8 × 15 mm，不代表拆摄像头后的高度。天线走线、佩戴重量与贴身信号仍需实测。
- [Seeed 麦克风实测教程](https://wiki.seeedstudio.com/xiao_esp32s3_sense_mic/)的 Arduino 3.x 示例使用 PDM 时钟 42、数据 41、16 kHz、单声道、16 位，与本项目一致。教程报告该采样率较稳定。官方示例使用 SD 的部分仅用于本地保存，本项目缓存到内存。
- [同板 Wi-Fi 音频服务器](https://github.com/fabio-garavini/Xiao_Sense_CameraWebServer_Audio/blob/47bb9edca88ae1209b40c2533157bd16829f3e3b/audio_server.h)实现音频流输出。[halo-esp 采集](https://github.com/sigmund-killian/halo-esp/blob/b1b1e5a3911c103898a78d7981e3de00230bbea2/src/audio_pipeline.c)和[发送](https://github.com/sigmund-killian/halo-esp/blob/b1b1e5a3911c103898a78d7981e3de00230bbea2/src/ws_transport.c)分别使用相同 PDM 引脚和 WebSocket 二进制发送。公开代码支持方案可行性，不能证明本项目 HTTPS 固件已上板。
- 本地 check.py 已验证 96000 字节 PCM 写入 WAV 后完全一致，并拒绝错误凭证和错误长度。尚未验证公网 TLS、固件编译、实物音质或连续运行。

## 暂缓采购

厂商标称带扩展板 Wi-Fi 活跃典型电流 110 mA。录音写卡的电池侧平均 64.5 mA 属于另一工况，不相加。若实际电池侧平均为 110 mA，按可用 80% 算，500 mAh 约 3.6 小时，5–6 小时约需 688–825 mAh。先测代表性负载再选电池。充电表中 100 mA 属于 Plus，Sense 一栏未标。不能承诺午休充满。

暂缓电芯、充电板、定制壳、SD 卡、外置麦克风和额外天线。若限制为含壳 15 mm，实测拆摄像头后的板高与电池空间后再决定是否改用分体布局。

[社区同板项目、实物装配及源码核查](COMMUNITY.md)
