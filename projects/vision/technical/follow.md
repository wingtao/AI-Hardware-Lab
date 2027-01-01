# Vision 0.16 · 手机定时提醒与响应提速

[本轮验收](../progress/assistant-0.16.md) · [时间线](timeline.md) · [多项委托](delegation.md)

## 在 Android 上使用

1. 覆盖安装，打开「设置与隐私 → 对话模式与隐私」。确认已开启「记住偏好、承诺和待办」，另选「本机定时提醒」，允许系统通知。升级保留旧的语音偏好，定时提醒默认关闭。系统若未允许准时闹钟，可在应用的特殊访问权限中允许「闹钟和提醒」。普通通知通道被禁用时无法发送。
2. 在私人环境点 AI 对话，说“我答应两分钟内把报告整理好”。也可说“下午四点我答应给设计组发方案”。后一句只为自己安排提醒，不发方案。看到本机待提醒数量更新后可以停止对话。网络断开不会影响已交给手机的事项。
3. 在下一次对话可说“给设计组发方案改到今天下午五点”“发方案这件事取消了”或“已经完成了”。等手机同步后再退出。时间线状态和本机计数分别代表服务器记录及本机计划，都不能证明通知已显示。需要立即全部停用时在权限页取消勾选并保存，可离线操作。
4. 用系统设置关闭通知后，应用在下次启动、同步或闹钟唤起时检查权限并清理。撤销应用内授权也会删除手机上的加密提醒及已发通知，服务器的历史自述仍需用「删除记忆」单独处理。重新同意不会自动导入之前的记录。

## 权限和同步

- 只在 WSS 语音会话中，由已授权的手机连同原有设备标识、记忆、时间线和多模态标志发送 X-Vision-Local。其值为一次授权生成的 32 位随机十六进制标识。服务器仍校验配对口令和设备，授权标识不替代认证。0.15 无此标识，只使用既有前台能力。
- [服务端](../personal_agent/local_follow.py)只对语义判断为本人承诺、原文明确表态且时间可解析的事项设置授权关联。范围是北京时间、未来三天内的部分表达，支持相对分钟、明确的今明后天和时刻。单独“下午四点”解释为今天，已过的时刻不自动顺延。未明确时间、其他人、假设和会议候选无本地计划。改期需能定位原事项。转写和模型均可能出错，复杂多时刻表达请拆开说。
- 建连及新增、更正、完成、取消和删除时，服务经原连接发送 local 事件。items 是当前授权下的完整列表，含字符串 id、毫秒 due 和原话 text。删除源记录自动清理关联。重连以同一授权恢复，改期产生新编号。由手机接管的定时承诺跳过同会话的主动建议，减少重复打扰。关闭手机授权不会自动关闭另行授权的前台主动建议。
- [手机](../android/src/main/java/lab/vision/LocalAgenda.kt)将事项和已处理状态用 Android Keystore 密钥及 AES-GCM 加密，绑定授权标识。单次最多 256 项。AlarmManager 只安排最近一个时刻，使用不可变、显式 PendingIntent。允许精确闹钟时同时保留非精确兜底，时间到、重启解锁、更新应用、时间变更和恢复前台时重新检查。只补发一小时内遗漏的事项。提交本地状态后才发通知，重复唤醒不重复发布。发布瞬间崩溃仍可能漏报。
- 通知使用 VISIBILITY_SECRET，内容由系统通知服务处理。请注意手表、通知读取应用和厂商系统的转发策略。后台接收器不请求网络、相机或麦克风。无常驻服务，系统强行停止、关机未解锁、极端省电、时钟错误或应用权限变化均可能导致延迟或丢失。离线期间无法收到其他端的修改。不能用于安全告警。
- 限制跨设备推送、代发消息和外部写入。清除应用数据、卸载或回滚前应撤销授权。回滚包基于 94fba53，沿用签名和版本号 16。东京保留 rollback-0.15，回退前确认无正在使用的助理连接，再恢复旧目录及服务单元，避免直接覆盖用户数据库。

## 语音和视觉

