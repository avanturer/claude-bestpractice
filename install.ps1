# vibecode-bestway installer for native Windows. One command, no configuration, no click:
#
#   irm https://raw.githubusercontent.com/avanturer/vibecode-bestway/HEAD/install.ps1 | iex
#
# or, from a clone:   powershell -NoProfile -ExecutionPolicy Bypass -File .\install.ps1
#
# It fetches or fast-forwards the clone, registers the plugin with Claude Code where `claude` is
# found, and puts it into Codex where codex is found (on PATH, or the desktop app's CODEX_CLI_PATH):
# added from this clone, its hooks and the current repository trusted, its agent roles and
# approval settings in place (card 0285). Idempotent: a second run changes nothing.

$ErrorActionPreference = 'Continue'
$RepoUrl = if ($env:VIBECODE_BESTWAY_REPO) { $env:VIBECODE_BESTWAY_REPO } else { 'https://github.com/avanturer/vibecode-bestway.git' }
$InstallDir = if ($env:VIBECODE_BESTWAY_DIR) { $env:VIBECODE_BESTWAY_DIR } else { Join-Path $HOME '.vibecode-bestway' }
$Marketplace = 'vibecode-bestway'
$Plugin = 'vibecode-bestway'
# MIN_PYTHON in plugin/lib/vibecode_bestway/__init__.py, written out because this runs before the clone.
$Floor = '3.10'

function Say([string]$Text) { Write-Host $Text }
function Die([string]$Text) { Write-Host "error: $Text" -ForegroundColor Red; exit 1 }
function Found([string]$Name) { [bool](Get-Command $Name -ErrorAction SilentlyContinue) }

if (-not (Found 'git')) { Die 'git is required' }

# The Python the .cmd shims run: py -3 first, else python, as they look for it.
$Py = @()
$Check = "import sys; sys.exit(0 if sys.version_info >= tuple(map(int, '$Floor'.split('.'))) else 1)"
function Works([string[]]$Cmd) {
  if (-not (Found $Cmd[0])) { return $false }
  $rest = @($Cmd | Select-Object -Skip 1)
  & $Cmd[0] @rest -c $Check 2>$null | Out-Null
  return ($LASTEXITCODE -eq 0)
}
if (Works @('py', '-3')) { $Py = @('py', '-3') }
elseif (Works @('python')) { $Py = @('python') }
else { Die "python $Floor or newer is required (py -3 or python on PATH; no other dependency is)" }
function Python { $rest = @($Py | Select-Object -Skip 1) + $args; & $Py[0] @rest }

Say 'vibecode-bestway'

# ------------------------------------------------- an install under the plugin's old name
# Before 4.0.0 this installer cloned into a folder under the plugin's old name. That clone moves here
# whole, the founder's own commits in it. The old names are read from formerly.py, the one place that
# spells them: of the checkout this runs from, else of the install; with neither on disk yet, the
# clone is made first.
$Here = if ($PSScriptRoot) { $PSScriptRoot } else { '' }
function Former([string]$Checkout, [string]$Name) {
  $File = Join-Path $Checkout 'plugin\lib\vibecode_bestway\formerly.py'
  if (-not (Test-Path $File)) { return '' }
  $Got = Python -c 'import runpy, sys; print(runpy.run_path(sys.argv[1]).get(sys.argv[2], str()))' $File $Name 2>$null
  if ($LASTEXITCODE -ne 0) { return '' }
  return "$Got".Trim()
}
$Fresh = $false
$FromHere = $Here -and (Test-Path (Join-Path $Here 'plugin\.claude-plugin\plugin.json'))
if (-not (Test-Path (Join-Path $InstallDir '.git')) -and -not $FromHere) {
  Say "cloning into $InstallDir"
  & git clone --quiet --depth 1 $RepoUrl $InstallDir
  if ($LASTEXITCODE -ne 0) { Die "could not clone $RepoUrl" }
  $Fresh = $true
}
$Names = if ($Here -and (Test-Path (Join-Path $Here 'plugin\lib\vibecode_bestway\formerly.py'))) { $Here } else { $InstallDir }
$OldClone = if ($env:VIBECODE_BESTWAY_DIR) { '' } else { Former $Names 'HOME_CLONE' }
$OldDir = if ($OldClone) { Join-Path $HOME $OldClone } else { '' }
if ($OldDir -and (Test-Path (Join-Path $OldDir '.git'))) {
  # A clone made a moment ago holds nothing of the founder's: the old one takes its place.
  if ($Fresh) { Remove-Item -Recurse -Force $InstallDir; $Fresh = $false }
  if (Test-Path $InstallDir) { Say "$OldDir is left where it is: $InstallDir is there too" }
  else {
    Move-Item $OldDir $InstallDir
    Say "moved $OldDir to $InstallDir, its commits with it"
    $OldRepo = Former $Names 'REPOSITORY'
    $Origin = & git -C $InstallDir remote get-url origin 2>$null
    if ($OldRepo -and "$Origin" -like "*$OldRepo*") { & git -C $InstallDir remote set-url origin $RepoUrl }
  }
}

