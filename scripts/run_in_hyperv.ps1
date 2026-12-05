<#
.SYNOPSIS
    Run a DesktopAgentBench evaluation inside a Hyper-V guest, restoring a clean
    checkpoint before (and optionally after) the run, then copy results back.

.DESCRIPTION
    Host-side driver. Real agents (claude_cua, claude_a11y) send real mouse and
    keyboard input, and several tasks change per-user settings, so they should
    never run on your own desktop. This script:
      1. restores a named checkpoint of the guest (clean state);
      2. starts the guest and waits for PowerShell Direct;
      3. runs `python bench.py run ...` in the guest's interactive session
         via a scheduled task (GUI automation needs a logged-on desktop);
      4. copies the guest's results folder back to the host;
      5. optionally restores the checkpoint again.

    STATUS: UNTESTED. Written against the documented Hyper-V cmdlets
    (Restore-VMCheckpoint, Start-VM, Invoke-Command -VMName, Copy-Item
    -FromSession). Hyper-V needs Windows 10/11 Pro, Enterprise or Education
    (or Windows Server); it is not available on Windows Home. Run elevated.

    Guest prerequisites (do these once, then take the checkpoint):
      - Windows 11 with auto-logon for -GuestUser, screen 1920x1080, no lock screen
      - Python 3.11+, the repo at -GuestRepo, `pip install -e .[agents]`
      - Anthropic credentials for real agents: run `ant auth login` in the guest,
        or pass -ApiKey to set ANTHROPIC_API_KEY for this run only
      - Network access if you run the browser tasks

.EXAMPLE
    .\scripts\run_in_hyperv.ps1 -VMName DAB-Win11 -Checkpoint clean `
        -BenchArgs '--agent claude_cua --profile clean --chaos-trigger step -n 3' `
        -HostResults .\results
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)] [string] $VMName,
    [Parameter(Mandatory)] [string] $Checkpoint,
    [string] $BenchArgs = '--agent noop --profile clean --chaos-trigger step -n 1',
    [string] $GuestRepo = 'C:\DesktopAgentBench',
    [string] $GuestUser = 'bench',
    [string] $HostResults = (Join-Path $PSScriptRoot '..\results'),
    [string] $ApiKey,
    [int]    $TimeoutMinutes = 240,
    [switch] $RestoreAfter
)

$ErrorActionPreference = 'Stop'

Write-Host "Restoring checkpoint '$Checkpoint' on $VMName ..."
Stop-VM -Name $VMName -TurnOff -Force -ErrorAction SilentlyContinue
Get-VMCheckpoint -VMName $VMName -Name $Checkpoint | Restore-VMCheckpoint -Confirm:$false
Start-VM -Name $VMName

$cred = Get-Credential -UserName $GuestUser -Message "Guest account for $VMName"

Write-Host 'Waiting for PowerShell Direct ...'
$deadline = (Get-Date).AddMinutes(10)
$session = $null
while (-not $session) {
    try { $session = New-PSSession -VMName $VMName -Credential $cred -ErrorAction Stop }
    catch {
        if ((Get-Date) -gt $deadline) { throw "Guest did not come up: $_" }
        Start-Sleep -Seconds 5
    }
}

try {
    # GUI automation must run in the logged-on user's interactive session, not in
    # the PowerShell Direct session, so launch it as an interactive scheduled task.
    $exitCode = Invoke-Command -Session $session -ArgumentList $GuestRepo, $BenchArgs, $GuestUser, $ApiKey, $TimeoutMinutes -ScriptBlock {
        param($repo, $benchArgs, $user, $apiKey, $timeoutMin)
        $log = Join-Path $repo 'results\hyperv_run.log'
        New-Item -ItemType Directory -Force (Split-Path $log) | Out-Null
        $envLine = ''
        # Quoted form: in cmd.exe, `set VAR=value && ...` keeps the space before
        # && as part of the value, which would corrupt the key.
        if ($apiKey) { $envLine = "set `"ANTHROPIC_API_KEY=$apiKey`"&& " }
        $cmd = "/c cd /d `"$repo`" && $envLine python bench.py run $benchArgs > `"$log`" 2>&1"
        $action = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument $cmd
        $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
        Register-ScheduledTask -TaskName 'DAB-Run' -Action $action -Principal $principal -Force | Out-Null
        Start-ScheduledTask -TaskName 'DAB-Run'
        $end = (Get-Date).AddMinutes($timeoutMin)
        do {
            Start-Sleep -Seconds 10
            $state = (Get-ScheduledTask -TaskName 'DAB-Run').State
        } while ($state -eq 'Running' -and (Get-Date) -lt $end)
        $info = Get-ScheduledTaskInfo -TaskName 'DAB-Run'
        Unregister-ScheduledTask -TaskName 'DAB-Run' -Confirm:$false
        return $info.LastTaskResult
    }
    Write-Host "Guest run finished (exit $exitCode). Copying results ..."
    New-Item -ItemType Directory -Force $HostResults | Out-Null
    Copy-Item -FromSession $session -Path (Join-Path $GuestRepo 'results\*') -Destination $HostResults -Recurse -Force
    Write-Host "Results copied to $HostResults"
}
finally {
    Remove-PSSession $session -ErrorAction SilentlyContinue
    if ($RestoreAfter) {
        Write-Host 'Restoring clean checkpoint ...'
        Stop-VM -Name $VMName -TurnOff -Force
        Get-VMCheckpoint -VMName $VMName -Name $Checkpoint | Restore-VMCheckpoint -Confirm:$false
    }
}
