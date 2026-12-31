# SPDX-License-Identifier: Apache-2.0
# Copyright 2025-2026 fiyo (Jack Ge) <sdfiyon@gmail.com>
# Author: fiyo (Jack Ge) - https://github.com/fiyo/DBCheck
#
# SPDX-License-Identifier: Apache-2.0
# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# Author: sec.hn.cn  (X.U zx) - https://github.com/zhongxinxuhk/DBCheck
#
# RaccoonX remote host collector for Windows targets.
#
# The whole file is piped to stdin by the center host over an existing SSH
# session; no file is written on the target and no extra dependency is needed
# (PowerShell 3+ / CIM / Get-Process ship with Windows).
#
# Launcher used by modules/pro/metrics_collector.py:
#   powershell.exe or pwsh.exe -NoLogo -NoProfile -NonInteractive -EncodedCommand <launcher>
#
# Optional config is injected by the center host as a single extra first line:
#   $RxConfigB64 = '<base64 of a UTF-8 JSON object>'
# Supported keys: service_patterns (array of -like wildcards), sample_ms.
#
# Output: exactly ONE line of compact JSON on stdout. Diagnostics go to stderr.
# Requires PowerShell 3.0+ ([ordered] hashtables). Windows Server 2012+ ships it.
# NOTE: keep this file pure ASCII. Windows PowerShell 5.1 reads piped script
# text using the console ANSI codepage, so non-ASCII source would be mangled.

$ErrorActionPreference = 'SilentlyContinue'
$ProgressPreference = 'SilentlyContinue'
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}
try { $OutputEncoding = [Text.Encoding]::UTF8 } catch {}

# Probe once. Repeating a denied WMI request for each metric can exhaust
# the SSH deadline before even a basic memory sample reaches the client.
$osObj = $null
$hasCim = [bool](Get-Command Get-CimInstance -ErrorAction SilentlyContinue)
try {
    if ($hasCim) {
        $osObj = Get-CimInstance -ClassName Win32_OperatingSystem -OperationTimeoutSec 2 -ErrorAction Stop
    } else {
        $osObj = Get-WmiObject -Class Win32_OperatingSystem -ErrorAction Stop
    }
} catch {}

function Get-WmiObj([string]$class, [string]$filter = '', [string]$onError = 'SilentlyContinue') {
    if (-not $osObj) { return }
    $argsMap = @{ErrorAction=$onError}
    if ($filter) { $argsMap.Filter = $filter }
    if ($hasCim) {
        return Get-CimInstance -ClassName $class -OperationTimeoutSec 2 @argsMap
    }
    return Get-WmiObject -Class $class @argsMap
}

# -- Config ----------------------------------------------------------------
$patterns = @()
$sampleMs = 900
$explicitCfg = $false
try {
    if ($RxConfigB64) {
        $cfgJson = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($RxConfigB64))
        $cfg = ConvertFrom-Json -InputObject $cfgJson
        if ($cfg.service_patterns) { $patterns = @($cfg.service_patterns) }
        if ($cfg.sample_ms) { $sampleMs = [int]$cfg.sample_ms }
        if ($cfg.explicit) { $explicitCfg = [bool]$cfg.explicit }
    }
} catch { $patterns = @() }
if ($sampleMs -lt 200) { $sampleMs = 200 }
if ($sampleMs -gt 3000) { $sampleMs = 3000 }

# Default: database-related Windows services. Users can override with an
# explicit list on the datasource form (comma separated, * wildcard allowed).
if ($patterns.Count -eq 0) {
    $patterns = @(
        'MSSQLSERVER', 'MSSQL$*', 'SQLSERVERAGENT', 'SQLAgent$*',
        'OracleService*', 'OracleOraDb*TNSListener*', 'Oracle*Listener*',
        'DmService*', 'DmAPService*', 'Dm*Watcher*',
        'MySQL*', 'MariaDB*', 'PostgreSQL*', 'postgresql*',
        'Kingbase*', 'highgo*', 'hgdb*', 'IvorySQL*', 'UXDB*', 'vastbase*',
        'MongoDB*', 'mongod*', 'Redis*',
        'OceanBase*', 'observer*', 'GBase*', 'ClickHouse*'
    )
}

