<#
.SYNOPSIS
  Baut den moptics Designer für Windows: Rust-Kern, PyInstaller-Ordner,
  Rauchtest und Setup-EXE (Inno Setup), dazu die SHA-256-Prüfsumme.

.DESCRIPTION
  Ein Befehl, im Ordner TOL\moptics (oder im Repo moptics):

    powershell -ExecutionPolicy Bypass -File packaging\build_release.ps1

  Ablauf
    1. Build-venv aus packaging\requirements-build.txt (nur beim ersten Mal
       oder wenn sich die Datei ändert)
    2. Quelle: im Repo Lehre ein frischer Export mit export_repo.py nach
       <BuildDir>\src (nur freigegebene Dateien, fünf Glaskataloge); im
       exportierten Repo moptics der Baum selbst (packaging\EXPORT.txt)
    3. Rust-Kern mit maturin (eigener CARGO_TARGET_DIR), _kern.pyd in die Quelle
    4. PyInstaller (onedir) nach <BuildDir>\dist\moptics-designer
    5. Rauchtest des Ordners (echte Fenster, 3D mit OpenGL)
    6. Inno Setup nach <BuildDir>\release, Prüfsumme .sha256
    7. mit -Installtest: Setup still in einen Testordner installieren,
       Rauchtest des installierten Programms, wieder deinstallieren

  Alles Erzeugte liegt unter <BuildDir> (Vorgabe %LOCALAPPDATA%\moptics-build),
  nicht in Nextcloud und nicht im Quellbaum (außer _kern.pyd im Repo-Modus).
#>
param(
    [string]$Profil = "alpha",
    [string]$Version = "0.1.0a1",
    [string]$BuildDir = "$env:LOCALAPPDATA\moptics-build",
    [string]$Python = "",
    [switch]$OhneRauchtest,
    [switch]$OhneSetup,
    [switch]$Installtest
)

$ErrorActionPreference = "Stop"
$Pkg = $PSScriptRoot
$Root = Split-Path $Pkg -Parent
# aus der Claude-Shell: sonst findet cmd Programme im aktuellen Ordner nicht
Remove-Item Env:NoDefaultCurrentDirectoryInExePath -ErrorAction SilentlyContinue
$t0 = Get-Date

function Write-Step([string]$text) {
    Write-Host ""
    Write-Host ("== {0}  ({1:mm\:ss})" -f $text, ((Get-Date) - $t0)) -ForegroundColor Cyan
}

function Invoke-Native([string]$exe, [string[]]$arguments) {
    Write-Host ("> " + $exe + " " + ($arguments -join " ")) -ForegroundColor DarkGray
    & $exe @arguments
    if ($LASTEXITCODE -ne 0) { throw "Fehler ($LASTEXITCODE): $exe" }
}

function Get-DirSizeMB([string]$path) {
    $s = (Get-ChildItem $path -Recurse -File | Measure-Object Length -Sum).Sum
    return [math]::Round($s / 1MB, 1)
}

function Invoke-Rauchtest([string]$exe, [string]$name) {
    $json = Join-Path $BuildDir "$name.json"
    $bilder = Join-Path $BuildDir "$name-bilder"
    Remove-Item $json -ErrorAction SilentlyContinue
    $kat = (Get-ChildItem (Join-Path $Src "moptics\data\glass") -Filter *.agf | ForEach-Object { $_.BaseName }) -join ","
    $p = Start-Process $exe -ArgumentList "--rauchtest", "`"$json`"", "--bilder", "`"$bilder`"", "--kataloge", $kat, "--profil", $Profil -Wait -PassThru
    if (-not (Test-Path $json)) { throw "Rauchtest ohne Bericht (Exitcode $($p.ExitCode)): $exe" }
    $r = Get-Content $json -Raw -Encoding UTF8 | ConvertFrom-Json
    foreach ($c in $r.checks) {
        $mark = if ($c.ok) { "OK    " } else { "FEHLER" }
        $d = [string]$c.detail
        if ($d.Length -gt 160) { $d = $d.Substring(0, 160) + " …" }
        Write-Host ("  {0} {1}  {2}" -f $mark, $c.name, $d)
    }
    if (-not $r.ok) { throw "Rauchtest nicht bestanden, Bericht: $json" }
    Write-Host "  Rauchtest bestanden ($($r.sekunden) s), Bilder: $bilder" -ForegroundColor Green
}

New-Item -ItemType Directory -Force $BuildDir | Out-Null

