<#
.SYNOPSIS
    Keeps the files shared by the AI Delivery Orchestrator Blueprint in step with its main branch.
.DESCRIPTION
    orchestrator.lock records the repository, the pinned commit and the SHA-256 of every shared file
    (line endings are normalized to LF before hashing, so Windows checkouts match).

    -Mode check   Offline. Verifies the files against the lock. Fails on any difference.
    -Mode update  Default. Compares the pinned commit with the remote main branch and, when it is
                  newer, copies the shared files and rewrites the lock. Changes stay uncommitted.
                  An unreachable remote is not an error: the pinned version stays in use.
#>
param(
    [ValidateSet('update', 'check')]
    [string]$Mode = 'update'
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$lockPath = Join-Path $root 'orchestrator.lock'
$utf8 = New-Object System.Text.UTF8Encoding($false)

function Get-LfHash([string]$Path) {
    $text = [System.Text.Encoding]::UTF8.GetString([System.IO.File]::ReadAllBytes($Path))
    $bytes = $utf8.GetBytes($text.Replace("`r`n", "`n"))
    $hash = [System.Security.Cryptography.SHA256]::Create().ComputeHash($bytes)
    return ([System.BitConverter]::ToString($hash) -replace '-', '').ToLowerInvariant()
}

# Runs git without letting a native stderr line become a PowerShell error (Windows PowerShell 5.1).
function Invoke-Git([string[]]$GitArgs) {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $output = & git @GitArgs 2>&1
        return [pscustomobject]@{ Code = $LASTEXITCODE; Output = @($output | ForEach-Object { "$_" }) }
    } finally {
        $ErrorActionPreference = $previous
    }
}

function Fail([string]$Message) {
    [Console]::Error.WriteLine("[ERROR] $Message")
    exit 1
}

function Test-Files($Lock) {
    $problems = @()
    foreach ($entry in $Lock.files.PSObject.Properties) {
        $path = Join-Path $root $entry.Name
        if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
            $problems += "missing: $($entry.Name)"
        } elseif ((Get-LfHash $path) -ne $entry.Value) {
            $problems += "differs from orchestrator.lock: $($entry.Name)"
        }
    }
    return $problems
}

if (-not (Test-Path -LiteralPath $lockPath -PathType Leaf)) { Fail 'orchestrator.lock is missing.' }
$lock = Get-Content -Raw -LiteralPath $lockPath | ConvertFrom-Json
if ($lock.commit -notmatch '^[0-9a-f]{40}$') { Fail 'orchestrator.lock does not hold a full commit SHA.' }

$problems = Test-Files $lock
if ($problems.Count -gt 0) {
    $problems | ForEach-Object { [Console]::Error.WriteLine("[ERROR] $_") }
    Fail 'Shared orchestrator files do not match orchestrator.lock. Restore them with git, or run update on a clean checkout.'
}
if ($Mode -eq 'check') {
    Write-Output "orchestrator files match orchestrator.lock (commit $($lock.commit.Substring(0, 7)))."
    exit 0
}

$env:GIT_TERMINAL_PROMPT = '0'
$remote = Invoke-Git @('ls-remote', $lock.repository, "refs/heads/$($lock.branch)")
if ($remote.Code -ne 0 -or -not ($remote.Output -join '') -match '^[0-9a-f]{40}') {
    Write-Warning "Could not reach the orchestrator repository; keeping commit $($lock.commit.Substring(0, 7))."
    exit 0
}
$latest = ($remote.Output[0] -split '\s+')[0]
if ($latest -eq $lock.commit) {
    Write-Output "orchestrator files are up to date (commit $($latest.Substring(0, 7)))."
    exit 0
}

$temp = Join-Path ([System.IO.Path]::GetTempPath()) ("orchestrator-" + [guid]::NewGuid().ToString('N'))
try {
    $clone = Invoke-Git @('-c', 'core.autocrlf=false', 'clone', '--quiet', '--depth', '1',
        '--branch', $lock.branch, $lock.repository, $temp)
    if ($clone.Code -ne 0) {
        Write-Warning "Could not download the orchestrator repository; keeping commit $($lock.commit.Substring(0, 7))."
        exit 0
    }
    $head = Invoke-Git @('-C', $temp, 'rev-parse', 'HEAD')
    $newCommit = $head.Output[0].Trim()
    if ($head.Code -ne 0 -or $newCommit -notmatch '^[0-9a-f]{40}$') { Fail 'Could not read the downloaded commit.' }

    $hashes = [ordered]@{}
    foreach ($entry in $lock.files.PSObject.Properties) {
        $source = Join-Path $temp $entry.Name
        if (-not (Test-Path -LiteralPath $source -PathType Leaf)) {
            Fail "The orchestrator no longer provides $($entry.Name); nothing was changed."
        }
        $hashes[$entry.Name] = Get-LfHash $source
    }

    $changed = @()
    foreach ($name in $hashes.Keys) {
        if ($hashes[$name] -ne $lock.files.$name) { $changed += $name }
        $destination = Join-Path $root $name
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $destination) | Out-Null
        Copy-Item -LiteralPath (Join-Path $temp $name) -Destination $destination -Force
    }

    $lines = @('{',
        "  `"repository`": `"$($lock.repository)`",",
        "  `"branch`": `"$($lock.branch)`",",
        "  `"commit`": `"$newCommit`",",
        '  "files": {')
    $count = 0
    foreach ($name in $hashes.Keys) {
        $count++
        $comma = if ($count -lt $hashes.Count) { ',' } else { '' }
        $lines += "    `"$name`": `"$($hashes[$name])`"$comma"
    }
    $lines += '  }', '}'
    [System.IO.File]::WriteAllText($lockPath, (($lines -join "`n") + "`n"), $utf8)

    Write-Output "orchestrator files updated: $($lock.commit.Substring(0, 7)) -> $($newCommit.Substring(0, 7))."
    if ($changed.Count -gt 0) { $changed | ForEach-Object { Write-Output "  changed: $_" } }
    else { Write-Output '  the shared files themselves did not change.' }
    Write-Output 'The changes are uncommitted; review them with git diff.'
} finally {
    if (Test-Path -LiteralPath $temp) { Remove-Item -Recurse -Force -LiteralPath $temp -ErrorAction SilentlyContinue }
}
