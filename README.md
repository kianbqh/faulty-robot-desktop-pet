# 故障机器人桌宠

让一只故障机器人住在桌面角落：拖到喜欢的位置，换一套皮肤，或者点开聊两句。

**[下载桌宠源码 ZIP](https://github.com/kianbqh/faulty-robot-desktop-pet/archive/refs/heads/main.zip)** · [安装步骤](#开始使用) · [操作方式](#操作方式) · [English](#english-summary)

在 Windows 上准备好 64 位 Python 3.10–3.13，解压后双击 **启动故障机器人.cmd** 即可安装。桌宠可以独立使用，聊天可选接入[你自己的 OpenAI API](#对话与本地数据)。

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/images/turn-and-switch-still.png">
  <img src="docs/images/turn-and-switch.gif" width="800" alt="Q 版机器人从左侧拖到右侧，松手后转身看向屏幕中央，随后换上正面抱芯皮肤。">
</picture>

把「Q 版活泼」拖到右边，松手，它会转身朝向中央。最后换上「Q 版抱芯」，它就正面看着你。这 7.2 秒取自程序在空白虚拟屏幕上接收自动拖放、换肤操作时的实际窗口画面。[查看静态分镜](docs/images/turn-and-switch-still.png)

## 选一只陪你

| 经典比例 | Q 版抱芯 | Q 版活泼 |
| :---: | :---: | :---: |
| <img src="assets/robot-pet.png" width="220" alt="经典比例故障机器人皮肤"> | <img src="assets/robot-pet-chibi-front-v2.png" width="220" alt="正面抱芯的 Q 版故障机器人皮肤"> | <img src="assets/robot-pet-chibi.png" width="220" alt="Q 版活泼故障机器人皮肤"> |

以上为仓库内的三款角色皮肤预览。项目是非官方粉丝作品，角色美术的署名与使用说明见[版权与素材](#版权与素材)。

## 桌面上的小伙伴

- **拖动并记住位置**：透明无边框窗口，重新打开时回到上次的位置。
- **三款皮肤**：经典比例、Q 版抱芯、Q 版活泼，在右键菜单中切换。
- **智能朝向**：方向型皮肤会根据所在屏幕的位置面向屏幕内部，也可手动选择朝向。
- **调整大小和动态**：60%–150% 尺寸调节，适配屏幕 DPI，支持减少动态效果。
- **随手打开聊天**：单击展开，支持多行输入、取消请求和清空对话。
- **系统托盘**：可隐藏桌宠、再次打开或彻底退出，也可切换始终置顶。

## 开始使用

### 准备环境

| 项目 | 要求 |
| --- | --- |
| 操作系统 | Windows 11 x64；Windows 10 22H2 x64 尽力兼容 |
| Python | python.org 提供的 64 位 CPython 3.10–3.13，推荐 3.13 |
| 网络 | 首次安装需要下载 Python 依赖；对话功能需要连接 OpenAI API |
| 项目目录 | 当前 Windows 用户可写的目录，用于保存环境和本地数据 |

安装器会自动查找符合要求的 Python，不使用 Anaconda / Conda 解释器。当前不支持 32 位 Windows、原生 Windows on ARM、macOS 或 Linux。

### 安装与启动

克隆仓库，或在本页 **Code → Download ZIP** 下载源码并解压。项目目前提供源码运行方式，不提供预构建 EXE。

在项目目录打开 PowerShell，执行：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\install.ps1
```

脚本会检查 Python，在项目内创建 `.venv`，安装锁定的依赖，校验公开文件与运行入口，然后创建 `故障机器人.lnk` 并启动桌宠。

以后双击 **`启动故障机器人.cmd`** 或 **`故障机器人.lnk`** 即可。也可以直接双击 CMD 完成首次安装和启动。

不配置 API Key 也能拖动、换皮肤和使用其他桌宠功能。想启用聊天时，右键机器人 → **设置**，填写自己的 OpenAI API Key 和有权调用的模型名称。

## 操作方式

| 操作 | 效果 |
| --- | --- |
| 单击机器人 | 打开或收起聊天 |
| 拖动机器人 | 移动位置，松开后保存 |
| 右键机器人 | 切换皮肤、朝向、置顶和动态效果，打开设置、隐藏或退出 |
| 设置 → 桌宠大小 | 在 60%–150% 之间调整尺寸 |
| `Enter` | 发送消息 |
| `Shift+Enter` | 输入换行 |
| `Esc` | 收起聊天 |
| 点击系统托盘图标 | 再次显示桌宠并打开 / 收起聊天 |

隐藏后桌宠仍在运行；要关闭程序，请在右键或托盘菜单中选择“退出故障机器人”。

## 对话与本地数据

聊天请求直接发送到 OpenAI 的 Responses API，使用你填写的 API Key 和模型名称。模型权限、API 额度和调用费用由你的 OpenAI API 账户决定；模型需要支持本程序使用的 Responses API 请求参数。

只有主动发送消息时才会提交聊天请求，随请求发送当前对话上下文。项目没有自己的中转服务器，也不包含遥测、广告或自动更新器。

默认数据保存在项目目录中：

| 内容 | 路径 |
| --- | --- |
| 位置、皮肤、尺寸、模型等设置 | `data/settings.json` |
| 最近对话 | `data/conversation.json` |
| Windows DPAPI 加密的 API Key | `data/secrets/openai-api-key.dpapi.json` |
| 诊断日志 | `data/logs/tower-pet.log` |
| 运行、安装、自测与构建的临时数据 | `data` 下的缓存目录、`.runtime`、`work` |

设置中默认开启“把最近对话保存在本地”，对话文件是未加密的 JSON。可以关闭该选项停止保存并删除已有历史，也可以用“清空对话”清除当前会话和本地记录。

通过设置保存的 Key 使用当前 Windows 用户的 DPAPI 加密，可在设置中删除。换电脑或 Windows 用户后需要重新输入；DPAPI 保护磁盘凭据文件，不能隔离同一用户会话中已取得控制权的程序。详细数据流与清理方法见 [PRIVACY.md](PRIVACY.md)，凭据和安全问题见 [SECURITY.md](SECURITY.md)。

## 常见问题

**移动目录后不能启动？**

Python 虚拟环境不能直接跨路径或跨电脑搬运。在新目录运行以下命令，重建 `.venv` 并更新快捷方式：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\install.ps1 -Recreate
```

应用设置和数据不会因重建虚拟环境而被清空。换 Windows 用户或电脑时，需要重新填写 API Key。

**机器人隐藏了，怎么找回来？**

点击系统托盘中的机器人图标；如果位置不合适，可在菜单中选择“恢复默认位置”。

**聊天失败？**

先核对设置中的 Key、模型名称、账户 API 额度和网络连接。模型输入框可编辑，请填写账户实际可调用且兼容请求参数的模型。需要排查启动或请求问题时，可查看 `data/logs/tower-pet.log`。

**为什么只有源码，没有 EXE？**

此前一个本地 PyInstaller 候选包触发过火绒启发式检测，因此当前公开版本采用源码分发。事件说明和本地构建注意事项见 [SECURITY.md](SECURITY.md#火绒与-pyinstaller-说明)。

## 开发与本地构建

运行时依赖是 [requirements.txt](requirements.txt) 中锁定的 PySide6；[requirements-dev.txt](requirements-dev.txt) 额外包含 PyInstaller。安装开发环境并运行校验：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\install.ps1 -Developer -NoLaunch
.\.venv\Scripts\python.exe -B .\scripts\validate_release.py
.\.venv\Scripts\python.exe -B .\src\tower_pet.py --self-test
```

公开文件校验检查目录、源码语法、素材和敏感信息；隔离自测会将临时数据与截图写入被忽略的 `work` 目录。仓库 CI 配置在 Windows 上使用 Python 3.10 和 3.13 执行上述校验。

需要自行生成 Windows 应用目录时，继续运行：

```powershell
.\build.ps1
```

构建采用 PyInstaller `--onedir`，默认执行打包后的自测。产物写入 `work/release-stage/FaultyRobot-v<版本>-<时间戳>/`，其中包含 `dist/FaultyRobot/FaultyRobot.exe` 及 SHA-256 清单；不会覆盖现有 `dist` 或用户数据。构建结果供本地检查与使用，不属于公开 EXE Release。

主要实现位于 [src/tower_pet.py](src/tower_pet.py)：Qt 桌宠窗口、聊天界面、设置、DPAPI 存储和 API 请求均在此文件中。贡献前请阅读 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 版权与素材

原创软件代码、脚本与配置采用 [MIT License](LICENSE)，署名为 Faulty Robot Desktop Pet contributors。维护者将本项目定位为非官方、非商业粉丝作品，这一定位不缩减 MIT 对原创代码授予的权利。

《杀戮尖塔》《杀戮尖塔 2》及故障机器人角色的相关权利归 Mega Crit 或相应权利人所有。三款皮肤和角色图标是非官方、AI 辅助制作的衍生粉丝美术，并非从游戏包中提取；它们**不适用 MIT 代码许可**。复用代码时，请移除角色素材或取得所需权利。

项目与 Mega Crit、OpenAI 无隶属、合作、赞助或认可关系，也不声称获得了独立桌宠素材分发的专项授权。完整素材来源、政策链接及可能的移除或替换安排见 [ASSET_NOTICE.md](ASSET_NOTICE.md)。

## English summary

Faulty Robot Desktop Pet is a Windows desktop companion built with Python and PySide6. It offers a transparent draggable window, three character skins, automatic facing for directional skins, adjustable size, a system tray menu and optional chat through your own OpenAI API account. The UI is Simplified Chinese.

Run `powershell -NoProfile -ExecutionPolicy Bypass -File .\install.ps1` from a writable source directory with 64-bit CPython 3.10–3.13 installed. Windows 11 x64 is the primary target; Windows 10 22H2 x64 is supported on a best-effort basis. No prebuilt executable is distributed. Original code is MIT-licensed; character artwork is excluded from that license. See [ASSET_NOTICE.md](ASSET_NOTICE.md) for attribution and asset terms.