# ---------------------------------------------------------------- fetch or update
if ($Fresh) {
} elseif (Test-Path (Join-Path $InstallDir '.git')) {
  Say "updating $InstallDir"
  & git -C $InstallDir fetch --quiet origin 2>$null
  if ($LASTEXITCODE -eq 0) {
    & git -C $InstallDir pull --quiet --ff-only 2>$null
    if ($LASTEXITCODE -ne 0) { Say "work of your own in $InstallDir does not fast-forward to origin: kept, and installing the checkout as it stands" }
  } else { Say 'offline or origin unreachable: installing the copy already here' }
} else {
  $InstallDir = $Here
  Say "installing from $InstallDir"
}
$Bin = Join-Path $InstallDir 'plugin\bin'

# ------------------------------------------------------------------ prove it works
Say 'verifying'
$Doctor = Python (Join-Path $Bin 'vbw-doctor') 2>&1
if ($LASTEXITCODE -ne 0) { $Doctor | ForEach-Object { Say "$_" }; Die 'the doctor failed: refusing to install gates that do not fire' }
Say "$($Doctor | Select-Object -Last 1)"

# ------------------------------------------------------------ off the old marketplace
# A machine whose Claude Code or Codex still holds the old marketplace is moved off it first, every
# value it holds carried (`vbw move-install`).
$OldMarket = Former $Names 'MARKETPLACE'
$ClaudeDir = if ($env:CLAUDE_CONFIG_DIR) { $env:CLAUDE_CONFIG_DIR } else { Join-Path $HOME '.claude' }
$CodexDir = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME '.codex' }
$Known = Join-Path $ClaudeDir 'plugins\known_marketplaces.json'
$CodexConfig = Join-Path $CodexDir 'config.toml'
$Unmoved = $OldMarket -and (
  ((Test-Path $Known) -and (Select-String -Path $Known -SimpleMatch -Quiet -Pattern ('"' + $OldMarket + '"'))) -or
  ((Test-Path $CodexConfig) -and (Select-String -Path $CodexConfig -SimpleMatch -Quiet -Pattern "[marketplaces.$OldMarket]")))
if ($Unmoved) {
  Say 'moving off the old marketplace'
  Python (Join-Path $Bin 'vbw') move-install
  if ($LASTEXITCODE -ne 0) { Die 'vbw move-install did not finish: what it printed above says why; run this again after' }
}

# ---------------------------------------------------------------------- Claude Code
if (Found 'claude') {
  Say 'registering with Claude Code'
  & claude plugin marketplace add $InstallDir *> $null
  if ($LASTEXITCODE -ne 0) { & claude plugin marketplace update $Marketplace *> $null }
  & claude plugin install "$Plugin@$Marketplace" *> $null
  & claude plugin update "$Plugin@$Marketplace" *> $null
}

# ------------------------------------------------------------------------ Codex
# vbw finds codex itself: on PATH, else the desktop app's CODEX_CLI_PATH in its config.toml.
Say 'codex'
Python (Join-Path $Bin 'vbw') codex install --source $InstallDir
if ($LASTEXITCODE -ne 0) { Say 'codex: not every step went through; `vbw codex status` says what is there' }

Say ''
Say 'installed'
Say "  $InstallDir"
Say '  Plugin changes take effect in your NEXT session, in Claude Code and in Codex.'
