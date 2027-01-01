param(
    [Parameter(Mandatory = $true)]
    [string]$BackupFile,
    # Skip the interactive confirmation prompt (e.g. for scripted/automated use,
    # such as run_automated_dr_drill.py's --execute path).
    [switch]$Yes,
    # Skip the pre-restore safety snapshot of the current live database.
    [switch]$SkipPreRestoreSnapshot,
    [string]$ComposeFile = "deploy/docker-compose.yaml"
)

$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not (Test-Path $BackupFile)) {
    throw "backup file not found: $BackupFile"
}

# 1. Verify the backup's manifest/checksum before restoring over the live DB —
#    refuse to restore a possibly corrupted or tampered backup.
$manifestPath = "$BackupFile.json"
$checksumPath = "$BackupFile.sha256"
$actualHash = (Get-FileHash -Algorithm SHA256 -Path $BackupFile).Hash.ToLowerInvariant()

if (Test-Path $manifestPath) {
    $manifest = Get-Content -Path $manifestPath -Raw | ConvertFrom-Json
    if ($manifest.sha256 -and $manifest.sha256 -ne $actualHash) {
        throw "backup checksum mismatch: manifest says $($manifest.sha256), file hash is $actualHash. Refusing to restore a possibly corrupted/tampered backup."
    }
    Write-Host "Manifest checksum verified: $actualHash"
    if ($manifest.dry_run) {
        throw "$BackupFile is a dry-run sample, not a real backup. Refusing to restore it."
    }
}
elseif (Test-Path $checksumPath) {
    $expected = (Get-Content -Path $checksumPath -Raw).Split(" ")[0].Trim()
    if ($expected -and $expected -ne $actualHash) {
        throw "backup checksum mismatch: .sha256 file says $expected, file hash is $actualHash. Refusing to restore a possibly corrupted/tampered backup."
    }
    Write-Host "Checksum file verified: $actualHash"
}
else {
    Write-Warning "No manifest (.json) or checksum (.sha256) file found alongside $BackupFile -- integrity cannot be verified. Proceeding without a checksum check."
}

# The restore replaces the whole schema, so a partial or sample file must never get that far.
$tail = Get-Content -Path $BackupFile -Tail 10
if (-not ($tail -match "PostgreSQL database dump complete")) {
    throw "$BackupFile is not a complete PostgreSQL dump: the end-of-dump marker is missing. Refusing to restore it."
}

# 2. Require explicit confirmation before restoring over the live database.
if (-not $Yes) {
    $confirmation = Read-Host "This will OVERWRITE the live 'ulr' database with $BackupFile. Type 'yes' to continue"
    if ($confirmation -ne "yes") {
        Write-Host "Aborted: restore not confirmed."
        exit 1
    }
}

# 3. Pre-restore safety snapshot of the current live database, so an
#    accidental or wrong restore can itself be undone.
if (-not $SkipPreRestoreSnapshot) {
    $preRestoreTimestamp = Get-Date -Format "yyyyMMdd_HHmmss"
    Write-Host "Snapshotting current live database before restore (pre-restore safety net)..."
    & (Join-Path $PSScriptRoot "backup_postgres.ps1") -Timestamp "prerestore_$preRestoreTimestamp" -ComposeFile $ComposeFile
}

Write-Host "Restoring PostgreSQL from $BackupFile"
# A plain dump only creates objects, so it fails on a database that already has them. Drop and
# recreate the schema first, in the same transaction as the restore: any error rolls back
# everything and leaves the live data as it was. Dropping the schema also removes the audit
# tables without firing their UPDATE/DELETE/TRUNCATE guards; the dump puts both back.
$restoreId = [guid]::NewGuid().ToString("N")
$resetFile = Join-Path ([System.IO.Path]::GetTempPath()) "restore_reset_$restoreId.sql"
$dumpFile = (Resolve-Path $BackupFile).Path
$convertedFile = $null
$containerReset = "/tmp/restore_reset_$restoreId.sql"
$containerDump = "/tmp/restore_dump_$restoreId.sql"
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
try {
    [System.IO.File]::WriteAllText($resetFile, @"
SET lock_timeout = '30s';
DROP SCHEMA public CASCADE;
CREATE SCHEMA public;
ALTER SCHEMA public OWNER TO pg_database_owner;
GRANT USAGE ON SCHEMA public TO PUBLIC;
"@.Replace("`r`n", "`n"), $utf8NoBom)

    # Backups made by earlier versions of backup_postgres.ps1 are UTF-16, which psql cannot read.
    $stream = [System.IO.File]::OpenRead($dumpFile)
    try { $first = $stream.ReadByte(); $second = $stream.ReadByte() } finally { $stream.Dispose() }
    if ($first -eq 0xFF -and $second -eq 0xFE) {
        Write-Warning "This backup was made by an older script that could replace non-ASCII characters. Check such text after the restore."
        $convertedFile = Join-Path ([System.IO.Path]::GetTempPath()) "restore_dump_$restoreId.sql"
        $text = [System.IO.File]::ReadAllText($dumpFile, [System.Text.Encoding]::Unicode)
        [System.IO.File]::WriteAllText($convertedFile, $text.Replace("`r`n", "`n"), $utf8NoBom)
        $dumpFile = $convertedFile
    }

    docker compose -f $ComposeFile cp $resetFile "postgres:$containerReset"
    if ($LASTEXITCODE -ne 0) { throw "copying the restore script failed with exit code $LASTEXITCODE" }
    docker compose -f $ComposeFile cp $dumpFile "postgres:$containerDump"
    if ($LASTEXITCODE -ne 0) { throw "copying the backup failed with exit code $LASTEXITCODE" }
    docker compose -f $ComposeFile exec -T -u root postgres chmod 0644 $containerReset $containerDump
    if ($LASTEXITCODE -ne 0) { throw "preparing the backup failed with exit code $LASTEXITCODE" }
    docker compose -f $ComposeFile exec -T postgres sh -c "psql -q -v ON_ERROR_STOP=1 --single-transaction -U `$POSTGRES_USER -d `$POSTGRES_DB -f $containerReset -f $containerDump"
    if ($LASTEXITCODE -ne 0) {
        throw "PostgreSQL restore failed with exit code $LASTEXITCODE. Nothing was changed. If it timed out waiting for a lock, stop the api-gateway, orchestrator and worker services and try again."
    }
}
finally {
    docker compose -f $ComposeFile exec -T -u root postgres rm -f $containerReset $containerDump
    foreach ($temp in @($resetFile, $convertedFile)) {
        if ($temp -and (Test-Path $temp)) { Remove-Item -Path $temp -Force }
    }
}
Write-Host "Restore complete"
