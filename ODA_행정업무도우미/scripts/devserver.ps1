# 웹 앱 서버 관리 — Claude Code · Codex 어느 쪽에서든 같은 방법으로 쓴다.
#   powershell -NoProfile -File scripts/devserver.ps1 status    # 떠 있는지 · 코드가 서버보다 새로운지
#   powershell -NoProfile -File scripts/devserver.ps1 start
#   powershell -NoProfile -File scripts/devserver.ps1 stop
#   powershell -NoProfile -File scripts/devserver.ps1 restart   # 코드를 고친 뒤. 진행 중 작업이 있으면 거절(-Force 로 강제)
param([string]$cmd = "status", [switch]$Force)
$root = Split-Path -Parent $PSScriptRoot
$port = 5174
function Get-Listener { Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1 }
function Show-Status {
  $l = Get-Listener
  if (-not $l) { Write-Output "서버 꺼져 있음 (포트 $port)"; return }
  Write-Output "서버 켜져 있음: pid $($l.OwningProcess) · http://127.0.0.1:$port"
  try {
    $h = Invoke-RestMethod "http://127.0.0.1:$port/api/health" -TimeoutSec 5
    Write-Output "시작 $($h.started) · 진행 중 작업 $($h.running_jobs)건"
    foreach ($j in $h.jobs) { Write-Output "  - $($j.kind) $($j.target) ($($j.mode) 모드, $($j.status), 예상 $([math]::Round($j.est_sec/60))분)" }
    if ($h.running_jobs -gt 0) { Write-Output "※ 웹 앱이 토큰을 쓰는 중 — 다른 도구는 무거운 작업을 미루세요." }
    if ($h.stale.Count -gt 0) { Write-Output "코드가 서버 시작 뒤에 바뀜 → restart 필요: $($h.stale -join ', ')" } else { Write-Output "코드 최신 상태" }
  } catch { Write-Output "/api/health 응답 없음(이전 버전 서버일 수 있음 → restart)" }
}
function Stop-Server {
  $l = Get-Listener
  if ($l) {
    try { $h = Invoke-RestMethod "http://127.0.0.1:$port/api/health" -TimeoutSec 5
      if ($h.running_jobs -gt 0 -and -not $Force) { Write-Output "진행 중인 작업 $($h.running_jobs)건이 있어 종료하지 않습니다(중단하면 쓴 토큰이 낭비됨). 끝난 뒤에 하거나 -Force 를 붙이세요."; return $false }
    } catch {}
    Stop-Process -Id $l.OwningProcess -Force; Start-Sleep -Seconds 1; Write-Output "서버 종료"
  } else { Write-Output "이미 꺼져 있음" }
  return $true
}
function Start-Server {
  if (Get-Listener) { Write-Output "이미 켜져 있음"; return }
  $py = (Get-Command py -ErrorAction Stop).Source
  Start-Process -FilePath $py -ArgumentList @("-I", "webapp\app.py") -WorkingDirectory $root -WindowStyle Hidden `
    -RedirectStandardOutput (Join-Path $root "jobs\server.log") -RedirectStandardError (Join-Path $root "jobs\server.err.log")
  Start-Sleep -Seconds 3; Show-Status
}
switch ($cmd) { "status" { Show-Status } "start" { Start-Server } "stop" { [void](Stop-Server) } "restart" { if (Stop-Server | Select-Object -Last 1) { Start-Server } } default { Write-Output "사용: status | start | stop | restart" } }
