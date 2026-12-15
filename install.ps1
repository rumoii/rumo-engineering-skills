<#
.SYNOPSIS
Checks the selected skills and links them into the selected agent clients.

.PARAMETER Repo
Local skills repository. Defaults to RUMO_SKILLS_REPO, then this script's checkout, then ~/.rumo-engineering-skills.

.PARAMETER ProfilesRepo
Optional private project profiles repository to save in ~/.rumo-engineering-skills/config.json.

.PARAMETER CodexHome
Codex home directory. Defaults to CODEX_HOME, then ~/.codex.

.PARAMETER ClaudeHome
Claude Code home directory. Defaults to CLAUDE_HOME, then CLAUDE_CONFIG_DIR, then ~/.claude.

.PARAMETER AgentsHome
Shared agent skills home directory. Defaults to AGENTS_HOME, then ~/.agents.

.PARAMETER Only
Select clients by name: codex, claude, agents. Accepts comma-separated values and can be passed more than once.

.PARAMETER Python
Try this interpreter path first for baseline or profiles operations. Linking skills does not require Python.

.PARAMETER Remote
Clone URL used when the repository is absent. Defaults to RUMO_SKILLS_REMOTE.

.PARAMETER Extras
Also install these optional skills, for example rumo-diagram,rumo-document-writing.

.PARAMETER RemoveExtras
Remove these optional skills.

.PARAMETER ListExtras
List optional skills without changing anything.

.PARAMETER NoPull
Do not update an existing checkout.

.PARAMETER DryRun
Print the plan without changing files or links.

.PARAMETER ReplaceForeignLinks
Replace same-name links that point into another repository.

.PARAMETER Baseline
Add the always-on baseline block to CLAUDE.md and AGENTS.md of each detected Claude Code and Codex home. Later runs keep it current.

.PARAMETER RemoveBaseline
Remove the always-on baseline block from those files.

.PARAMETER Uninstall
Remove the rumo-* links that point into this repository and remove its baseline block for the selected clients. Keeps the repository, its configuration, and project profiles.

.PARAMETER Help
Print this help and exit without checking or changing anything.

.EXAMPLE
.\install.ps1 -NoPull

.EXAMPLE
.\install.ps1 -NoPull -ListExtras

.EXAMPLE
.\install.ps1 -NoPull -Extras rumo-diagram,rumo-document-writing

.EXAMPLE
.\install.ps1 -NoPull -Baseline

.EXAMPLE
.\install.ps1 -Uninstall -DryRun
#>
# PowerShell's named parameter binder rejects repeated flags, including array parameters.
$Options = @{
  Repo = $env:RUMO_SKILLS_REPO
  ProfilesRepo = ""
  CodexHome = $env:CODEX_HOME
  ClaudeHome = $env:CLAUDE_HOME
  AgentsHome = $env:AGENTS_HOME
  Remote = if ($env:RUMO_SKILLS_REMOTE) { $env:RUMO_SKILLS_REMOTE } else { "https://github.com/rumoii/rumo-engineering-skills.git" }
  Only = @()
  Python = ""
  Extras = @()
  RemoveExtras = @()
}
$SwitchNames = @("ListExtras", "NoPull", "DryRun", "ReplaceForeignLinks", "Baseline", "RemoveBaseline", "Uninstall", "Help")
foreach ($Name in $SwitchNames) { $Options[$Name] = $false }
$Seen = @{}
for ($Index = 0; $Index -lt $args.Count; $Index++) {
  $Token = $args[$Index]
  if ($Token -in @("-h", "--help")) { $Token = "-Help" }
  if ($Token -isnot [string] -or $Token -notmatch '^-(?<name>[A-Za-z]+)(?<colon>:)?$' -or -not $Options.ContainsKey($Matches.name)) {
    throw "Unknown option: $Token"
  }
  $Name = $Matches.name
  if ($Seen.ContainsKey($Name) -and $Name -ne "Only") { throw "Option -$Name was passed more than once; nothing was changed." }
  $Seen[$Name] = $true
  if ($Name -in $SwitchNames -and -not $Matches.colon) {
    $Options[$Name] = $true
    continue
  }
  if ($Index + 1 -eq $args.Count -or ($args[$Index + 1] -is [string] -and $args[$Index + 1] -match '^--?[A-Za-z]+:?$')) {
    throw "Missing value for -$Name; nothing was changed."
  }
  $Index++
  if ($Name -eq "Only") { $Options[$Name] += @($args[$Index]) }
  else { $Options[$Name] = $args[$Index] }
}
foreach ($Name in $Options.Keys) { Set-Variable -Name $Name -Value $Options[$Name] }