function Test-ServicePattern([string]$name, $pats) {
    foreach ($p in $pats) {
        if ($name -like $p) { return $true }
    }
    return $false
}

# CPU time snapshots keyed by PID. TotalProcessorTime is a cumulative counter,
# so a two-sample delta / wall time gives a per-core CPU percentage. This is
# locale independent (unlike Get-Counter, whose paths are localized on zh-CN).
function Get-CpuTimeMap {
    $m = @{}
    foreach ($p in (Get-Process)) {
        try { $m[[int]$p.Id] = [double]$p.TotalProcessorTime.TotalSeconds } catch {}
    }
    return $m
}

function Get-ProcInfoMap {
    $m = @{}
    foreach ($p in (Get-Process)) {
        try {
            $m[[int]$p.Id] = @{
                mem  = [double]$p.WorkingSet64
                name = [string]$p.ProcessName
            }
        } catch {}
    }
    return $m
}

# -- Whole machine (same field names as remote_host_shell.sh) ---------------
$cpuCount = 0
try { $cpuCount = [int][Environment]::ProcessorCount } catch {}
$cpuModel = 'unknown'
try {
    $cpuObj = Get-WmiObj 'Win32_Processor' | Select-Object -First 1
    if ($cpuObj -and $cpuObj.Name) { $cpuModel = [string]$cpuObj.Name }
} catch {}

$cpuPct = $null
try {
    $perfCpu = Get-WmiObj 'Win32_PerfFormattedData_PerfOS_Processor' "Name='_Total'"
    if ($null -ne $perfCpu.PercentProcessorTime) { $cpuPct = [double]$perfCpu.PercentProcessorTime }
} catch {}
if ($null -eq $cpuPct) {
    try {
        $avg = Get-WmiObj 'Win32_Processor' | Where-Object { $null -ne $_.LoadPercentage } | Measure-Object -Property LoadPercentage -Average
        if ($null -ne $avg.Average) { $cpuPct = [double]$avg.Average }
    } catch {}
}

$memTotalB = 0.0; $memAvailB = 0.0; $memUsedB = 0.0; $memPct = 0.0
try {
    if ($osObj.TotalVisibleMemorySize -gt 0 -and $null -ne $osObj.FreePhysicalMemory) {
        $memTotalB = [double]$osObj.TotalVisibleMemorySize * 1024
        $memAvailB = [double]$osObj.FreePhysicalMemory * 1024
    } else {
        Add-Type -AssemblyName Microsoft.VisualBasic
        $machine = New-Object Microsoft.VisualBasic.Devices.ComputerInfo
        $memTotalB = [double]$machine.TotalPhysicalMemory
        $memAvailB = [double]$machine.AvailablePhysicalMemory
    }
    $memUsedB = $memTotalB - $memAvailB
    if ($memUsedB -lt 0) { $memUsedB = 0 }
    if ($memTotalB -gt 0) { $memPct = $memUsedB / $memTotalB * 100.0 }
} catch {}

$swapTotalB = 0.0; $swapUsedB = 0.0; $swapPct = 0.0
try {
    $pageFiles = $null
    if ($osObj) {
        $pageFiles = @(Get-WmiObj 'Win32_PageFileUsage' -onError Stop)
    }
    foreach ($pf in $pageFiles) {
        $swapTotalB += [double]$pf.AllocatedBaseSize * 1048576
        $swapUsedB += [double]$pf.CurrentUsage * 1048576
    }
    if ($swapTotalB -gt 0) { $swapPct = $swapUsedB / $swapTotalB * 100.0 }
} catch {}

