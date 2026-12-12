$ErrorActionPreference = 'Stop'
$target = $env:RELEASE_TARGET
$stage = $env:RELEASE_STAGE
$backup = $stage + '.previous'
$installed = $false
try {
    $parent = [Diagnostics.Process]::GetProcessById([int]$env:RELEASE_PID)
    if ($parent.MainModule.FileName -ne $target) { throw 'Application path changed' }
    $stream = [IO.File]::Open($stage, 'Open', 'Read', 'Read, Delete')
    try {
        $sha = [Security.Cryptography.SHA256]::Create()
        $digest = [BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-', '')
        if ($digest -ne $env:RELEASE_SHA) { throw 'Invalid SHA-256' }
        [Console]::WriteLine('READY')
        if ([Console]::ReadLine() -ne 'INSTALL') { return }
        if (!$parent.WaitForExit(45000)) { throw 'Application is still running' }
        $stream.Dispose()
        for ($i=0; $i -lt 100; $i++) {
            try {
                [IO.File]::Replace($stage, $target, $backup)
                $installed = $true
                break
            } catch [IO.IOException] {
                [Threading.Thread]::Sleep(150)
            }
        }
        if (!$installed) { throw 'File is in use' }
    } finally { $stream.Dispose() }
    $start = [Diagnostics.ProcessStartInfo]::new($target)
    $start.WorkingDirectory = [IO.Path]::GetDirectoryName($target)
    $start.UseShellExecute = $false
    $start.EnvironmentVariables['PYINSTALLER_RESET_ENVIRONMENT'] = '1'
    foreach ($k in 'RELEASE_PID','RELEASE_SHA','RELEASE_STAGE','RELEASE_TARGET') {
        $start.EnvironmentVariables.Remove($k)
    }
    try {
        $verify = [IO.File]::OpenRead($target)
        try {
            if ([BitConverter]::ToString($sha.ComputeHash($verify)).Replace('-', '') -ne $digest) { throw 'Invalid installed file' }
            [void][Diagnostics.Process]::Start($start)
        } finally { $verify.Dispose() }
    }
    catch {
        [IO.File]::Replace($backup, $target, $stage)
        [void][Diagnostics.Process]::Start($start)
        throw
    }
    try { [IO.File]::Delete($backup) } catch {}
} catch {
    if ($parent -and $parent.HasExited) {
        Add-Type -AssemblyName System.Windows.Forms
        [void][Windows.Forms.MessageBox]::Show($_.Exception.Message, 'Обновление не установлено')
    }
    exit 1
} finally {
    try { [IO.File]::Delete($stage) } catch {}
}