if ($Help) {
  Write-Host 'Usage: .\install.ps1 [options]'
  $HelpText = [regex]::Match((Get-Content -LiteralPath $PSCommandPath -Raw), '(?s)\A<#(.*?)#>').Groups[1].Value
  foreach ($Entry in [regex]::Matches($HelpText, '(?ms)^\.PARAMETER (\w+)\r?\n(.+?)(?=^\.\w+|\z)')) {
    Write-Host ("  -{0,-23} {1}" -f $Entry.Groups[1].Value, $Entry.Groups[2].Value.Trim())
  }
  exit 0
}

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
$PullCompleted = $false
$CurrentStep = ""
$CompletedSteps = [System.Collections.Generic.List[string]]::new()
trap {
  if ($CurrentStep) {
    if ($CompletedSteps.Count) {
      Write-Host "Completed steps:"
      foreach ($Step in $CompletedSteps) { Write-Host "  $Step" }
    } else { Write-Host "Completed steps: none" }
    Write-Host "Failed step: $CurrentStep"
  }
  if ($PullCompleted) {
    Write-Host "Repository pull completed, but installation did not finish; existing skill links may already serve updated content."
  }
  throw $_
}
$CodexHomeExplicit = -not [string]::IsNullOrWhiteSpace($CodexHome)
if (-not $ClaudeHome) { $ClaudeHome = $env:CLAUDE_CONFIG_DIR }
$ClaudeHomeExplicit = -not [string]::IsNullOrWhiteSpace($ClaudeHome)
$AgentsHomeExplicit = -not [string]::IsNullOrWhiteSpace($AgentsHome)
$ProfilesRepoExplicit = -not [string]::IsNullOrWhiteSpace($ProfilesRepo)
if (-not $ProfilesRepo) { $ProfilesRepo = $env:RUMO_SKILL_PROFILES_REPO }
$MinimumPython = [version]"3.11"

function Invoke-Step {
  param([Parameter(Mandatory = $true)][string]$Display, [Parameter(Mandatory = $true)][scriptblock]$Command)
  $script:CurrentStep = $Display
  & $Command
  if (-not $DryRun) { $CompletedSteps.Add($Display) }
  $script:CurrentStep = ""
}

function Get-ProbedPython {
  param([string]$Candidate, [switch]$Launcher)
  if (($Candidate -split '[/\\]') -contains "WindowsApps") { throw "Microsoft Store stub (WindowsApps)" }
  if (-not (Test-Path -LiteralPath $Candidate -PathType Leaf)) { throw "file not found" }
  $StartInfo = [Diagnostics.ProcessStartInfo]::new()
  $StartInfo.FileName = $Candidate
  $StartInfo.Arguments = '-E -S -c "import os, sys; os.write(1, (''%d.%d\n%s\n'' % (sys.version_info[0], sys.version_info[1], sys.executable)).encode(''utf-8''))"'
  if ($Launcher) { $StartInfo.Arguments = "-3 $($StartInfo.Arguments)" }
  $StartInfo.UseShellExecute = $false
  $StartInfo.CreateNoWindow = $true
  $StartInfo.RedirectStandardOutput = $true
  $StartInfo.RedirectStandardError = $true
  $StartInfo.StandardOutputEncoding = [Text.Encoding]::UTF8
  $Process = [Diagnostics.Process]::Start($StartInfo)
  try {
    $StandardOutput = $Process.StandardOutput.ReadToEndAsync()
    [void]$Process.StandardError.ReadToEndAsync()
    if (-not $Process.WaitForExit(3000)) {
      try { $Process.Kill() } catch [InvalidOperationException] { }
      throw "probe timed out after 3 seconds"
    }
    if ($Process.ExitCode -ne 0) { throw "probe exited with code $($Process.ExitCode)" }
    if (-not $StandardOutput.Wait(500)) { throw "probe output did not close" }
    $Lines = $StandardOutput.Result.TrimEnd("`r", "`n") -split '\r?\n'
    if ($Lines.Count -ne 2 -or $Lines[0] -notmatch '^\d+\.\d+$') { throw "probe did not report a Python version and executable" }
    if ([version]$Lines[0] -lt $MinimumPython) { throw "Python $($Lines[0]) is below $MinimumPython" }
    $Executable = $Lines[1]
    if (($Executable -split '[/\\]') -contains "WindowsApps") { throw "reported a Microsoft Store stub (WindowsApps)" }
    if (-not [IO.Path]::IsPathRooted($Executable) -or -not (Test-Path -LiteralPath $Executable -PathType Leaf)) {
      throw "probe did not report an existing absolute executable path"
    }
    return $Executable
  } finally { $Process.Dispose() }
}

