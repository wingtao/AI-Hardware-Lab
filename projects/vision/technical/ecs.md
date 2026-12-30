# Vision 网关的 ECS 部署

首次在阿里云 ECS 实例详情中使用「远程连接」打开 Workbench。若提供免密登录，优先用该入口。也可通过云助手运行检查命令。用户自己的登录会话不会自动授权开发环境。无需为自动发布开放入站 SSH。

```bash
whoami
uname -m
grep '^PRETTY_NAME=' /etc/os-release
docker --version
```

## 从开发环境使用 Workbench CLI（已安装，待授权）

下载并在个人浏览器打开[单实例 RAM 配置页](ram.html)。仅输入主账号数字 UID 和北京实例 ID，在本地生成三段策略。账号管理员先从网页初始化 Workbench 服务角色，确认安全组影响。部署用的 RAM 用户只允许扮演指定角色，角色的实例操作只请求目标实例 ARN。该策略没有授予管理 RAM、修改安全组或购买资源的操作。实例内的命令仍可能以 root 执行，不能把这组授权当作只读权限。

无需终端的接入方式见[配置页第五步](ram.html)。在私有可信任务中绑定个人环境变量 `VISION_RAM_KEY_ID`、`VISION_RAM_KEY_SECRET` 和 `VISION_RAM_ROLE_ARN`。Workbench 在本地签名，代理替换的 HTTP 密钥占位符不适用。任务内的进程能读取环境变量，不要向共享用户或不可信代码开放凭证。

由助手在产品目录运行 `python3 deploy/ram_workbench.py`，无参数仅检查临时配置能否加载。通过后可用 `python3 deploy/ram_workbench.py exec -i "$INSTANCE_ID" -r cn-beijing -u "$ECS_USER" -c 'whoami && uname -m' --output json` 做首次验证，先确认安全组影响与远端用户名。脚本为本次命令创建独立的临时 HOME 和权限 0600 的配置，正常退出后清理。不要在调用期间保存环境快照。用完可解除变量绑定，永久撤销时还应在 RAM 停用对应密钥。自动发布定时器与 CLI 登录相互独立。

[阿里云 Workbench CLI 指南](https://help.aliyun.com/zh/ecs/user-guide/connect-to-an-instance-through-workbench-cli/)对应控制台的「本地连接」。客户端应安装在发起操作的机器上。要从云开发环境执行命令，需在该环境核对官方安装脚本并完成授权。个人电脑上的登录不会自动共享。先验证安装源和文档域名能通过 HTTPS 访问，再根据官方指引检查登录和连接所需的服务。首次仅在目标实例运行上方只读检查。不要在聊天或仓库中保存验证码、授权链接或长期凭据。

当前开发环境的客户端位于 `/workspace/vision-tools/bin/workbench`。按[凭证指南](https://help.aliyun.com/zh/ecs/user-guide/install-and-configure-workbench-cli-credentials)使用仅具备目标实例所需权限的 RAM 身份。可在云桌面终端执行 `workbench config --mode StsToken` 录入短期凭证，使用临时 HOME 时后续调用须指定同一目录。凭证过期后需重新授权。不要把凭证文件打包或保存进环境快照。

首次连接可能在实例安全组添加允许 Workbench 内网来源 `100.104.0.0/16` 访问 TCP 22 的规则，先确认影响范围。验证命令为 `workbench exec -i "$INSTANCE_ID" -r cn-beijing -c 'whoami && uname -m' --output json`。CLI 默认以 root 登录，已有非特权用户时用 `-u` 指定。仅在收到目标主机的真实输出后记录连接成功。

### 角色授权排查

若 GetCallerIdentity 成功，但 sts:AssumeRole 返回 AccountLevelIdentityBasedPolicy 和 ImplicitDeny，在 [RAM 用户授权](https://help.aliyun.com/zh/ram/user-guide/grant-permissions-to-the-ram-user)中检查 vision-codex 是否在账号级别绑定了 VisionAssumeDeploy。该策略的默认版本仅允许对 vision-deploy 的完整 ARN 执行 sts:AssumeRole。仅创建策略不会生效。角色的信任策略和 ECS 操作权限分开核对。无需向部署用户开放 RAM 管理或策略列表权限。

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

首次安装生成仅用户可读写的 `~/.local/state/vision/gateway.env`。切勿分享内容。默认只在 127.0.0.1:8766 提供服务。自检覆盖健康、拒绝未授权请求、合成帧和音频回声。配置百炼时通过服务器私有编辑器在该文件增加 DASHSCOPE_API_KEY 后重新运行 install 以重建容器，注意这会切回离线版本。有更新时再运行 sync。手机还需 [WSS 入口](setup.md)，不要公开 8766。

## 可选的自动发布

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
