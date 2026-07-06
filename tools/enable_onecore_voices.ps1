# Makes voices installed via Settings > Time & Language > Speech visible to
# classic SAPI5 apps (like Read Aloud).
#
# Background: Windows keeps newer "OneCore" voices in a separate registry area
# that desktop SAPI5 apps cannot see. This script copies the voice entries over.
# It only ADDS registry keys; to undo, delete the copied keys from the
# destination paths below.
#
# RUN AS ADMINISTRATOR:  right-click this file -> Run with PowerShell (as admin)
# or from an elevated PowerShell:  powershell -ExecutionPolicy Bypass -File .\enable_onecore_voices.ps1

$source = 'HKLM:\SOFTWARE\Microsoft\Speech_OneCore\Voices\Tokens'
$destinations = @(
    'HKLM:\SOFTWARE\Microsoft\Speech\Voices\Tokens',
    'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Speech\Voices\Tokens'
)

if (-not (Test-Path $source)) {
    Write-Host 'No OneCore voices found - nothing to do.'
    exit 0
}

$copied = 0
foreach ($token in Get-ChildItem $source) {
    foreach ($dest in $destinations) {
        if (Test-Path $dest) {
            $target = Join-Path $dest $token.PSChildName
            if (-not (Test-Path $target)) {
                Copy-Item $token.PSPath $dest -Recurse
                $copied++
                Write-Host "Copied: $($token.PSChildName) -> $dest"
            }
        }
    }
}

if ($copied -eq 0) {
    Write-Host 'All OneCore voices were already visible to SAPI5.'
} else {
    Write-Host ''
    Write-Host "$copied voice entries copied. Restart Read Aloud to see the new voices."
}