function Resolve-InstallerPython {
  $Failures = [System.Collections.Generic.List[string]]::new()
  if ($Python) {
    try { return Get-ProbedPython ($ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Python)) }
    catch { $Failures.Add("-Python ($Python): $($_.Exception.Message)") }
  }
  foreach ($Name in @("py", "python3", "python")) {
    $Label = if ($Name -eq "py") { "py -3" } else { $Name }
    $Candidates = @(Get-Command $Name -CommandType Application -All -ErrorAction SilentlyContinue)
    if ($Candidates.Count -eq 0) { $Failures.Add("${Label}: not found on PATH") }
    foreach ($Candidate in $Candidates) {
      try { return Get-ProbedPython $Candidate.Path -Launcher:($Name -eq "py") }
      catch { $Failures.Add("$Label ($($Candidate.Path)): $($_.Exception.Message)") }
    }
  }
  Write-Host "Python $MinimumPython or later is required for the requested baseline or profiles operation."
  foreach ($Failure in $Failures) { Write-Host "  $Failure" }
  throw "Pass -Python <path> to a working interpreter. Nothing was changed."
}

function Sync-BaselineBlock {
  param([Parameter(Mandatory = $true)][string]$Target, [Parameter(Mandatory = $true)][string]$Mode)
  $Arguments = @($BaselineScript, "--target", $Target, "--$Mode")
  if ($DryRun) { $Arguments += "--dry-run" }
  $Output = Invoke-Step "Baseline ${Mode}: $Target" {
    & $PythonPath @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Baseline block update failed for $Target." }
  }
  $Action = "$Output".Trim()
  if ($Action -in @("added", "updated", "removed")) {
    $Prefix = if ($DryRun) { "Would update baseline" } else { "Baseline" }
    Write-Host "$Prefix ($Action): $Target"
  }
  return $Action
}

function Sync-ProfilesRepo {
  # Reuse the helper's config reader and writer paths, skipping an identical configuration.
  $Script = @'
import runpy
import sys

script, profiles = sys.argv[1:]
helper = runpy.run_path(script)
try:
    if helper['read_profiles_repo']() == helper['validate_profiles_repo'](profiles):
        sys.exit(0)
except (ValueError, OSError, RuntimeError):
    pass
sys.argv = [script, '--profiles-repo', profiles]
sys.exit(helper['main']())
'@
  & $PythonPath -B -c $Script $ProfileConfig $ProfilesRepo
  if ($LASTEXITCODE -ne 0) { throw "Profiles repository configuration failed; no skill links were changed." }
}

function Remove-SkillLink {
  param([Parameter(Mandatory = $true)][System.IO.FileSystemInfo]$Item)
  if ($Item.LinkType -notin @("SymbolicLink", "Junction")) {
    throw "Refusing to remove a non-link skill path: $($Item.FullName)"
  }
  if ($Item.PSIsContainer) { [System.IO.Directory]::Delete($Item.FullName) }
  else { [System.IO.File]::Delete($Item.FullName) }
}

function Get-LinkTarget {
  param([Parameter(Mandatory = $true)][System.IO.FileSystemInfo]$Item)
  $Target = if ($Item.Target -is [array]) { $Item.Target[0] } else { $Item.Target }
  if (-not $Target) { return "" }
  try {
    if ([IO.Path]::IsPathRooted([string]$Target)) { return [IO.Path]::GetFullPath([string]$Target) }
    return [IO.Path]::GetFullPath((Join-Path ([IO.Path]::GetDirectoryName($Item.FullName)) ([string]$Target)))
  }
  catch { return [string]$Target }
}

function Split-NameList {
  param([string[]]$Values)
  return @($Values | ForEach-Object { $_ -split "," } | ForEach-Object { $_.Trim() } | Where-Object { $_ })
}

function Get-SkillDirs {
  param([Parameter(Mandatory = $true)][string]$Root)
  if (-not (Test-Path -LiteralPath $Root -PathType Container)) { return @() }
  return @(Get-ChildItem -LiteralPath $Root -Directory | Where-Object { $_.Name -like "rumo-*" } | Sort-Object Name)
}

