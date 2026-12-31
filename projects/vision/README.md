# 随身视觉 AI 助手

用安卓手机或 ESP32-S3-CAM 提供第一视角，耳机完成对话，网关默认接入阿里云百炼 Qwen。长期目标是了解用户偏好和经历、能判断何时提醒和何时保持安静的个人助理。基础视觉问答可用。[0.9 对话记忆](technical/memory.md)和[宠物提醒](technical/personal-agent-hermes.md)已在东京部署。[验收记录](progress/memory-0.9.md)区分模拟客户端和实物验证。

[产品需求](requirements/README.md) · [技术架构与选型](technical/README.md) · [项目进度](progress/README.md)

- 没有开发板或密钥也能试。安装调试版，先用手机相机点「仅预览」和「本机自检」。
- [安装、配对、百炼配置与到货联调](technical/setup.md) · [换卡记录表](progress/acceptance.csv)
- [Android 工程](android/) · [模型网关](gateway/) · [开发板固件](firmware/vision_cam/) · [联调测试脚本](check.sh)
