# 个人文库与登录

## 站内个人登录码

1. 打开侧栏「创建个人文库」，复制整段 YK 登录码，单独存入密码管理器。确认保存后创建文库，当前访客的主题、论文文字、问答和已保存的笔记会一同保留。无需跳转第三方账号。
2. 状态为「已同步」时可以退出。下次在任一设备展开「登录个人文库」，输入同一码即可恢复。登录已有文库会清空当前访客会话。不能用邮箱、昵称、GitHub 身份或下载包代替登录码。
3. 「下载我的数据」可选择全部主题或当前主题，点击「生成资料包」后下载 ZIP。研究笔记和问答用 Markdown 阅读，筛选结果含 CSV、BibTeX 和 RIS。data.json 供后续处理。PDF 原件只有本次会话内仍可用时才可选带出。下载包未加密，请妥善保管。

登录码只在创建时展示，任何持码人均可读写文库。请勿分享登录码。若丢失但页面仍开着，立即下载备份。未保存的表单、检索结果、PDF 原件和草稿不会恢复。两个窗口进行冲突编辑时，旧版本会提示先备份并重新登录，避免覆盖新版本。不要在多台设备同时编辑。

### 部署与容量

已配置 Pinecone 且无 `[auth]` 时默认开启。可在 Secrets 顶层用 `PERSONAL_LOGIN = true` 与 OIDC 并用，用 `false` 关闭登录码入口。保留原索引。首次创建会使用独立的 `personal-libraries-v1` 命名空间，全站共用一个。不会读取旧文库。登录码服务使用单实例内的写入锁和版本检查，多实例部署需先引入支持原子条件写入的存储。

每个码含 160 位服务端随机数。服务端通过 HKDF 分别派生文库标识、Fernet 密钥和内容校验密钥。压缩后的资料分段加密再入库，原码和解密密钥不写入云端索引。应用服务器仍处理明文，调用模型会发送相应文字。当前公开站点及其存储涉及境外处理，上传前请核对所属机构的资料要求。

单库上限为 20 MiB 序列化文本、256 个压缩数据块，每块最多 22,500 字节。任一超限会停止提交并提示下载。故障时先导出，重试后确认显示「已同步」。存储和接口调用消耗现有 Pinecone 额度。公开运营需关注配额和账单。

## 可选的邮箱注册、GitHub 登录与原文库

访客可以直接试用。需要跨设备恢复主题、研读笔记、计划和论文文本时，在侧栏点「登录 / 注册」。先导出临时会话中的资料，登录会打开新会话。

- **邮箱用户**在托管登录页选 Sign up 注册。收到验证邮件后点开链接，回到本站退出并重新登录。忘记密码时在登录页重设。
- **GitHub 用户**选 Continue with GitHub。即使邮箱相同，邮箱注册和 GitHub 登录也各有一份文库。
- **原文库所有者**使用管理员指定的 GitHub 账号登录。看到「已关联原文库」表示身份匹配。请再核对实际主题和笔记是否恢复。

Auth0 处理登录。论文文本和笔记保存在原 Pinecone 服务中，PDF 原件只保留在当前会话。应用不会将论文推送到 GitHub。登录不会把临时笔记或其他登录方式下的资料合并进来。

## 管理员配置

### 1. 创建登录页