# ---------------------------------------------------------------- 1. venv
Write-Step "Build-Umgebung"
if (-not $Python) {
    $cand = @("$env:ProgramFiles\Python313\python.exe")
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd) { $cand += $cmd.Source }
    $Python = $cand | Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $Python) { throw "Kein Python gefunden; -Python angeben (3.11 oder neuer)." }
}
$Venv = Join-Path $BuildDir "venv"
$VPy = Join-Path $Venv "Scripts\python.exe"
$Req = Join-Path $Pkg "requirements-build.txt"
$ReqHash = (Get-FileHash $Req -Algorithm SHA256).Hash
$Stamp = Join-Path $Venv "requirements.sha256"
if (-not (Test-Path $VPy) -or -not (Test-Path $Stamp) -or (Get-Content $Stamp) -ne $ReqHash) {
    if (Test-Path $Venv) { Remove-Item $Venv -Recurse -Force }
    Invoke-Native $Python @("-m", "venv", $Venv)
    Invoke-Native $VPy @("-m", "pip", "install", "--quiet", "--upgrade", "pip")
    Invoke-Native $VPy @("-m", "pip", "install", "--quiet", "-r", $Req)
    Set-Content $Stamp $ReqHash
} else {
    Write-Host "venv aktuell: $Venv"
}

# ---------------------------------------------------------------- 2. Kern
# Vor dem Export: Das Profil demo legt den Kern nur als Binärdatei bei
# (export_repo.py --kern-pyd). Gebaut wird aus den Rust-Quellen in $Root\kern;
# im exportierten Demo-Repo gibt es keine, dort gilt moptics\_kern.pyd.
$Exported = Test-Path (Join-Path $Root "packaging\EXPORT.txt")
if ($Exported) {
    $line = Select-String -Path (Join-Path $Root "packaging\EXPORT.txt") -Pattern '^Profil: (\S+)' | Select-Object -First 1
    if ($line) { $Profil = $line.Matches[0].Groups[1].Value }
}
Write-Host "Profil: $Profil"
# Demo: eigener Kern mit dem Cargo-Feature demo (6 Flächen, 99 Strahlen je
# Feld und Wellenlänge, keine Optimierung; kern\moptics-py\src\demo.rs)
$KernDemo = $Profil -eq "demo"
$KernTag = if ($KernDemo) { "kern-demo" } else { "kern" }
$KernPyd = Join-Path $BuildDir "$KernTag\_kern.pyd"
if (Test-Path (Join-Path $Root "kern\moptics-py\Cargo.toml")) {
    Write-Step "Rust-Kern"
    $env:PATH = "$env:USERPROFILE\.cargo\bin;$env:PATH"
    $env:CARGO_TARGET_DIR = Join-Path $BuildDir $(if ($KernDemo) { "target-demo" } else { "target" })
    Remove-Item Env:RUSTFLAGS -ErrorAction SilentlyContinue   # portabel, kein target-cpu=native
    $KernDist = Join-Path $BuildDir "$KernTag-dist"
    if (Test-Path $KernDist) { Remove-Item $KernDist -Recurse -Force }
    $MaturinArgs = @("-m", "maturin", "build", "--release", "-i", $VPy, "-o", $KernDist,
                     "-m", (Join-Path $Root "kern\moptics-py\Cargo.toml"))
    if ($KernDemo) { $MaturinArgs += @("--features", "demo") }
    Invoke-Native $VPy $MaturinArgs
    $wheel = Get-ChildItem $KernDist -Filter *.whl | Select-Object -First 1
    $extract = @"
import sys, zipfile
z = zipfile.ZipFile(sys.argv[1])
n = [x for x in z.namelist() if x.rsplit('/', 1)[-1].startswith('_kern') and x.endswith('.pyd')]
assert len(n) == 1, n
open(sys.argv[2], 'wb').write(z.read(n[0]))
print(n[0], '->', sys.argv[2])
"@
    New-Item -ItemType Directory -Force (Split-Path $KernPyd) | Out-Null
    Invoke-Native $VPy @("-c", $extract, $wheel.FullName, $KernPyd)
} else {
    $KernPyd = Join-Path $Root "moptics\_kern.pyd"
    if (-not (Test-Path $KernPyd)) { throw "Weder Rust-Quellen (kern\) noch moptics\_kern.pyd vorhanden." }
    Write-Host "Ohne Rust-Quellen: Kern als Binärdatei $KernPyd"
}

# -------------------------------------------------------------- 3. Quelle
Write-Step "Quelle"
if ($Exported) {
    $Src = $Root
    Write-Host "Exportiertes Repo, baue direkt aus $Src"
} else {
    $Src = Join-Path $BuildDir "src"
    Invoke-Native $VPy @((Join-Path $Pkg "export_repo.py"), "--profil", $Profil, "--ziel", $Src,
                         "--kern-pyd", $KernPyd, "--ohne-git", "--still")
}
$SrcPyd = [IO.Path]::GetFullPath((Join-Path $Src "moptics\_kern.pyd"))
if ([IO.Path]::GetFullPath($KernPyd) -ne $SrcPyd) {
    Copy-Item $KernPyd $SrcPyd -Force
}

