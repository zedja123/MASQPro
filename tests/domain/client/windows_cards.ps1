# Opens a replay of a Domain duel with 4 players on Windows and takes a picture of each card in the hand.
# The cards with another text must show DOMAIN and the image with that text. Used by windows-test.yml.
param($Game = 'C:\MASQPro', $Shots = 'shots')
$ErrorActionPreference = 'Stop'
. ./tools.ps1
Add-Type -Namespace Win -Name Window -MemberDefinition @'
public struct Point { public int X, Y; }
[DllImport("user32.dll")] public static extern bool ClientToScreen(System.IntPtr window, ref Point point);
[DllImport("user32.dll")] public static extern bool SetWindowPos(System.IntPtr window, System.IntPtr after, int x, int y, int w, int h, uint flags);
'@
# The positions below are those of a window of 1024x640.
$config = "$Game\config\system.conf"
$lines = @(Get-Content $config | Where-Object { $_ -notmatch '^(dpi_scale|windowStruct|fullscreen)\s*=' }) + 'dpi_scale = 1.0'
Set-Content $config $lines
New-Item -ItemType Directory "$Game\replay" -Force | Out-Null
Get-ChildItem "$Game\replay" -Filter *.yrpX | Remove-Item
Copy-Item "$PSScriptRoot\four_players.yrpX" "$Game\replay"

$p = Start-Process "$Game\MASQPro.exe" -ArgumentList '-i-want-to-be-admin' -WorkingDirectory $Game -PassThru
Start-Sleep 45
$p.Refresh()
[Win.Window]::SetWindowPos($p.MainWindowHandle, [IntPtr]::Zero, 0, 0, 0, 0, 1) | Out-Null
$origin = New-Object Win.Window+Point
[Win.Window]::ClientToScreen($p.MainWindowHandle, [ref]$origin) | Out-Null
function Point-At($x, $y) { [System.Windows.Forms.Cursor]::Position = New-Object System.Drawing.Point ($origin.X + $x), ($origin.Y + $y) }
function Press($x, $y) { Click ($origin.X + $x) ($origin.Y + $y) }
Shot 'cards-menu'
Press 509 420   # Replays
Start-Sleep 2
Press 349 142   # the only replay
Start-Sleep 1
Shot 'cards-replay'
Press 727 460   # Load Replay
Start-Sleep 3
Press 249 157   # Pause
Start-Sleep 1
$i = 0
foreach ($x in 442, 497, 552, 607, 662) {
  Point-At $x 545
  Start-Sleep 5
  Shot "cards-$((++$i))"
}
if ($p.HasExited) { throw "MASQPro closed with code $($p.ExitCode)" }
Stop-Process $p
$images = @(Get-ChildItem "$Game\pics\domain" -Filter *.jpg -ErrorAction SilentlyContinue)
$images | Format-Table Name, Length -AutoSize
if (!$images) { throw 'No image with a Domain text was downloaded' }
