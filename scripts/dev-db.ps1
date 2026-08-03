<#
.SYNOPSIS
    Start, stop, or inspect the local PostgreSQL + Redis services for InspectWP.

.DESCRIPTION
    Docker is not installed on this machine, so the local development database
    and cache run inside WSL Ubuntu instead of docker-compose. This script is
    the equivalent of `docker compose up -d postgres redis`.

    WHY A KEEPALIVE PROCESS IS NEEDED

    WSL terminates a distro once no session is attached to it. systemd being
    PID 1 does not prevent that - the whole lightweight VM is torn down, and
    PostgreSQL and Redis go with it. The symptom is confusing, because it is
    not a startup failure:

        # immediately after any wsl.exe command - works
        postgres : PostgreSQL 18.4 ... connected: user=inspectwp

        # a few minutes later, same code, no changes
        ConnectionRefusedError: [WinError 10061] ... actively refused it

    Holding one long-lived process open inside the distro keeps it alive, and
    therefore keeps the services listening. That is what `Start` does.

    NETWORKING

    %USERPROFILE%\.wslconfig sets networkingMode=mirrored so that Windows
    `localhost` reaches services bound to 127.0.0.1 inside the distro. Under
    WSL's default NAT mode they are unreachable from the host, and the
    alternative - rebinding PostgreSQL and Redis to 0.0.0.0 - would expose an
    unauthenticated Redis far more widely than necessary. See the comments in
    .wslconfig itself.

.PARAMETER Action
    Start   - boot the distro, ensure both services are up, hold it open.
    Stop    - release the keepalive and shut the distro down.
    Status  - report distro state, service state, and host reachability.

.EXAMPLE
    .\scripts\dev-db.ps1 Start
    .\scripts\dev-db.ps1 Status
#>
[CmdletBinding()]
param(
    [ValidateSet('Start', 'Stop', 'Status')]
    [string]$Action = 'Start'
)

$ErrorActionPreference = 'Stop'
$env:WSL_UTF8 = 1

$Distro    = 'Ubuntu'
$PidFile   = Join-Path $env:LOCALAPPDATA 'InspectWP\wsl-keepalive.pid'
$PidDir    = Split-Path $PidFile -Parent

function Test-Port {
    param([int]$Port)
    $c = New-Object System.Net.Sockets.TcpClient
    try {
        # ConnectAsync + Wait, so a filtered port cannot hang this script.
        if ($c.ConnectAsync('127.0.0.1', $Port).Wait(3000) -and $c.Connected) { return $true }
        return $false
    } catch { return $false } finally { $c.Dispose() }
}

function Get-KeepalivePid {
    if (-not (Test-Path $PidFile)) { return $null }
    $procId = (Get-Content $PidFile -Raw).Trim()
    if (-not $procId) { return $null }
    $p = Get-Process -Id $procId -ErrorAction SilentlyContinue
    # Confirm it is still OUR process and not a recycled PID.
    if ($p -and $p.ProcessName -eq 'wsl') { return $p }
    return $null
}

switch ($Action) {

    'Start' {
        if (Get-KeepalivePid) {
            Write-Host '  keepalive already running' -ForegroundColor DarkGray
        } else {
            if (-not (Test-Path $PidDir)) { New-Item -ItemType Directory -Path $PidDir -Force | Out-Null }
            # `sleep infinity` costs nothing and keeps the distro attached.
            # Hidden window so it does not clutter the desktop.
            $p = Start-Process -FilePath 'wsl.exe' `
                               -ArgumentList '-d', $Distro, '-u', 'root', '--', 'sleep', 'infinity' `
                               -WindowStyle Hidden -PassThru
            Set-Content -Path $PidFile -Value $p.Id -Encoding ascii
            Write-Host "  keepalive started (pid $($p.Id))" -ForegroundColor DarkGray
        }

        # systemd starts both units on boot because they were enabled, but a
        # `start` here is idempotent and covers a unit that failed to come up.
        wsl.exe -d $Distro -u root -- systemctl start postgresql redis-server 2>&1 | Out-Null

        Write-Host '  waiting for services...' -ForegroundColor DarkGray
        $ready = $false
        foreach ($i in 1..45) {
            if ((Test-Port 5432) -and (Test-Port 6379)) { $ready = $true; break }
            Start-Sleep -Milliseconds 700
        }

        if ($ready) {
            Write-Host '  postgres  localhost:5432  ready' -ForegroundColor Green
            Write-Host '  redis     localhost:6379  ready' -ForegroundColor Green
        } else {
            Write-Host '  services did not become reachable within ~30s' -ForegroundColor Red
            Write-Host '  run:  .\scripts\dev-db.ps1 Status' -ForegroundColor Yellow
            exit 1
        }
    }

    'Stop' {
        $p = Get-KeepalivePid
        if ($p) {
            Stop-Process -Id $p.Id -Force
            Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
            Write-Host "  keepalive stopped (pid $($p.Id))" -ForegroundColor DarkGray
        } else {
            Write-Host '  no keepalive running' -ForegroundColor DarkGray
        }
        wsl.exe --terminate $Distro 2>&1 | Out-Null
        Write-Host '  distro terminated' -ForegroundColor DarkGray
    }

    'Status' {
        Write-Host '  distro:'
        (wsl.exe -l -v) -split "`n" | Where-Object { $_ -match $Distro } | ForEach-Object { "    $($_.Trim())" }

        $p = Get-KeepalivePid
        Write-Host "  keepalive: $(if ($p) { "running (pid $($p.Id))" } else { 'NOT running - services will die' })"

        Write-Host '  services (inside WSL):'
        (wsl.exe -d $Distro -u root -- systemctl is-active postgresql redis-server 2>&1) -split "`n" |
            Where-Object { $_.Trim() } | ForEach-Object { "    $($_.Trim())" }

        Write-Host '  reachable from Windows:'
        Write-Host "    localhost:5432  $(if (Test-Port 5432) { 'yes' } else { 'NO' })"
        Write-Host "    localhost:6379  $(if (Test-Port 6379) { 'yes' } else { 'NO' })"
    }
}