# ---------------------------------------------------------- 4. PyInstaller
Write-Step "PyInstaller"
$m = [regex]::Match($Version, '^(\d+)\.(\d+)\.(\d+)(?:(a|b|rc)(\d+))?$')
if (-not $m.Success) { throw "Version $Version nicht im Format 1.2.3 oder 1.2.3a1" }
$build = if ($m.Groups[4].Success) { [int]$m.Groups[5].Value } else { 0 }
$nums = "$($m.Groups[1].Value), $($m.Groups[2].Value), $($m.Groups[3].Value), $build"
$VersionFile = Join-Path $BuildDir "version_info.txt"
@"
VSVersionInfo(
  ffi=FixedFileInfo(filevers=($nums), prodvers=($nums)),
  kids=[StringFileInfo([StringTable('040704b0', [
    StringStruct('CompanyName', 'HAW Kiel'),
    StringStruct('FileDescription', 'moptics Designer'),
    StringStruct('FileVersion', '$Version'),
    StringStruct('ProductName', 'moptics Designer'),
    StringStruct('ProductVersion', '$Version'),
    StringStruct('LegalCopyright', 'Thomas Rinder, HAW Kiel')])]),
    VarFileInfo([VarStruct('Translation', [0x0407, 1200])])]
)
"@ | Set-Content $VersionFile -Encoding UTF8
$env:MOPTICS_SRC = $Src
$env:MOPTICS_PACKAGING = Join-Path $Src "packaging"
$env:MOPTICS_VERSION_FILE = $VersionFile
$Dist = Join-Path $BuildDir "dist"
Invoke-Native $VPy @("-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN",
                     "--distpath", $Dist, "--workpath", (Join-Path $BuildDir "work"),
                     (Join-Path $Src "packaging\moptics_designer.spec"))
$App = Join-Path $Dist "moptics-designer"
$Exe = Join-Path $App "moptics-designer.exe"
$IsDemo = ($Profil -eq "demo")
Write-Host "Programmordner: $App ($(Get-DirSizeMB $App) MB)"

# ------------------------------------------------------------ 5. Rauchtest
if (-not $OhneRauchtest) {
    Write-Step "Rauchtest (Programmordner)"
    Invoke-Rauchtest $Exe "rauchtest-dist"
}

# ---------------------------------------------------------------- 6. Setup
if ($OhneSetup) { Write-Step "fertig ohne Setup"; return }
Write-Step "Inno Setup"
$Iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
          "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
          "$env:ProgramFiles\Inno Setup 6\ISCC.exe") |
        Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $Iscc) { throw "Inno Setup 6 (ISCC.exe) nicht gefunden, siehe packaging\README.md" }
$Release = Join-Path $BuildDir "release"
New-Item -ItemType Directory -Force $Release | Out-Null
Push-Location (Join-Path $Src "packaging")
try {
    $isccArgs = @("/Q", "/DAppVersion=$Version", "/DDistDir=$App", "/DOutDir=$Release")
    if ($IsDemo) { $isccArgs += "/DDemo=1" }
    Invoke-Native $Iscc ($isccArgs + "moptics_designer.iss")
} finally { Pop-Location }
$SetupName = if ($IsDemo) { "moptics-designer-demo" } else { "moptics-designer" }
$Setup = Join-Path $Release "$SetupName-$Version-setup.exe"
$hash = (Get-FileHash $Setup -Algorithm SHA256).Hash.ToLower()
"$hash  $(Split-Path $Setup -Leaf)" | Set-Content "$Setup.sha256" -Encoding ASCII
Write-Host ("Setup: {0} ({1} MB)" -f $Setup, [math]::Round((Get-Item $Setup).Length / 1MB, 1)) -ForegroundColor Green
Write-Host "SHA-256: $hash"

# ---------------------------------------------------------- 7. Installtest
if ($Installtest) {
    Write-Step "Installtest"
    $AppDirName = if ($IsDemo) { "moptics Designer Demo" } else { "moptics Designer" }
    $ProgId = if ($IsDemo) { "moptics.DesignerDemo.mdesign" } else { "moptics.Designer.mdesign" }
    $Target = Join-Path $BuildDir "installtest\$AppDirName"
    if (Test-Path (Split-Path $Target)) { Remove-Item (Split-Path $Target) -Recurse -Force }
    $log = Join-Path $BuildDir "installtest-setup.log"
    $p = Start-Process $Setup -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART",
        "/CURRENTUSER", "/DIR=`"$Target`"", "/TASKS=assoc", "/LOG=`"$log`"" -Wait -PassThru
    if ($p.ExitCode -ne 0) { throw "Setup Exitcode $($p.ExitCode), Log: $log" }
    $assoc = (Get-ItemProperty "HKCU:\Software\Classes\$ProgId\shell\open\command" -ErrorAction SilentlyContinue).'(default)'
    Write-Host "Verknüpfung .mdesign: $assoc"
    try {
        Invoke-Rauchtest (Join-Path $Target "moptics-designer.exe") "rauchtest-installiert"
    } finally {
        $un = Join-Path $Target "unins000.exe"
        if (Test-Path $un) {
            $p = Start-Process $un -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART" -Wait -PassThru
            Write-Host "Deinstalliert (Exitcode $($p.ExitCode))"
        }
    }
    $rest = Test-Path "HKCU:\Software\Classes\$ProgId"
    if ($rest) { throw "Nach der Deinstallation steht die Verknüpfung noch in der Registry." }
    Write-Host "Registry nach Deinstallation sauber." -ForegroundColor Green
}

Write-Step "fertig"
