$ErrorActionPreference = 'Stop'

$port = 9224
$profile = Join-Path $env:TEMP ("monorange-edge-fake-camera-" + [guid]::NewGuid().ToString("N"))
$edgePaths = @(
  "$env:ProgramFiles (x86)\Microsoft\Edge\Application\msedge.exe",
  "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe"
)
$edge = $edgePaths | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $edge) {
  throw "Edge not found"
}

$edgeArgs = @(
  "--headless=new",
  "--disable-gpu",
  "--no-first-run",
  "--remote-debugging-port=$port",
  "--user-data-dir=$profile",
  "--use-fake-device-for-media-stream",
  "--use-fake-ui-for-media-stream",
  "--autoplay-policy=no-user-gesture-required",
  "--window-size=390,844",
  "about:blank"
)

$proc = Start-Process -FilePath $edge -ArgumentList $edgeArgs -PassThru -WindowStyle Hidden
try {
  Start-Sleep -Seconds 3
  $env:CDP_PORT = "$port"
  $env:TEST_URL = "https://frontend-azure-beta-85.vercel.app/?v=browser-local-v1"
  node (Join-Path $PSScriptRoot "check-public-browser-local.mjs")
  if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
  }
}
finally {
  Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
}