function Test-PathWithin {
  param([string]$Path, [Parameter(Mandatory = $true)][string]$Root)
  if (-not $Path) { return $false }
  $Prefix = ([IO.Path]::GetFullPath($Root)).TrimEnd([IO.Path]::DirectorySeparatorChar) + [IO.Path]::DirectorySeparatorChar
  return $Path.StartsWith($Prefix, [StringComparison]::OrdinalIgnoreCase)
}

function Test-OwnedLinkTarget {
  param([string]$Target)
  return (Test-PathWithin $Target $RepoSkills) -or (Test-PathWithin $Target $RepoExtras)
}

function Get-RumoLinks {
  param([Parameter(Mandatory = $true)][string]$TargetSkillsPath)
  return @(Get-ChildItem -LiteralPath $TargetSkillsPath -Force -ErrorAction SilentlyContinue |
    Where-Object { $_.Name -like "rumo-*" -and $_.LinkType -in @("SymbolicLink", "Junction") } | Sort-Object Name)
}

function Get-DesiredSkillDirs {
  param([Parameter(Mandatory = $true)][string]$TargetSkillsPath)
  # Default skills, requested extras, and extras this checkout already installed here.
  $Selected = [System.Collections.Generic.SortedSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
  foreach ($Name in $ExtraNames) { [void]$Selected.Add($Name) }
  foreach ($Link in (Get-RumoLinks $TargetSkillsPath)) {
    if ($ExtraDirs.ContainsKey($Link.Name) -and (Test-PathWithin (Get-LinkTarget $Link) $RepoExtras)) {
      [void]$Selected.Add($Link.Name)
    }
  }
  foreach ($Name in $RemoveExtraNames) { [void]$Selected.Remove($Name) }

  $Desired = [ordered]@{}
  foreach ($Dir in $CoreDirs) { $Desired[$Dir.Name] = $Dir.FullName }
  foreach ($Name in $Selected) {
    $Source = $ExtraDirs[$Name]
    $Desired[[IO.Path]::GetFileName($Source)] = $Source
  }
  return $Desired
}

function Get-RemovalNotice {
  param([Parameter(Mandatory = $true)][string]$Name)
  if ($RemoveExtraNames -contains $Name) { return "Removed optional skill $Name." }
  if ($ExtraDirs.ContainsKey($Name)) { return "$Name is optional now; reinstall it with -Extras $Name." }
  return "Removed stale link $Name."
}

function Assert-SelectedSkill {
  param([string]$Source, [string]$Name)
  if (-not (Test-Path -LiteralPath $Source -PathType Container)) { throw "Selected skill directory not found: $Source" }
  $SkillFile = Join-Path $Source "SKILL.md"
  if (-not (Test-Path -LiteralPath $SkillFile -PathType Leaf)) { throw "Selected skill file not found: $SkillFile" }
  $Lines = @(Get-Content -LiteralPath $SkillFile -Encoding UTF8)
  $Closing = if ($Lines.Count -gt 1) { [Array]::IndexOf($Lines, "---", 1) } else { -1 }
  if ($Closing -gt 1 -and $Lines[0] -ceq "---") {
    $Names = @(foreach ($Line in $Lines[1..($Closing - 1)]) {
      if ($Line -cmatch '^name:\s*(.*?)\s*$') { $Matches[1] -replace '^("|'')(.*)\1$', '$2' }
    })
    if ($Names.Count -eq 1 -and $Names[0] -ceq $Name) { return }
  }
  throw "Expected frontmatter name '$Name' in $SkillFile."
}

function Get-LinkPlan {
  param([Parameter(Mandatory = $true)][string]$TargetSkillsPath)
  $Desired = if ($Uninstall) { [ordered]@{} } else { Get-DesiredSkillDirs $TargetSkillsPath }
  foreach ($Name in $Desired.Keys) {
    $LinkPath = Join-Path $TargetSkillsPath $Name
    $Source = $Desired[$Name]
    Assert-SelectedSkill $Source $Name
    $Existing = Get-Item -LiteralPath $LinkPath -Force -ErrorAction SilentlyContinue
    $Actual = ""
    $Action = "created"
    if ($Existing) {
      if ($Existing.LinkType -notin @("SymbolicLink", "Junction")) {
        throw "Skill link preflight failed; no links were changed: $LinkPath exists as a real file or directory; move or rename it, then rerun."
      }
      $Actual = Get-LinkTarget $Existing
      $Action = "updated"
      if ($Actual -eq $Source) { $Action = "unchanged" }
      elseif (-not (Test-OwnedLinkTarget $Actual) -and -not $ReplaceForeignLinks) {
        throw "Skill link preflight failed; no links were changed: $LinkPath points to $Actual (expected $Source); use -ReplaceForeignLinks to replace it."
      }
    }
    [pscustomobject]@{ Action = $Action; Path = $LinkPath; Source = $Source; Previous = $Actual; Name = $Name }
  }
  foreach ($Link in (Get-RumoLinks $TargetSkillsPath)) {
    $Actual = Get-LinkTarget $Link
    if (-not $Desired.Contains($Link.Name) -and (Test-OwnedLinkTarget $Actual)) {
      [pscustomobject]@{ Action = "removed"; Path = $Link.FullName; Source = ""; Previous = $Actual; Name = $Link.Name }
    }
  }
}

function Show-LinkPlan {
  param([string]$TargetSkillsPath, [object[]]$Plan)
  $Counts = @{ created = 0; updated = 0; unchanged = 0; removed = 0 }
  if (-not $Uninstall -and -not (Test-Path -LiteralPath $TargetSkillsPath -PathType Container)) {
    Write-Host "Plan: create skills directory $TargetSkillsPath"
  }
  foreach ($Entry in $Plan) {
    $Counts[$Entry.Action]++
    switch ($Entry.Action) {
      created { Write-Host "Plan: create $($Entry.Path) -> $($Entry.Source)" }
      updated { Write-Host "Plan: update $($Entry.Path) -> $($Entry.Source)" }
      removed { Write-Host "Plan: remove $($Entry.Path)" }
    }
  }
  Write-Host "Skill links in ${TargetSkillsPath}: created=$($Counts.created), updated=$($Counts.updated), unchanged=$($Counts.unchanged), removed=$($Counts.removed)"
}

function Apply-LinkPlan {
  param([string]$TargetSkillsPath, [object[]]$Plan)
  if (-not $Uninstall -and -not (Test-Path -LiteralPath $TargetSkillsPath -PathType Container)) {
    Invoke-Step "Create skills directory: $TargetSkillsPath" { [void][IO.Directory]::CreateDirectory($TargetSkillsPath) }
  }
  foreach ($Entry in $Plan) {
    if ($Entry.Action -in @("updated", "removed")) {
      Invoke-Step "Remove link: $($Entry.Path)" {
        $Existing = Get-Item -LiteralPath $Entry.Path -Force -ErrorAction SilentlyContinue
        if (-not $Existing -or $Existing.LinkType -notin @("SymbolicLink", "Junction") -or (Get-LinkTarget $Existing) -ne $Entry.Previous) {
          throw "Skill path changed since planning: $($Entry.Path). Rerun to see the new plan."
        }
        Remove-SkillLink $Existing
      }
      if (-not $Uninstall -and $Entry.Action -eq "removed") { Write-Host (Get-RemovalNotice $Entry.Name) }
    }
    if ($Entry.Action -in @("created", "updated")) {
      Invoke-Step "Create link: $($Entry.Path)" {
        if (Get-Item -LiteralPath $Entry.Path -Force -ErrorAction SilentlyContinue) {
          throw "Skill path changed since planning: $($Entry.Path). Rerun to see the new plan."
        }
        New-Item -ItemType Junction -Path $Entry.Path -Target $Entry.Source | Out-Null
      }
    }
  }
}

function Test-ClaudePluginInstalled {
  $Record = Join-Path $ClaudeHome "plugins\installed_plugins.json"
  if (-not (Test-Path -LiteralPath $Record -PathType Leaf)) { return $false }
  try {
    $Registry = Get-Content -LiteralPath $Record -Raw -Encoding UTF8 | ConvertFrom-Json
    if (-not $Registry -or -not $Registry.PSObject.Properties["plugins"]) { return $false }
    $Plugins = $Registry.plugins
    if (-not $Plugins) { return $false }
    $Entry = $Plugins.PSObject.Properties | Where-Object { $_.Name -ceq $ClaudePluginId } | Select-Object -First 1
    return $Entry -and $Entry.Value -is [array] -and $Entry.Value.Count -gt 0 -and $Entry.Value[0] -is [pscustomobject]
  } catch { return $false }
}

function Quote-PowerShellPath {
  param([string]$Value)
  return "'" + $Value.Replace("'", "''") + "'"
}

function Assert-ExtraNames {
  foreach ($Name in @($ExtraNames + $RemoveExtraNames)) {
    if (-not $ExtraDirs.ContainsKey($Name)) {
      throw "Unknown optional skill: $Name. Run with -ListExtras to see available names; nothing was changed."
    }
  }
}

function Show-Extras {
  if ($ExtraDirs.Count -eq 0) {
    Write-Host "No optional skills are available in $Repo."
    return
  }
  Write-Host "Optional skills (install with -Extras <name>[,<name>]):"
  foreach ($Name in ($ExtraDirs.Keys | Sort-Object)) {
    $SkillText = Get-Content -LiteralPath (Join-Path $ExtraDirs[$Name] "SKILL.md") -Raw -Encoding UTF8
    $Description = if ($SkillText -match "(?m)^description:\s*(.+?)\s*$") { $Matches[1].Trim('"', "'") } else { "" }
    $Description = ($Description -split "(?<=\.)\s", 2)[0]
    Write-Host "  $Name  $Description"
  }
}

$ScriptRoot = $PSScriptRoot
if (-not $Repo) { $Repo = if (Test-Path (Join-Path $ScriptRoot "skills")) { $ScriptRoot } else { Join-Path $HOME ".rumo-engineering-skills" } }
$Repo = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Repo)
$CodexHome = if ($CodexHome) { $CodexHome } else { Join-Path $HOME ".codex" }
$ClaudeHome = if ($ClaudeHome) { $ClaudeHome } else { Join-Path $HOME ".claude" }
$AgentsHome = if ($AgentsHome) { $AgentsHome } else { Join-Path $HOME ".agents" }
$CodexHome = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($CodexHome)
$ClaudeHome = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($ClaudeHome)
$AgentsHome = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($AgentsHome)
$RepoSkills = Join-Path $Repo "skills"
$RepoExtras = Join-Path $Repo "extras"
$ExtraDirs = @{}
foreach ($Dir in (Get-SkillDirs $RepoExtras)) { $ExtraDirs[$Dir.Name] = $Dir.FullName }

