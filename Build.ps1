$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
$tempBuild = Join-Path $env:TEMP ("droplipi-" + [guid]::NewGuid().ToString('N'))
$web = Resolve-Path .\web
$license = Resolve-Path .\vendor\qrcode-LICENSE.txt
python -B -m PyInstaller --noconfirm --log-level WARN --onefile --name DropLipi --distpath .\dist --workpath "$tempBuild\work" --specpath "$tempBuild\spec" --add-data "$web;web" --add-data "$license;vendor" --paths .\vendor --hidden-import qrcode --exclude-module PIL --exclude-module numpy --exclude-module pytest .\app.py
if ($LASTEXITCODE -ne 0) { throw "Build failed" }
Get-Item -LiteralPath .\dist\DropLipi.exe
python -B direct.py
if ($LASTEXITCODE -ne 0) { throw "Portable page build failed" }
