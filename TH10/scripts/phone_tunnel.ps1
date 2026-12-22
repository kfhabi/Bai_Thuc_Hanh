param(
    [switch]$Stop,
    [string]$Domain = "",
    [switch]$Cloudflare,
    [switch]$UrlOnly
)
$ErrorActionPreference = "Stop"
$th10 = Split-Path -Parent $PSScriptRoot
$dataDir = Join-Path $th10 "data"
$domainFile = Join-Path $dataDir "ngrok-domain.txt"
$defaultDomain = "sinuous-upstream-tray.ngrok-free.dev"
$cloudflareBinary = Join-Path $dataDir "cloudflared.exe"
$statePath = Join-Path $dataDir "phone-tunnel.json"
$guard = [Threading.Mutex]::new($false, "Local\TH10-PhoneTunnel-8461")
$locked = $false

function Write-TunnelLinks([string]$BaseUrl, [string]$Provider) {
    if ($UrlOnly) {
        Write-Output $BaseUrl
        return
    }
    if ($Provider -eq "ngrok") {
        Write-Host ("Link web co dinh (PC & dien thoai): " + $BaseUrl + "/")
        Write-Host ("Link giao dien dien thoai: " + $BaseUrl + "/mobile.html")
    } else {
        Write-Host ($BaseUrl + "/mobile.html")
    }
}

function Resolve-NgrokDomain([string]$ExplicitDomain) {
    $raw = $ExplicitDomain
    if (-not $raw -and (Test-Path -LiteralPath $domainFile)) {
        $raw = (Get-Content -LiteralPath $domainFile -Encoding UTF8 | Where-Object { $_.Trim() } | Select-Object -First 1)
    }
    if (-not $raw) { $raw = $defaultDomain }
    $clean = $raw.Trim() -replace '^https?://', ''
    $clean = ($clean -split '/', 2)[0].Trim()
    if (-not $clean -or $clean -notmatch '^[a-zA-Z0-9.-]+$') {
        throw "Ten mien ngrok khong hop le: $raw"
    }
    return $clean
}

function Find-NgrokBinary {
    $local = Join-Path $dataDir "ngrok.exe"
    if (Test-Path -LiteralPath $local) { return $local }
    $cmd = Get-Command ngrok.exe -ErrorAction SilentlyContinue
    if ($cmd -and $cmd.Source) { return $cmd.Source }
    $cmd = Get-Command ngrok -ErrorAction SilentlyContinue
    if ($cmd -and $cmd.Source) { return $cmd.Source }
    throw "Chua tim thay ngrok.exe. Hay cai ngrok (winget install Ngrok.Ngrok) hoac dat ngrok.exe vao TH10\data."
}

function Format-NgrokError([string]$Detail, [string]$LogPath) {
    if ($Detail -match 'ERR_NGROK_4018|authtoken') {
        return "ngrok chua duoc cau hinh authtoken. Chay 1 lan: ngrok config add-authtoken <TOKEN> (lay token tai https://dashboard.ngrok.com)."
    }
    if ($Detail -match 'ERR_NGROK_334|already online') {
        return "Ten mien ngrok dang duoc su dung boi mot phien ngrok khac. Hay tat phien cu hoac chay Mo-link-dien-thoai.cmd -Stop."
    }
    if ($Detail) {
        return "ngrok da dung: $Detail (xem $LogPath)"
    }
    return "ngrok da dung. Xem $LogPath"
}