$ExtraNames = @(Split-NameList $Extras)
$RemoveExtraNames = @(Split-NameList $RemoveExtras)
$OnlyNames = @(Split-NameList $Only)
if ($Seen.ContainsKey("Only") -and $OnlyNames.Count -eq 0) { throw "-Only requires at least one client: codex, claude, agents." }
foreach ($Name in $OnlyNames) {
  if ($Name -notin @("codex", "claude", "agents")) { throw "Unknown client for -Only: $Name. Choose codex, claude, or agents." }
}
foreach ($Name in $ExtraNames) {
  if ($RemoveExtraNames -contains $Name) { throw "$Name was passed to both -Extras and -RemoveExtras; nothing was changed." }
}
if ($Baseline -and $RemoveBaseline) { throw "-Baseline and -RemoveBaseline cannot be combined; nothing was changed." }
if ($Uninstall -and ($ExtraNames -or $RemoveExtraNames -or $Baseline -or $RemoveBaseline -or $ProfilesRepoExplicit -or $ReplaceForeignLinks -or $ListExtras)) {
  throw "-Uninstall cannot be combined with options that install or configure skills; nothing was changed."
}

if ($ListExtras) {
  if (-not (Test-Path $RepoSkills)) { throw "Skills repository not found: $Repo. Install once before listing optional skills." }
  Show-Extras
  exit 0
}

