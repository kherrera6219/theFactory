param(
    [switch]$DryRun,
    [string]$Timestamp,
    [string]$ComposeFile = "deploy/docker-compose.yaml"
)

$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$backupDir = Join-Path $root "backups"
[System.IO.Directory]::CreateDirectory($backupDir) | Out-Null

$timestamp = if ($Timestamp) { $Timestamp } else { Get-Date -Format "yyyyMMdd_HHmmss" }
$backupPath = Join-Path $backupDir "ulr_$timestamp.sql"

if ($DryRun) {
    Write-Host "Dry-run mode enabled. Writing simulated backup: $backupPath"
    @(
        "-- dry-run backup artifact"
        "-- generated $(Get-Date -Format o)"
        "CREATE TABLE IF NOT EXISTS missions (mission_id text primary key, state text);"
        "INSERT INTO missions (mission_id, state) VALUES ('dry-run-001', 'VERIFIED');"
    ) | Set-Content -Path $backupPath -Encoding UTF8
}
else {
    Write-Host "Creating PostgreSQL backup: $backupPath"
    # Dump to a file inside the container and copy it out. Redirecting with ">" makes
    # Windows PowerShell re-encode the dump, which damages every non-ASCII character.
    $containerPath = "/tmp/ulr_$timestamp.sql"
    try {
        docker compose -f $ComposeFile exec -T postgres sh -c "pg_dump -U `$POSTGRES_USER -d `$POSTGRES_DB -f $containerPath"
        if ($LASTEXITCODE -ne 0) { throw "pg_dump failed with exit code $LASTEXITCODE" }
        docker compose -f $ComposeFile cp "postgres:$containerPath" $backupPath
        if ($LASTEXITCODE -ne 0) { throw "copying the backup out of the container failed with exit code $LASTEXITCODE" }
    }
    finally {
        docker compose -f $ComposeFile exec -T postgres rm -f $containerPath
    }
    $tail = Get-Content -Path $backupPath -Tail 10 -Encoding UTF8
    if (-not ($tail -match "PostgreSQL database dump complete")) {
        throw "backup file is incomplete: the end-of-dump marker is missing"
    }
}

if (-not (Test-Path $backupPath)) {
    throw "backup file was not created"
}

$size = (Get-Item $backupPath).Length
if ($size -lt 64) {
    throw "backup file appears truncated ($size bytes)"
}
$hash = (Get-FileHash -Algorithm SHA256 -Path $backupPath).Hash.ToLowerInvariant()
$manifestPath = "$backupPath.json"
$checksumPath = "$backupPath.sha256"
$manifest = @{
    backup_file = (Resolve-Path $backupPath).Path
    generated_at_utc = (Get-Date).ToUniversalTime().ToString("o")
    dry_run = [bool]$DryRun
    size_bytes = $size
    sha256 = $hash
}
$manifest | ConvertTo-Json -Depth 4 | Set-Content -Path $manifestPath -Encoding UTF8
"$hash  $(Split-Path -Leaf $backupPath)" | Set-Content -Path $checksumPath -Encoding UTF8
Write-Host "Backup complete ($size bytes)"
Write-Host "Backup SHA-256: $hash"
Write-Host "Backup manifest: $manifestPath"