$diskReadBytes = 0.0; $diskWriteBytes = 0.0
$diskReadCount = 0.0; $diskWriteCount = 0.0
$diskReadMs = 0.0; $diskWriteMs = 0.0
$pd = $null
try {
    $pd = Get-WmiObj 'Win32_PerfRawData_PerfDisk_PhysicalDisk' "Name='_Total'"
    if ($pd) {
        $diskReadBytes = [double]$pd.DiskReadBytesPerSec
        $diskWriteBytes = [double]$pd.DiskWriteBytesPerSec
        $diskReadCount = [double]$pd.DiskReadsPerSec
        $diskWriteCount = [double]$pd.DiskWritesPerSec
        # PerfRawData time counters are cumulative 100ns ticks -> milliseconds
        $diskReadMs = [double]$pd.PercentDiskReadTime / 10000
        $diskWriteMs = [double]$pd.PercentDiskWriteTime / 10000
    }
} catch {}

# Fixed local volumes only. Never enumerate files or wait on network shares.
$volumes = @()
try {
    foreach ($drive in [IO.DriveInfo]::GetDrives()) {
        try {
            if ($drive.DriveType -ne 'Fixed' -or -not $drive.IsReady) { continue }
            $size = $drive.TotalSize
            $free = $drive.TotalFreeSpace
            if ($size -gt 0 -and $free -ge 0 -and $free -le $size) {
                $volumes += [ordered]@{
                    drive = $drive.Name.Substring(0,2)
                    total_bytes = $size
                    free_bytes = $free
                    used_pct = [math]::Round(100.0 * ($size - $free) / $size, 1)
                }
            }
        } catch {}
    }
} catch {}

# Read local Windows counters without WMI. Restricted PowerShell policies
# may disallow Add-Type; keep independent .NET / CIM readings in that case.
$native = $false
$needIo = $null -eq $pd.DiskReadBytesPerSec -or $null -eq $pd.DiskWriteBytesPerSec
if ($null -eq $cpuPct -or $memTotalB -le 0 -or $needIo -or $null -eq $pageFiles) {
    try {
        if (-not ('DBPulseHostCounters' -as [type])) {
            Add-Type -ErrorAction Stop -TypeDefinition @'
using System;
using System.Runtime.InteropServices;

public sealed class DBPulseHostCounters : IDisposable {
    [DllImport("kernel32.dll")]
    static extern bool GetSystemTimes(out long idle, out long kernel, out long user);
    [DllImport("kernel32.dll")]
    static extern ushort GetActiveProcessorGroupCount();
    [StructLayout(LayoutKind.Sequential)]
    struct Memory {
        public uint length, load;
        public ulong total, free, page, freePage, address, freeAddress, extended;
    }
    [DllImport("kernel32.dll")]
    static extern bool GlobalMemoryStatusEx(ref Memory m);
    public static ulong[] PhysicalMemory() {
        Memory m = new Memory();
        m.length = (uint)Marshal.SizeOf(typeof(Memory));
        if (!GlobalMemoryStatusEx(ref m) || m.total == 0 || m.free > m.total) return null;
        return new ulong[]{m.total, m.free};
    }
    public static long[] CpuTimes() {
        long idle, kernel, user;
        // GetSystemTimes covers only one group on large systems.
        if (GetActiveProcessorGroupCount() != 1 || !GetSystemTimes(out idle, out kernel, out user)) return null;
        return new long[]{idle, kernel + user};
    }

    [StructLayout(LayoutKind.Sequential)]
    struct Value { public uint status; public double number; }
    [DllImport("pdh.dll", CharSet=CharSet.Unicode, ExactSpelling=true)]
    static extern uint PdhOpenQueryW(string source, UIntPtr user, out IntPtr query);
    [DllImport("pdh.dll", CharSet=CharSet.Unicode, ExactSpelling=true)]
    static extern uint PdhAddEnglishCounterW(IntPtr query, string path, UIntPtr user, out IntPtr counter);
    [DllImport("pdh.dll")] static extern uint PdhCollectQueryData(IntPtr query);
    [DllImport("pdh.dll")] static extern uint PdhGetFormattedCounterValue(IntPtr counter, uint format, IntPtr type, out Value value);
    [DllImport("pdh.dll")] static extern uint PdhCloseQuery(IntPtr query);
    IntPtr query;
    public void Open() {
        IntPtr q;
        if (PdhOpenQueryW(null, UIntPtr.Zero, out q) == 0) query = q;
    }
    public IntPtr Add(string path) {
        IntPtr h;
        if (query != IntPtr.Zero && PdhAddEnglishCounterW(query, path, UIntPtr.Zero, out h) == 0) return h;
        return IntPtr.Zero;
    }
    public bool Collect() { return query != IntPtr.Zero && PdhCollectQueryData(query) == 0; }
    public double? Read(IntPtr h) {
        Value v;
        // PDH_FMT_DOUBLE, valid or new data only.
        if (h == IntPtr.Zero || PdhGetFormattedCounterValue(h, 0x200, IntPtr.Zero, out v) != 0 ||
            v.status > 1 || Double.IsInfinity(v.number) || Double.IsNaN(v.number) || v.number < 0) return null;
        return v.number;
    }
    public void Dispose() {
        if (query != IntPtr.Zero) { PdhCloseQuery(query); query = IntPtr.Zero; }
    }
}
'@
        }
        $native = $true
    } catch {}
}
if ($native -and $memTotalB -le 0) {
    try {
        $physical = [DBPulseHostCounters]::PhysicalMemory()
        if ($physical) {
            $memTotalB = $physical[0]
            $memAvailB = $physical[1]
            $memUsedB = $memTotalB - $memAvailB
            $memPct = 100.0 * $memUsedB / $memTotalB
        }
    } catch {}
}