$SyncCodex = if ($OnlyNames.Count) { $OnlyNames -contains "codex" } else {
  $CodexHomeExplicit -or (Get-Command codex -ErrorAction SilentlyContinue) -or (Test-Path -LiteralPath $CodexHome -PathType Container)
}
$SyncClaude = if ($OnlyNames.Count) { $OnlyNames -contains "claude" } else {
  $ClaudeHomeExplicit -or (Get-Command claude -ErrorAction SilentlyContinue) -or (Test-Path -LiteralPath $ClaudeHome -PathType Container)
}
$SyncAgents = if ($OnlyNames.Count) { $OnlyNames -contains "agents" } else {
  $AgentsHomeExplicit -or (Test-Path -LiteralPath $AgentsHome -PathType Container) -or (Get-Command grok -ErrorAction SilentlyContinue) -or (Test-Path (Join-Path $HOME ".grok"))
}
if (-not ($SyncCodex -or $SyncClaude -or $SyncAgents)) {
  if ($Uninstall) { Write-Host "No supported agent client was detected; nothing to uninstall."; exit 0 }
  throw "No supported agent client was detected; no links were changed. Pass -Only, -CodexHome, -ClaudeHome, or -AgentsHome to choose a target explicitly."
}

$ClaudePluginId = "rumo-engineering-skills@rumo-engineering-skills"
$SkipClaudeLinks = -not $Uninstall -and $SyncClaude -and (Test-ClaudePluginInstalled)
$TargetSkillsPaths = [System.Collections.Generic.List[string]]::new()
if ($SyncCodex) { $TargetSkillsPaths.Add((Join-Path $CodexHome "skills")) }
if ($SyncClaude -and -not $SkipClaudeLinks) { $TargetSkillsPaths.Add((Join-Path $ClaudeHome "skills")) }
if ($SyncAgents) { $TargetSkillsPaths.Add((Join-Path $AgentsHome "skills")) }
if ($SkipClaudeLinks) {
  Write-Host "Claude Code already has $ClaudePluginId installed as a plugin; skipping Claude Code skill links."
  $OwnedClaudeLinks = @(Get-RumoLinks (Join-Path $ClaudeHome "skills") | Where-Object { Test-OwnedLinkTarget (Get-LinkTarget $_) })
  if ($OwnedClaudeLinks.Count) {
    Write-Host ("Existing installer links duplicate the plugin. Remove them with: powershell -NoProfile -ExecutionPolicy Bypass -File " +
      "$(Quote-PowerShellPath $PSCommandPath) -Repo $(Quote-PowerShellPath $Repo) -ClaudeHome $(Quote-PowerShellPath $ClaudeHome) -Only claude -Uninstall")
  }
}

