# Read on standard input by install.cmd. Paths from cmd stay in the environment.
$ErrorActionPreference = 'Stop'
$env:USERPROFILE = $env:AGENTDFT_SETUP_PROFILE
function Install-Runtime($pin, $base, $wheels, $dry) {
    $target = Join-Path $base $pin.folder
    $python = Join-Path $target 'python\python.exe'
    $marker = 'agentdft-runtime.json'
    if (Test-Path -LiteralPath $target) {
        $saved = $null
        try { $saved = Get-Content -LiteralPath (Join-Path $target $marker) -Raw | ConvertFrom-Json } catch {}
        if ($saved.file -ne $pin.file -or $saved.sha256 -ne $pin.sha256 -or ![IO.File]::Exists($python)) {
            throw "The runtime at $target is incomplete or belongs to another installation. Move or delete it before installing."
        }
        Write-Host "Reuse the verified runtime at $target."
        return $python
    }
    $cache = Join-Path $base $pin.download_folder
    $archive = Join-Path $cache $pin.file
    $nonce = [guid]::NewGuid().ToString('N')
    $partial = Join-Path $cache "$nonce.partial"
    $stage = "$target.$nonce.partial"
    if ([IO.File]::Exists($archive) -and (Get-FileHash -LiteralPath $archive).Hash -eq $pin.sha256) {
        Write-Host "Reuse the verified archive at $archive."
    } else {
        if (!$dry) { [void][IO.Directory]::CreateDirectory($cache) }
        try {
            if ($wheels) {
                $source = Join-Path $wheels $pin.file
                Write-Host "Copy $source to $partial."
                if (!$dry) { [IO.File]::Copy($source, $partial) }
            } else {
                Write-Host "Download $($pin.url) to $partial."
                if (!$dry) {
                    & "$env:SystemRoot\System32\curl.exe" --fail --location --proto '=https' --tlsv1.2 --output $partial $pin.url
                    if ($LASTEXITCODE) { throw 'The download failed. Run the installer again to retry.' }
                }
            }
            Write-Host "Verify SHA-256 $($pin.sha256) and rename the download to $archive."
            if (!$dry) {
                if ((Get-FileHash -LiteralPath $partial).Hash -ne $pin.sha256) { throw "The checksum does not match for $($pin.file). Obtain a fresh copy." }
                Move-Item -LiteralPath $partial -Destination $archive -Force
            }
        } finally {
            if (!$dry -and [IO.File]::Exists($partial)) { [IO.File]::Delete($partial) }
        }
    }
    Write-Host "Unpack $archive into $stage."
    Write-Host "Write $stage\$marker and rename the folder to $target."
    if (!$dry) {
        [void](New-Item -ItemType Directory -Path $stage)
        & "$env:SystemRoot\System32\tar.exe" -xzf $archive -C $stage
        if ($LASTEXITCODE -or ![IO.File]::Exists((Join-Path $stage 'python\python.exe'))) {
            throw "Could not unpack the interpreter in $stage. Run the installer again to retry."
        }
        $record = @{file=$pin.file; sha256=$pin.sha256} | ConvertTo-Json
        [IO.File]::WriteAllText((Join-Path $stage $marker), $record)
        [IO.Directory]::Move($stage, $target)
    }
    return $python
}

try {
    $repo = [IO.Path]::GetFullPath($env:AGENTDFT_SETUP_ROOT)
    $base = if ($env:AGENTDFT_RUNTIME_DIR) { [IO.Path]::GetFullPath($env:AGENTDFT_RUNTIME_DIR) } else { Join-Path $env:USERPROFILE '.agentdft-runtime' }
    $runtime = Join-Path $repo 'bootstrap\runtime-windows-x64.json'
    $pin = Get-Content -LiteralPath $runtime -Raw | ConvertFrom-Json
    $lock = Join-Path $repo 'bootstrap\windows-x64.lock'
    $venv = Join-Path $repo '.venv'
    $wheels = $env:AGENTDFT_SETUP_FROM
    $dry = $env:AGENTDFT_SETUP_DRY
    $python = Install-Runtime $pin $base $wheels $dry
    $script = Join-Path $repo 'bootstrap\install.py'
    $options = @('-I', '-B', $script, '--runtime', $runtime, '--lock', $lock)
    if ($wheels) { $options += @('--from', $wheels) }
    if ($dry) { $options += '--dry-run' }
    if ($dry -and ![IO.File]::Exists($python)) {
        # On a fresh clone there is no Python to run the second half of this preview.
        $stage = Join-Path $repo ('.venv-' + [guid]::NewGuid().ToString('N') + '.partial')
        $locations = if ($wheels) { " --no-index --find-links `"$wheels`"" } else { '' }
        Write-Host "Run `"$python`" -I -B `"$script`" with the lock $lock."
        if (Test-Path -LiteralPath $venv) {
            $saved = $null
            try { $saved = Get-Content -LiteralPath "$venv\agentdft-env.json" -Raw | ConvertFrom-Json } catch {}
            if ($saved.runtime_sha256 -ne $pin.sha256 -or $saved.lock_sha256 -ne (Get-FileHash -LiteralPath $lock).Hash -or ![IO.File]::Exists("$venv\Scripts\python.exe")) {
                throw "The environment at $venv is incomplete or belongs to another installation. Move or delete it before installing."
            }
            Write-Host "Check imports with $venv\Scripts\python.exe and reuse $venv."
        } else {
            Write-Host "Create the environment with `"$python`" -m venv `"$stage`"."
            Write-Host "Run `"$stage\Scripts\python.exe`" -m pip install --no-deps --only-binary :all: --require-hashes -r `"$lock`"$locations."
            Write-Host "Check imports of rdkit, numpy and matplotlib and run `"$stage\Scripts\python.exe`" `"$repo\dft`" --help."
            Write-Host "Write $stage\agentdft-env.json and rename the folder to $venv."
        }
    } else {
        & $python @options
        if ($LASTEXITCODE) { exit $LASTEXITCODE }
    }
    Write-Host "Runtime interpreter: $python"
    Write-Host "Environment: $venv"
    Write-Host "From PowerShell, run & `"$repo\dft.cmd`" --help."
    Write-Host 'From the checkout, run .\dft.cmd site onboard, then .\dft.cmd agent configure. Use --help for their arguments.'
    exit 0
} catch {
    [Console]::Error.WriteLine($_.Exception.Message)
    exit 1
}

