$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$SourceDir = Join-Path $ScriptDir ".agents\skills\webgl-pro-max"
$TargetDir = ".claude\skills\webgl-pro-max"
$DryRun = $false
$Force = $false

$i = 0
while ($i -lt $args.Count) {
    $arg = $args[$i]
    switch ($arg) {
        "--dry-run" {
            $DryRun = $true
            $i += 1
        }
        "--force" {
            $Force = $true
            $i += 1
        }
        "--target" {
            if ($i + 1 -ge $args.Count) {
                Write-Error "Missing value for --target"
                exit 2
            }
            $TargetDir = $args[$i + 1]
            $i += 2
        }
        "-h" {
            Write-Output "Usage: install.ps1 [--dry-run] [--force] [--target <dir>]"
            exit 0
        }
        "--help" {
            Write-Output "Usage: install.ps1 [--dry-run] [--force] [--target <dir>]"
            exit 0
        }
        default {
            Write-Error "Unknown argument: $arg"
            exit 2
        }
    }
}

if (-not (Test-Path -LiteralPath $SourceDir)) {
    Write-Error "Skill source directory not found: $SourceDir"
    exit 1
}

$Normalized = $TargetDir.Trim().TrimEnd('\', '/')
$HomeNorm = if ($env:USERPROFILE) { $env:USERPROFILE.TrimEnd('\', '/') } else { "" }
if (-not $Normalized -or $Normalized -in @(".", "..", "~") -or $Normalized -match '^[A-Za-z]:$' -or ($HomeNorm -and $Normalized -eq $HomeNorm)) {
    [Console]::Error.WriteLine("Error: refusing unsafe --target directory: '$TargetDir'")
    exit 2
}

if ($DryRun) {
    Write-Output "[DRY-RUN] Would copy '$SourceDir' -> '$TargetDir'"
    exit 0
}

if ((Test-Path -LiteralPath $TargetDir) -and (-not $Force) -and (-not (Test-Path -LiteralPath (Join-Path $TargetDir "SKILL.md")))) {
    [Console]::Error.WriteLine("Error: target '$TargetDir' already exists and is not a skill directory (pass --force to overwrite)")
    exit 2
}

$ParentDir = Split-Path -Parent $TargetDir
if ($ParentDir -and -not (Test-Path -LiteralPath $ParentDir)) {
    New-Item -ItemType Directory -Path $ParentDir -Force | Out-Null
}
if (Test-Path -LiteralPath $TargetDir) {
    Remove-Item -LiteralPath $TargetDir -Recurse -Force
}
Copy-Item -LiteralPath $SourceDir -Destination $TargetDir -Recurse -Force
Write-Output "Installed webgl-pro-max to $TargetDir"
