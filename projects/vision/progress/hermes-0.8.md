# Vision 0.8 · 东京验收记录

2026-12-31。以下为脱敏摘要。测试仅用合成语音、纯色几何图和 scikit-image 的公开 [Chelsea 猫图](https://github.com/scikit-image/scikit-image/blob/v0.22.0/skimage/data/chelsea.png)。真实百炼 API 调用会计费。

## 环境和本地测试

- 主机 2 核，内存约 1967 MiB，部署前可用约 1418 MiB，磁盘可用约 32 GiB。Vision 用户切片上限 800 MiB。最后一轮助理用户服务峰值约 156 MiB，服务 active，NRestarts=0。检查 8766 和 8767 均只监听回环地址。检查助理日志未发现当前模型密钥或网关口令值。
- 本地与服务器分别运行 personal_agent 目录的 `python -B -m unittest test_personal_agent`，19 项通过。原网关 10 项、Android 31 项通过，包含模拟播放凭据状态和本机 Python WebSocket 回声。Android 0.8 APK 已构建并用 apksigner 确认与 0.7 签名一致。
- 安装包 SHA-256 为 `5713ff241a5a1056215b39422540b21b42226418801b4f3493448976dc091252`。本轮没有运行实体 Android、耳机和 ESP32。

## 真实模型和公网 WSS

[验收程序](../personal_agent/verify_live.py) 运行于东京专用账号下，连接现有 HTTPS 站点的 WSS。使用 Python 3.12，运行目录含无个人信息的 none.jpg、pet.jpg、speech.wav 和 command.wav。语音为合成的英文看图问题及百炼生成的中文口令。使用受控测试身份，分阶段运行 create、重启助理服务、resume、ack、final。另行运行 voice 和 plain。仅在无活动用户时重启，使用独立测试目录，禁传真实用户凭据或媒体到仓库。

| 检查 | 实际结果 |
| --- | --- |
| 未授权连接 | 错误 Bearer 在升级前被拒，HTTP 403 |
| 任务解析 | 真实 Hermes 调用 MCP watch_pet，文本“当看到宠物后提醒我”创建持久任务。单独口述测试经 4 秒收音、百炼 ASR、Hermes，约 14.9 秒后 active，随即取消成功 |
| 同时问答 | 最后一轮建任务过程中，8 秒合成问题测试收到 218880 字节实时回答音频，任务随后变 active。未测真机首音和主观音质 |
| 进程重启 | 重启 vision-pa 后查询返回 paused，读取此前明确保存的“我喜欢猫”。恢复前展示猫图未提醒 |
| 非匹配与触发 | 恢复后 6 秒几何图未触发。约 9.5 秒开始送猫图，12.5 秒确认，22.2 秒实际收到 Hermes 的“发现一只猫，快来看一眼！”。持续输入没有第二次提醒 |
| 投递与重连 | 断开前 pending，重连仍为 pending，错误 ACK 不改变状态。测试客户端模拟正确 ACK 后 delivered，重复 ACK 未重复记账。再次连接没有重播，随后清除测试偏好。上述 ACK 是协议仿真 |
| 原通路 | 不加助理头访问 /ws/live，合成测试返回 241920 字节音频。网关原有健康、鉴权、图像和 PCM 回声检查通过 |

实测说明这条路径可行。例图数量不足以评估真实环境的准确率，单次延迟不代表服务水平。尚需使用实际耳机和镜头确认取景、离线中文 TTS、路由、回声和 onDone 后回执，尤其是播报中断或用户插话的体验。
