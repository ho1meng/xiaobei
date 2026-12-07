# 味律独立实例

此目录用于在现有 Linux Docker 主机旁部署独立的小贝。它不接管宿主机或已有项目。现有默认 Docker 配置的宽权限不适用于本实例。

## 构建与验收

`Build WEILV Image` 工作流在 GitHub Linux runner 上从当前 Fork commit 和 `openclaw.version` 的引擎 commit 构建。主机只加载通过检查的镜像，不编译引擎。构建不用企业证件、SSH 私钥、网站部署 token 或模型密钥。

工作流先运行 `python3 -B -m unittest discover -s test/weilv`，再构建原版基础镜像及本目录的 overlay，使用相同 Compose 限额启动一次无模型调用的健康检查和浏览器冒烟检查。检查不通过时不发布镜像，不扩大权限以跳过失败。

镜像包含该 Fork 的源 commit；发布资产中的 SHA-256 校验与 commit 信息必须匹配。所有服务器配置、实际凭据、账号登录态和客户数据留在私有实例，不能提交本目录。

## 私有运行配置

在实例目录创建权限 0600 的 `runtime.env`，配置本项目的 `XIAOBEI_MODEL_BASE_URL`、`XIAOBEI_MODEL_ID`、`XIAOBEI_MODEL_API_KEY`。当前指定接口为 `https://api.muzeai.top/v1`，模型为 `gpt-6.1-sol`，通过 OpenAI Chat Completions 协议接入。所有 crew 的默认模型均指向该模型，不配置其他供应商后备；JSON 只保存密钥变量引用。65536 上下文和 8192 输出是本实例的使用预算，不代表供应商最大能力。未配置自定义模型时，才支持原有 `AWK_API_KEY` 配置。

`image.env` 只包含已核验的 `XIAOBEI_IMAGE=xiaobei:weilv-<commit>`。Compose 的 `env_file` 读取固定文件，避免 shell 或全局同名 token 覆盖它。不要把整个网站 env 复制进来。第一方询盘接入使用专用 `INQUIRY_AUTOMATION_URL` 和 `INQUIRY_AUTOMATION_TOKEN`，不能传入网站部署凭据。

```bash
env -i PATH=/usr/local/bin:/usr/bin:/bin docker compose --env-file ./image.env -f ./compose.json config --quiet
env -i PATH=/usr/local/bin:/usr/bin:/bin docker compose --env-file ./image.env -f ./compose.json up -d --no-build
```

首次启动从镜像 seed 初始化空的 `xiaobei-weilv-openclaw` 卷，载入业务知识和任务说明。重启不会覆盖现有配置、登录态或客户数据；发现其他实例或部分初始化数据时停止。浏览器状态位于独立的 `xiaobei-weilv-browser` 卷。管理面只映射宿主回环端口 18789、6080，远程使用 SSH 隧道。

启动前重新确认可用内存至少 7168 MiB（预留 4096 MiB 加本服务上限 3072 MiB）、磁盘至少 30 GiB，端口及卷名无冲突。加载镜像前后和启动后核对原有容器状态。若不满足条件，则停止部署并保留已准备文件。

## 运行能力与任务状态

本实例的抖音、小红书图文入口已改为 `selfhosted-browser`；Compose 和镜像禁用供应方签名服务，部署不注入 OFB_KEY。按 [DOMESTIC.md](DOMESTIC.md) 使用新的登录、账号绑定、请求准备及单次提交命令。代码的离线验证不代表实号发布验收；私信收发、留资卡及视频仍不支持这条独立路由。

初始化会关闭未绑定渠道和默认心跳，单任务并发，CPU 上限 1.5 核、内存 3072 MiB、浏览器串行。不挂宿主目录或 Docker socket，不开启 SYS_ADMIN、SYS_PTRACE、host network 或不受限制的 seccomp。

`business-knowledge.md` 是产品事实；`mission.md` 是本实例流程，部署至主工作区。原版 crew 模板保持原有职责。初始化只是准备，不自动建立周期任务或宣称账号已注册。

模型、发布与收信账号、第一方询盘连接器验证成功后，通过原生 Automations 建立运营及跟进任务，并回读任务 ID、时区、下次执行时间和真实回执。当前代码不包含已验收的网站连接器、自动报价单或平台账号；缺项在验收中明确记录，不靠占位配置代替。

商业采集按原 LICENSE 的限制另核验；此实例先使用原创内容、自有询盘和主动咨询。保留原项目许可证和署名。