try {
    try { $locked = $guard.WaitOne(0) } catch [Threading.AbandonedMutexException] { $locked = $true }
    if (-not $locked) { throw "Mot cua so khac dang cap nhat tunnel." }
    $running = $null
    $state = $null
    if (Test-Path -LiteralPath $statePath) {
        try {
            $state = Get-Content -LiteralPath $statePath -Raw | ConvertFrom-Json
            $candidate = Get-Process -Id $state.processId -ErrorAction SilentlyContinue
            if ($candidate -and $candidate.ProcessName -in @("ngrok", "cloudflared") -and
                $candidate.StartTime.ToUniversalTime().Ticks.ToString() -eq $state.started) {
                $running = $candidate
            }
        } catch {
            $state = $null
            $running = $null
        }
    }
    if ($Stop) {
        if ($running) { $running.Kill(); $running.WaitForExit() }
        if (Test-Path -LiteralPath $statePath) { Remove-Item -LiteralPath $statePath }
        if (-not $UrlOnly) { Write-Host "Da tat link Internet cua nha kinh." }
        return
    }
    $provider = if ($Cloudflare) { "cloudflare" } else { "ngrok" }
    $targetUrl = ""
    if ($provider -eq "ngrok") {
        $resolvedDomain = Resolve-NgrokDomain $Domain
        $targetUrl = "https://$resolvedDomain"
    }
    if ($running) {
        $currentProvider = if ($state.provider) { [string]$state.provider } else { "cloudflared" }
        if ($currentProvider -eq "cloudflared") { $currentProvider = "cloudflare" }
        $sameTarget = ($currentProvider -eq $provider) -and (($provider -eq "cloudflare") -or (-not $state.url) -or ($state.url -eq $targetUrl))
        if ($sameTarget -and $state.url) {
            Write-TunnelLinks $state.url $provider
            return
        }
        if (-not $sameTarget) {
            $running.Kill()
            $running.WaitForExit()
            Remove-Item -LiteralPath $statePath -ErrorAction SilentlyContinue
            $running = $null
            $state = $null
        }
    }
    if ($provider -eq "cloudflare" -and -not (Test-Path -LiteralPath $cloudflareBinary)) {
        throw "Can cai cloudflared.exe vao TH10\data."
    }
    $rootCert = Join-Path $th10 "broker\private\ca.crt"
    $python = Join-Path $th10 ".venv\Scripts\python.exe"
    if (-not (Test-Path -LiteralPath $python)) { $python = Join-Path (Split-Path -Parent $th10) "TH5\.venv\Scripts\python.exe" }
    if (-not (Test-Path -LiteralPath $python)) { $python = "python" }
    $probe = 'import ssl,sys,urllib.request; r=urllib.request.urlopen("https://127.0.0.1:8461/login.html",context=ssl.create_default_context(cafile=sys.argv[1]),timeout=4); sys.exit(0 if r.headers.get("X-TH10-Profile")=="greenhouse-mqtt" else 1)'
    # Pass the probe on stdin so Windows PowerShell 5.1 preserves Python string literals.
    $probe | & $python - $rootCert 2>$null
    if ($LASTEXITCODE -ne 0) { throw "Hay mo Mo-web-nha-kinh.cmd va doi web khoi dong xong truoc." }
    $logDir = Join-Path $th10 "logs"
    if (-not (Test-Path -LiteralPath $logDir)) { New-Item -ItemType Directory -Path $logDir | Out-Null }
    $stamp = Get-Date -Format "yyyyMMdd-HHmmss-fff"
    if ($provider -eq "ngrok") {
        $ngrokBinary = Find-NgrokBinary
        $ngrokLog = Join-Path $logDir "ngrok-$stamp.log"
        $stderr = Join-Path $logDir "ngrok-$stamp.err.log"
        $stdout = Join-Path $logDir "ngrok-$stamp.out.log"
        if (-not $running) {
            $running = Start-Process -FilePath $ngrokBinary -ArgumentList @(
                "http", "https://127.0.0.1:8461",
                "--url", $targetUrl,
                "--upstream-tls-verify",
                "--upstream-tls-verify-cas", ('"' + $rootCert + '"'),
                "--log", ('"' + $ngrokLog + '"'),
                "--log-format", "json",
                "--log-level", "info"
            ) -RedirectStandardError $stderr -RedirectStandardOutput $stdout -WindowStyle Hidden -PassThru
            $state = [pscustomobject]@{
                provider = "ngrok"
                processId = $running.Id
                started = $running.StartTime.ToUniversalTime().Ticks.ToString()
                log = $ngrokLog
                errLog = $stderr
                url = ""
            }
            $state | ConvertTo-Json | Set-Content -LiteralPath $statePath -Encoding UTF8
        }
        $deadline = (Get-Date).AddSeconds(30)
        $lastError = ""
        do {
            $rawLog = [string](Get-Content -LiteralPath $state.log -Raw -ErrorAction SilentlyContinue)
            if ($rawLog) {
                foreach ($line in ($rawLog -split "`r?`n")) {
                    $trimmed = $line.Trim()
                    if (-not $trimmed) { continue }
                    try {
                        $entry = $trimmed | ConvertFrom-Json
                        if ($entry.err) {
                            $lastError = [string]$entry.err
                        } elseif ($entry.lvl -in @("eror", "error", "crit") -and $entry.msg) {
                            $lastError = [string]$entry.msg
                        }
                        if ($entry.msg -eq "started tunnel" -or ($entry.url -eq $targetUrl -and -not $entry.err)) {
                            $state.url = $targetUrl
                            $state | ConvertTo-Json | Set-Content -LiteralPath $statePath -Encoding UTF8
                            Write-TunnelLinks $state.url "ngrok"
                            return
                        }
                    } catch {
                        if ($trimmed -match 'ERR_NGROK_\d+') { $lastError = $trimmed }
                    }
                }
            }
            if ($running.HasExited) {
                if (-not $lastError -and $state.errLog) {
                    $errText = [string](Get-Content -LiteralPath $state.errLog -Raw -ErrorAction SilentlyContinue)
                    if ($errText.Trim()) { $lastError = $errText.Trim() }
                }
                Remove-Item -LiteralPath $statePath -ErrorAction SilentlyContinue
                throw (Format-NgrokError $lastError $state.log)
            }
            Start-Sleep -Milliseconds 300
        } until ((Get-Date) -gt $deadline)
        if ($lastError) {
            throw (Format-NgrokError $lastError $state.log)
        }
        throw "ngrok dang ket noi qua lau. Mo lai de xem link hoac xem $($state.log)"
    }
    if (-not $running) {
        $stderr = Join-Path $logDir "cloudflare-$stamp.err.log"
        $stdout = Join-Path $logDir "cloudflare-$stamp.out.log"
        $running = Start-Process -FilePath $cloudflareBinary -ArgumentList @(
            "tunnel", "--no-autoupdate", "--protocol", "http2", "--edge-ip-version", "4", "--origin-ca-pool",
            ('"' + $rootCert + '"'), "--url", "https://127.0.0.1:8461"
        ) -RedirectStandardError $stderr -RedirectStandardOutput $stdout -WindowStyle Hidden -PassThru
        $state = [pscustomobject]@{
            provider = "cloudflare"
            processId = $running.Id
            started = $running.StartTime.ToUniversalTime().Ticks.ToString()
            log = $stderr
            url = ""
        }
        $state | ConvertTo-Json | Set-Content -LiteralPath $statePath -Encoding UTF8
    }
    $deadline = (Get-Date).AddSeconds(90)
    do {
        if ($running.HasExited) {
            Remove-Item -LiteralPath $statePath -ErrorAction SilentlyContinue
            throw "Cloudflare da dung. Xem $($state.log)"
        }
        $log = [string](Get-Content -LiteralPath $state.log -Raw -ErrorAction SilentlyContinue)
        $link = [regex]::Match($log, 'https://(?!api\.)[a-z0-9-]+\.trycloudflare\.com(?=\s|\||")')
        if ($link.Success -and $log -match 'Registered tunnel connection') {
            $state.url = $link.Value
            $state | ConvertTo-Json | Set-Content -LiteralPath $statePath -Encoding UTF8
            Write-TunnelLinks $state.url "cloudflare"
            return
        }
        Start-Sleep -Milliseconds 500
    } until ((Get-Date) -gt $deadline)
    throw "Cloudflare dang ket noi. Mo lai de xem link hoac xem $($state.log)"
} finally {
    if ($locked) { $guard.ReleaseMutex() }
    $guard.Dispose()
}
