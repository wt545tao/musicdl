# 拾音小站（Tunefetch WebStation）

基于 [musicdl](https://github.com/CharlesPikachu/musicdl)（本仓库为其 Tunefetch fork）构建的在线网页版音乐个人小站。

核心特性：

1. **Authenticator 授权访问**：站点采用 TOTP（RFC 6238）动态口令登录，与 Google Authenticator、Microsoft Authenticator 等验证器应用配合使用。首次启动后访问站点出现初始化页面（仅对本机开放），扫码或手动输入密钥后输入当前动态码激活；之后凭动态码进入，同一动态码不可重放，错误尝试有频率限制。
2. **密钥不落盘**：TOTP 密钥与会话签名密钥从环境变量 `STATION_TOTP_SECRET` / `STATION_FLASK_SECRET` 读取，应用自身不向磁盘写入任何密钥或登录状态；未设置环境变量时使用仅存在于内存中的临时密钥（启动时打印到控制台，重启即更换）。登录会话本身是签名过的浏览器 Cookie，服务端无会话存储。
3. **继承 musicdl 下载能力**：搜索与下载直接复用 musicdl 的音源客户端（默认咪咕、网易云、QQ、酷我、千千五个大陆源，可在 `instance/config.json` 中调整）。结果带音质标签与假无损 FAKE! 标记，同曲跨源自动选最优，曲目先进下载队列（复用 fork 的 DownloadCart），批量下载后自动补全歌词与标签，完成的文件进入音乐库，可在线播放或保存。
4. **双界面**：默认单页应用（搜索/队列/音乐库三个视图）；同时提供完全不需要 JavaScript 的经典版 `/classic`（纯表单 + 服务端渲染 + 页面自动刷新），适用于禁用脚本的企业浏览器环境。
5. **清新极简界面**：薄荷绿主色调，无前端框架依赖。

## 目录结构

```
webstation/
├── app.py            # Flask 应用：认证、搜索任务、队列、下载、音乐库、经典版路由
├── totp.py           # 纯标准库 RFC 6238 TOTP 实现
├── selftest.py       # 离线自测（RFC 官方向量 + 全链路假客户端测试）
├── templates/        # login / setup / index（单页版）+ classic_*（经典版）
├── static/           # style.css + app.js
├── instance/         # 运行期数据（gitignore）：config.json、downloads/、.cart.json（无任何密钥）
└── README.md
```

## 快速开始

```bash
cd webstation
set STATION_TOTP_SECRET=<base32密钥>       # 可选；不设则每次启动临时生成
set STATION_FLASK_SECRET=<64位hex>         # 可选；不设则重启后会话失效
py -3.8 app.py
```

首次访问流程：

1. 打开 `http://127.0.0.1:5001`，自动进入初始化页面（该页面对非本机 IP 返回 403）；
2. 用验证器应用扫描页面二维码（或手动输入页面上的密钥）；
3. 输入验证器当前显示的 6 位动态码，激活并进入小站。激活状态只存在于服务端内存，每次重启服务后需重新输入一次动态码（验证器里的账户不用重新添加）；
4. 之后每次访问在登录页输入当前动态码，会话保持 7 天（设置 `STATION_FLASK_SECRET` 后重启不掉线）。

浏览器禁用 JavaScript 时，登录、初始化以及 `/classic` 经典版全部可正常使用（纯表单交互），页面顶部会提示进入经典版。

依赖：`flask>=2.0`（必需）、`segno`（可选，渲染二维码）、musicdl 本身的依赖（见仓库根 requirements.txt）。

## 配置（instance/config.json）

| 键 | 默认值 | 说明 |
|---|---|---|
| site_name | 拾音小站 | 站点名称，显示在页面与验证器账户中 |
| account | listener | 验证器中的账户名 |
| sources | 咪咕/网易云/QQ/酷我/千千 | 启用的音源客户端类名列表 |
| search_size_per_source | 5 | 每个音源的目标结果数 |
| search_timeout_per_source | 90 | 单个音源搜索的看门狗超时（秒），卡住的音源会被标记超时，不阻塞整个站点 |
| download_timeout_per_source | 600 | 单批下载的看门狗超时（秒） |
| port | 5001 | 监听端口（也可用环境变量 PORT 覆盖） |

## 安全说明

- TOTP 密钥与 Flask 签名密钥只从环境变量或内存中来，应用不写任何密钥文件；`instance/` 目录里只有配置、下载文件与购物车（购物车属于业务数据，若也要求纯内存可以再调整）。
- 初始化页面会展示 TOTP 密钥，因此仅对本机回环地址开放，远端 IP 一律 403；公网部署时这保证了密钥不会经网络泄露给陌生访客。
- 同一动态码验签后立即作废（防重放），容忍前后各 30 秒时钟偏差；初始化与登录共用每 IP 每分钟 10 次失败尝试限制。
- 登录后同时最多 3 个搜索/歌单任务、1 个下载任务在跑；受保护接口在做重活之前直接 401；请求体上限 1MB。
- 站点默认只监听 127.0.0.1。公网部署请置于反向代理之后并启用 HTTPS；代理场景下所有访客共享代理 IP，会共用同一个限流桶，如需按真实客户端 IP 限流请在代理层解析 X-Forwarded-For。
- 换手机或丢失验证器时：重新生成一个 base32 密钥（如 `python -c "import totp; print(totp.new_secret())"`），以 `STATION_TOTP_SECRET` 环境变量重启服务，然后在验证器应用中手动添加账户即可，无需触碰任何文件。

## 自测

```bash
cd webstation
py -3.8 selftest.py
```

17 个用例全部离线运行（不需要网络）：TOTP 对 RFC 6238 官方测试向量的逐条验证、时钟偏差容忍、防重放、密钥永不落盘（环境变量密钥注入 + 全目录扫描断言）、初始化页仅限本机、初始化与登录全流程（含频率限制）、搜索/音质过滤/跨源选优/批量入队/批量移除/歌单解析/下载/音乐库/文件服务全链路（注入假音源客户端）、经典版无脚本全流程（表单搜索/全部入队/下载/音乐库）、搜索看门狗超时收敛、下载单飞与搜索并发上限。

## 与 example 用例的关系

`examples/claudeai-modern-web-music-player`（Flask + SSE 流式搜索 + 音频代理）验证了 musicdl 可以被 Web 服务驱动的可行性。小站在其基础上做了三点不同的选择：访问控制引入 Authenticator 授权且密钥不落盘；下载直接调用 `BaseMusicClient.download`，继承 HLS 分片解密、重试、歌词与标签补全等全部能力；音质选优与下载队列复用 fork 的 `quality.py` 与 `cart.py`。

## 许可

继承 musicdl 的 PolyForm-Noncommercial-1.0.0，仅限非商业用途。下载内容请遵守当地法律与各音乐平台服务条款，只获取你有权访问的内容。
