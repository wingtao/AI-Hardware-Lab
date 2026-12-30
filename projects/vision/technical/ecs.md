# Vision 网关的 ECS 部署

首次在阿里云 ECS 实例详情中使用「远程连接」打开 Workbench。若提供免密登录，优先用该入口。也可通过云助手运行检查命令。用户自己的登录会话不会自动授权开发环境。无需为自动发布开放入站 SSH。

```bash
whoami
uname -m
grep '^PRETTY_NAME=' /etc/os-release
docker --version
```

## 从开发环境使用 Workbench CLI（已验证远程执行）

下载并在个人浏览器打开[单实例 RAM 配置页](ram.html)。仅输入主账号数字 UID 和北京实例 ID，在本地生成三段策略。账号管理员先从网页初始化 Workbench 服务角色，确认安全组影响。部署用的 RAM 用户只允许扮演指定角色，角色的实例操作只请求目标实例 ARN。该策略没有授予管理 RAM、修改安全组或购买资源的操作。实例内的命令仍可能以 root 执行，不能把这组授权当作只读权限。

无需终端的接入方式见[配置页第五步](ram.html)。在私有可信任务中绑定个人环境变量 `VISION_RAM_KEY_ID`、`VISION_RAM_KEY_SECRET` 和 `VISION_RAM_ROLE_ARN`。Workbench 在本地签名，代理替换的 HTTP 密钥占位符不适用。任务内的进程能读取环境变量，不要向共享用户或不可信代码开放凭证。

由助手在产品目录运行 `python3 deploy/ram_workbench.py`，无参数仅检查临时配置能否加载。通过后可用 `python3 deploy/ram_workbench.py exec -i "$INSTANCE_ID" -r cn-beijing -u "$ECS_USER" -c 'whoami && uname -m' --output json` 做首次验证，先确认安全组影响与远端用户名。脚本为本次命令创建独立的临时 HOME 和权限 0600 的配置，正常退出后清理。不要在调用期间保存环境快照。用完可解除变量绑定，永久撤销时还应在 RAM 停用对应密钥。自动发布定时器与 CLI 登录相互独立。