[自然语音](../personal_agent/natural.py)在时间线会话使用 650 毫秒的服务端断句配置。前景候选判断与语音识别重叠运行。完成前景、隐私和原话检查后，普通问题可直接播放 Qwen 输出，不做记忆写入或工具调用。历史、任务、撤销等请求仍需独立处理。慢语速停顿、混合问句和身份识别仍有边界。

[视觉委托](../personal_agent/goals.py)用同一张图并行判断多个条件，画面变化时缩短下次采样等待。完全相同的字节可延后复检，定时复查和需要二次确认消失时不按普通重复帧跳过。没有复用旧命中作为新证据。

无显式委托的主动建议单独计时。通常距上次合格检查 8 秒才再次检查，省流为 22 秒。普通模式有时间线、有先前已确认场景时，每分钟最多允许一次提前的场景变化检查，距上次至少 2 秒。仍需连续稳定、画面变化、有效计划、前台空闲和模型证据，计入原有 60 次上限。动作仍有独立的工具授权与证据校验。普通摄像头连续 JPEG 很少逐字节相同，实物下节省幅度可能更小。

## 复跑

在 personal_agent 下运行 Python unittest，模块清单与 [release.sh](../personal_agent/release.sh) 一致。Android 使用既有离线构建和 testDebugUnitTest。额外的 [AgendaProbe](../android/src/androidTest/java/lab/vision/AgendaProbe.kt) 仅用于无私人数据的专用模拟器，不能在日常安装上运行。构建 assembleDebugAndroidTest 后在同一模拟器安装调试包和测试包，使用以下命令检查系统行为。

```sh
adb shell pm grant lab.vision android.permission.POST_NOTIFICATIONS
adb shell am instrument -w -e mode schedule -e delay 30 lab.vision.test/lab.vision.AgendaProbe
adb shell am kill lab.vision
adb shell dumpsys alarm | grep lab.vision
sleep 40
adb shell dumpsys notification | grep 'NotificationRecord(.*lab.vision'
adb shell am instrument -w -e mode check lab.vision.test/lab.vision.AgendaProbe
adb shell am instrument -w -e mode clear lab.vision.test/lab.vision.AgendaProbe
```

真实回放需另行授权计费。使用独立测试目录、已部署服务和服务测试配置，固定 none、keys、lamp、pet 四份 JPEG。在服务器的 pa 目录下运行 `python build/day_cases.py` 一次，保留同批输出。两次运行之间切换实际版本，old 参数本身不会降级服务。下列每批串行运行，每轮只允许一个测试连接。保留原始失败日志，额外重试用另一个文件名。

```sh
v=new
python -Bu build/verify_day.py "$v" qa talk quiet > "day16/$v-a.log"
python -Bu build/verify_day.py "$v" calendar revoke private finish > "day16/$v-b.log"
python -Bu build/verify_day.py "$v" watch pair edit > "day16/$v-c.log"
python -Bu build/verify_day.py "$v" history meeting > "day16/$v-d.log"
python build/day_metrics.py "$v"
```

[测试脚本](../personal_agent/verify_day.py)记录合成样本事件和独立转写，不保存用户素材。[统计脚本](../personal_agent/day_metrics.py)仅按测试窗口汇总计量和时延，取每个完整场景最后一次完成记录，失败需要另外报告。

其余验证使用同批素材。在独立测试主机的 pa 目录中，令 build 指向含测试脚本的目录，rev 指向固定的 0.15 或 0.16 服务目录。事先向测试进程注入已有的环境配置，不要在命令行填写密钥。相位对照用两版分别执行，断句诊断只在新版本执行。

```sh
rev=current
export PYTHONPATH="$(readlink -f "$rev"):$PWD/build"
hermes/.venv/bin/python -Bu -c 'from verify_phase import main,asyncio; asyncio.run(main())'
hermes/.venv/bin/python -Bu -m verify_endpoint
```

[视觉分段对照](../personal_agent/verify_phase.py)有普通和省流两档，先看台灯再换钥匙，有效计划为出门带钥匙。含无计划、忙碌、推理时画面已过期的对照。[断句诊断](../personal_agent/verify_endpoint.py)对同一双目标合成录音依次使用 520、760 和 650 毫秒静音阈值。测试脚本只用于合成资料，日志可能含合成转写。
