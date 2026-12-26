# MultiCodex

在同一窗口查看 Windows、WSL 和 SSH Linux 的 Codex 会话。前端使用 React、TypeScript、Vite，服务端使用 Python 标准库和系统 OpenSSH。只监听本机 `127.0.0.1:17654`，没有公网入口。

## 在 Windows 上运行

安装 Python 3.13、Node.js 24 和 Codex CLI。在要使用的环境中完成 Codex 登录。双击 `Start MultiCodex.cmd`。首次启动会安装前端依赖并构建。打开 [本机界面](http://127.0.0.1:17654/) 即可使用。关闭网页后服务继续运行，可在设置底部退出。

- `Ctrl K` 搜索标题、项目路径或会话 ID。`Alt N` 新建会话。输入框支持粘贴、拖入和选择图片。
- 右键会话可置顶、重命名、归档或创建分支。切到项目视图后用图钉固定文件夹。置顶、草稿和显示偏好按浏览器保存在本机。
- 在设置里添加 SSH 别名或 `user@host`。主机必须已获 OpenSSH 信任并能通过密钥登录。仅本机保存别名、地址和端口，位于 `%LOCALAPPDATA%\MultiCodex\hosts.json`。
- WSL 和 SSH 目标需要 Python 3.9+，登录 shell 应能找到 `codex`。读取进程通过标准输入传入，无需安装常驻服务。Pillow 可选，用于生成缩略图。

## 会话边界

浏览历史使用只读 SQLite 连接和旧版 JSONL 记录。每页六轮，工具正文和图片单独加载。查看原图使用会话绑定的内容引用。项目外的任意本地路径和网页外链不会被自动加载。

发送、分支、归档、提问和审批使用原生 Codex app-server。优先连接已运行的共享服务。没有共享服务时，明确操作会启动独立的标准输入输出连接，使用目标环境原有的账号和权限设置。会话仍在其他非共享客户端中运行时，只跟随已落盘的进度。实时回答、审批、补充指令与停止需要对应的活动连接。历史提问可以引用，不能重新批准。创建分支从当前会话末尾开始。

## 开发与验证

```powershell
npm ci
npm run build
npm start
npm test
npm run test:native
```

原生集成测试使用临时 Codex 目录、独立工作目录和本机模拟 Responses 服务，覆盖提问、流式回答、续聊、分支、停止和归档。构建产物、测试临时目录、会话数据与凭据不提交。
