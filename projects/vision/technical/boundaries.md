# Vision 0.17 · 从一句话到系统通知

[验收与限制](../progress/assistant-0.17.md) · [原有权限与手机调度](follow.md) · [手机联调](setup.md)

## 日常用法

覆盖安装后，在「设置与隐私 → 对话模式与隐私」开启自动记忆、本机定时提醒，允许系统通知。先说“我答应两分钟内整理好报告”。听到确认后看一下本机待提醒数。系统不允许精确闹钟时可能晚到。说“这件事取消了”或“整理报告已经完成了”，等本机计数减少再停止采集。关闭应用内授权可离线清除。退出前台后不继续观察、听音或运行模型。系统强行停止、手机关机或未解锁时不保证通知，错过一小时后不补发。

说“看见台灯只记录一次，看见水杯提醒我喝水”时，两件事在同一句交代。结束采集后不会继续看画面。全员同意后才能记录会议。追问“刚才会议上还有哪些事没定”只检索已授权的归档。问本人事项和问全部会议分工的范围不同。

## 实现与边界

- [语音入口](../personal_agent/natural.py)采用 1250 毫秒静音阈值处理时间线会话。服务端不把两段独立转写拼成一条授权。前景分类与 ASR 并行。[声音判断](../personal_agent/acoustic.py)对模型判定为单一近讲的片段另查一秒窗口，最高均方根幅度不足 1000 时不授权。低声说话、耳机增益低可能漏掉。响亮的电视和旁人仍可能被误认，不能当作声纹验证。普通只读问答仍可流式播放，涉及先后关系、最后决定和会议分工时走历史检索。
- [视觉任务](../personal_agent/goal_tools.py)对没有既存委托、各条件和动作均可从原文逐字定位的一次性新任务，在一次 Hermes 工具请求中核对全部草案。模型必须按顺序逐项返回一致的目标和动作，任一项不确定即拒绝整批。没有绕过前景、隐私、可见性、授权范围、次数、过期检查。指代、补充、持续观察或复查仍走完整规划。删除清除正在服务本人的进程，保留尚未处理任何用户内容的空闲进程。
- [省流检查](../personal_agent/perception.py)保留 22 秒间隔。时间线启用且已确认上一场景时，5 秒后可用一次缩略图试探。16×12 RGB 平均绝对差至少 35 才等第二张确认，连续稳定才调用模型。未达到变化标准或两次仍不稳定就等常规窗口。每 180 秒至多一次提前推理，仍计入会话 60 次限制。普通模式沿用 8 秒间隔，每分钟最多一次提前至 2 秒。无计划、忙碌、证据过期和一分钟内重复打扰保护继续生效。
- [定时事项](../personal_agent/local_follow.py)只接受已授权的明确个人承诺。单句自我更正要求日期明确、前后动作相同，仅校正时刻，保留原话。并列承诺须有独立日期、明确时刻、完整动作且模型逐项确认，2–4 项同一事务写入。有重复或不能确定时不部分写入。只承诺提醒本人，不向外发送资料。
- [Android 确认](../android/src/main/java/lab/vision/Assistant.kt)处理 local 全量快照。新建或改期的 say 事件可携带 requiresLocal 数组，列出本轮新增的事项 ID。手机核对当前连接内成功安排的全部未到期 ID 及本机授权。任一缺失便提示未确认。成功表示已安排本机提醒，实际通知仍由系统控制。旧手机会忽略新增字段。勿用客户端播报回执代替系统或听感验收。

## 在专用测试环境复跑

