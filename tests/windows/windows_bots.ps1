# Hosts a room for a boss duel with 4 players and one for a duel on Windows, and opens the window for bots in both.
# fake_server.py stands in for the server of MASQPro. Used by windows-test.yml.
param($Game = 'C:\MASQPro', $Shots = 'shots')
$ErrorActionPreference = 'Stop'
. ./tools.ps1
Add-Type -Namespace Bots -Name Window -MemberDefinition @'
public struct Point { public int X, Y; }
[DllImport("user32.dll")] public static extern bool ClientToScreen(System.IntPtr window, ref Point point);
[DllImport("user32.dll")] public static extern bool SetWindowPos(System.IntPtr window, System.IntPtr after, int x, int y, int w, int h, uint flags);
'@
# The positions below are those of a window of 1024x640.
python "$PSScriptRoot\fake_server.py" --configure $Game
if ($LASTEXITCODE) { throw 'The configuration failed' }
$server = Start-Process python -ArgumentList "`"$PSScriptRoot\fake_server.py`"" -RedirectStandardOutput "$Shots\bots-server.log" -PassThru
$p = Start-Process "$Game\MASQPro.exe" -ArgumentList '-i-want-to-be-admin' -WorkingDirectory $Game -PassThru
Start-Sleep 45
$p.Refresh()
[Bots.Window]::SetWindowPos($p.MainWindowHandle, [IntPtr]::Zero, 0, 0, 0, 0, 1) | Out-Null
$origin = New-Object Bots.Window+Point
[Bots.Window]::ClientToScreen($p.MainWindowHandle, [ref]$origin) | Out-Null
function Press($x, $y, $wait = 2) { Click ($origin.X + $x) ($origin.Y + $y); Start-Sleep $wait }
Press 510 282 5   # Servers
Shot 'bots-1-rooms'
Press 958 38      # Host
Press 563 232     # Boss duel
Press 546 209 1   # the number of players
Shot 'bots-2-boss-players'
Press 520 299     # 4 vs. boss
Shot 'bots-3-boss-host'
Press 643 509 4   # OK
Press 490 162 4   # Choose a boss
Press 800 158     # the only one
Shot 'bots-4-boss-room'
Press 675 472 4   # Exit
Press 958 38      # Host
Press 563 232     # no boss duel
Press 643 509 4   # OK
Press 490 162 4   # Add a bot
Press 800 158     # the first one
Shot 'bots-5-room'
if ($p.HasExited) { throw "MASQPro closed with code $($p.ExitCode)" }
Stop-Process $p, $server
Start-Sleep 1
$log = Get-Content "$Shots\bots-server.log"
$log
foreach ($line in 'teams: 5 0', 'teams: 1 1') {
  if ($log -notcontains $line) { throw "No room with $line" }
}
if (@($log | Select-String '/v1/bots').Count -lt 2) { throw 'The window for bots did not open in both rooms' }
