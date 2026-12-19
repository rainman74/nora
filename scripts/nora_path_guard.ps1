function Get-NoraInstallPrefixes {
    param([Parameter(Mandatory)][string]$Root)
    $rootPrefix = $Root.TrimEnd('\') + '\'
    $prefixes = @($rootPrefix)
    # A normal install has real directories. The development layout can
    # replace server/venv/models with junctions; Windows then reports the
    # process executable under the junction target (for example
    # C:\ProgramData\nora\...). Accept both spellings, never foreign paths.
    Get-ChildItem -LiteralPath $Root -Force -Directory -ErrorAction SilentlyContinue |
        Where-Object { $_.LinkType -eq 'Junction' -and $_.Target } |
        ForEach-Object {
            foreach ($target in @($_.Target)) {
                if (-not $target) { continue }
                $prefix = ([string]$target).TrimEnd('\') + '\'
                if ($prefixes -notcontains $prefix) { $prefixes += $prefix }
            }
        }
    return $prefixes
}

function Test-NoraExecutable {
    param([string]$Exe, [string[]]$Prefixes)
    if (-not $Exe) { return $false }
    foreach ($prefix in $Prefixes) {
        if ($Exe.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase)) { return $true }
    }
    return $false
}
