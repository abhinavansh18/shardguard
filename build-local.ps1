$ErrorActionPreference = 'Stop'
$localRust = Join-Path $PSScriptRoot '.rust/rustup/toolchains/stable-x86_64-pc-windows-gnu/bin/rustc.exe'
$output = Join-Path $PSScriptRoot 'target'
New-Item -ItemType Directory -Path $output -Force | Out-Null
$options = @('--edition', '2021', '-O', (Join-Path $PSScriptRoot 'footers.rs'), '-o', (Join-Path $output 'footers.exe'))
if (Test-Path -LiteralPath $localRust) {
    & $localRust -C linker=rust-lld -C link-self-contained=yes @options
} else {
    & rustc @options
}
if ($LASTEXITCODE -ne 0) { throw 'Rust helper build failed' }
