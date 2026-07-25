$ErrorActionPreference = "Stop"

$root = (Resolve-Path ".").Path
$staging = Join-Path $root "_submission_build"
$zipPath = Join-Path $root "MonoRangeAI_submission_2026-07-25.zip"

if (Test-Path $staging) {
  $resolvedStaging = (Resolve-Path $staging).Path
  if (-not $resolvedStaging.StartsWith($root, [System.StringComparison]::OrdinalIgnoreCase)) {
    throw "Refusing to delete staging path outside workspace: $resolvedStaging"
  }
  Remove-Item -LiteralPath $resolvedStaging -Recurse -Force
}

if (Test-Path $zipPath) {
  $resolvedZip = (Resolve-Path $zipPath).Path
  if (-not $resolvedZip.StartsWith($root, [System.StringComparison]::OrdinalIgnoreCase)) {
    throw "Refusing to replace zip outside workspace: $resolvedZip"
  }
  Remove-Item -LiteralPath $resolvedZip -Force
}

$packageRoot = Join-Path $staging "MonoRangeAI"
New-Item -ItemType Directory -Force -Path $packageRoot | Out-Null

$excludeDirs = @(
  "\frontend\node_modules\",
  "\frontend\dist\",
  "\frontend\.vercel\",
  "\frontend\.vite\",
  "\backend\.pytest_cache\",
  "\backend\.ruff_cache\",
  "\__pycache__\",
  "\.git\",
  "\_submission_build\"
)

$excludeFiles = @(
  "MonoRangeAI_submission_2026-07-25.zip"
)

Get-ChildItem -LiteralPath $root -Recurse -File -Force | ForEach-Object {
  $full = $_.FullName
  $relative = $full.Substring($root.Length).TrimStart("\")
  $relativeWithSlashes = "\" + ($relative -replace "/", "\")

  if ($excludeFiles -contains $_.Name) {
    return
  }

  foreach ($dir in $excludeDirs) {
    if ($relativeWithSlashes.IndexOf($dir, [System.StringComparison]::OrdinalIgnoreCase) -ge 0) {
      return
    }
  }

  if ($relative -like "backend\data\*" -and $_.Name -ne ".gitkeep") {
    return
  }

  $target = Join-Path $packageRoot $relative
  New-Item -ItemType Directory -Force -Path (Split-Path $target -Parent) | Out-Null
  Copy-Item -LiteralPath $full -Destination $target -Force
}

Compress-Archive -LiteralPath $packageRoot -DestinationPath $zipPath -CompressionLevel Optimal

$zip = Get-Item -LiteralPath $zipPath
$fileCount = (Get-ChildItem -LiteralPath $packageRoot -Recurse -File -Force).Count
if (Test-Path $staging) {
  $resolvedStaging = (Resolve-Path $staging).Path
  if (-not $resolvedStaging.StartsWith($root, [System.StringComparison]::OrdinalIgnoreCase)) {
    throw "Refusing to delete staging path outside workspace: $resolvedStaging"
  }
  Remove-Item -LiteralPath $resolvedStaging -Recurse -Force
}
[pscustomobject]@{
  ZipPath = $zip.FullName
  SizeMB = [math]::Round($zip.Length / 1MB, 2)
  FileCount = $fileCount
  StagingCleaned = -not (Test-Path $staging)
}