所有云端回放需要已授权计费的独立测试身份和无隐私合成素材。使用服务器的 pa 目录和已注入环境变量的测试进程。不要导出真实密钥、访客语音或设备数据库。把脚本放在 build 下，准备与 [0.16](follow.md#复跑)相同的 JPEG 和讨论文件。服务单次只接一个会话，顺序执行。每个版本单独部署，记录摘要和时间。下列 b16、f17 只用于文件命名。传给测试器的 new 表示开启两版都支持的本机授权协议。

```sh
py=hermes/.venv/bin/python
export PYTHONPATH="$PWD/build"
"$py" -Bu build/boundary_cases.py
v=f17
"$py" -Bu build/verify_boundary.py new os pause multi selfedit sequence unknown two >"day16/$v-a.log"
"$py" -Bu build/verify_boundary.py new repeat vision held minutes >"day16/$v-b.log"
"$py" -Bu build/verify_day.py new qa talk quiet calendar revoke private finish >"day16/$v-c.log"
"$py" -Bu build/verify_day.py new watch pair edit history meeting >"day16/$v-d.log"
grep '^failed ' day16/"$v"-*.log
"$py" -Bu build/day_metrics.py "$v"
"$py" -Bu build/verify_endpoint.py split
PYTHONPATH="$(readlink -f current):$PWD/build" "$py" -Bu -c 'from verify_phase import main,asyncio;asyncio.run(main())'
```

[素材](../personal_agent/boundary_cases.py)在原 28 句之外增加 22 段，生成一次重复使用。[回放](../personal_agent/verify_boundary.py)校验任务、图像和实际下发列表。身份随机且独立，时刻按北京时间，上午复跑保证“今天下午”的目标还未过期。日志存于私有目录，禁止用个人素材。统计以完成组为单位，重试保留新文件并另报原失败。脚本输出中 local 事件的 items 仅用于测试。

## 模拟器

用隔离的 API 33 官方 x86 模拟器和同签名调试包，另构建 assembleDebugAndroidTest 安装测试包。先按 [0.16 步骤](follow.md#复跑)开启通知。仅在专用模拟器执行，测试会替换本机授权。下列 payload 文件只包含合成测试第一次下发的完整 JSON 数组，必须在截止时间前留足软件模拟器启动时间。它没有网关凭据。真实回放器在随后会模拟原设备完成任务，离线分支专门验证只收到第一份快照时的行为。不能推断离线端能收到服务器的新修改。

```sh
probe=lab.vision.test/lab.vision.AgendaProbe
adb shell cmd connectivity airplane-mode enable
adb shell am instrument -w -e mode reschedule "$probe"
adb shell dumpsys alarm | grep lab.vision
adb shell cmd notification list | grep lab.vision
adb shell am instrument -w -e mode cancel "$probe"
grep '^snapshot device ' day16/f17-a.log | head -1 | cut -d' ' -f3- > items.json
adb shell am instrument -w -e mode snapshot -e payload "$(base64 -w0 items.json)" "$probe"
adb shell dumpsys alarm | grep lab.vision
adb reboot
adb wait-for-device
```

reschedule 使用 35、40、95 秒，分别在旧截止之后和新截止之后检查，再取消。snapshot 模式重复应用同一快照两次。重启完成并解锁后等待系统分发开机广播，不启动 App，不主动触发检查。用 dumpsys alarm 比对恢复的 origWhen，再锁屏等到期。检查系统通知列表、锁屏可见内容和通知的可见性。最后用 check 验证无剩余计划，用 cancel、clear 清理。测试不会授予相机或麦克风权限。

## 不调用模型的资源对照

在 personal_agent 目录使用含 Pillow 的 Python 3.11/3.12。fixture 指向含 lamp.jpg、keys.jpg 的合成测试目录。两次运行仅切换被测的 perception.py。

```sh
here=$PWD
old=$(mktemp -d)
git show 6cb5371:projects/vision/personal_agent/perception.py > "$old/perception.py"
(cd "$old" && PYTHONPATH="$here" python3 -B -m verify_budget "$fixture")
python3 -B -m verify_budget "$fixture"
```

[预算脚本](../personal_agent/verify_budget.py)用虚拟单调时钟驱动两版真实的场景筛选和图片处理，以不发言的本地替身统计模型调用次数。结果不含耗时等待和真实手机电池测量。

## 回退

手机回退前撤销本机提醒并确认清空，使用同签名、安装版本号 17 的 0.16 回退包。不要直接卸载，否则配对状态也会丢失。服务器以 vision 用户操作，只切换个人助理。保持独立的模型配置不变，保留用户数据库。先确认没有使用中的助理连接。以下命令须在东京对应目录运行。

```sh
set -eu
cd "$HOME/pa"
test -f rollback-0.16/vision-pa.service
if ss -ntH state established 'sport = :8767' | grep -q .; then exit 1; fi
ln -sfn "$(readlink -f rollback-0.16)" current
install -m 600 current/vision-pa.service "$HOME/.config/systemd/user/vision-pa.service"
systemctl --user daemon-reload
systemctl --user restart vision-pa.service
systemctl --user is-active vision-pa.service
ss -ltnH 'sport = :8767' | grep 127.0.0.1
```

服务回退不撤销已交给手机的事项。验证服务后仍应以合成输入检查会话。若服务原有配置、文件权限或机器发生变化，应重新检查目标目录。

## 复核证据

在同一 pa 目录中运行 `python3 build/score_boundary.py b16` 和 `python3 build/score_boundary.py f17`，参数使用现场的日志前缀。[规则脚本](../personal_agent/score_boundary.py)只从测试事件和合成回读核对时刻、委托数量、静默保护、问答关键词与纪要必需项。observed 表示规则找到对应证据，review 要逐条查缺项，missing 或 incomplete 表示缺日志。不能把命中词数当作正确率。每次保留最初的错误结果，结合实际转写和后续计划人工判断。系统计时观察点与语音端的答复分开检验。

## 额外语句与停顿对照

复现整批基准时使用提交 3c7f5e6 的服务端。修订版对本机已授权事项改期时，只有在校验新时间后才替换原话。说“交报告的时间换到明天下午两点”后，仍需核对手机收到的新时刻。若语音识别把事项听错或无法匹配，原安排可能还在。

仅在上文的专用测试环境中，使用已备好合成素材和服务端依赖的 pa 目录。两项试验使用临时身份、回环地址与独立存储，均会产生模型调用费用。先明确选择被测版本所在的目录，按 0.16、整批构件顺序分别测新增语句，只对整批构件做一次停顿试验。不能用正式用户录音。

```sh
rev=rollback-0.17-base
export PYTHONPATH="$(readlink -f "$rev"):$PWD/build"
hermes/.venv/bin/python -Bu -m verify_fresh new
hermes/.venv/bin/python -Bu -m verify_vad synthetic
```

[语音对照](../personal_agent/verify_vad.py)核对模型实际返回的端点类型，换独立身份测试简短取消。每个条件都要逐条核对转写、计划列表、静默记录、播报与取消后画面。仅收到“好的”不能判定两项都已执行。
