param(
    [Parameter(Mandatory = $true)]
    [string] $DatabaseEnvFile,
    [string] $Python = '.venv/Scripts/python.exe'
)

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$privateEnv = (Resolve-Path -LiteralPath $DatabaseEnvFile).Path
$stage = Join-Path $root 'outputs/vercel-apbwas-cloud'
$image = 'apbwas-vercel-release'
$projectFile = Join-Path $stage '.vercel/project.json'
if (-not (Test-Path -LiteralPath $projectFile)) {
    throw 'Link outputs/vercel-apbwas-cloud to cap6/apbwas-nova-commerce before releasing.'
}
$project = Get-Content -LiteralPath $projectFile -Raw | ConvertFrom-Json
if ($project.projectId -ne 'prj_BAlwYMkYeZa4DIDmvQJaAAhs27Rd') {
    throw 'The staging directory is linked to a different Vercel project.'
}
Push-Location -LiteralPath $root
try {
    docker build -f Dockerfile.vercel -t $image .
    if ($LASTEXITCODE -ne 0) { throw 'Release image build failed.' }

    $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
    & $Python scripts/cloud_database.py backup --env-file $privateEnv --archive "backups/neon-$stamp.dump"
    if ($LASTEXITCODE -ne 0) { throw 'Cloud backup failed. Release stopped.' }
    & $Python scripts/cloud_database.py migrate --env-file $privateEnv --image $image
    if ($LASTEXITCODE -ne 0) { throw 'Cloud migration failed. Release stopped.' }

    New-Item -ItemType Directory -Force -Path $stage | Out-Null
    foreach ($name in @('package.json','package-lock.json','index.html','vite.config.ts','tsconfig.json',
                       'postcss.config.js','tailwind.config.js','Dockerfile.vercel','Dockerfile.vercel.dockerignore',
                       'vercel.json','.vercelignore')) {
        Copy-Item -LiteralPath (Join-Path $root $name) -Destination (Join-Path $stage $name) -Force
    }
    Copy-Item -LiteralPath (Join-Path $root 'src') -Destination $stage -Recurse -Force
    $backend = New-Item -ItemType Directory -Force -Path (Join-Path $stage 'backend')
    foreach ($name in @('Dockerfile','.dockerignore','requirements.lock','alembic.ini')) {
        Copy-Item -LiteralPath (Join-Path $root "backend/$name") -Destination $backend.FullName -Force
    }
    foreach ($name in @('app','migrations')) {
        Copy-Item -LiteralPath (Join-Path $root "backend/$name") -Destination $backend.FullName -Recurse -Force
    }
    $unsafe = Get-ChildItem -LiteralPath $stage -File -Force -Recurse |
        Where-Object { $_.Name -match '^\.env(?:\.|$)|\.(dump|pem|key|db)$' }
    if ($unsafe) { throw 'Private files exist in the deployment directory.' }
    $env:VERCEL_TELEMETRY_DISABLED = '1'
    npx --yes vercel@65.17.0 --cwd $stage deploy --prod --yes --scope cap6 --archive=tgz
    if ($LASTEXITCODE -ne 0) { throw 'Vercel deployment failed.' }
} finally {
    Pop-Location
}
