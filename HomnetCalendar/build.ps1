# exe 빌드: .\build.ps1  →  dist\홈플랜.exe
# 실행할 때마다 압축을 풀면 느리므로 폴더형으로 빌드한 뒤 실행기(launcher.cs) 하나에 넣는다.
$py = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
$csc = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
$name = "홈플랜"
Set-Location $PSScriptRoot
& $py -m PyInstaller --noconfirm --clean --onedir --windowed --name $name --distpath "build\stage" `
    --icon "assets\app.ico" --add-data "assets;assets" `
    --collect-all customtkinter --collect-all playwright --collect-all tkinterdnd2 `
    --hidden-import holidays.countries.south_korea --collect-data holidays `
    app.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller 빌드 실패" }

Add-Type -AssemblyName System.IO.Compression.FileSystem
$zip = "$PSScriptRoot\build\app.zip"
$version = "$PSScriptRoot\build\version.txt"
Remove-Item $zip -ErrorAction SilentlyContinue
[IO.Compression.ZipFile]::CreateFromDirectory("$PSScriptRoot\build\stage\$name", $zip)
(Get-FileHash $zip -Algorithm SHA256).Hash.Substring(0, 16) | Out-File $version -Encoding ascii

# exe 속성의 파일 버전 (version.py의 APP_VERSION)
$appVersion = [regex]::Match((Get-Content version.py -Raw -Encoding UTF8), 'APP_VERSION = "([\d.]+)"').Groups[1].Value
if (-not $appVersion) { throw "version.py에서 버전을 찾지 못했습니다" }
$info = "$PSScriptRoot\build\assembly_info.cs"
@"
using System.Reflection;
[assembly: AssemblyTitle("홈플랜(Homplan)")]
[assembly: AssemblyProduct("홈플랜(Homplan)")]
[assembly: AssemblyVersion("$appVersion.0")]
[assembly: AssemblyFileVersion("$appVersion.0")]
[assembly: AssemblyInformationalVersion("$appVersion")]
"@ | Out-File $info -Encoding utf8

New-Item -ItemType Directory -Force dist | Out-Null
& $csc /nologo /target:winexe /optimize /codepage:65001 "/out:dist\$name.exe" /win32icon:assets\app.ico `
    "/resource:$zip,app.zip" "/resource:$version,version.txt" `
    /r:System.IO.Compression.dll /r:System.IO.Compression.FileSystem.dll `
    /r:System.Windows.Forms.dll /r:System.Drawing.dll launcher.cs $info
if ($LASTEXITCODE -ne 0) { throw "실행기 빌드 실패 (실행 중인 프로그램을 끄고 다시 시도)" }