在 [Auth0 控制台](https://manage.auth0.com/) 的 Applications 中创建一个 **Regular Web Application**，记录该应用的 Domain 和 Client ID。使用标准 Auth0 租户域名，例如 `example.us.auth0.com`。本集成根据该域名识别 Auth0，暂不支持自定义域名。

假设公开站点是 `https://example.streamlit.app`，请把下面的 example 换成实际域名。

| [应用设置](https://auth0.com/docs/get-started/applications/application-settings) | 填写内容 |
| --- | --- |
| Allowed Callback URLs | `https://example.streamlit.app/oauth2callback` |
| Allowed Logout URLs | `https://example.streamlit.app/` |

在 Authentication → Database 中启用[邮箱密码连接](https://auth0.com/docs/authenticate/database-connections)，允许注册，启用[邮箱验证](https://auth0.com/docs/manage-users/user-accounts/verify-emails)。确保这个连接对上述应用开启。对外开放前配置[发信服务](https://auth0.com/docs/customize/email)，测试注册验证和找回密码能否送达。

### 2. 添加 GitHub 登录

按照 [Auth0 的 GitHub 接入说明](https://auth0.com/docs/authenticate/identity-providers/social-identity-providers/github)，在 [GitHub OAuth Apps](https://github.com/settings/developers) 创建 OAuth App。Homepage URL 使用公开站点，Authorization callback URL 使用 **Auth0 的域名**，例如 `https://example.us.auth0.com/login/callback`。

在 Auth0 的 Authentication → Social 创建 GitHub 连接，用途选择登录。将 **GitHub OAuth App** 的 Client ID 和 Client Secret 填在此连接中，并在 Applications 页启用目标应用。仅需登录身份，不需要仓库读写权限。保持两种身份独立，不要配置按邮箱自动关联账号的规则。

### 3. 配置 Streamlit

在应用的 Settings → Secrets 中保留原有服务密钥、`PINECONE_INDEX_NAME` 和 `WORKSPACE_ID`。原来没有 `WORKSPACE_ID` 时请继续留空。不要覆盖整份配置。

只在已确认原资料归属时，才在第一个 TOML 表之前的顶层添加下面的设置。将示例值替换成账号在 GitHub 公开用户资料中的数字 `id`，可以通过 `https://api.github.com/users/用户名` 核实。不要使用用户名、邮箱、仓库 ID 或 GitHub 应用 ID。

```toml
LEGACY_GITHUB_USER_ID = "<原文库所有者的 GitHub 数字 ID>"
```

将下方设置放在 Secrets 末尾。如已有 `[auth]`，合并到原表。这里使用 **Auth0 Web 应用** 的 Client ID 和 Client Secret。cookie_secret 请通过密码管理器生成独立的长随机值。仅在配置控制台填写真实值，不要放入聊天、截图或 Git。

```toml
[auth]
redirect_uri = "https://example.streamlit.app/oauth2callback"
cookie_secret = "<单独生成的随机值>"
client_id = "<Auth0 Client ID>"
client_secret = "<Auth0 Client Secret>"
server_metadata_url = "https://example.us.auth0.com/.well-known/openid-configuration"
client_kwargs = { prompt = "login" }
```

本项目使用 [Streamlit 的单一 OIDC 登录配置](https://docs.streamlit.io/develop/api-reference/user/st.login)。Auth0 负责展示注册与 GitHub 登录选项。认证成功后，应用检查签发方、应用 ID、有效期和提供方的账号标识。仅匹配 `github|数字ID` 的身份使用原空间。Auth0 模式忽略旧的 `LEGACY_WORKSPACE_OWNER` 邮箱设置。未设置数字 ID 时，所有用户都进入独立个人空间。

### 4. 核对结果

1. 打开一个新的访客会话。确认文库为空，旧资料不会显示。
2. 使用指定的 GitHub 账号登录。确认原主题、论文和笔记可见，再退出。出现原文库提示但资料为空时，先检查云端同步状态、索引和 `WORKSPACE_ID`，不要直接迁移或清空资料。
3. 用邮箱注册并验证，重新登录。确认看不到原文库，保存一条测试笔记，再从新窗口登录同一账号核对笔记。
4. 用其他 GitHub 账号登录，确认与前两个空间相互独立。退出后再核对访客页面。

原资料通过工作区映射恢复，没有复制或删除数据。更改 GitHub 数字 ID 会改变谁能打开原空间。要暂停关联，可在保留 Auth0 配置的同时移除该顶层设置。切换租户、登录方式或账号映射前，请先备份需要保留的个人资料。
