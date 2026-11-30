$ErrorActionPreference = "Stop"
Set-Location "$PSScriptRoot\..\backend"

if (-not (Test-Path ".env")) {
    Write-Error "Không tìm thấy tệp cấu hình backend\.env. Hãy sao chép từ backend\.env.example và thiết lập JWT_SECRET (>= 32 ký tự)."
    exit 1
}

$jwtSecret = $env:JWT_SECRET
if (-not $jwtSecret) {
    $jwtLine = Get-Content ".env" | Where-Object { $_ -match '^\s*JWT_SECRET\s*=' } | Select-Object -First 1
    if ($jwtLine) {
        $jwtSecret = ($jwtLine -replace '^\s*JWT_SECRET\s*=\s*', '').Trim().Trim('"').Trim("'")
    }
}

if (-not $jwtSecret -or $jwtSecret.Length -lt 32) {
    Write-Error "Biến JWT_SECRET chưa được cấu hình hoặc ngắn hơn 32 ký tự trong môi trường / backend\.env. Vui lòng cập nhật JWT_SECRET trước khi khởi động."
    exit 1
}

if (Test-Path ".\.venv\Scripts\uvicorn.exe") {
    .\.venv\Scripts\uvicorn.exe app.main:app --reload --host 0.0.0.0 --port 8000
} else {
    uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
}
