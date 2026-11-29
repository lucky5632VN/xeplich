param(
    [switch]$Reset
)

$ErrorActionPreference = "Stop"
Set-Location "$PSScriptRoot\..\backend"

if (-not $env:JWT_SECRET) {
    $env:JWT_SECRET = "dev-local-jwt-secret-key-at-least-32-chars"
}
if (-not $env:SEED_ADMIN_PASSWORD) {
    $env:SEED_ADMIN_PASSWORD = "AdminDemo@2026!"
}

.\.venv\Scripts\alembic.exe upgrade head
if ($Reset) {
    .\.venv\Scripts\python.exe -m app.seeds.seed_data --reset
} else {
    .\.venv\Scripts\python.exe -m app.seeds.seed_data
}

