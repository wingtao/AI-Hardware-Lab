# 腾讯云东京 · Vision 部署与迁移

目标为东京轻量应用服务器 Lighthouse。域名继续使用 vision.wingtao.com。先做私网网关自检，后切换 DNS。原北京 ECS 使用的 Workbench 和 RAM 身份不能操作腾讯云。禁止将云开发环境的浏览器预览入口或 8766 直接公开。

## 一次性接入

1. 在[轻量应用服务器控制台](https://console.cloud.tencent.com/lighthouse/instance/index)核对东京、实例 ID、系统和公网 IP。确认自动化助手 TAT 在该实例可用且在线。若系统镜像缺少助手，按官方控制台指引安装，不能仅凭实例运行中判断助手可用。
2. 在[访问管理 CAM](https://console.cloud.tencent.com/cam)创建独立子用户 vision-codex，仅开启编程访问。不要使用主账号密钥。先用自定义策略授予 `tat:DescribeAutomationAgentStatus`，测试成功后再评估 `tat:RunCommand` 和 `tat:DescribeInvocationTasks`。查询任务输出可能涉及其他命令的敏感信息。
3. 在策略生成器里确认每项操作的资源级授权能力。命令执行必须尽量限定到目标实例，查看策略预览中是否包含其他资源。若无法限定，不要直接使用全账号执行权限，改用控制台手工初始化或专用发布通道。TAT 可在主机以高权限运行，脚本使用普通用户不能代替云侧权限控制。无需授予 CAM 管理、购机、DNS 或防火墙修改权限。
4. 将子用户的 SecretId 和 SecretKey 分别放入当前受信任云环境的个人变量 `VISION_TENCENT_SECRET_ID`、`VISION_TENCENT_SECRET_KEY`，应用到当前对话。不要发到聊天、写入脚本、上传截图或提交版本库。运维端将 `VISION_TENCENT_INSTANCE_ID` 固定为已核对的东京轻量实例 ID。停用时在 CAM 禁用对应密钥并解除环境绑定。

### 区分环境配置和接口权限

「更新环境」保存供将来启动的任务使用的配置。「应用到当前聊天」更新本次任务的运行环境，可能触发重连。两者都不会将个人保险库中的密钥值共享给其他用户。

在当前对话应用个人变量后，分别核对环境报告的变量绑定状态和新进程的实际可用性。若报告暂时为 unknown，等待环境重新连接。脚本遇到缺项只列出缺失的变量名，尚未调用腾讯云 API。此阶段无需轮换密钥或扩大 CAM 权限。重新连接后以新进程运行 status，确认助手在线后再做主机预检。

若新进程可以读取变量但 SDK 抛出 ClientNetworkError，先核实证书链。脚本让 SDK 优先使用 REQUESTS_CA_BUNDLE，其次 SSL_CERT_FILE，未设置时沿用 SDK 默认受信 CA。切勿关闭证书校验。

若 status 返回 UnauthorizedOperation，先只授予查询身份所需的权限。本次查询单台轻量实例时，腾讯云返回的鉴权资源为 `qcs::lighthouse:ap-tokyo:uin/<主账号 UIN>:instance/*`。该范围覆盖这个账号的东京轻量实例，动作只允许 `name/tat:DescribeAutomationAgentStatus`。不要将相同资源范围直接套用到 RunCommand。由 CAM 管理员将策略关联到专用子用户后重新运行 status，确认在线前不下发任务。

### 东京轻量实例的 CAM 范围

本次在 ap-tokyo 调用腾讯云 API 得到以下鉴权资源。按动作拆分策略，保留原助手查询授权，禁止给 RunCommand 使用区域通配符。主账号 UIN、实例 ID 和密钥不入库。

| 操作 | 腾讯云返回的资源 | 影响 |
| --- | --- | --- |
| `name/tat:DescribeAutomationAgentStatus` | `qcs::lighthouse:ap-tokyo:uin/<主账号 UIN>:instance/*` | 查询东京轻量实例的助手状态 |
| `name/tat:RunCommand` | `qcs::lighthouse:ap-tokyo:uin/<主账号 UIN>:instance/<目标实例 ID>` | 在一台实例上执行命令，可能拥有 root 权限 |
| `name/tat:DescribeInvocationTasks` | `qcs::lighthouse:ap-tokyo:uin/<主账号 UIN>:instance/*` 和 `qcs::tat:ap-tokyo:uin/<主账号 UIN>:command/*` | 即使按单台实例过滤，接口仍鉴权东京轻量实例和命令集合。可读取任务及输出 |

RunCommand 可以成功而 DescribeInvocationTasks 被拒绝。遇到这种情况，先恢复任务查询权限并检查已下发的任务，避免重复发布。不要将敏感信息写入命令或返回值。若不能接受任务查询范围，改由管理员在实例终端操作。助手在线仅代表控制通道就绪，必须以实际任务结果验证远程执行权限。

## 按需运维

安装环境与应用运行环境分离。从产品目录在受信任的 Python 3.12 虚拟环境中执行。SDK 仅部署端使用，网关镜像无需腾讯云凭据。

```bash
python -m pip install -r deploy/tencent-requirements.txt -r gateway/requirements.txt
(cd deploy && python -B -m unittest test_tencent_tat test_publish)
python deploy/tencent_tat.py status
python deploy/tencent_tat.py preflight
```

[发布工具](../deploy/tencent_tat.py)只接受东京 Lighthouse 目标。默认只查助手状态。`preflight` 以 ubuntu 用户检查系统、架构、443 和 8766 的监听、反向代理和 vision 账号。若默认用户不同或助手未上线，停止并核对镜像。命令不包含模型 Key、口令或云密钥。

首次初始化由管理员在确认系统及架构后完成，不由日常发布隐式提权。若为 Ubuntu 24.04 amd64，可复用[隔离引擎安装步骤](ecs.md#安装私有引擎和构建环境)，用新账号生成新口令。部署包校验通过后以 vision 身份运行 [deploy.sh](../deploy/deploy.sh) 的 install 或 local-image。百炼凭据仅通过私有方式配置，禁止把明文密钥写入 TAT 命令和输出。单独核实东京到北京百炼业务空间的访问权限、首音延迟和数据处理要求，首次使用合成素材。

```bash
python deploy/tencent_tat.py check
python deploy/tencent_tat.py publish
```

`check` 在已安装实例上执行网关自检。`publish` 先执行本地网关测试，再以 vision 发布已审核的网关源码。运行时文件仅用作基线校验。若校验失败需重新审核基础镜像。切换后自动核对鉴权、图像和回声，服务异常时由部署脚本尝试恢复上一版。超时先核实原任务是否完成，不盲目重复发布。仅在显式调用时发布，不监控任意分支。

### 凭据放在哪里

| 配置 | 使用位置 | 更新方式 |
| --- | --- | --- |
| 百炼 DASHSCOPE_API_KEY 和工作空间 DASHSCOPE_WORKSPACE_ID | 东京网关和个人助理服务都需要在运行时读取。开发环境仅在本地调用或经授权安全传输时需要相应配置 | 更新服务器专用账号的私有配置后执行部署脚本的 reload，重启 vision-pa，再验证两项服务。只改云开发环境个人变量、推送代码或重启旧容器均不会替换运行时值 |
| DEEPSEEK_API_KEY | 仅东京 vision-pa 需读取独立 text.env，云环境用于授权的配置传输 | 见[图文助理配置](voice.md#模型配置与回滚)，只重启 vision-pa，不应写入 gateway.env |
| VISION_TOKEN | 服务端保存，手机配对后在本机加密保存 | 独立于模型凭据。轮换该口令后手机需要重新配对 |
| 腾讯云管理凭据 | 仅受信任的部署环境需要 | 用于调用 TAT。不要放入网关、APK、固件或代码仓库。原北京 ECS 的运维凭据也不属于东京网关 |

网关容器创建时用 `--env-file` 注入配置。服务器文件权限 0600 限制访问，文件内容为明文，服务器管理员和有足够权限的部署身份仍能读取。不要将文件放进项目、提交历史、镜像、TAT 命令或日志。检查时只返回是否存在和权限是否正确。更新密钥后先验证新凭据，再停用旧凭据。

### 本机安装记录

东京系统为 Ubuntu 24.04 x86_64。专用用户 vision 已启用 linger 和 vision-docker.service，个人引擎来自 Ubuntu 包并解压在 ~/engine。构建目录为 ~/build-v1，使用 [build-noble.sh](../deploy/build-noble.sh) 和锁定哈希的 Python 依赖。部署目录为 ~/vision，配置保存在权限 0600 的 ~/.local/state/vision/gateway.env。首次配置时在实例上生成临时密钥对，用公钥加密工作空间和模型凭据后传输，解密后移除临时私钥。日常发布不需要重新传送模型密钥。

容器只映射到 127.0.0.1:8766。Caddy 的共享配置为 /etc/caddy/Caddyfile，站点位于 /etc/caddy/sites-enabled/vision.caddy。管理接口使用权限受限的 Unix 套接字。系统提示 dbus 升级需重启，在维护窗口安排重启并复测用户服务和网关，避免打断其他业务。

## 可选助理

0.8 新增同一站点内的可选助理分流。独立运行时、凭据更新和回滚边界见[个人助理部署](personal-agent-hermes.md#部署和回滚)。两项服务都在运行时，轮换百炼或配对配置后还需由 vision 用户重启 vision-pa，让新凭据生效。

## 切换与验收

东京入口已启用。手机配对见[操作步骤](setup.md#云端版手机配对)。迁移时重新生成了口令，旧服务器口令不可用于东京。以下步骤供复查和后续切换使用。

- 先核实原实例与其他业务情况。新机只将 127.0.0.1:8766 提供给反代。在轻量实例的防火墙以及系统防火墙核对 TCP 443。不为部署增加公网 SSH，不开放 8766。已有反代时只加入 Vision 的站点配置。
- 按[公网入口步骤](ecs.md#公网入口)准备[单站点配置](../deploy/vision.caddy)，在网关本地自检完成后才切换。由域名 DNS 管理账号记录原值和 TTL，只调整 vision 的 A 记录，在两台权威 DNS 检查完整的目标 IPv4，核实无冲突 AAAA。切换期间还要核对客户端实际解析，在旧缓存过期前避免发送口令。根域名、其他服务和 NS 保持不动。证书通过 TCP 443 的 TLS-ALPN-01 验证。
- 核验权威解析、证书链及主机名、根路径 200、未授权请求拒绝、带口令 WSS 101 和 ready、合成媒体回声、模型回答和真机延迟。新口令仅在服务器私有终端查看。失败时暂停切换并保留现场，不能自动回退到未备案的北京公网入口。
- 海外网关会处理手机上传的画面与声音，百炼使用北京业务空间。上线前评估实际数据路径、授权、服务条款和合规要求。
