# 从可穿戴产品到可验证的助理行为

核对日期 2027-01-01（北京时间）。产品网页说明厂商主张，代码只能证明对应版本有实现。没有购买这些产品或测量其真实准确率，也没有复用外部代码。

| 对标原文 | 可核实的能力与限制 | Vision 0.14 的差距和取舍 |
| --- | --- | --- |
| [Omi](https://docs.omi.me/doc/get_started/what-is-omi) · [应用接口](https://docs.omi.me/doc/developer/apps/Introduction) | 语音、说话人识别、分段记忆和事项，支持事件 webhook 及 MCP。核查源码见下 | P0 给每项保留来源和时间。未区分发言人时只建立会议候选，拒绝自动认领。P2 外部插件延后 |
| [Bee](https://bee.computer/) · [Amazon 说明](https://www.aboutamazon.com/news/devices/amazon-personal-ai-bee-frontier-bee-eclipse) | 日常对话时间线、建议待办、个人规律。官方描述音频处理后删除、转写用设备控制的密钥加密。部分功能收费 | P0 三种存储统一查询和纠正。东京服务需要读取明文处理，不能宣称相同加密保证 |
| [Project Astra](https://deepmind.google/models/project-astra/) | 研究原型。忽略背景讲话、主动开启交流、跨设备上下文和真实工具 | P0 区分有用、无关、已经办完和当前不宜打断。P2 跨设备身份及说话人认证仍待解决 |
| [Even G2](https://www.evenrealities.com/smart-glasses) | AI Cues 在视野中安静显示语境。官网 FAQ 说明未配摄像头 | P0 保留安静的私有待跟进项，听觉打扰比显示的代价高 |
| [Letta 状态](https://docs.letta.com/v1-sdk/concepts/stateful-agents) · [Dreaming](https://docs.letta.com/configuration/memory) | 旧版 SDK 文档分离记忆块和消息。Letta Code 文档描述后台回顾、合并与额外模型消耗 | P1 在授权对话中做增量合并与修订，限定注入上下文。无需常驻反思进程 |
| [Screenpipe](https://github.com/screenpipe/screenpipe) | 可检索历史，按事件或时刻触发程序。源码可读，有商业限制 | P1 借鉴调度限额和证据回查。手机退出不采集，本轮不增加后台权限 |

## 源码与复用判断

- Omi 的 [MIT 许可](https://github.com/BasedHardware/omi/blob/d5606f5f3ebd0aebd9a2e4da40d85da5826b619b/LICENSE)允许按条件复用。其[记忆候选](https://github.com/BasedHardware/omi/blob/d5606f5f3ebd0aebd9a2e4da40d85da5826b619b/backend/utils/llm/memories.py#L110-L137)携带原文、出处、归属和置信度，[行动筛选](https://github.com/BasedHardware/omi/blob/d5606f5f3ebd0aebd9a2e4da40d85da5826b619b/backend/utils/conversations/action_item_extraction.py#L25-L47)区分他人的事项与状态描述。模块依赖其身份服务、规则和指标，且 Vision 缺少身份归属信息。采用可追溯的私有投影，保留 Hermes 和现有 SQLite。
- 核查 Screenpipe 的 [检索实现](https://github.com/screenpipe/screenpipe/blob/25bfae6094f6c44d6f859b341b311b1193eaf610/crates/screenpipe-db/src/db/search.rs#L17)与[事件并发限制](https://github.com/screenpipe/screenpipe/blob/25bfae6094f6c44d6f859b341b311b1193eaf610/crates/screenpipe-core/src/pipes/mod.rs#L184-L232)。[商业许可](https://github.com/screenpipe/screenpipe/blob/25bfae6094f6c44d6f859b341b311b1193eaf610/LICENSE.md)要求商用另行许可，未复制、编译或分发其实现。

## 评测如何转化为测试

- [ContextAgent](https://arxiv.org/abs/2505.14668) 摘要报告 1,000 个样本、九类场景和二十种工具。用相同钥匙画面对照不同计划，同时查实际写入。
- [ProSeek-Bench](https://arxiv.org/abs/2612.26541) 摘要报告 373 段可回放场景。分别判断是否需要、现在是否适合、是否真的取得依据。即使最终识别正确，过早打断或靠猜也计为失败。
- [π-Bench](https://arxiv.org/abs/2605.14678) 摘要介绍 100 个多轮任务和五类用户。用跨会话纠正、承诺与依赖关系测试持续性。上述论文仅提供测试思路，未运行其完整基准，不宣称论文成绩。

见[本轮实测](../progress/assistant-0.15.md)。
