# Veröffentlicht die Upload-Website auf Google Cloud Run (Region Frankfurt).
#   powershell -ExecutionPolicy Bypass -File cloud\deploy.ps1 -Project MEIN-PROJEKT
# Legt beim ersten Mal einen privaten Bucket an (Daten werden nach 1 Tag automatisch gelöscht)
# und einen Betreiber-Schlüssel (cloud\betreiber-schluessel.txt). Erneut ausführen = Update.
param(
  [Parameter(Mandatory = $true)][string]$Project,
  [string]$Region = "europe-west3",
  [string]$Service = "plotlet-upload",
  [string]$EventName = "KI-Con 2026",
  [int]$RetentionHours = 24
)
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $here

function Run($cmd) { Write-Host "> $cmd" -ForegroundColor DarkGray; Invoke-Expression $cmd; if ($LASTEXITCODE) { throw "Fehlgeschlagen: $cmd" } }

# Betreiber-Schlüssel und Bucket-Name einmal erzeugen und merken
$tokFile = Join-Path $here "betreiber-schluessel.txt"
if (-not (Test-Path $tokFile)) {
  $bytes = New-Object byte[] 18; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
  [Convert]::ToBase64String($bytes).Replace("+", "-").Replace("/", "_").TrimEnd("=") | Out-File -Encoding ascii -NoNewline $tokFile
}
$token = (Get-Content $tokFile -Raw).Trim()
$bucketFile = Join-Path $here "bucket.txt"
if (-not (Test-Path $bucketFile)) {
  "plotlet-uploads-" + (-join ((97..122) + (48..57) | Get-Random -Count 8 | ForEach-Object { [char]$_ })) | Out-File -Encoding ascii -NoNewline $bucketFile
}
$bucket = (Get-Content $bucketFile -Raw).Trim()

Write-Host "Projekt: $Project · Region: $Region · Dienst: $Service · Bucket: $bucket" -ForegroundColor Cyan

Run "gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com storage.googleapis.com --project $Project"

# Privater Bucket: Fotos, Zeichnungen und Einträge nach 1 Tag automatisch löschen; anonyme Bewertungen bleiben
$exists = $true
try { gcloud storage buckets describe "gs://$bucket" --project $Project --format="value(name)" 2>$null | Out-Null; if ($LASTEXITCODE) { $exists = $false } } catch { $exists = $false }
if (-not $exists) {
  Run "gcloud storage buckets create gs://$bucket --project $Project --location $Region --uniform-bucket-level-access --public-access-prevention"
}
$lc = Join-Path $env:TEMP "plotlet-lifecycle.json"
'{"rule":[{"action":{"type":"Delete"},"condition":{"age":1,"matchesPrefix":["images/","thumbs/","items/","drawings/"]}}]}' | Out-File -Encoding ascii $lc
Run "gcloud storage buckets update gs://$bucket --lifecycle-file=`"$lc`" --project $Project"

# Bereitstellen (Cloud Build baut das Dockerfile). Eine Instanz reicht für einen Stand und hält die Nummern eindeutig.
$envs = "^##^OPERATOR_TOKEN=$token##BUCKET=$bucket##EVENT_NAME=$EventName##RETENTION_HOURS=$RetentionHours"
Run "gcloud run deploy $Service --source . --project $Project --region $Region --allow-unauthenticated --max-instances 1 --concurrency 60 --memory 512Mi --cpu 1 --set-env-vars `"$envs`" --quiet"

$url = (gcloud run services describe $Service --project $Project --region $Region --format="value(status.url)").Trim()
Write-Host ""
Write-Host "Fertig!" -ForegroundColor Green
Write-Host "  Website (für den QR-Code):   $url"
Write-Host "  Betreiber-Schlüssel:          $token   (steht auch in cloud\betreiber-schluessel.txt)"
Write-Host "Beides im Laptop unter KI -> Handy-Uploads eintragen."
