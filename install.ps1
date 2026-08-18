[CmdletBinding()]
param(
    [switch]$Developer,
    [switch]$NoLaunch,
    [switch]$Recreate
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$VenvRoot = Join-Path $ProjectRoot ".venv"
$VenvPython = Join-Path $VenvRoot "Scripts\python.exe"
$VenvPythonw = Join-Path $VenvRoot "Scripts\pythonw.exe"
$VenvMarker = Join-Path $VenvRoot ".towerpet-root"
$RuntimeRoot = Join-Path $ProjectRoot ".runtime\setup"
$MainScript = Join-Path $ProjectRoot "src\tower_pet.py"
$LauncherScript = Join-Path $ProjectRoot "启动故障机器人.cmd"

$env:TEMP = Join-Path $RuntimeRoot "temp"
$env:TMP = $env:TEMP
$env:TMPDIR = $env:TEMP
$env:PIP_CACHE_DIR = Join-Path $RuntimeRoot "pip-cache"
$env:PYTHONPYCACHEPREFIX = Join-Path $RuntimeRoot "pycache"
$env:XDG_CACHE_HOME = Join-Path $RuntimeRoot "xdg-cache"
$env:APPDATA = Join-Path $RuntimeRoot "profile\Roaming"
$env:LOCALAPPDATA = Join-Path $RuntimeRoot "profile\Local"

New-Item -ItemType Directory -Force -Path @(
    $env:TEMP,
    $env:PIP_CACHE_DIR,
    $env:PYTHONPYCACHEPREFIX,
    $env:XDG_CACHE_HOME,
    $env:APPDATA,
    $env:LOCALAPPDATA
) | Out-Null

function Get-NormalizedPath {
    param([Parameter(Mandatory = $true)][string]$Path)

    return ([System.IO.Path]::GetFullPath($Path)).TrimEnd([char[]]@('\', '/'))
}

function Test-PathInsideVenv {
    param([Parameter(Mandatory = $true)][string]$Path)

    $Candidate = Get-NormalizedPath -Path $Path
    $Root = Get-NormalizedPath -Path $VenvRoot
    return $Candidate.Equals($Root, [System.StringComparison]::OrdinalIgnoreCase) -or
        $Candidate.StartsWith($Root + [System.IO.Path]::DirectorySeparatorChar, [System.StringComparison]::OrdinalIgnoreCase)
}

function Test-PythonCandidate {
    param(
        [Parameter(Mandatory = $true)][string]$Command,
        [string[]]$Prefix = @()
    )

    $Probe = "import pathlib,struct,sys; base=pathlib.Path(sys.base_prefix); ok=sys.version_info[:2] in ((3,10),(3,11),(3,12),(3,13)) and struct.calcsize('P')==8 and not (base/'conda-meta').is_dir() and 'anaconda' not in sys.version.lower(); raise SystemExit(0 if ok else 1)"
    $PreviousPreference = $ErrorActionPreference
    try {
        # Windows PowerShell 5.1 can promote py.exe's stderr for a missing
        # requested version to a terminating NativeCommandError when the
        # script-wide preference is Stop.  A failed candidate is expected and
        # must not prevent probing the next installed version.
        $ErrorActionPreference = "SilentlyContinue"
        & $Command @Prefix -I -B -c $Probe *> $null
        return $LASTEXITCODE -eq 0
    } catch {
        return $false
    } finally {
        $ErrorActionPreference = $PreviousPreference
    }
}

function Find-SystemPython {
    $Launcher = Get-Command "py.exe" -ErrorAction SilentlyContinue
    if ($Launcher) {
        foreach ($Version in @("3.13", "3.12", "3.11", "3.10")) {
            $Prefix = @("-$Version")
            if (Test-PythonCandidate -Command $Launcher.Source -Prefix $Prefix) {
                return [pscustomobject]@{ Command = $Launcher.Source; Prefix = $Prefix }
            }
        }
    }

    # If this script was launched from the project's activated environment,
    # python.exe on PATH points into .venv and must not be used to recreate itself.
    foreach ($Python in @(Get-Command "python.exe" -All -ErrorAction SilentlyContinue)) {
        if (-not (Test-PathInsideVenv -Path $Python.Source) -and
            (Test-PythonCandidate -Command $Python.Source)) {
            return [pscustomobject]@{ Command = $Python.Source; Prefix = @() }
        }
    }

    # The base interpreter may be usable even when it is not on PATH.
    if (Test-Path -LiteralPath $VenvPython -PathType Leaf) {
        try {
            $BaseExecutable = (& $VenvPython -I -B -c "import sys; print(sys._base_executable)" 2>$null | Select-Object -First 1)
            if ($LASTEXITCODE -eq 0 -and $BaseExecutable -and
                -not (Test-PathInsideVenv -Path $BaseExecutable) -and
                (Test-PythonCandidate -Command $BaseExecutable)) {
                return [pscustomobject]@{ Command = $BaseExecutable; Prefix = @() }
            }
        } catch {
            # The caller receives one actionable error if no candidate works.
        }
    }

    return $null
}

function Get-VenvStatus {
    if (-not (Test-Path -LiteralPath $VenvRoot -PathType Container)) {
        return [pscustomobject]@{ Valid = $false; Missing = $true; Reason = "虚拟环境尚未创建。" }
    }
    if (-not (Test-Path -LiteralPath $VenvPython -PathType Leaf) -or
        -not (Test-Path -LiteralPath $VenvPythonw -PathType Leaf)) {
        return [pscustomobject]@{ Valid = $false; Missing = $false; Reason = "现有 .venv 不完整（缺少 python.exe 或 pythonw.exe）。" }
    }

    $ExpectedVenv = Get-NormalizedPath -Path $VenvRoot
    $ExpectedRoot = Get-NormalizedPath -Path $ProjectRoot

    if (Test-Path -LiteralPath $VenvMarker -PathType Leaf) {
        try {
            $RecordedRoot = (Get-Content -LiteralPath $VenvMarker -Raw -ErrorAction Stop).Trim()
            if ($RecordedRoot -and
                -not (Get-NormalizedPath -Path $RecordedRoot).Equals($ExpectedRoot, [System.StringComparison]::OrdinalIgnoreCase)) {
                return [pscustomobject]@{
                    Valid = $false
                    Missing = $false
                    Reason = "项目路径已变化：此 .venv 记录的是 '$RecordedRoot'，当前路径是 '$ExpectedRoot'。Python 虚拟环境不可安全跨路径搬运。"
                }
            }
        } catch {
            return [pscustomobject]@{ Valid = $false; Missing = $false; Reason = "无法读取 .venv 路径标记：$($_.Exception.Message)" }
        }
    } else {
        # Compatibility check for environments created before the marker existed.
        $ActivateBat = Join-Path $VenvRoot "Scripts\activate.bat"
        if (Test-Path -LiteralPath $ActivateBat -PathType Leaf) {
            $RecordedVenv = $null
            foreach ($Line in Get-Content -LiteralPath $ActivateBat -ErrorAction SilentlyContinue) {
                if ($Line -match '^\s*set\s+"?VIRTUAL_ENV=(.+?)"?\s*$') {
                    $RecordedVenv = $Matches[1].Trim().Trim('"')
                    break
                }
            }
            if ($RecordedVenv -and
                -not (Get-NormalizedPath -Path $RecordedVenv).Equals($ExpectedVenv, [System.StringComparison]::OrdinalIgnoreCase)) {
                return [pscustomobject]@{
                    Valid = $false
                    Missing = $false
                    Reason = "项目路径已变化：activate.bat 仍指向 '$RecordedVenv'，当前虚拟环境是 '$ExpectedVenv'。"
                }
            }
        }
    }

    $ConfigPath = Join-Path $VenvRoot "pyvenv.cfg"
    if (-not (Test-Path -LiteralPath $ConfigPath -PathType Leaf)) {
        return [pscustomobject]@{ Valid = $false; Missing = $false; Reason = "现有 .venv 缺少 pyvenv.cfg。" }
    }
    $BaseHome = $null
    foreach ($Line in Get-Content -LiteralPath $ConfigPath -ErrorAction SilentlyContinue) {
        if ($Line -match '^\s*home\s*=\s*(.+?)\s*$') {
            $BaseHome = $Matches[1].Trim()
            break
        }
    }
    if ($BaseHome -and -not (Test-Path -LiteralPath $BaseHome -PathType Container)) {
        return [pscustomobject]@{ Valid = $false; Missing = $false; Reason = "虚拟环境依赖的基础 Python 已不存在：'$BaseHome'。" }
    }

    $Probe = @'
import os
import pathlib
import struct
import sys

expected = os.path.normcase(os.path.realpath(sys.argv[1]))
actual = os.path.normcase(os.path.realpath(sys.prefix))
supported = sys.version_info[:2] in ((3, 10), (3, 11), (3, 12), (3, 13))
base = pathlib.Path(sys.base_prefix)
standard_cpython = not (base / 'conda-meta').is_dir() and 'anaconda' not in sys.version.lower()
ok = actual == expected and supported and struct.calcsize('P') == 8 and standard_cpython
raise SystemExit(0 if ok else 1)
'@
    try {
        $ProbeOutput = @(& $VenvPython -I -B -c $Probe $VenvRoot 2>&1)
        $ProbeExitCode = $LASTEXITCODE
    } catch {
        return [pscustomobject]@{ Valid = $false; Missing = $false; Reason = "现有 .venv 的 Python 无法启动：$($_.Exception.Message)" }
    }
    if ($ProbeExitCode -ne 0) {
        $Details = ($ProbeOutput | ForEach-Object { $_.ToString() }) -join [Environment]::NewLine
        if (-not $Details) {
            $Details = "解释器路径、版本或 64 位架构不匹配。"
        }
        return [pscustomobject]@{ Valid = $false; Missing = $false; Reason = "现有 .venv 验证失败：$Details" }
    }

    return [pscustomobject]@{ Valid = $true; Missing = $false; Reason = "" }
}

function Invoke-RuntimePreflight {
    $Probe = @'
import os
import pathlib
import struct
import sys

venv = os.path.normcase(os.path.realpath(sys.argv[1]))
if os.path.normcase(os.path.realpath(sys.prefix)) != venv:
    raise RuntimeError('虚拟环境路径与解释器 sys.prefix 不一致')
if sys.version_info[:2] not in ((3, 10), (3, 11), (3, 12), (3, 13)):
    raise RuntimeError(f'不支持的 Python 版本：{sys.version.split()[0]}')
if struct.calcsize('P') != 8:
    raise RuntimeError('需要 64 位 Python')

import PySide6
from PySide6 import QtCore, QtGui, QtNetwork, QtWidgets

entry = pathlib.Path(sys.argv[2])
if not entry.is_file():
    raise FileNotFoundError(f'没有找到主程序：{entry}')
compile(entry.read_bytes(), str(entry), 'exec')
print(f'Runtime preflight OK: Python {sys.version.split()[0]} / PySide6 {PySide6.__version__}')
'@

    & $VenvPython -I -B -c $Probe $VenvRoot $MainScript
    if ($LASTEXITCODE -ne 0) {
        throw "运行预检失败，退出码：$LASTEXITCODE"
    }
}

if (-not (Test-Path -LiteralPath $MainScript -PathType Leaf)) {
    throw "没有找到主程序：$MainScript。请重新下载完整仓库。"
}
if (-not (Test-Path -LiteralPath $LauncherScript -PathType Leaf)) {
    throw "没有找到启动脚本：$LauncherScript。请重新下载完整仓库。"
}

$VenvStatus = Get-VenvStatus
$NeedsCreate = $VenvStatus.Missing
if ($Recreate) {
    $NeedsCreate = $true
} elseif (-not $VenvStatus.Valid -and -not $VenvStatus.Missing) {
    throw "$($VenvStatus.Reason)`n请明确重建：powershell -NoProfile -ExecutionPolicy Bypass -File `"$($MyInvocation.MyCommand.Path)`" -Recreate"
}

if ($NeedsCreate) {
    $PythonInfo = Find-SystemPython
    if (-not $PythonInfo) {
        throw "需要 python.org 提供的 64 位 CPython 3.10–3.13（不使用 Anaconda/Conda 解释器）。请从 https://www.python.org/downloads/windows/ 安装后重试。"
    }

    if (Test-Path -LiteralPath $VenvRoot) {
        $SafeTarget = Get-NormalizedPath -Path (Join-Path $ProjectRoot ".venv")
        if (-not (Get-NormalizedPath -Path $VenvRoot).Equals($SafeTarget, [System.StringComparison]::OrdinalIgnoreCase)) {
            throw "拒绝删除非预期路径：$VenvRoot"
        }
        $VenvItem = Get-Item -LiteralPath $VenvRoot -Force
        if (($VenvItem.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) {
            throw "拒绝自动删除指向其他位置的 .venv 重解析点：$VenvRoot。请人工核对后处理。"
        }
        Write-Host "[1/5] 正在删除旧虚拟环境……"
        Remove-Item -LiteralPath $VenvRoot -Recurse -Force
    } else {
        Write-Host "[1/5] 准备创建项目虚拟环境……"
    }

    $BasePython = $PythonInfo.Command
    $BasePrefix = @($PythonInfo.Prefix)
    & $BasePython @BasePrefix -m venv $VenvRoot
    if ($LASTEXITCODE -ne 0) {
        throw "创建虚拟环境失败，退出码：$LASTEXITCODE"
    }

    $VenvStatus = Get-VenvStatus
    if (-not $VenvStatus.Valid) {
        throw "新虚拟环境验证失败：$($VenvStatus.Reason)"
    }
} else {
    Write-Host "[1/5] 现有虚拟环境有效，继续使用。"
}

# Record the project location so a copied repository is diagnosed before launch.
Set-Content -LiteralPath $VenvMarker -Value (Get-NormalizedPath -Path $ProjectRoot) -Encoding UTF8

$Requirements = if ($Developer) {
    Join-Path $ProjectRoot "requirements-dev.txt"
} else {
    Join-Path $ProjectRoot "requirements.txt"
}
if (-not (Test-Path -LiteralPath $Requirements -PathType Leaf)) {
    throw "没有找到依赖清单：$Requirements"
}

Write-Host "[2/5] 正在安装依赖……"
& $VenvPython -I -B -m pip install --disable-pip-version-check --no-input -r $Requirements
if ($LASTEXITCODE -ne 0) {
    throw "依赖安装失败，退出码：$LASTEXITCODE"
}

Write-Host "[3/5] 正在验证公开版本……"
$ReleaseValidator = Join-Path $ProjectRoot "scripts\validate_release.py"
if (-not (Test-Path -LiteralPath $ReleaseValidator -PathType Leaf)) {
    throw "没有找到版本验证脚本：$ReleaseValidator"
}
& $VenvPython -I -B $ReleaseValidator
if ($LASTEXITCODE -ne 0) {
    throw "版本验证失败，退出码：$LASTEXITCODE"
}

Write-Host "[4/5] 正在检查 PySide6 与主程序入口……"
Invoke-RuntimePreflight

Write-Host "[5/5] 正在创建便携快捷方式……"
$ShortcutPath = Join-Path $ProjectRoot "故障机器人.lnk"
$IconPath = Join-Path $ProjectRoot "assets\tower-pet.ico"
$Shell = New-Object -ComObject WScript.Shell
$Shortcut = $Shell.CreateShortcut($ShortcutPath)
$Shortcut.TargetPath = $LauncherScript
$Shortcut.Arguments = ""
$Shortcut.WorkingDirectory = $ProjectRoot
$Shortcut.IconLocation = "$IconPath,0"
$Shortcut.Description = "故障机器人桌宠"
$Shortcut.WindowStyle = 7
$Shortcut.Save()

Write-Host "安装完成。以后可双击 启动故障机器人.cmd 或 故障机器人.lnk。"

if (-not $NoLaunch) {
    Start-Process -FilePath $VenvPythonw -ArgumentList @("-B", "`"$MainScript`"") -WorkingDirectory $ProjectRoot
}