$BaselineMode = if ($Baseline) { "install" } elseif ($Uninstall -or $RemoveBaseline) { "remove" } else { "refresh" }
$BaselineScript = Join-Path $RepoSkills "rumo-coding-guidelines\scripts\baseline_block.py"
$ClaudeBaselineTarget = Join-Path $ClaudeHome "CLAUDE.md"
$BaselineTargets = @(
  if ($SyncCodex) { Join-Path $CodexHome "AGENTS.md" }
  if ($SyncClaude) { $ClaudeBaselineTarget }
)
$BaselineWork = @()
$BaselineMissing = @()
$BaselineLeftInPlace = @()
foreach ($Target in $BaselineTargets) {
  if ($Baseline -or $RemoveBaseline -or ((Test-Path -LiteralPath $Target -PathType Leaf) -and
      (Select-String -LiteralPath $Target -Quiet -SimpleMatch -CaseSensitive -Pattern "<!-- rumo-engineering-skills:baseline:start -->", "<!-- rumo-engineering-skills:baseline:end -->"))) {
    $BaselineWork += $Target
  } elseif ($BaselineMode -eq "refresh" -and (-not $SkipClaudeLinks -or $Target -ne $ClaudeBaselineTarget)) {
    $BaselineMissing += $Target
  }
}
if ($Uninstall -and $BaselineWork.Count -and -not (Test-Path -LiteralPath $BaselineScript -PathType Leaf)) {
  if ($DryRun) {
    Write-Host "Baseline helper not found: $BaselineScript. Remove the baseline block by hand from $($BaselineWork -join ', ')."
  } else {
    Write-Host "Baseline helper not found: $BaselineScript."
  }
  $BaselineLeftInPlace = $BaselineWork
  $BaselineWork = @()
}
if ($ProfilesRepoExplicit -or $BaselineWork.Count) { $PythonPath = Resolve-InstallerPython }

# Preserve the checkout update order. Uninstall also works without Git or the checkout.
if (-not $Uninstall) {
  if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    throw "Git is required. Install it (Windows: winget install --id Git.Git; macOS: xcode-select --install; Linux: your package manager), then rerun. Nothing was changed."
  }
  if (Test-Path -LiteralPath $RepoSkills -PathType Container) { Assert-ExtraNames }
  if (Test-Path -LiteralPath (Join-Path $Repo ".git")) {
    if (-not $NoPull) {
      if ($DryRun) { Write-Host "+ git -C `"$Repo`" pull --ff-only" }
      else {
        Invoke-Step "git pull --ff-only: $Repo" {
          git -C $Repo pull --ff-only
          if ($LASTEXITCODE -ne 0) { throw "git pull --ff-only failed." }
        }
        $PullCompleted = $true
      }
    }
  } elseif (-not (Test-Path -LiteralPath $RepoSkills -PathType Container)) {
    $Parent = Split-Path -Parent $Repo
    if ($DryRun) {
      Write-Host "+ New-Item -ItemType Directory -Force -Path `"$Parent`""
      Write-Host "+ git clone `"$Remote`" `"$Repo`""
      Write-Host "Dry-run stopped after previewing clone."
      exit 0
    }
    if (-not (Test-Path -LiteralPath $Parent -PathType Container)) {
      Invoke-Step "Create repository parent directory: $Parent" { [void][IO.Directory]::CreateDirectory($Parent) }
    }
    Invoke-Step "git clone: $Repo" {
      git clone $Remote $Repo
      if ($LASTEXITCODE -ne 0) { throw "git clone failed." }
    }
  }
  $CurrentStep = "Check selected skills and plan link changes"
  if (-not (Test-Path -LiteralPath $RepoSkills -PathType Container)) { throw "Skills directory not found: $RepoSkills" }
  if ($BaselineWork.Count -and -not (Test-Path -LiteralPath $BaselineScript -PathType Leaf)) {
    throw "Baseline helper not found: $BaselineScript; no skill links were changed."
  }
  $CoreDirs = @(Get-ChildItem -LiteralPath $RepoSkills | Where-Object { $_.Name -like "rumo-*" } | Sort-Object Name)
  if ($TargetSkillsPaths.Count -and -not $CoreDirs.Count) { throw "No default skill directories found in $RepoSkills." }
  $ExtraDirs = @{}
  foreach ($Dir in (Get-SkillDirs $RepoExtras)) { $ExtraDirs[$Dir.Name] = $Dir.FullName }
  Assert-ExtraNames
}

