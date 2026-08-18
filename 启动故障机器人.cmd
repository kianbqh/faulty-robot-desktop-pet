@echo off
chcp 65001 >nul
setlocal EnableExtensions
set "PET_ROOT=%~dp0"
set "PET_VENV=%PET_ROOT%.venv"
set "PET_CONSOLE=%PET_VENV%\Scripts\python.exe"
set "PET_WINDOWED=%PET_VENV%\Scripts\pythonw.exe"
set "PET_SCRIPT=%PET_ROOT%src\tower_pet.py"
set "TEMP=%PET_ROOT%data\tmp"
set "TMP=%TEMP%"
set "APPDATA=%PET_ROOT%data\profile\Roaming"
set "LOCALAPPDATA=%PET_ROOT%data\profile\Local"
set "PYTHONPYCACHEPREFIX=%PET_ROOT%data\pycache"

if not exist "%PET_SCRIPT%" goto not_found
if not exist "%PET_VENV%\" goto first_install
if not exist "%PET_CONSOLE%" goto environment_invalid
if not exist "%PET_WINDOWED%" goto environment_invalid

:preflight
echo [故障机器人] 正在检查运行环境……
"%PET_CONSOLE%" -I -B -c "import os,pathlib,struct,sys; expected=os.path.normcase(os.path.realpath(sys.argv[1])); actual=os.path.normcase(os.path.realpath(sys.prefix)); assert actual==expected, '虚拟环境路径不匹配，请重建 .venv'; assert sys.version_info[:2] in ((3,10),(3,11),(3,12),(3,13)), '需要 Python 3.10-3.13'; assert struct.calcsize('P')==8, '需要 64 位 Python'; import PySide6; from PySide6 import QtCore,QtGui,QtNetwork,QtWidgets; entry=pathlib.Path(sys.argv[2]); assert entry.is_file(), '没有找到主程序入口'; compile(entry.read_bytes(),str(entry),'exec'); print('[故障机器人] 预检通过：Python '+sys.version.split()[0]+' / PySide6 '+PySide6.__version__)" "%PET_VENV%" "%PET_SCRIPT%"
if errorlevel 1 goto preflight_failed

:start_pet
pushd "%PET_ROOT%" || goto launch_failed
start "TowerPet" "%PET_WINDOWED%" -B "%PET_SCRIPT%"
set "START_RESULT=%ERRORLEVEL%"
popd
if not "%START_RESULT%"=="0" goto launch_failed
exit /b 0

:first_install
echo [故障机器人] 首次运行，正在安装项目环境……
powershell -NoProfile -ExecutionPolicy Bypass -File "%PET_ROOT%install.ps1" -NoLaunch
if errorlevel 1 goto install_failed
goto preflight

:environment_invalid
echo [故障机器人] 现有 .venv 不完整，缺少控制台或窗口版 Python。
echo 请在此目录运行下面的命令明确重建：
echo powershell -NoProfile -ExecutionPolicy Bypass -File "install.ps1" -Recreate -NoLaunch
pause
exit /b 3

:preflight_failed
echo.
echo [故障机器人] 启动前检查失败，上方是 Python 返回的具体原因。
echo 如果项目换过电脑或目录，请运行：
echo powershell -NoProfile -ExecutionPolicy Bypass -File "install.ps1" -Recreate -NoLaunch
pause
exit /b 4

:install_failed
echo.
echo [故障机器人] 安装失败，上方是 PowerShell 返回的具体原因。
echo 修复后可重新双击；如需重建环境，请给 install.ps1 传入 -Recreate。
pause
exit /b 5

:launch_failed
echo [故障机器人] 无法交给 pythonw 启动，系统返回错误码 %START_RESULT%。
echo 请查看 data\logs\tower-pet.log；也可以运行 install.ps1 -Recreate -NoLaunch。
pause
exit /b 1

:not_found
echo [故障机器人] 没有找到 src\tower_pet.py，请重新下载完整仓库。
pause
exit /b 2
