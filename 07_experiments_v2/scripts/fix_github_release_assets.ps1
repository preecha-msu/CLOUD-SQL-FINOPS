$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$V2  = "E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2"
$Ana = "$V2\08_analysis_and_manuscript_v2"
Set-Location $V2

# 1. Read GitHub token from Git Credential Manager
$CredLines = "protocol=https`nhost=github.com`n`n" | git credential fill
$PassLine  = ($CredLines | Where-Object { $_ -like "password=*" } | Select-Object -First 1)
if (-not $PassLine) { throw "Could not retrieve GitHub token from git credential fill." }
$Tok = $PassLine.Substring(9).Trim()

$Headers = @{
    "Authorization"        = "Bearer $Tok"
    "Accept"               = "application/vnd.github+json"
    "X-GitHub-Api-Version" = "2022-11-28"
}
$ApiBase = "https://api.github.com/repos/preecha-msu/PLSQL-FINOPS"

# 2. Update GitHub About description (4,872 verified runs)
$AboutBody = @{
    description = "PLSQL-FINOPS v2.0: 4,872-Run Empirical Cost-Performance and Cross-Architecture Cloud FinOps Benchmark of 5 Open-Source DB Engines up to 100M Rows Across On-Premise NVMe and Google Cloud (Intel N2 and AMD N2D)"
} | ConvertTo-Json -Compress
Invoke-RestMethod -Method Patch -Uri $ApiBase -Headers $Headers -UserAgent "PLSQL-FINOPS-V2" -ContentType "application/json; charset=utf-8" -Body $AboutBody | Out-Null
Write-Host "=== [1/4] Updated GitHub About Description (4,872 Runs) ===" -ForegroundColor Cyan

# 3. Locate Release v2.0.0-ieee-tcc and update release title/notes
$AllRels = Invoke-RestMethod -Method Get -Uri "$ApiBase/releases" -Headers $Headers -UserAgent "PLSQL-FINOPS-V2"
$Rel = $AllRels | Where-Object { $_.tag_name -eq "v2.0.0-ieee-tcc" } | Select-Object -First 1
if (-not $Rel) { $Rel = $AllRels | Select-Object -First 1 }
if (-not $Rel -or -not $Rel.id) { throw "No GitHub Release found on repository." }

$RelId = $Rel.id.ToString().Trim()
Write-Host "=== [2/4] Updating Release ID=$RelId (Tag=$($Rel.tag_name)) ===" -ForegroundColor Cyan

$RelNotes = @(
    "## PLSQL-FINOPS v2.0.0 - Reproducible 4,872-Run Empirical Benchmark & Disjoint Cloud FinOps Artifact",
    "",
    "Complete **4,872-run** empirical dataset (17 raw telemetry CSVs verified via SHA-256), Docker `@sha256` parity configs, Terraform GCE IaC, statistical synthesis scripts (directional Wilcoxon, stratified van Elteren, mixed-effects, and zero-double-count disjoint FinOps sensitivity), and compiled 9-page manuscript:",
    "- **5 Open-Source Engines:** PostgreSQL 17.12, MySQL 8.4.9, MariaDB 12.3 (`ORACLE` mode), ClickHouse 24.8, and DuckDB 2.0",
    "- **Scale & Environments:** Up to **100,000,000 rows** on both **On-Premise PCIe Gen4 NVMe** (`i5-13420H`, `WSL2 6.18.33.2`) and **Google Compute Engine** (`n2-standard-8` Intel & `n2d-standard-8` AMD with `500 GB pd-ssd`), plus **60M-row TPC-H SF=10**, **4/8/16 GiB hard-cgroup sensitivity**, and **WAL/redo kernel diagnostics**."
) -join "`n"

$RelPatch = @{
    name = "PLSQL-FINOPS v2.0.0 - 4,872-Run 5-Engine On-Premise and Google Cloud Benchmark"
    body = $RelNotes
} | ConvertTo-Json -Compress
Invoke-RestMethod -Method Patch -Uri "$ApiBase/releases/$RelId" -Headers $Headers -UserAgent "PLSQL-FINOPS-V2" -ContentType "application/json; charset=utf-8" -Body $RelPatch | Out-Null

# 4. Clean stale assets and upload all 4 verified deliverables
Write-Host "=== [3/4] Uploading 4 Verified Deliverables to uploads.github.com ===" -ForegroundColor Cyan
$RelFresh = Invoke-RestMethod -Method Get -Uri "$ApiBase/releases/$RelId" -Headers $Headers -UserAgent "PLSQL-FINOPS-V2"
foreach ($old in $RelFresh.assets) {
    Invoke-RestMethod -Method Delete -Uri "$ApiBase/releases/assets/$($old.id)" -Headers $Headers -UserAgent "PLSQL-FINOPS-V2" | Out-Null
}

$Assets = @(
    @{ Path = "$V2\PLSQL-FINOPS-V2-IEEE-TCC-Manuscript.pdf";           Name = "PLSQL-FINOPS-V2-IEEE-TCC-Manuscript.pdf";     Mime = "application/pdf" },
    @{ Path = "$Ana\PLSQL_FINOPS_V2_IEEE_TCC_Submission.zip";          Name = "PLSQL_FINOPS_V2_IEEE_TCC_Submission.zip";     Mime = "application/zip" },
    @{ Path = "$V2\SHA256-Manifest.txt";                               Name = "SHA256-Manifest.txt";                         Mime = "text/plain" },
    @{ Path = "$Ana\MASTER_4872_SHA256_MANIFEST.json";                 Name = "MASTER_4872_SHA256_MANIFEST.json";            Mime = "application/json" }
)

foreach ($a in $Assets) {
    if (-not (Test-Path -LiteralPath $a.Path)) { throw "Missing file: $($a.Path)" }
    $EscName = [System.Uri]::EscapeDataString($a.Name)
    $FullUrl = "https://uploads.github.com/repos/preecha-msu/PLSQL-FINOPS/releases/$RelId/assets?name=$EscName"
    $Res     = Invoke-RestMethod -Method Post -Uri $FullUrl -Headers $Headers -UserAgent "PLSQL-FINOPS-V2" -ContentType $a.Mime -InFile $a.Path
    Write-Host ("  [OK] {0,-44} | {1,9:N0} bytes | state={2}" -f $Res.name, $Res.size, $Res.state) -ForegroundColor Green
}

# 5. Verify live assets on GitHub Release
Write-Host "`n=== [4/4] VERIFIED LIVE GITHUB RELEASE ASSETS ===" -ForegroundColor Cyan
$Verify = Invoke-RestMethod -Method Get -Uri "$ApiBase/releases/$RelId" -Headers $Headers -UserAgent "PLSQL-FINOPS-V2"
$Verify.assets | Select-Object name, size, state, updated_at | Format-Table -AutoSize