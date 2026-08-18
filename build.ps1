[CmdletBinding()]
param(
    [string]$Version = "1.2.0",
    [switch]$SkipSelfTest
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$VenvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$WorkRoot = Join-Path $ProjectRoot "work"

$env:TEMP = Join-Path $WorkRoot "temp"
$env:TMP = $env:TEMP
$env:TMPDIR = $env:TEMP
$env:PIP_CACHE_DIR = Join-Path $WorkRoot "pip-cache"
$env:PYTHONPYCACHEPREFIX = Join-Path $WorkRoot "pycache"
$env:PYINSTALLER_CONFIG_DIR = Join-Path $WorkRoot "pyinstaller-config"
$env:XDG_CACHE_HOME = Join-Path $WorkRoot "xdg-cache"
$env:APPDATA = Join-Path $WorkRoot "profile\Roaming"
$env:LOCALAPPDATA = Join-Path $WorkRoot "profile\Local"

$RequiredDirectories = @(
    $env:TEMP,
    $env:PIP_CACHE_DIR,
    $env:PYTHONPYCACHEPREFIX,
    $env:PYINSTALLER_CONFIG_DIR,
    $env:XDG_CACHE_HOME,
    $env:APPDATA,
    $env:LOCALAPPDATA
)
New-Item -ItemType Directory -Force -Path $RequiredDirectories | Out-Null

if (-not (Test-Path -LiteralPath $VenvPython)) {
    throw "Project virtual environment was not found. Run .\install.ps1 -Developer -NoLaunch first."
}

& $VenvPython -c "import PyInstaller" 2>$null
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller is not installed. Run .\install.ps1 -Developer -NoLaunch first."
}

$EntryPoint = Join-Path $ProjectRoot "src\tower_pet.py"
$Asset = Join-Path $ProjectRoot "assets\robot-pet.png"
$ChibiAsset = Join-Path $ProjectRoot "assets\robot-pet-chibi.png"
$ChibiFrontAsset = Join-Path $ProjectRoot "assets\robot-pet-chibi-front-v2.png"
$Icon = Join-Path $ProjectRoot "assets\tower-pet.ico"
$Timestamp = Get-Date -Format "yyyyMMdd-HHmmss"
$StageRoot = Join-Path $WorkRoot "release-stage\FaultyRobot-v$Version-$Timestamp"
$DistPath = Join-Path $StageRoot "dist"
$BuildPath = Join-Path $StageRoot "build"
$SpecPath = Join-Path $StageRoot "spec"
New-Item -ItemType Directory -Force -Path $DistPath, $BuildPath, $SpecPath | Out-Null

& $VenvPython -m PyInstaller `
    --noconfirm `
    --clean `
    --onedir `
    --windowed `
    --noupx `
    --name "FaultyRobot" `
    --icon $Icon `
    --add-data "$Asset;assets" `
    --add-data "$ChibiAsset;assets" `
    --add-data "$ChibiFrontAsset;assets" `
    --add-data "$Icon;assets" `
    --distpath $DistPath `
    --workpath $BuildPath `
    --specpath $SpecPath `
    $EntryPoint

if ($LASTEXITCODE -ne 0) {
    throw "Build failed with exit code: $LASTEXITCODE"
}

$AppDirectory = Join-Path $DistPath "FaultyRobot"
$Executable = Join-Path $AppDirectory "FaultyRobot.exe"
if (-not (Test-Path -LiteralPath $Executable)) {
    throw "Build output is incomplete or was removed by security software: $Executable"
}

$ExpectedAssets = @(
    "robot-pet.png",
    "robot-pet-chibi.png",
    "robot-pet-chibi-front-v2.png",
    "tower-pet.ico"
)
foreach ($AssetName in $ExpectedAssets) {
    $BundledAsset = Join-Path $AppDirectory "_internal\assets\$AssetName"
    if (-not (Test-Path -LiteralPath $BundledAsset)) {
        throw "Build output is missing an asset: $AssetName"
    }
}

if (-not $SkipSelfTest) {
    Write-Host "Running isolated packaged self-test..."
    & $Executable --self-test
    if ($LASTEXITCODE -ne 0) {
        throw "Packaged self-test failed with exit code: $LASTEXITCODE"
    }

    $SelfTestWork = Join-Path $AppDirectory "work"
    if (Test-Path -LiteralPath $SelfTestWork) {
        $ResolvedApp = (Resolve-Path -LiteralPath $AppDirectory).Path
        $ResolvedSelfTest = (Resolve-Path -LiteralPath $SelfTestWork).Path
        if ([IO.Path]::GetDirectoryName($ResolvedSelfTest) -ne $ResolvedApp) {
            throw "Refusing to clean an unexpected self-test path: $ResolvedSelfTest"
        }
        Remove-Item -LiteralPath $ResolvedSelfTest -Recurse -Force
    }
}

$Manifest = Join-Path $StageRoot "SHA256SUMS.txt"
$HashLines = Get-ChildItem -LiteralPath $AppDirectory -Recurse -File |
    Sort-Object FullName |
    ForEach-Object {
        $Relative = $_.FullName.Substring($AppDirectory.Length)
        if ($Relative.StartsWith('\')) {
            $Relative = $Relative.Substring(1)
        }
        $Relative = $Relative.Replace('\', '/')
        $Hash = (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
        "$Hash  $Relative"
    }
[IO.File]::WriteAllLines($Manifest, $HashLines, [Text.UTF8Encoding]::new($false))

Write-Host "Build candidate ready: $AppDirectory"
Write-Host "SHA-256 manifest: $Manifest"
Write-Host "The existing dist directory and user data were not modified."
