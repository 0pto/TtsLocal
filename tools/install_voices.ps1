# Installs Microsoft text-to-speech voices for extra languages, then makes them
# visible to Read Aloud.
#
# Windows ships TTS voices for most European languages, but installs none of
# them by default - which is why Read Aloud only offers English on a fresh PC.
# This downloads them from Windows Update and then runs the OneCore -> SAPI5
# registry fix so classic desktop apps (Read Aloud included) can see them.
#
# RUN AS ADMINISTRATOR:
#   right-click -> Run with PowerShell,  or from an elevated PowerShell:
#   powershell -ExecutionPolicy Bypass -File .\install_voices.ps1
#
# Examples:
#   .\install_voices.ps1                        # the default European set
#   .\install_voices.ps1 -List                  # just show what's available
#   .\install_voices.ps1 -Languages ru-RU,bg-BG # only these
#   .\install_voices.ps1 -All                   # every language Microsoft offers

[CmdletBinding()]
param(
    [string[]] $Languages,
    [switch]   $All,
    [switch]   $List
)

$DefaultLanguages = @(
    'ru-RU',  # Russian
    'bg-BG',  # Bulgarian
    'uk-UA',  # Ukrainian
    'pl-PL',  # Polish
    'cs-CZ',  # Czech
    'sk-SK',  # Slovak
    'hr-HR',  # Croatian
    'sl-SI',  # Slovenian
    'ro-RO',  # Romanian
    'hu-HU',  # Hungarian
    'el-GR',  # Greek
    'tr-TR',  # Turkish
    'de-DE',  # German
    'fr-FR',  # French
    'es-ES',  # Spanish
    'it-IT',  # Italian
    'pt-PT',  # Portuguese
    'nl-NL',  # Dutch
    'sv-SE'   # Swedish
)

# --- must be elevated -------------------------------------------------------
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = New-Object Security.Principal.WindowsPrincipal($identity)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Host 'This script must run as administrator.' -ForegroundColor Red
    Write-Host 'Right-click it and choose "Run with PowerShell", or open an elevated'
    Write-Host 'PowerShell and run it again.'
    exit 1
}

Write-Host 'Asking Windows which speech voices are available...' -ForegroundColor Cyan
try {
    $available = @(Get-WindowsCapability -Online -Name 'Language.TextToSpeech*' -ErrorAction Stop)
} catch {
    Write-Host "Could not query Windows capabilities: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}

function Get-LangTag($capabilityName) { ($capabilityName -split '~')[3] }

if ($List) {
    Write-Host ''
    Write-Host 'Language   State' -ForegroundColor Cyan
    Write-Host '--------   -----'
    $available | Sort-Object { Get-LangTag $_.Name } | ForEach-Object {
        '{0,-10} {1}' -f (Get-LangTag $_.Name), $_.State
    }
    Write-Host ''
    Write-Host 'Install some with:  .\install_voices.ps1 -Languages ru-RU,bg-BG'
    exit 0
}

if ($All) {
    $wanted = $available | ForEach-Object { Get-LangTag $_.Name }
} elseif ($Languages) {
    $wanted = $Languages
} else {
    $wanted = $DefaultLanguages
}

Write-Host ''
Write-Host "Installing voices for $($wanted.Count) language(s). This downloads from" -ForegroundColor Cyan
Write-Host 'Windows Update and can take a few minutes.' -ForegroundColor Cyan
Write-Host ''

$installed = 0
$already = 0
$failed = @()
$missing = @()

foreach ($lang in $wanted) {
    $cap = $available | Where-Object { (Get-LangTag $_.Name) -eq $lang } | Select-Object -First 1
    if (-not $cap) {
        Write-Host "  $lang - Microsoft has no voice for this language" -ForegroundColor Yellow
        $missing += $lang
        continue
    }
    if ($cap.State -eq 'Installed') {
        Write-Host "  $lang - already installed"
        $already++
        continue
    }
    Write-Host "  $lang - downloading..." -NoNewline
    try {
        Add-WindowsCapability -Online -Name $cap.Name -ErrorAction Stop | Out-Null
        Write-Host ' done' -ForegroundColor Green
        $installed++
    } catch {
        Write-Host ' FAILED' -ForegroundColor Red
        Write-Host "      $($_.Exception.Message)" -ForegroundColor DarkGray
        $failed += $lang
    }
}

# --- expose the new voices to classic SAPI5 apps ----------------------------
Write-Host ''
Write-Host 'Making the new voices visible to desktop apps...' -ForegroundColor Cyan
$unhide = Join-Path $PSScriptRoot 'enable_onecore_voices.ps1'
if (Test-Path $unhide) {
    & $unhide
} else {
    Write-Host "  Could not find $unhide - run it yourself afterwards." -ForegroundColor Yellow
}

# --- summary ----------------------------------------------------------------
Write-Host ''
Write-Host '---------------------------------------------' -ForegroundColor Cyan
Write-Host "Newly installed : $installed"
Write-Host "Already present : $already"
if ($failed.Count)  { Write-Host "Failed          : $($failed -join ', ')" -ForegroundColor Red }
if ($missing.Count) { Write-Host "Not offered by Microsoft: $($missing -join ', ')" -ForegroundColor Yellow }
Write-Host ''
Write-Host 'Now restart Read Aloud (tray icon -> Restart Read Aloud) and the new'
Write-Host 'voices will appear in Settings. Language auto-detection will start'
Write-Host 'using them straight away.'
Write-Host ''
Write-Host 'Note: Microsoft ships no Serbian voice. Serbian needs the Piper neural'
Write-Host 'engine, which is planned as a second engine for this app.' -ForegroundColor DarkGray
