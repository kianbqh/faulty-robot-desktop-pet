# 故障机器人桌宠

一个仅支持 Windows 的透明桌面宠物，提供拖动、智能朝向、皮肤切换、尺寸调节、系统托盘，以及可选的 OpenAI API 对话功能。

<p align="center">
  <img src="assets/robot-pet.png" alt="故障机器人桌宠经典比例皮肤" width="360">
</p>

> [!IMPORTANT]
> 这是非官方、非商业的粉丝项目，与 Mega Crit 或 OpenAI 不存在隶属、合作、赞助或认可关系。仓库有意保留了以《杀戮尖塔 2》故障机器人为原型的非官方衍生角色美术；这些美术不适用本项目的 MIT 代码许可。公开发布独立桌宠并不在 Mega Crit 当前内容政策的明确授权范围内，详情见 [ASSET_NOTICE.md](ASSET_NOTICE.md)。

## 功能

- 透明无边框桌宠，可拖动并记住位置。
- 方向型皮肤根据桌宠所在屏幕位置智能面向屏幕内部。
- 三款非官方粉丝皮肤：经典比例、Q 版抱芯、Q 版活泼。
- 60%–150% 尺寸调节，并按当前屏幕 DPI 平滑缩放。
- 单击展开聊天，右键打开功能菜单。
- 可选通过 OpenAI API 对话；不配置 API Key 时仍可作为普通桌宠使用。
- API Key 使用 Windows DPAPI 按当前用户加密后保存在项目目录。
- 设置、最近对话、日志和缓存均保存在项目目录的 `data` 下。
- 不包含遥测、广告或自动更新器。

## 系统要求

- Windows 11，64 位；Windows 10 22H2 仅作尽力兼容。
- python.org 提供的 64 位 CPython 3.10–3.13，推荐 Python 3.13；安装器不使用 Anaconda/Conda 解释器。
- 首次安装依赖时需要访问 Python 包索引。
- 使用对话功能时需要自己的 OpenAI API Key、可用的 API 额度和网络连接。

本项目不支持 32 位 Windows、原生 Windows on ARM、macOS 或 Linux。窗口行为、DPAPI 凭据存储和快捷方式创建均依赖 Windows。

## 从源码安装

公开项目不提供预构建 EXE。请克隆仓库或下载源码压缩包，并放在当前 Windows 用户拥有写权限的任意目录中；不要求使用特定盘符。

在项目目录打开 PowerShell，执行：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\install.ps1
```

安装脚本会：

1. 检查可用的 64 位 Python 3.10–3.13；
2. 在项目内创建 `.venv`；
3. 安装 `requirements.txt` 中锁定的依赖；
4. 运行公开版本校验；
5. 创建指向当前目录的 `故障机器人.lnk`；
6. 启动桌宠。

也可以双击 `启动故障机器人.cmd`。若尚未安装，它会调用同一安装脚本；之后仍由项目内的 Python 环境运行源码。

如果移动了整个项目目录或换了电脑，请不要继续使用复制来的 `.venv` 或旧快捷方式；在新位置明确重建本机环境：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\install.ps1 -Recreate
```

换 Windows 用户后也需要重新安装并重新输入 API Key。

## 使用

- 单击机器人：打开或收起聊天窗口。
- 拖动机器人：移动位置并在松开后保存。
- 右键机器人：切换皮肤、朝向、尺寸、置顶、减少动态、设置、隐藏或退出。
- 输入框：`Enter` 发送，`Shift+Enter` 换行，`Esc` 收起。
- 设置页：填写 API Key、模型名称，选择皮肤和桌宠大小。

模型是否可用取决于你的 OpenAI API 账户。请填写账户实际有权调用的模型；本项目不会为用户提供或代付 API 额度。

## 数据与隐私

默认数据位置均相对于项目目录：

| 内容 | 路径 |
| --- | --- |
| 设置 | `data/settings.json` |
| 最近对话 | `data/conversation.json` |
| 加密 API Key | `data/secrets/openai-api-key.dpapi.json` |
| 日志 | `data/logs/tower-pet.log` |
| 缓存与临时文件 | `data/`、`.runtime/`、`work/` |

对话内容只有在用户主动发送消息时才会发送到 OpenAI API。API Key 在磁盘上使用 Windows 当前用户的 DPAPI 保护，但这不能防御已控制当前 Windows 会话的恶意软件。请阅读完整的 [隐私说明](PRIVACY.md) 和 [安全说明](SECURITY.md)。

## 为什么没有 EXE Release

一个本地 PyInstaller 候选包曾触发火绒启发式检测，名称为 `Trojan/Python.ShellLoader.avjx`。根据从源码运行和本地检查结果，这被视为疑似打包误报，但未经安全厂商复核的判断不应被当作绝对保证。

因此本项目目前不发布任何预构建 EXE，也不会要求用户关闭火绒、Windows 安全中心或添加宽泛排除项。推荐从可审查源码运行；如需 EXE，请自行安装开发依赖、构建并使用自己的安全工具检查产物。

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\install.ps1 -Developer -NoLaunch
.\build.ps1
```

本地构建会写入带时间戳的 `work/release-stage` 候选目录，生成 SHA-256 清单，不覆盖现有 `dist` 或用户数据；这些产物不会被纳入公开仓库。

## 开发与验证

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\install.ps1 -Developer -NoLaunch
.\.venv\Scripts\python.exe -B .\scripts\validate_release.py
.\.venv\Scripts\python.exe -B .\src\tower_pet.py --self-test
```

自测截图和临时运行数据写入被忽略的 `work` 目录。贡献代码前请阅读 [CONTRIBUTING.md](CONTRIBUTING.md)。安全问题请按 [SECURITY.md](SECURITY.md) 私下报告。

## 版权与许可

- 本项目原创软件代码依据 [MIT License](LICENSE) 提供。
- “非商业粉丝项目”描述的是维护者对本项目及角色美术的发布定位，不缩减 MIT 对原创代码授予的权利；将代码用于其他项目时，仍须自行移除角色素材或取得所需权利。
- MIT 许可不涵盖 `assets` 中的故障机器人角色皮肤、角色图标、Mega Crit 的名称、游戏、角色、美术或其他第三方权利。
- 角色皮肤是基于受保护角色制作的非官方、AI 辅助衍生粉丝美术，并非从游戏包中提取的资源；这并不自动赋予项目维护者重新许可角色设计的权利。
- 原始游戏截图和私人参考图不会纳入公开仓库。
- 相关角色素材可能因权利人请求而移除或替换，恕不保证永久提供。

完整说明见 [ASSET_NOTICE.md](ASSET_NOTICE.md)。Mega Crit 的官方说明可参阅其 [FAQ](https://www.megacrit.com/faq/) 与 [Content Policy](https://www.megacrit.com/content-policy/)；链接仅用于说明政策来源，不表示本项目已获授权。
