<#
.SYNOPSIS
    Windows PowerShell entrypoint to generate a new AI project, run local CI checks, and push to GitHub.
.EXAMPLE
    .\bootstrap.ps1 -Target C:\projects\my-ai-project -GhRepo dackard-prot/my-ai-project -Push -Watch
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$Target,

    [string]$Name = "",
    [string]$Description = "",
    [string]$Remote = "",
    [string]$GhRepo = "",
    [switch]$Public,
    [switch]$Push,
    [switch]$Watch,
    [switch]$SkipLocalChecks
)

$ErrorActionPreference = "Stop"

# Problems found before Python starts end the same way as the generator: an [ERROR] line, a final
# RESULT line, and an exit code.
function Stop-Run([string]$Message, [int]$Code) {
    [Console]::Error.WriteLine("[ERROR] $Message")
    [Console]::Out.WriteLine("RESULT: failed - nothing was changed.")
    exit $Code
}

if ($Description.Contains('"')) { Stop-Run "-Description must not contain double quotes." 2 }

$pyArgs = @((Join-Path $PSScriptRoot "scripts\bootstrap_project.py"), "--target", $Target)
if ($Name -ne "") { $pyArgs += @("--name", $Name) }
if ($Description -ne "") { $pyArgs += @("--description", $Description) }
if ($Remote -ne "") { $pyArgs += @("--remote", $Remote) }
if ($GhRepo -ne "") { $pyArgs += @("--gh-repo", $GhRepo) }
if ($Public) { $pyArgs += "--public" }
if ($Push) { $pyArgs += "--push" }
if ($Watch) { $pyArgs += "--watch" }
if ($SkipLocalChecks) { $pyArgs += "--skip-local-checks" }

if (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3 @pyArgs
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
    & python @pyArgs
} else {
    Stop-Run "Python 3.11+ was not found on PATH. Install it, open a new terminal and re-run." 1
}
exit $LASTEXITCODE
