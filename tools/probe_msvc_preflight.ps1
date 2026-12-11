# Read-only Windows prerequisite probe; not production installer code.
param([switch]$SelfTest)
$ErrorActionPreference = 'Stop'
$minimum = [version]'14.51.36247.0'
$required = @('msvcp140.dll','msvcp140_1.dll','msvcp140_2.dll','vcruntime140.dll','vcruntime140_1.dll')

function Get-Decision($registration, $files) {
    if ($null -eq $registration -or $registration.Installed -ne 1 -or
        $null -eq $registration.Version -or $registration.Version -lt $minimum) {
        return 'registry_missing_or_old'
    }
    foreach ($name in $required) {
        $item = $files[$name]
        if ($null -eq $item -or $item.Architecture -ne 0x8664 -or
            $null -eq $item.Version -or $item.Version -lt $minimum -or
            -not $item.ValidMicrosoftSignature) {
            return 'files_missing_or_invalid'
        }
    }
    return 'ready'
}
function New-TestFiles {
    $items = @{}
    foreach ($name in $required) {
        $items[$name] = @{ Architecture = 0x8664; Version = $minimum; ValidMicrosoftSignature = $true }
    }
    return $items
}
if ($SelfTest) {
    $reg = @{ Installed = 1; Version = $minimum }
    $tests = 0
    function Assert-Decision($registry, $files, $expected) {
        $actual = Get-Decision $registry $files
        if ($actual -ne $expected) { throw "Expected $expected, got $actual" }
        $script:tests++
    }
    Assert-Decision $reg (New-TestFiles) 'ready'
    Assert-Decision @{Installed=1; Version=[version]'14.52.37029.0'} (New-TestFiles) 'ready'
    Assert-Decision $null (New-TestFiles) 'registry_missing_or_old'
    Assert-Decision @{Installed=0; Version=$minimum} (New-TestFiles) 'registry_missing_or_old'
    Assert-Decision @{Installed=1; Version=[version]'14.50.0.0'} (New-TestFiles) 'registry_missing_or_old'
    Assert-Decision @{Installed=1; Version=$null} (New-TestFiles) 'registry_missing_or_old'
    foreach ($name in $required) {
        $f = New-TestFiles; $f.Remove($name)
        Assert-Decision $reg $f 'files_missing_or_invalid'
        $f = New-TestFiles; $f[$name].Architecture = 0x14c
        Assert-Decision $reg $f 'files_missing_or_invalid'
        $f = New-TestFiles; $f[$name].Version = [version]'14.50.0.0'
        Assert-Decision $reg $f 'files_missing_or_invalid'
        $f = New-TestFiles; $f[$name].ValidMicrosoftSignature = $false
        Assert-Decision $reg $f 'files_missing_or_invalid'
    }
    Write-Host "PASS: $tests synthetic prerequisite decisions"
    exit 0
}
if (-not [Environment]::Is64BitProcess -or
    [System.Runtime.InteropServices.RuntimeInformation]::OSArchitecture.ToString() -ne 'X64') {
    throw 'Expected native Windows x64 process'
}
$base = [Microsoft.Win32.RegistryKey]::OpenBaseKey(
    [Microsoft.Win32.RegistryHive]::LocalMachine, [Microsoft.Win32.RegistryView]::Registry64)
$registration = $null
try {
    $key = $base.OpenSubKey('SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64')
    if ($null -ne $key) {
        try {
            $version = $null
            $raw = $key.GetValue('Version')
            if ($raw -is [string] -and $raw -match '^v?(\d+\.\d+\.\d+\.\d+)$') {
                $version = [version]$Matches[1]
            }
            $registration = @{ Installed = $key.GetValue('Installed'); Version = $version }
            Write-Host "Registry x64 Installed=$($registration.Installed) Version=$version"
        } finally { $key.Dispose() }
    }
} finally { $base.Dispose() }
$files = @{}
foreach ($name in $required) {
    $path = Join-Path ([Environment]::SystemDirectory) $name
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { continue }
    $file = Get-Item -LiteralPath $path
    if ($file.Attributes -band [IO.FileAttributes]::ReparsePoint) { continue }
    $stream = [IO.File]::OpenRead($path)
    $reader = [IO.BinaryReader]::new($stream)
    try {
        if ($reader.ReadUInt16() -ne 0x5a4d -or $stream.Length -lt 64) { throw "Invalid PE: $name" }
        $stream.Position = 60
        $offset = $reader.ReadUInt32()
        if ($offset -gt ($stream.Length - 6)) { throw "Invalid PE offset: $name" }
        $stream.Position = $offset
        if ($reader.ReadUInt32() -ne 0x4550) { throw "Invalid PE signature: $name" }
        $arch = $reader.ReadUInt16()
    } finally { $reader.Dispose() }
    $v = $file.VersionInfo
    $version = [version]::new($v.FileMajorPart,$v.FileMinorPart,$v.FileBuildPart,$v.FilePrivatePart)
    $signature = Get-AuthenticodeSignature -LiteralPath $path
    $valid = $signature.Status -eq 'Valid' -and
             $signature.SignerCertificate.Subject -match '(?:^|,\s*)O=Microsoft Corporation(?:,|$)'
    $files[$name] = @{Architecture=$arch; Version=$version; ValidMicrosoftSignature=$valid}
    Write-Host "$name machine=$arch version=$version MicrosoftSignature=$valid"
}
$result = Get-Decision $registration $files
Write-Host "Prerequisite: $result"
if ($result -ne 'ready') { exit 1 }
Write-Host 'PASS: existing native x64 central runtime verified; no runtime installation.'
