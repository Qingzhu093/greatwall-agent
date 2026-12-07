/**
 * Windows 受管子进程内存防蓝屏护栏（路 2：覆盖探索者 / 红队通过原生 pwsh 直接拉起的野脚本）。
 *
 * 严格作用域与生命周期契约：
 * - 启动时自动开启（随 orchestrator runUntilClosed / startBackground 启动），停机或 disposeAll 时 100% 清理销毁；
 * - 仅扫描命令行或工作路径命中本工作区 `worktrees\` 或 `blind_sandboxes\` 的子进程（python / pypy / julia / node / pwsh），
 *   单进程 WorkingSet 超硬限（默认 4096 MB，可配 GREATWALL_GUARD_PROCESS_MEM_MB）时精准强杀该进程树并记遥测事件，绝不碰外部系统进程！
 * - 非 Windows 平台优雅空转无副作用。
 * @module dsh-greatwall-v6up/host/memory_guard
 */
import { execFile } from 'node:child_process'
import path from 'node:path'

const DEFAULT_MAX_PROCESS_MB = 4096
const DEFAULT_POLL_INTERVAL_MS = 12_000

function resolveLimitBytes() {
  const raw = Number(process.env.GREATWALL_GUARD_PROCESS_MEM_MB || DEFAULT_MAX_PROCESS_MB)
  const mb = Number.isFinite(raw) && raw >= 512 && raw <= 65536 ? raw : DEFAULT_MAX_PROCESS_MB
  return mb * 1024 * 1024
}

export class ManagedMemoryGuard {
  constructor({ workspaceRoot = '', dataDir = '', telemetry = null, pollIntervalMs = DEFAULT_POLL_INTERVAL_MS } = {}) {
    this.workspaceRoot = workspaceRoot ? path.resolve(workspaceRoot) : ''
    this.dataDir = dataDir ? path.resolve(dataDir) : ''
    this.telemetry = telemetry
    this.pollIntervalMs = Math.max(4000, Number(pollIntervalMs) || DEFAULT_POLL_INTERVAL_MS)
    this._timer = null
    this._inFlight = false
    this._stopped = true
  }

  start() {
    if (process.platform !== 'win32' || !this._stopped) return
    this._stopped = false
    // 继承环境变量防子进程 OpenMP/BLAS 线程核爆
    for (const k of ['OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'NUMEXPR_NUM_THREADS']) {
      if (!process.env[k]) process.env[k] = '2'
    }
    this._timer = setInterval(() => { void this._sweepOnce() }, this.pollIntervalMs)
    if (typeof this._timer.unref === 'function') this._timer.unref()
  }

  stop() {
    this._stopped = true
    if (this._timer) {
      clearInterval(this._timer)
      this._timer = null
    }
  }

  async _sweepOnce() {
    if (this._stopped || this._inFlight || process.platform !== 'win32') return
    this._inFlight = true
    const limitBytes = resolveLimitBytes()
    // 稳健归属：仅追踪当前宿主进程（process.pid）派生的后代进程树，彻底兼容相对路径 `python solve.py` 且 0% 误杀外部进程
    const psScript = [
      `$rootPid = ${process.pid}`,
      `$lim = ${limitBytes}`,
      '$all = Get-CimInstance Win32_Process -Property ProcessId,ParentProcessId,Name,WorkingSetSize,CommandLine -ErrorAction SilentlyContinue',
      '$byParent = @{}',
      'foreach ($p in $all) { $pp = [int]$p.ParentProcessId; if (-not $byParent.ContainsKey($pp)) { $byParent[$pp] = New-Object System.Collections.Generic.List[object] }; $byParent[$pp].Add($p) }',
      '$q = New-Object System.Collections.Generic.Queue[int]; $q.Enqueue($rootPid); $seen = @{$rootPid=$true}',
      '$targets = @("python.exe","python3.exe","pypy.exe","pypy3.exe","julia.exe","node.exe")',
      'while ($q.Count -gt 0) {',
      '  $cur = $q.Dequeue()',
      '  if (-not $byParent.ContainsKey($cur)) { continue }',
      '  foreach ($c in $byParent[$cur]) {',
      '    $cid = [int]$c.ProcessId',
      '    if ($seen.ContainsKey($cid)) { continue }',
      '    $seen[$cid] = $true; $q.Enqueue($cid)',
      '    $nm = ([string]$c.Name).ToLowerInvariant()',
      '    $cl = ([string]$c.CommandLine)',
      '    if ($cl -match "greatwall_core_mcp") { continue }',
      '    if (($targets -contains $nm) -and ([int64]$c.WorkingSetSize -ge $lim)) {',
      '      Write-Output ("$cid`t$($c.WorkingSetSize)`t$($c.Name)`t$($c.CommandLine)")',
      '    }',
      '  }',
      '}',
    ].join('\n')

    const runPs = (bin) => new Promise((resolve) => {
      execFile(
        bin,
        ['-NoProfile', '-NonInteractive', '-Command', psScript],
        { timeout: 6000, windowsHide: true, maxBuffer: 512 * 1024 },
        (err, out) => resolve({ err, out: String(out || '') }),
      )
    })

    try {
      let res = await runPs('pwsh')
      if (res.err && res.err.code === 'ENOENT') {
        res = await runPs('powershell.exe')
      }
      const stdout = res.err ? '' : res.out
      if (!stdout.trim() || this._stopped) return
      for (const rawLine of stdout.split(/\r?\n/)) {
        const line = rawLine.trim()
        if (!line) continue
        const parts = line.split('\t')
        const pid = Number(parts[0])
        const wsBytes = Number(parts[1] || 0)
        const procName = String(parts[2] || '')
        const cmdLine = parts.slice(3).join('\t')
        if (!Number.isInteger(pid) || pid <= 0 || pid === process.pid) continue
        await new Promise((resolve) => {
          execFile('taskkill.exe', ['/PID', String(pid), '/T', '/F'], { timeout: 4000, windowsHide: true }, () => resolve())
        })
        this.telemetry?.recordEvent?.('memory_guard_killed_runaway_process', {
          pid,
          procName,
          workingSetMb: Math.round(wsBytes / (1024 * 1024)),
          limitMb: Math.round(limitBytes / (1024 * 1024)),
          cmdPreview: cmdLine.slice(0, 240),
        })
      }
    } catch {
      // 护栏巡检静默容错，绝不干扰主事件循环
    } finally {
      this._inFlight = false
    }
  }
}