# Share the service sampling interval; no second sleep or remote connection.
$times0 = $null
$perf = $null
$rates = @{}
$handles = @{}
$started = $false
try {
    if ($native -and $null -eq $cpuPct) {
        try { $times0 = [DBPulseHostCounters]::CpuTimes() } catch {}
    }
    if ($native -and ($needIo -or $null -eq $pageFiles -or ($null -eq $cpuPct -and !$times0))) {
        try {
            $perf = New-Object DBPulseHostCounters
            $perf.Open()
            if ($needIo) {
                $handles.host_disk_read_mb_s = $perf.Add('\PhysicalDisk(_Total)\Disk Read Bytes/sec')
                $handles.host_disk_write_mb_s = $perf.Add('\PhysicalDisk(_Total)\Disk Write Bytes/sec')
            }
            if ($null -eq $pageFiles) { $handles.host_swap_pct = $perf.Add('\Paging File(_Total)\% Usage') }
            if ($null -eq $cpuPct -and !$times0) { $handles.host_cpu = $perf.Add('\Processor Information(_Total)\% Processor Time') }
            $started = $perf.Collect()
        } catch {}
    }
    $t0 = Get-Date
    $cpu0 = Get-CpuTimeMap
    Start-Sleep -Milliseconds $sampleMs
    $cpu1 = Get-CpuTimeMap
    $t1 = Get-Date
    if ($times0) {
        try {
            $times1 = [DBPulseHostCounters]::CpuTimes()
            if ($times1) {
                $total = $times1[1] - $times0[1]
                $idle = $times1[0] - $times0[0]
                if ($total -gt 0 -and $idle -ge 0 -and $idle -le $total) {
                    $cpuPct = 100.0 * ($total - $idle) / $total
                }
            }
        } catch {}
    }
    if ($started -and $perf.Collect()) {
        foreach ($key in $handles.Keys) {
            $reading = $perf.Read($handles[$key])
            if ($null -eq $reading) { continue }
            if ($key -like 'host_disk_*') { $rates[$key] = [math]::Round($reading / 1048576, 3) }
            elseif ($reading -le 100) { $rates[$key] = [math]::Round($reading, 1) }
        }
    }
} catch {} finally { if ($perf) { $perf.Dispose() } }
$procInfo = Get-ProcInfoMap
$dtSec = ($t1 - $t0).TotalSeconds
if ($dtSec -le 0) { $dtSec = 1.0 }

