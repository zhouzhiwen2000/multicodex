# MultiCodex

MultiCodex 在独立的桌面窗口中管理本机、WSL 和 SSH Linux 的 Codex 会话。界面使用 React、TypeScript 和系统 WebView。独立后台服务使用 Python，只监听本机 `127.0.0.1:17654`。首次打开桌面端会自动启动服务。重复启动会唤起已有窗口。

可以随时关窗口或在设置里选择「退出桌面端」。后台服务继续处理会话和保留待答问题。再次打开时会连接同一服务。只有「停止后台服务」才会检查未完成任务并退出服务。服务运行在当前用户的登录会话内，不保证关机、注销或网络中断后任务仍在执行。

## 安装桌面版

登录 GitHub 后，打开 [Desktop 工作流](https://github.com/zhouzhiwen2000/multicodex/actions/workflows/desktop.yml)，选择一次成功的构建，在 Artifacts 中下载对应平台的文件，解开外层归档。使用前请在每个目标环境中安装并登录 Codex CLI。能使用系统 OpenSSH 的环境可添加 SSH 主机。

- **Windows x64** 解压 `MultiCodex-Windows.zip`，保留同目录的 `_internal`，双击 `MultiCodex.exe`。需要 WebView2 Runtime。Windows 会自动发现已安装的 WSL 发行版。
- **macOS Apple 芯片** 解压 `MultiCodex-macOS-arm64.zip`，把 `MultiCodex.app` 放进“应用程序”。构建未使用 Apple 开发者证书签名和公证。
- **Linux** 在下载目录执行 `sudo apt install ./MultiCodex-linux.deb`，然后从应用菜单启动。依赖 Python 3.10+、GTK 3 和 WebKitGTK 4.1，已在 Ubuntu 24.04 验证。

## 使用

- Windows 桌面版把标题栏合入会话和设置顶栏。拖动顶栏空白处可移动窗口，双击可最大化或还原。右上角关闭按钮只退出桌面窗口。较旧的 WebView2 运行时会保留系统标题栏。
- 环境标签放不下时，可用滚轮或触控板横向浏览，或点击右侧下拉箭头，按名称、SSH 地址或端口搜索。聚焦标签后用左右方向键切换，Home 和 End 跳到首尾。
- `Ctrl K` 搜索标题、项目路径或会话 ID。`Alt N` 新建会话。输入框支持粘贴、拖入和选择图片。
- 在输入框开头输入 `/` 查看可用命令，继续输入可筛选。用 ↑ ↓ 选择，Enter 或 Tab 确认，Esc 收起。`/plan` 切换计划模式，`/plan 任务` 直接以计划模式发送。`/goal` 打开目标管理，`/goal 目标内容` 预填目标。确认启动后 Codex 会自动执行，支持预算、暂停、继续和清除。需要目标环境的 CLI 支持原生目标接口。
- 用输入框旁的拼图按钮、单独的 `@` 或 `/plugins` 查看当前环境的已安装插件，选择后随消息发送原生插件引用。插件要求的简单确认会显示在对话中。需要专用客户端授权、登录或复杂表单的插件仍受其运行环境限制。
- Windows 会话的浏览器功能需要 Microsoft Edge 和 Node.js 20+。输入 `/browser 读取我选择的页面标题`，或在插件里选择「当前浏览器 · Edge」。先在 Edge 默认配置中安装微软的 [Playwright 扩展](https://chromewebstore.google.com/detail/playwright-extension/mmlmfjhmonkocbjadbfplnigmagldckm)。按提示在 MultiCodex 审批工具调用，然后在 Edge 确认连接并选择标签页。扩展能使用现有登录状态，连接时请核对会话名称和标签页，用完可从扩展断开连接。MultiCodex 不保存扩展的免确认令牌。
- 输入 `/isolated 打开 https://example.com 并读取标题` 或选择「独立浏览器 · Edge」，无需安装扩展。独立窗口按会话在 `%LOCALAPPDATA%\MultiCodex\Edge` 保存资料，首次使用需自行登录，创建分支时不共享登录状态。两种方式使用不同的工具，连接失败不会自动切换。若当前权限禁止工具调用且不允许显示审批，可选择「工作区写入」后再试。
- 在会话底部或右键菜单选择「断开会话」，也可输入 `/detach`。保留历史和草稿，浏览记录不会自动重连。右键「复制会话 ID」可供同一环境的其他客户端接手。点击「重连」、输入 `/attach` 或再次发送消息可恢复连接。
- 共享后台中的运行任务和活动 Goal 可以在确认后断开。窗口继续跟随已保存的进度，关闭 MultiCodex 也不会停止共享后台。接手方须连接同一环境的同一个 Codex 后台。已有待答问题或审批，或兼容模式下独立进程仍在执行任务时，可选择「空闲后断开」。期间可取消，MultiCodex 不会为了断开而停止任务、关闭其他会话或代答问题。
- 右键会话可置顶、重命名、归档或创建分支。切到项目视图后用图钉固定文件夹。桌面版的置顶、草稿和显示偏好保存在独立的本地 WebView 配置中，与之前的浏览器分开。
- 在设置里添加 SSH 别名或 `user@host`。主机必须已获 OpenSSH 信任并能通过密钥登录。别名、地址和端口保存在本机。Windows 使用 `%LOCALAPPDATA%\MultiCodex\hosts.json`，macOS 和 Linux 使用 `~/.config/MultiCodex/hosts.json`。
- WSL 和 SSH 目标需要 Python 3.9+，登录 shell 应能找到 `codex`。读取进程通过标准输入传入，无需安装常驻服务。Pillow 可选，用于生成缩略图。读取压缩日志中的图片副本需要目标环境有 `zstd` 命令。

## 会话边界

浏览历史使用只读 SQLite 连接和旧版 JSONL 记录。每页六轮，工具正文和图片单独加载。查看过的图片优先读取项目内原件，原件缺失或超出项目目录时，按事件编号从同一会话提取图片，并在预览中标记为“会话副本”。副本可能经过缩放或压缩。查看原图使用会话绑定的内容引用。项目外的任意本地路径和网页外链不会被自动加载。

发送、分支、归档、提问和审批使用原生 Codex app-server。Windows、WSL、macOS、Linux 和 SSH 环境按需复用或启动本地共享后台（`codex app-server daemon start`），通过 `codex app-server proxy` 连接。沿用目标环境的账号和权限设置。Windows 桌面内置 CLI 缺少后台安装包时会尝试用户安装的 npm CLI。缺少后台支持的 CLI 仍使用独立进程。会话仍在其他非共享客户端中运行时，只跟随已落盘的进度。实时回答、审批、补充指令与停止需要对应的活动连接。历史提问可以引用，不能重新批准。创建分支从当前会话末尾开始。

## 开发与验证

```powershell
npm ci
npm run build
npm start
npm test
npm run test:native
```

源码运行使用 Node.js 24 和 Python 3.13。Windows 和 macOS 在已激活的 Python 虚拟环境中安装 `python -m pip install -r desktop/requirements.txt`，执行上面的前端构建，再用 `python desktop/build.py` 打包。Windows 也可双击 `Start MultiCodex.cmd`，它优先打开本机已安装的版本。Linux 在构建前端后运行 `bash desktop/build-linux.sh`。产物位于 `.build/packages`。

Windows 的 `npm test` 和 `npm run test:native` 通过 Python 启动器运行。其他平台分别使用 `node --test tests/*.test.mjs`、`python3 -B -m unittest discover -s tests` 和 `python3 -B tests/native_flow.py`。原生集成测试使用临时 Codex 目录、独立工作目录和本机模拟 Responses 服务，核对模型收到的问答内容，覆盖流式回答、续聊、目标管理、分支、停止和归档。打包后的应用支持 `--smoke-test`，它使用临时配置启动窗口并检查斜杠菜单。构建产物、测试临时目录、会话数据与凭据不提交。

## 许可证

MultiCodex 是独立开发的第三方客户端，项目源码采用 [MIT 许可证](LICENSE)。第三方依赖保留各自的许可证。