[阿里云 Workbench CLI 指南](https://help.aliyun.com/zh/ecs/user-guide/connect-to-an-instance-through-workbench-cli/)对应控制台的「本地连接」。客户端应安装在发起操作的机器上。要从云开发环境执行命令，需在该环境核对官方安装脚本并完成授权。个人电脑上的登录不会自动共享。先验证安装源和文档域名能通过 HTTPS 访问，再根据官方指引检查登录和连接所需的服务。首次仅在目标实例运行上方只读检查。不要在聊天或仓库中保存验证码、授权链接或长期凭据。

当前开发环境的客户端位于 `/workspace/vision-tools/bin/workbench`。按[凭证指南](https://help.aliyun.com/zh/ecs/user-guide/install-and-configure-workbench-cli-credentials)使用仅具备目标实例所需权限的 RAM 身份。可在云桌面终端执行 `workbench config --mode StsToken` 录入短期凭证，使用临时 HOME 时后续调用须指定同一目录。凭证过期后需重新授权。不要把凭证文件打包或保存进环境快照。

首次连接可能在实例安全组添加允许 Workbench 内网来源 `100.104.0.0/16` 访问 TCP 22 的规则，先确认影响范围。验证命令为 `workbench exec -i "$INSTANCE_ID" -r cn-beijing -c 'whoami && uname -m' --output json`。CLI 默认以 root 登录，已有非特权用户时用 `-u` 指定。仅在收到目标主机的真实输出后记录连接成功。

### 角色授权排查

若 GetCallerIdentity 成功，但 sts:AssumeRole 返回 AccountLevelIdentityBasedPolicy 和 ImplicitDeny，在 [RAM 用户授权](https://help.aliyun.com/zh/ram/user-guide/grant-permissions-to-the-ram-user)中检查 vision-codex 是否在账号级别绑定了 VisionAssumeDeploy。该策略的默认版本仅允许对 vision-deploy 的完整 ARN 执行 sts:AssumeRole。仅创建策略不会生效。角色的信任策略和 ECS 操作权限分开核对。无需向部署用户开放 RAM 管理或策略列表权限。

## 共享主机的边界

- 专用账号 `vision` 不加入 sudo 或 docker 组，主目录权限 0700。独立的用户级 Docker 只管理本产品。主机上其他服务使用各自的账号、数据目录及端口。
- [账号资源上限](../deploy/vision.slice.conf)通过 `/etc/systemd/system/user-<vision UID>.slice.d/vision.conf` 生效。0.9 核、640 MiB 内存软阈值、800 MiB 硬上限和 384 个任务覆盖该账号的用户服务。容器限 384 MiB、96 个任务，日志每份 5 MiB，最多两份。这些值是 PoC 预算，不能用来推算并发容量。构建用用户级 systemd，在同一预算内运行。
- 只映射 `127.0.0.1:8766`。域名确认后先查现有 80/443 监听和证书归属，在共享反向代理中仅新增 Vision 子域名。转发 /ws/echo 和 /ws/live，保留 Authorization 和 WebSocket 升级，设置限速与连接数限制，不对公网转发 /health。勿公开 8766 或直接覆盖整份代理配置。
- 维护时只操作自己的容器或用户服务。避免全局 Docker 清理、改系统 Docker 配置、重启宿主机或统一改防火墙。日志轮换不限制镜像大小，使用 `docker system df` 和 `df -h` 定期复核空间，保留当前镜像、基础镜像和可回退版本。

### 安装私有引擎和构建环境

适用于 Ubuntu 24.04 amd64。管理员检查账号和端口无冲突，创建专用锁定密码账号，安装 Ubuntu 的 uidmap、rootlesskit、slirp4netns，核对 /etc/subuid 和 /etc/subgid。使用 `loginctl enable-linger vision` 启用用户级服务。按实际 UID 放置上述资源配置后执行 `systemctl daemon-reload`。仅用发行版签名索引下载 docker.io、containerd、runc 和 docker-buildx，使用 dpkg-deb -x 解包到该用户的 ~/engine，链接 buildx 到 ~/.docker/cli-plugins/docker-buildx。私有引擎不随系统自动升级，需复核安全更新，另建目录验证后再切换。

将 [引擎单元](../deploy/vision-docker.service) 放在 ~/.config/systemd/user/，服务器端的部署命令均以 vision 身份执行。Workbench 的非交互登录可能没有用户级会话环境，每次先设置以下变量。

```bash
export PATH="$HOME/engine/usr/bin:$PATH"
export XDG_RUNTIME_DIR="/run/user/$(id -u)"
export DOCKER_HOST="unix://$XDG_RUNTIME_DIR/docker.sock"
systemctl --user daemon-reload
systemctl --user enable --now vision-docker.service
docker info --format '{{json .SecurityOptions}}'
```

首次安装可用离线包。若上传通道或 Docker Hub 不可用，在独立工作目录保留 gateway 和 deploy 的源码结构，运行 [本机构建脚本](../deploy/build-noble.sh)。它只下载并解包 Ubuntu 运行库，使用 [Python 3.12 锁文件](../deploy/python312-linux-amd64.lock) 验证 wheel 哈希，不在宿主机安装 Python 依赖。可在 systemd-run 中用 --setenv=VISION_PYPI_INDEX=https://mirrors.aliyun.com/pypi/simple/ 指定索引。若下载较慢，可预先按锁文件下载 wheel 到工作目录的 wheelhouse，构建命令添加 `--setenv=PIP_NO_INDEX=1 --setenv=PIP_FIND_LINKS="$PWD/wheelhouse"`。北京实例使用后一种方式，缓存位于 ~/build-v1/wheelhouse。修改依赖时重新核对锁文件与 requirements.txt。构建和首次安装示例适用于 ~/vision 尚不存在的情况。

```bash
systemd-run --user --wait --pipe --collect --working-directory="$PWD" \
  --setenv=PATH="$PATH" --setenv=DOCKER_HOST="$DOCKER_HOST" bash deploy/build-noble.sh
test ! -e "$HOME/vision" && cp -a deploy "$HOME/vision" && "$HOME/vision/deploy.sh" local-image
~/vision/deploy.sh check
```

## 离线安装和验证

部署包面向 Linux x86_64。需要专用普通用户、可工作的 Rootless Docker、Bash、curl、flock、OpenSSL 和 Git。使用该用户运行，避免加入 root 权限的 docker 组。包内包含网关镜像，不含 Docker 引擎。可信构建机可在产品目录执行 `./deploy/package.sh "$HOME/Vision-ECS-amd64.tar.gz"`，记录输出的 SHA-256。经 Workbench 上传到部署用户主目录后核对哈希，首次解压到新建目录。

```bash
cd "$HOME"
sha256sum Vision-ECS-amd64.tar.gz
# 核对哈希一致后执行以下命令
mkdir -m 700 vision && tar -xzf Vision-ECS-amd64.tar.gz -C vision
~/vision/deploy.sh install
~/vision/deploy.sh check
```

首次安装生成仅用户可读写的 `~/.local/state/vision/gateway.env`。切勿分享内容。默认只在 127.0.0.1:8766 提供服务。自检覆盖健康、拒绝未授权请求、合成帧和音频回声。配置百炼时通过服务器私有编辑器在该文件配置 DASHSCOPE_WORKSPACE_ID 和 DASHSCOPE_API_KEY 后执行 `~/vision/deploy.sh reload`，使用当前镜像重建容器。不要将明文密钥放入命令参数或 Workbench 历史。reload 失败时核查配置文件，旧容器仍使用原来的环境。手机还需 [WSS 入口](setup.md)，不要公开 8766。

## 公网入口

北京实例使用 Ubuntu 的 Caddy。无现有反代时才初始化 [共享配置](../deploy/Caddyfile) 对应的 /etc/caddy/Caddyfile 和 [服务覆盖配置](../deploy/caddy-admin.conf) 对应的 /etc/systemd/system/caddy.service.d/admin.conf。私有管理套接字在 /run/caddy 下。每个域名单独维护一个站点文件。已有反代的主机只合入本站规则，不能覆盖共享配置。

[Vision 站点](../deploy/vision.caddy) 放在 /etc/caddy/sites-enabled/vision.caddy。只允许携带 Bearer 头的 GET WebSocket 升级请求进入 /ws/live 和 /ws/echo，网关再核验口令。GET / 在 Caddy 直接返回静态 HTTPS 连接提示，不携带服务状态或凭据，不转发健康检查，不开启访问日志。关闭 HTTP 跳转和 HTTP-01 验证，使用 TCP 443 上的 TLS-ALPN-01。签发时需要公网直达该端口，不经过其他 TLS 终止代理。没有配置额外的应用层限速，多人使用前需补上限速和配额。

1. 确认已完成备案与接入。给 wingtao.com 增加 A 记录，主机记录 vision，值为目标 ECS 当前公网 IPv4。确认权威 DNS、公共解析都指向该 ECS，无冲突的 AAAA 记录。
2. 核对安全组入方向 TCP 443 以及端口占用情况。此方案不需要开放 80、8766 或新增公网 SSH。未确认 DNS 前不启动公网服务。
3. 首次安装执行 `systemctl daemon-reload` 和 `caddy validate --config /etc/caddy/Caddyfile`。就绪后执行 `systemctl enable --now caddy`。已运行的共享代理后续只执行配置校验和 `systemctl reload caddy`，避免无关站点停机。
4. 从实例外验证证书链、主机名和 WebSocket。GET / 应返回 200，/health 和未带凭据的 WebSocket 请求应返回 404，错误口令的升级请求返回 403。可信客户端带正确口令应收到 101 和 ready。只有 /ws/live 使用模型，真实问答会计费。测试用的临时自签证书不能用于手机公网访问。
5. 配对只需要 gateway.env 的 VISION_TOKEN。通过有权限的私有终端单独查看该字段，不打印整份环境文件。更换口令后用 reload 重建网关。密钥与口令不得入库。

### 两个账号的备案准备

- 域名账号核对 wingtao.com 持有人实名信息与拟备案主体的关系。域名注册、实名认证和可备案检测均不能证明已完成 ICP 备案。账号不同本身无需迁移域名。
- 在[阿里云备案中心](https://beian.aliyun.com/)用拟办理备案的账号检查主体及云资源资格。若主体已有阿里云备案，优先用原备案账号。若没有，可先用购买北京 ECS 的账号核验。需要其他账号的实例时，由实例账号按控制台指引授权。
- 申报时填写根域名 wingtao.com，按真实服务用途和已有主体备案情况选择办理类型。涉及证件、人脸或短信核验的步骤由本人在官方页面完成。按审核要求处理现有解析和站点，避免影响同机其他服务。
- 等待期间暂停公网联调，按[联调手册](setup.md)做手机自检和本地网关回声。备案通过并确认阿里云接入生效后，复测 HTTPS、WSS、回声。若仍重置，用新的复测时间和状态联系阿里云。

### 证书连接超时

先核对权威和公共 DNS，再对比 ECS 当前公网地址。`systemctl is-active caddy` 和 `ss -ltn` 只能说明服务和监听状态。若 ACME 的 TLS-ALPN-01 报 Timeout during connect，先核实系统防火墙、实例绑定的安全组入方向 TCP 443 及上游网络 ACL。仅在所需安全组添加规则，检查共用范围，不要为排障开放内网网关端口。Caddy 自动退避重试，避免频繁重启触发签发限制。签发后还需从公网检查证书和升级响应。

### TLS 握手时连接重置

1. 同一手机同一网络先用 App 检查连接，再从浏览器无痕窗口打开根路径。记录北京时间与两边结果。普通 HTTPS 的协议协商、连接复用及握手数据都可能有差异。
2. 对照该时段的网关响应、证书验证结果和 TCP 收发方向。若需观察流量，限本站端口和短时间窗口，仅汇总方向、标记、时间、长度，不保存地址或报文内容。共享入口有其他业务时先隔离观测范围。TLS 完成前发生的重置可能没有 HTTP 访问日志。
3. 对比初始握手往返时间与首批数据后收到 RST 的时间间隔。若实例在发送 TLS 数据前即收到外部 RST，核实公网链路、云端接入和网络防护事件，仅凭 TCP 标记无法确定发送方。不要关掉证书校验或开放额外端口。
4. 在[阿里云备案中心](https://beian.aliyun.com/)查询根域名的备案状态，再由办理备案的账号核对阿里云接入状态。若确认正常，向云厂商提供时间、区域、域名、端口及脱敏时序，请核查公网入口。工单勿附口令、密钥或完整抓包。

## 用 Workbench 按需发布

在已配置个人变量和网关 Python 依赖的可信开发环境，从产品目录执行以下命令。无需在服务器保存 Git 凭据。

```bash
(cd deploy && python3 -B -m unittest test_publish)
python3 deploy/publish.py "$INSTANCE_ID"
```

发布脚本先运行本地网关测试。只传 app.py、providers.py、Dockerfile 和 requirements.txt，后两项只用于基线校验。用 vision 身份在同一条远程命令中校验包、构建并验证，服务端用文件锁防止并发切换。重复发布相同内容只做自检。切换会短暂中断会话。失败后先检查旧版本是否恢复，再处理失败版本或配置。Workbench 的临时 HOME 使用独立守护进程，退出时请求关闭该进程的会话。遇到 Forbidden.ResourceSessionLimit 时等待空闲回收，不批量断开他人会话。

## 可选的 Git 定时发布

只在已确认仓库可访问、已发布并保护 `deploy/vision` 分支之后启用。限制该分支的写权限，发布的 Python 能读取网关密钥。私有仓库用服务器上专用的只读仓库凭据，不把凭据写进 URL。以下命令由部署用户首次执行，要求用户级 systemd 和 Rootless Docker 在注销后仍运行。

```bash
git init --bare ~/vision-releases.git
git --git-dir="$HOME/vision-releases.git" remote add origin https://github.com/wingtao/AI-Hardware-Lab.git
~/vision/deploy.sh sync
# 确认首次同步成功后启用定时检查
mkdir -p ~/.config/systemd/user
cp ~/vision/vision-sync.{service,timer} ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now vision-sync.timer
systemctl --user list-timers vision-sync.timer
```

定时器约每五分钟检查一次。仅复制 gateway 下的 app.py 和 providers.py，依赖或 Dockerfile 有变动需重新审查打包。切换版本会中断会话。自检失败时尝试恢复旧容器，跳过同一失败提交。用 `journalctl --user -u vision-sync.service` 排查，提交修复后重新同步。停用用 `systemctl --user disable --now vision-sync.timer`。此机制只能发布网关，无法远程管理主机。