$CurrentStep = "Check selected skills and plan link changes"
$LinkPlans = [ordered]@{}
foreach ($TargetSkillsPath in $TargetSkillsPaths) {
  if (-not $LinkPlans.Contains($TargetSkillsPath)) { $LinkPlans[$TargetSkillsPath] = @(Get-LinkPlan $TargetSkillsPath) }
}
$CurrentStep = ""

if ($ProfilesRepoExplicit) {
  $ProfileConfig = Join-Path $Repo "skills\rumo-project-profile\scripts\profile_config.py"
  Invoke-Step "Validate profiles repository: $ProfilesRepo" {
    & $PythonPath $ProfileConfig --profiles-repo $ProfilesRepo --dry-run
    if ($LASTEXITCODE -ne 0) { throw "Profiles repository configuration failed; no skill links were changed." }
  }
}
foreach ($TargetSkillsPath in $LinkPlans.Keys) { Show-LinkPlan $TargetSkillsPath $LinkPlans[$TargetSkillsPath] }
if (-not $DryRun) {
  if ($ProfilesRepoExplicit) {
    Invoke-Step "Configure profiles repository: $ProfilesRepo" { Sync-ProfilesRepo }
  }
  foreach ($TargetSkillsPath in $LinkPlans.Keys) { Apply-LinkPlan $TargetSkillsPath $LinkPlans[$TargetSkillsPath] }
}
if (-not $Uninstall -and -not $OnlyNames.Count) {
  if (-not $SyncCodex) { Write-Host "Codex was not detected; skipping." }
  if (-not $SyncClaude) { Write-Host "Claude Code was not detected; skipping." }
  if (-not $SyncAgents) { Write-Host "A shared agent client was not detected; skipping." }
}
foreach ($Target in $BaselineWork) { [void](Sync-BaselineBlock $Target $BaselineMode) }

if ($DryRun) {
  Write-Host "Dry run finished; nothing was changed."
  exit 0
}
if ($Uninstall) {
  if ($BaselineLeftInPlace.Count) {
    Write-Host "The baseline block in $($BaselineLeftInPlace -join ', ') was left in place and must be removed by hand."
    exit 1
  }
  Write-Host "Rumo skills uninstalled."
  Write-Host "Kept: the repository at $Repo, ~/.rumo-engineering-skills/config.json, and any project profiles. Delete them by hand if you no longer need them."
  exit 0
}
Write-Host "Rumo skills installation completed."
Write-Host "Repository: $Repo"
if (-not [string]::Equals($Repo, [IO.Path]::GetFullPath($ScriptRoot), [StringComparison]::OrdinalIgnoreCase)) {
  Write-Host "Recommended: set RUMO_SKILLS_REPO=$Repo so later runs from another copy of this script use the same checkout."
}
if ($ProfilesRepo) { Write-Host "Project profiles: $ProfilesRepo" }
if ($BaselineMissing.Count -gt 0) {
  Write-Host "Optional: rerun with -Baseline to keep the core rules always on in $($BaselineMissing -join ', '); see README."
}
if ($Baseline -and $SyncAgents) {
  Write-Host "Clients reading only the shared agents directory have no user-level instruction file here; paste skills\rumo-coding-guidelines\references\agents-snippet.md into their instructions by hand."
}
Write-Host 'Next: start a new session in your agent client; the installed skills load automatically.'