# -- Windows services ------------------------------------------------------
$unreadable = 0
$allServices = @()
try { $allServices = @(Get-WmiObj 'Win32_Service') } catch {}
if (-not $allServices.Count) {
    # Network logons may query named services but cannot enumerate the SCM.
    Add-Type -AssemblyName System.ServiceProcess
    $registry = Get-Item 'HKLM:\SYSTEM\CurrentControlSet\Services'
    if (-not $registry) { $unreadable++ }
    $allServices = @(foreach ($name in $registry.GetSubKeyNames()) {
        if (-not (Test-ServicePattern $name $patterns)) { continue }
        $service = $null
        try {
            $service = New-Object System.ServiceProcess.ServiceController -ArgumentList $name -ErrorAction Stop
            $state = [string]$service.Status
            if (-not $state) { $unreadable++; continue }
            $mode = [string]$service.StartType
            if ($mode -eq 'Automatic') { $mode = 'Auto' }
            [pscustomobject]@{ Name=$name; DisplayName=$service.DisplayName
                State=$state; StartMode=$mode; ProcessId=0 }
        } catch { $unreadable++ } finally { if ($service) { $service.Dispose() } }
    })
}

# How many services share each PID. svchost.exe hosts many services, so its
# CPU / working set cannot be split per service; we surface that explicitly
# instead of pretending the numbers are service-exclusive.
$servicesPerPid = @{}
foreach ($s in $allServices) {
    $svcPid = 0
    try { $svcPid = [int]$s.ProcessId } catch {}
    if ($svcPid -gt 0) {
        if ($servicesPerPid.ContainsKey($svcPid)) { $servicesPerPid[$svcPid]++ }
        else { $servicesPerPid[$svcPid] = 1 }
    }
}

$services = New-Object System.Collections.ArrayList
foreach ($s in $allServices) {
    if (-not (Test-ServicePattern ([string]$s.Name) $patterns)) { continue }

    $svcPid = 0
    try { $svcPid = [int]$s.ProcessId } catch {}
    $memB = 0.0
    $procName = ''
    $svcCpuPct = 0.0
    if ($svcPid -gt 0) {
        if ($procInfo.ContainsKey($svcPid)) {
            $memB = [double]$procInfo[$svcPid].mem
            $procName = [string]$procInfo[$svcPid].name
        }
        if ($cpu0.ContainsKey($svcPid) -and $cpu1.ContainsKey($svcPid)) {
            $delta = [double]$cpu1[$svcPid] - [double]$cpu0[$svcPid]
            if ($delta -lt 0) { $delta = 0 }
            $svcCpuPct = $delta / $dtSec * 100.0
        }
    }
    $sharedCount = 1
    if ($svcPid -gt 0 -and $servicesPerPid.ContainsKey($svcPid)) {
        $sharedCount = [int]$servicesPerPid[$svcPid]
    }
    $state = [string]$s.State
    $startMode = [string]$s.StartMode

    [void]$services.Add([ordered]@{
        name            = [string]$s.Name
        display_name    = [string]$s.DisplayName
        status          = $state
        start_mode      = $startMode
        pid             = $svcPid
        process_name    = $procName
        cpu_pct         = [math]::Round($svcCpuPct, 1)
        mem_mb          = [math]::Round($memB / 1048576, 1)
        mem_bytes       = [long]$memB
        shared_process  = [bool]($sharedCount -gt 1)
        shared_services = $sharedCount
        explicit        = [bool]$explicitCfg
    })
}

