# Gives the cards in the hand of a replay an animation of 64 numbered frames and takes pictures while it plays, on Windows.
# A card plays once when it appears and again when the player points at it; afterwards its still picture is back.
# Runs after windows_cards.ps1, which puts the replay and the settings in place. Used by windows-test.yml.
param($Game = 'C:\MASQPro')
$ErrorActionPreference = 'Stop'
. ./tools.ps1
Add-Type -Namespace Anim -Name Window -MemberDefinition @'
public struct Point { public int X, Y; }
[DllImport("user32.dll")] public static extern bool ClientToScreen(System.IntPtr window, ref Point point);
[DllImport("user32.dll")] public static extern bool SetWindowPos(System.IntPtr window, System.IntPtr after, int x, int y, int w, int h, uint flags);
'@
# 8 x 8 frames of 128 pixels: magenta with the number of the frame.
$sheet = New-Object System.Drawing.Bitmap 1024, 1024
$g = [System.Drawing.Graphics]::FromImage($sheet)
$g.Clear([System.Drawing.Color]::Magenta)
$font = New-Object System.Drawing.Font 'Arial', 56
foreach ($i in 0..63) { $g.DrawString("$i", $font, [System.Drawing.Brushes]::Black, ($i % 8) * 128, [Math]::Floor($i / 8) * 128 + 16) }
$folder = New-Item -ItemType Directory "$Game\pics\animated" -Force
# The first hand of the player at the bottom.
foreach ($code in 47471667, 15079028, 35848254, 57019473, 3376703) { $sheet.Save("$folder\$code.jpg", [System.Drawing.Imaging.ImageFormat]::Jpeg) }

$p = Start-Process "$Game\MASQPro.exe" -ArgumentList '-i-want-to-be-admin' -WorkingDirectory $Game -PassThru
Start-Sleep 45
$p.Refresh()
[Anim.Window]::SetWindowPos($p.MainWindowHandle, [IntPtr]::Zero, 0, 0, 0, 0, 1) | Out-Null
$origin = New-Object Anim.Window+Point
[Anim.Window]::ClientToScreen($p.MainWindowHandle, [ref]$origin) | Out-Null
function Press($x, $y) { Click ($origin.X + $x) ($origin.Y + $y) }
function Point-At($x, $y) { [System.Windows.Forms.Cursor]::Position = New-Object System.Drawing.Point ($origin.X + $x), ($origin.Y + $y) }
# Magenta pixels in the card info at the left and in the rest of the window.
function Count-Magenta {
  $b = New-Object System.Drawing.Bitmap 1024, 640
  [System.Drawing.Graphics]::FromImage($b).CopyFromScreen($origin.X, $origin.Y, 0, 0, $b.Size)
  $info = 0; $field = 0
  for ($y = 0; $y -lt 640; $y += 4) { for ($x = 0; $x -lt 1024; $x += 4) {
    $c = $b.GetPixel($x, $y)
    if ($c.R -gt 180 -and $c.B -gt 180 -and $c.G -lt 90) { if ($x -lt 220) { $info++ } else { $field++ } }
  } }
  [pscustomobject]@{ Info = $info; Field = $field }
}
Press 509 420   # Replays
Start-Sleep 2
Press 349 142   # the only replay
Start-Sleep 1
Press 727 460   # Load Replay
Start-Sleep 3
Press 249 157   # Pause
Start-Sleep 6
Shot 'animation-0-before'
Point-At 552 545
Start-Sleep -Milliseconds 700
Shot 'animation-1-early'
$playing = Count-Magenta
Start-Sleep -Milliseconds 300
Shot 'animation-2-later'
Start-Sleep 5
Shot 'animation-3-ended'
$ended = Count-Magenta
"Playing: $playing"
"Ended: $ended"
if ($p.HasExited) { throw "MASQPro closed with code $($p.ExitCode)" }
Stop-Process $p
if (!$playing.Info -or !$playing.Field) { throw 'The animation did not play in the hand and in the card info' }
if ($ended.Info -or $ended.Field) { throw 'The animation did not end' }
