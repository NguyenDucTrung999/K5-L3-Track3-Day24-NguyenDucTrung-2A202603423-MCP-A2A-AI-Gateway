# Tải dữ liệu bài Day 24 và dựng mock-data\world.json (Windows PowerShell).
#   powershell -ExecutionPolicy Bypass -File scripts\download_data.ps1
#
# 1. Bộ case + phần bổ sung của khoá học (GitHub Releases).
# 2. Bộ Olist gốc từ Kaggle (olistbr/brazilian-ecommerce) vào data\olist\.
# 3. Ghép thành mock-data\world.json (day24 build-world) và kiểm tra.
# Token Kaggle: https://www.kaggle.com/settings/api -> "Generate New Token" (README, Bước 0).
$ErrorActionPreference = "Stop"

$DataVersion = "v2"
$Asset = "day26-cases-$DataVersion.zip"
$Sha256 = "4cc6a3072af3b3861f39dc15b097fc62b4fe7d33c31b3f5a14f904fa545843cd"
$Url = "https://github.com/VinUni-AI20k/K5-L3-Track3-Day24-MCP-A2A-AI-Gateway/releases/download/data-$DataVersion/$Asset"
$KaggleDataset = "olistbr/brazilian-ecommerce"

$Root = Split-Path -Parent $PSScriptRoot
$Scripts = Join-Path $Root ".venv\Scripts"
$Python = Join-Path $Scripts "python.exe"
$Day24 = Join-Path $Scripts "day24.exe"
$Kaggle = Join-Path $Scripts "kaggle.exe"
$OlistDir = Join-Path $Root "data\olist"
$Needed = "olist_orders_dataset.csv", "olist_order_items_dataset.csv",
          "olist_order_payments_dataset.csv", "olist_customers_dataset.csv",
          "olist_sellers_dataset.csv", "olist_products_dataset.csv"

if (-not (Test-Path $Day24)) {
    throw "Chưa thấy .venv\Scripts\day24.exe. Chạy: .\.venv\Scripts\python.exe -m pip install -e `".[dev]`""
}
if (-not (Test-Path $Kaggle)) {
    Write-Host "Cài Kaggle CLI ..."
    & $Python -m pip install -q "kaggle>=1.7"
}

# 1. Bộ case + phần bổ sung
Write-Host "[1/3] Tải $Asset ..."
$Tmp = Join-Path ([System.IO.Path]::GetTempPath()) $Asset
Invoke-WebRequest -Uri $Url -OutFile $Tmp -UseBasicParsing
$Actual = (Get-FileHash -Algorithm SHA256 $Tmp).Hash.ToLower()
if ($Actual -ne $Sha256) {
    Remove-Item $Tmp
    throw "Sai mã SHA-256 (tệp hỏng hoặc sai phiên bản): $Actual"
}
Expand-Archive -Path $Tmp -DestinationPath $Root -Force
Remove-Item $Tmp
Write-Host "      OK: case-set.json, inputs\, mock-data\supplement.json"

# 2. Olist từ Kaggle
function Test-Olist { foreach ($f in $Needed) { if (-not (Test-Path (Join-Path $OlistDir $f))) { return $false } }; return $true }
function Test-Credentials {
    $dir = if ($env:KAGGLE_CONFIG_DIR) { $env:KAGGLE_CONFIG_DIR } else { Join-Path $HOME ".kaggle" }
    return [bool]($env:KAGGLE_API_TOKEN -or $env:KAGGLE_KEY -or
        (Test-Path (Join-Path $dir "access_token")) -or (Test-Path (Join-Path $dir "kaggle.json")))
}
function Read-KaggleToken {
    Write-Host ""
    Write-Host "      Nhập Kaggle API token (https://www.kaggle.com/settings/api -> Generate New Token)."
    Write-Host "      Token không hiện khi gõ/dán. Bấm Enter để bỏ qua và thử tải không cần token."
    $secure = Read-Host "      Token" -AsSecureString
    $token = [System.Net.NetworkCredential]::new("", $secure).Password
    if (-not $token) { return }
    if ($token -match '^[0-9a-f]{32}$') {
        $env:KAGGLE_USERNAME = Read-Host "      Kaggle username"
        $env:KAGGLE_KEY = $token
    } else {
        $env:KAGGLE_API_TOKEN = $token
        $save = Read-Host "      Lưu token vào ~\.kaggle\access_token để lần sau khỏi nhập? [y/N]"
        if ($save -eq "y") {
            $dir = Join-Path $HOME ".kaggle"
            New-Item -ItemType Directory -Force -Path $dir | Out-Null
            Set-Content -Path (Join-Path $dir "access_token") -Value $token -NoNewline
            Write-Host "      Đã lưu. Không commit file này."
        }
    }
}
function Get-Olist { & $Kaggle datasets download $KaggleDataset -p $OlistDir --unzip -q; return $LASTEXITCODE -eq 0 }

if (Test-Olist) {
    Write-Host "[2/3] Đã có Olist trong data\olist\, bỏ qua bước tải."
} else {
    Write-Host "[2/3] Tải Olist từ Kaggle ($KaggleDataset, ~43 MB, giấy phép CC BY-NC-SA 4.0) ..."
    if (-not (Test-Credentials)) { Read-KaggleToken }
    New-Item -ItemType Directory -Force -Path $OlistDir | Out-Null
    if (-not (Get-Olist)) {
        if ($env:KAGGLE_API_TOKEN -or $env:KAGGLE_KEY) { throw "Kaggle từ chối tải: kiểm tra token, hoặc tải tay vào data\olist\ (README, Bước 0)." }
        Read-KaggleToken
        if (-not (Get-Olist)) { throw "Vẫn không tải được. Kiểm tra token, hoặc tải tay vào data\olist\." }
    }
    if (-not (Test-Olist)) { throw "data\olist\ thiếu file CSV của Olist sau khi tải." }
    Write-Host "      OK: data\olist\"
}

# 3. Ghép
Write-Host "[3/3] Ghép Olist + phần bổ sung -> mock-data\world.json ..."
Push-Location $Root
try {
    & $Day24 build-world --olist data/olist
    if ($LASTEXITCODE -ne 0) { throw "day24 build-world lỗi." }
    & $Day24 validate-inputs
} finally { Pop-Location }