# Aggregate CPU / memory over UNIQUE pids, otherwise services sharing one
# svchost.exe would be summed several times and inflate the totals.
$seenPids = @{}
$aggCpu = 0.0; $aggMemB = 0.0
foreach ($svc in $services) {
    $p = [int]$svc.pid
    if ($p -gt 0 -and -not $seenPids.ContainsKey($p)) {
        $seenPids[$p] = $true
        $aggCpu += [double]$svc.cpu_pct
        $aggMemB += [double]$svc.mem_bytes
    }
}
$runningCount = 0; $stoppedCount = 0; $disabledStopped = 0; $autoAbnormal = 0
foreach ($svc in $services) {
    if ($svc.status -eq 'Running') { $runningCount++ }
    else {
        if ($svc.start_mode -eq 'Disabled') { $disabledStopped++ }
        else {
            $stoppedCount++
            # An automatic service that is not running is a real anomaly.
            # A manually started service being stopped is normal, unless the
            # user explicitly listed it on the datasource form.
            if ($svc.start_mode -eq 'Auto' -or $svc.explicit) { $autoAbnormal++ }
        }
    }
}

# -- Output (single compact JSON line) -------------------------------------
$out = [ordered]@{
    host_collector_source   = 'powershell'
    host_os                 = 'windows'
    host_cpu_count          = $cpuCount
    host_cpu_model          = $cpuModel
    host_mem_total          = [long]$memTotalB
    host_mem_used           = [long]$memUsedB
    host_mem_available      = [long]$memAvailB
    host_mem                = [math]::Round($memPct, 1)
    host_mem_used_gb        = [math]::Round($memUsedB / 1073741824, 1)
    host_mem_total_gb       = [math]::Round($memTotalB / 1073741824, 1)
    host_swap_total         = [long]$swapTotalB
    host_swap_used          = [long]$swapUsedB
    host_swap_pct           = [math]::Round($swapPct, 1)
    host_swap               = [math]::Round($swapPct, 1)
    host_disk_read_bytes    = [long]$diskReadBytes
    host_disk_write_bytes   = [long]$diskWriteBytes
    host_disk_read_count    = [long]$diskReadCount
    host_disk_write_count   = [long]$diskWriteCount
    host_disk_read_ms       = [long]$diskReadMs
    host_disk_write_ms      = [long]$diskWriteMs
    host_services           = $services
    host_services_unreadable = $unreadable
    host_services_count     = $services.Count
    host_services_running   = $runningCount
    host_services_stopped   = ($stoppedCount + $disabledStopped)
    host_services_abnormal  = $autoAbnormal
    host_services_cpu_pct   = [math]::Round($aggCpu, 1)
    host_services_mem_mb    = [math]::Round($aggMemB / 1048576, 1)
    host_services_shared    = $seenPids.Count
    host_service_sample_ms  = [int]($dtSec * 1000)
}

# A denied performance class must not turn into a healthy zero reading.
if ($null -ne $cpuPct) { $out.host_cpu = [math]::Round($cpuPct, 1) }
if ($null -eq $pageFiles) {
    foreach ($key in @($out.Keys)) {
        if ($key -like 'host_swap*') { $out.Remove($key) }
    }
}
if ($needIo) {
    foreach ($key in @($out.Keys)) {
        if ($key -like 'host_disk_*') { $out.Remove($key) }
    }
}
if ($unreadable -and -not $services.Count) {
    foreach ($key in @($out.Keys)) {
        if ($key -like 'host_services_*' -and $key -ne 'host_services_unreadable') { $out.Remove($key) }
    }
}
if ($memTotalB -le 0) {
    foreach ($key in @($out.Keys)) {
        if ($key -like 'host_mem*') { $out.Remove($key) }
    }
}
$out.host_wmi_available = [bool]$osObj
foreach ($key in $rates.Keys) { $out[$key] = $rates[$key] }
if ($volumes.Count) {
    $out.host_volumes = $volumes
    $out.host_disk_max_pct = ($volumes | ForEach-Object { $_.used_pct } | Measure-Object -Maximum).Maximum
}
if ($null -eq $out.host_cpu -and $null -eq $out.host_mem -and !$volumes.Count -and !$rates.Count -and !$pd) {
    [Console]::Error.WriteLine('Windows host metrics unavailable: Win32_OperatingSystem and native counters unavailable.')
    exit 2
}
Write-Output ($out | ConvertTo-Json -Compress -Depth 8)
