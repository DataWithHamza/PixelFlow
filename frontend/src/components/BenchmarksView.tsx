import React, { useMemo, useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  Activity,
  Download,
  Gauge,
  Loader2,
  Play,
  Printer,
  Square,
  Timer,
} from 'lucide-react';
import { apiUrl } from '../api';
import { JobResponse, PipelineConfig } from '../types';

interface BenchmarksViewProps {
  hasBatch: boolean;
  validCount: number;
  pipeline: PipelineConfig;
  activeJob: JobResponse | null;
  benchmarkProgressMsg: string | null;
  logicalCpus: number;
  onStartBenchmark: (cfg: { worker_counts: number[]; trials: number; warmup: boolean }) => void;
  onCancelJob: (jobId: string) => void;
}

export const BenchmarksView: React.FC<BenchmarksViewProps> = ({
  hasBatch,
  validCount,
  pipeline,
  activeJob,
  benchmarkProgressMsg,
  logicalCpus,
  onStartBenchmark,
  onCancelJob,
}) => {
  const [selectedPools, setSelectedPools] = useState<number[]>([1, 2, 4, 8]);
  const [trials, setTrials] = useState<number>(3);
  const [warmup, setWarmup] = useState<boolean>(true);
  const [selectedSpanPool, setSelectedSpanPool] = useState<number | null>(null);

  const isRunning =
    activeJob?.mode === 'benchmark' &&
    (activeJob.status === 'queued' || activeJob.status === 'running');

  const report = activeJob?.mode === 'benchmark' ? activeJob.benchmark_report : null;

  const togglePool = (p: number) => {
    setSelectedPools((prev) => {
      if (prev.includes(p)) {
        return prev.length > 1 ? prev.filter((x) => x !== p) : prev;
      }
      return [...prev, p].sort((a, b) => a - b);
    });
  };

  const chartData = useMemo(() => {
    if (!report) return [];
    return report.summaries.map((s) => ({
      label:
        s.mode === 'serial'
          ? 'Serial (1)'
          : s.requested_workers === s.actual_workers
          ? `${s.actual_workers} Workers`
          : `${s.actual_workers}W (req ${s.requested_workers})`,
      mode: s.mode,
      workers: s.actual_workers,
      medianSeconds: s.median_seconds,
      speedup: s.speedup ?? 0,
      idealSpeedup: s.mode === 'serial' ? 1 : s.actual_workers,
      rawTrials: s.trial_seconds.map((v) => v.toFixed(4)).join(', '),
      timeSavedPct: s.time_saved_pct,
    }));
  }, [report]);

  const parallelSpanPools = useMemo(() => {
    if (!report) return [];
    return Array.from(
      new Set(
        report.worker_spans
          .filter((sp) => sp.mode === 'parallel')
          .map((sp) => sp.actual_workers)
      )
    ).sort((a, b) => a - b);
  }, [report]);

  const activeSpanPool =
    selectedSpanPool && parallelSpanPools.includes(selectedSpanPool)
      ? selectedSpanPool
      : parallelSpanPools[parallelSpanPools.length - 1] ?? null;

  const ganttData = useMemo(() => {
    if (!report || activeSpanPool === null) return { pids: [] as number[], spans: [], maxEndMs: 1 };
    const spans = report.worker_spans.filter(
      (sp) => sp.mode === 'parallel' && sp.actual_workers === activeSpanPool
    );
    const pids = Array.from(new Set(spans.map((s) => s.worker_pid))).sort((a, b) => a - b);
    const maxEndMs = Math.max(1, ...spans.map((s) => s.end_offset_ms));
    return { pids, spans, maxEndMs };
  }, [report, activeSpanPool]);

  const bestParallel = useMemo(() => {
    if (!report) return null;
    const parallelSummaries = report.summaries.filter(
      (s) => s.mode === 'parallel' && s.speedup !== null
    );
    if (parallelSummaries.length === 0) return null;
    return parallelSummaries.reduce((best, cur) =>
      (cur.speedup ?? 0) > (best.speedup ?? 0) ? cur : best
    );
  }, [report]);

  return (
    <div className="space-y-5">
      {/* Control Panel */}
      <div className="no-print rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 className="text-base font-semibold text-slate-800">
              Parallel Scaling Benchmark Suite
            </h2>
            <p className="text-xs text-slate-500 mt-0.5">
              Benchmarks identical batch inputs ({validCount} valid images) and frozen pipeline
              steps ({pipeline.steps.filter((s) => s.enabled).length} active filters,{' '}
              {pipeline.export.format.toUpperCase()}) across serial baseline and spawn pools.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <div className="flex items-center gap-1.5 text-xs">
              <span className="text-slate-600 font-medium">Pools:</span>
              {[1, 2, 4, 8].map((p) => (
                <button
                  key={p}
                  type="button"
                  disabled={isRunning}
                  onClick={() => togglePool(p)}
                  className={`px-2.5 py-1 rounded border font-mono font-semibold ${
                    selectedPools.includes(p)
                      ? 'border-teal-600 bg-teal-600 text-white'
                      : 'border-slate-300 bg-white text-slate-700'
                  }`}
                >
                  {p}
                </button>
              ))}
            </div>

            <label className="inline-flex items-center gap-1.5 text-xs text-slate-700">
              <span>Trials:</span>
              <input
                type="number"
                min={3}
                max={10}
                disabled={isRunning}
                value={trials}
                onChange={(e) => setTrials(Math.max(3, Math.min(10, Number(e.target.value) || 3)))}
                className="w-14 rounded border border-slate-300 px-2 py-1 font-mono text-xs"
              />
            </label>

            <label className="inline-flex items-center gap-1.5 text-xs text-slate-700">
              <input
                type="checkbox"
                checked={warmup}
                disabled={isRunning}
                onChange={(e) => setWarmup(e.target.checked)}
                className="rounded border-slate-300 text-teal-600"
              />
              Warmup once
            </label>

            {isRunning && activeJob ? (
              <button
                type="button"
                onClick={() => onCancelJob(activeJob.job_id)}
                className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-rose-600 text-white text-xs font-semibold hover:bg-rose-700"
              >
                <Square className="w-3.5 h-3.5" />
                Cancel Benchmark
              </button>
            ) : (
              <button
                type="button"
                disabled={!hasBatch || validCount === 0}
                onClick={() =>
                  onStartBenchmark({ worker_counts: selectedPools, trials, warmup })
                }
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-teal-600 text-white text-xs font-semibold hover:bg-teal-700 disabled:opacity-50"
              >
                <Play className="w-3.5 h-3.5" />
                Run Benchmark Suite
              </button>
            )}
          </div>
        </div>

        {!hasBatch && (
          <div className="mt-3 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
            Upload images in the Batch Editor tab first to run a real local benchmark.
          </div>
        )}

        {isRunning && (
          <div className="mt-3 rounded-lg border border-teal-200 bg-teal-50 px-3 py-2.5 flex items-center gap-2 text-xs text-teal-900">
            <Loader2 className="w-4 h-4 animate-spin text-teal-700" />
            <span>
              {benchmarkProgressMsg ||
                `Running sequential trials (Serial + ${selectedPools.join(', ')} workers on ${logicalCpus} logical CPUs)...`}
            </span>
          </div>
        )}
      </div>

      {/* Benchmark Report */}
      {report && activeJob && (
        <div className="space-y-5">
          {/* Header Actions */}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h3 className="text-lg font-bold text-slate-900">
                Measured Benchmark Report ({activeJob.job_id})
              </h3>
              <p className="text-xs text-slate-500">
                {report.batch_stats.image_count} images · Resolutions:{' '}
                {report.batch_stats.resolutions.join(', ') || 'mixed'} · Format:{' '}
                {report.batch_stats.export_format.toUpperCase()} · {report.batch_stats.trials_per_mode}{' '}
                measured trials/mode (alternating order)
              </p>
            </div>
            <div className="no-print flex items-center gap-2">
              <a
                href={apiUrl(`/jobs/${activeJob.job_id}/benchmark/csv`)}
                download={`pixelflow_benchmark_${activeJob.job_id}.csv`}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-300 bg-white text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                <Download className="w-3.5 h-3.5 text-teal-600" />
                Export Raw CSV
              </a>
              <button
                type="button"
                onClick={() => window.print()}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 text-white text-xs font-medium hover:bg-slate-900"
              >
                <Printer className="w-3.5 h-3.5" />
                Print Report
              </button>
            </div>
          </div>

          {/* KPI Cards */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <div className="flex items-center justify-between text-xs text-slate-500">
                <span>Serial Median (Ts)</span>
                <Timer className="w-4 h-4 text-slate-400" />
              </div>
              <p className="text-2xl font-bold font-mono text-slate-900 mt-1">
                {report.serial_median_seconds !== null
                  ? `${report.serial_median_seconds.toFixed(3)} s`
                  : 'N/A'}
              </p>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <div className="flex items-center justify-between text-xs text-slate-500">
                <span>Best Parallel Median (Tp)</span>
                <Gauge className="w-4 h-4 text-teal-600" />
              </div>
              <p className="text-2xl font-bold font-mono text-slate-900 mt-1">
                {bestParallel ? `${bestParallel.median_seconds.toFixed(3)} s` : 'N/A'}
              </p>
              {bestParallel && (
                <p className="text-xs text-slate-500 mt-0.5">
                  at p={bestParallel.actual_workers} workers
                </p>
              )}
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <div className="flex items-center justify-between text-xs text-slate-500">
                <span>Best Speedup (Ts / Tp)</span>
                <Activity className="w-4 h-4 text-teal-600" />
              </div>
              <p className="text-2xl font-bold font-mono text-teal-700 mt-1">
                {bestParallel?.speedup !== null && bestParallel?.speedup !== undefined
                  ? `${bestParallel.speedup.toFixed(2)}x`
                  : 'N/A'}
              </p>
              {bestParallel?.efficiency_pct !== null && bestParallel?.efficiency_pct !== undefined && (
                <p className="text-xs text-slate-500 mt-0.5">
                  Efficiency: {bestParallel.efficiency_pct.toFixed(1)}%
                </p>
              )}
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <div className="flex items-center justify-between text-xs text-slate-500">
                <span>Best Time Saved</span>
                <Activity className="w-4 h-4 text-teal-600" />
              </div>
              <p
                className={`text-2xl font-bold font-mono mt-1 ${
                  (bestParallel?.time_saved_pct ?? 0) < 0 ? 'text-rose-600' : 'text-teal-700'
                }`}
              >
                {bestParallel?.time_saved_pct !== null && bestParallel?.time_saved_pct !== undefined
                  ? `${bestParallel.time_saved_pct.toFixed(1)}%`
                  : 'N/A'}
              </p>
            </div>
          </div>

          {/* Charts */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 print-break-inside-avoid">
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <h4 className="text-sm font-semibold text-slate-800 mb-3">
                Median Batch Time (seconds) vs Worker Count
              </h4>
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={chartData} margin={{ top: 10, right: 16, left: 0, bottom: 5 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="label" tick={{ fontSize: 11, fill: '#334155' }} />
                    <YAxis
                      tick={{ fontSize: 11, fill: '#334155' }}
                      label={{ value: 'Seconds', angle: -90, position: 'insideLeft', fontSize: 11 }}
                    />
                    <Tooltip
                      formatter={(val: any) => [`${Number(val).toFixed(4)} s`, 'Median Time']}
                      labelFormatter={(lbl, payload) => {
                        const item = payload?.[0]?.payload;
                        return item ? `${lbl} (trials: ${item.rawTrials} s)` : lbl;
                      }}
                    />
                    {report.serial_median_seconds !== null && (
                      <ReferenceLine
                        y={report.serial_median_seconds}
                        stroke="#475569"
                        strokeDasharray="4 4"
                        label={{ value: 'Serial Ts', position: 'right', fontSize: 10, fill: '#475569' }}
                      />
                    )}
                    <Bar dataKey="medianSeconds" name="Median Time (s)" fill="#0d9488" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <h4 className="text-sm font-semibold text-slate-800 mb-3">
                Observed Speedup (Ts / Tp) vs Ideal Linear Scaling
              </h4>
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={chartData} margin={{ top: 10, right: 16, left: 0, bottom: 5 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="label" tick={{ fontSize: 11, fill: '#334155' }} />
                    <YAxis
                      tick={{ fontSize: 11, fill: '#334155' }}
                      label={{ value: 'Speedup (x)', angle: -90, position: 'insideLeft', fontSize: 11 }}
                    />
                    <Tooltip />
                    <Legend wrapperStyle={{ fontSize: 11 }} />
                    <ReferenceLine y={1} stroke="#94a3b8" strokeDasharray="3 3" />
                    <Line
                      type="monotone"
                      dataKey="speedup"
                      name="Observed Speedup"
                      stroke="#0d9488"
                      strokeWidth={2.5}
                      dot={{ r: 4 }}
                    />
                    <Line
                      type="monotone"
                      dataKey="idealSpeedup"
                      name="Ideal Linear (y = p)"
                      stroke="#64748b"
                      strokeDasharray="5 5"
                      strokeWidth={1.5}
                      dot={false}
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </div>
          </div>

          {/* Worker Overlap Gantt Timeline */}
          {parallelSpanPools.length > 0 && (
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm print-break-inside-avoid">
              <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
                <div>
                  <h4 className="text-sm font-semibold text-slate-800">
                    Worker Process Overlap Timeline (Trial 1)
                  </h4>
                  <p className="text-xs text-slate-500">
                    Each horizontal lane is an OS worker PID executing whole images concurrently.
                  </p>
                </div>
                <div className="no-print flex items-center gap-1.5 text-xs">
                  <span className="text-slate-600">Pool size:</span>
                  {parallelSpanPools.map((p) => (
                    <button
                      key={p}
                      type="button"
                      onClick={() => setSelectedSpanPool(p)}
                      className={`px-2 py-0.5 rounded border font-mono ${
                        activeSpanPool === p
                          ? 'border-teal-600 bg-teal-600 text-white'
                          : 'border-slate-300 bg-white text-slate-700'
                      }`}
                    >
                      p={p}
                    </button>
                  ))}
                </div>
              </div>

              <div className="space-y-2">
                {ganttData.pids.map((pid) => {
                  const laneSpans = ganttData.spans.filter((s) => s.worker_pid === pid);
                  return (
                    <div key={pid} className="flex items-center gap-3">
                      <span className="w-20 text-xs font-mono text-slate-700 shrink-0">
                        PID {pid}
                      </span>
                      <div className="flex-1 h-7 rounded bg-slate-100 border border-slate-200 relative overflow-hidden">
                        {laneSpans.map((sp) => {
                          const leftPct = (sp.start_offset_ms / ganttData.maxEndMs) * 100;
                          const widthPct = Math.max(
                            0.8,
                            ((sp.end_offset_ms - sp.start_offset_ms) / ganttData.maxEndMs) * 100
                          );
                          return (
                            <div
                              key={`${sp.item_id}_${sp.start_offset_ms}`}
                              title={`${sp.original_filename}: ${sp.start_offset_ms.toFixed(
                                1
                              )}–${sp.end_offset_ms.toFixed(1)} ms (${sp.duration_ms.toFixed(1)} ms)`}
                              style={{ left: `${leftPct}%`, width: `${widthPct}%` }}
                              className="absolute top-1 bottom-1 rounded bg-teal-600/85 border border-teal-800/40 text-[10px] text-white px-1 flex items-center overflow-hidden whitespace-nowrap"
                            >
                              #{sp.order_index + 1}
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  );
                })}
                <div className="flex justify-between text-[11px] font-mono text-slate-500 pl-24">
                  <span>0 ms</span>
                  <span>{(ganttData.maxEndMs / 2).toFixed(0)} ms</span>
                  <span>{ganttData.maxEndMs.toFixed(0)} ms</span>
                </div>
              </div>
            </div>
          )}

          {/* Detailed Table */}
          <div className="rounded-xl border border-slate-200 bg-white shadow-sm overflow-x-auto print-break-inside-avoid">
            <table className="min-w-full text-xs text-left">
              <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 uppercase">
                <tr>
                  <th className="px-3 py-2.5">Mode</th>
                  <th className="px-3 py-2.5">Workers (Actual / Req)</th>
                  <th className="px-3 py-2.5">Pool Startup</th>
                  <th className="px-3 py-2.5">Raw Trials (s)</th>
                  <th className="px-3 py-2.5">Median (s)</th>
                  <th className="px-3 py-2.5">Speedup</th>
                  <th className="px-3 py-2.5">Efficiency</th>
                  <th className="px-3 py-2.5">Time Saved</th>
                  <th className="px-3 py-2.5">Throughput</th>
                  <th className="px-3 py-2.5">Peak RSS</th>
                  <th className="px-3 py-2.5">Norm CPU (Avg/Peak)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {report.summaries.map((s) => (
                  <tr key={`${s.mode}_${s.requested_workers}`} className="hover:bg-slate-50">
                    <td className="px-3 py-2 font-semibold capitalize text-slate-800">{s.mode}</td>
                    <td className="px-3 py-2 font-mono">
                      {s.actual_workers} / {s.requested_workers}
                      {s.cap_reason && (
                        <span className="block text-[10px] text-amber-700 font-sans">
                          {s.cap_reason}
                        </span>
                      )}
                    </td>
                    <td className="px-3 py-2 font-mono">
                      {s.mode === 'parallel' ? `${s.pool_startup_seconds.toFixed(3)} s` : '—'}
                    </td>
                    <td className="px-3 py-2 font-mono text-[11px] text-slate-600">
                      {s.trial_seconds.map((t) => t.toFixed(4)).join(', ')}
                    </td>
                    <td className="px-3 py-2 font-mono font-bold text-slate-900">
                      {s.median_seconds.toFixed(4)}
                    </td>
                    <td className="px-3 py-2 font-mono">
                      {s.speedup !== null ? `${s.speedup.toFixed(2)}x` : 'Incomplete'}
                    </td>
                    <td className="px-3 py-2 font-mono">
                      {s.efficiency_pct !== null ? `${s.efficiency_pct.toFixed(1)}%` : '—'}
                    </td>
                    <td
                      className={`px-3 py-2 font-mono font-semibold ${
                        (s.time_saved_pct ?? 0) < 0 ? 'text-rose-600' : 'text-teal-700'
                      }`}
                    >
                      {s.time_saved_pct !== null ? `${s.time_saved_pct.toFixed(1)}%` : '—'}
                    </td>
                    <td className="px-3 py-2 font-mono">{s.throughput_img_per_s.toFixed(2)} img/s</td>
                    <td className="px-3 py-2 font-mono">{s.peak_rss_mb.toFixed(1)} MiB</td>
                    <td className="px-3 py-2 font-mono">
                      {s.avg_cpu_normalized_pct.toFixed(1)}% /{' '}
                      {s.peak_cpu_normalized_pct.toFixed(1)}%
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Hardware, Metric Definitions & Limitations */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 print-break-inside-avoid">
            <div className="rounded-xl border border-slate-200 bg-white p-4 text-xs text-slate-700 space-y-1.5">
              <h4 className="text-sm font-semibold text-slate-800 mb-2">
                Environment & Measurement Definitions
              </h4>
              <p>
                <strong>CPU:</strong> {report.hardware.processor} ({report.hardware.physical_cores ?? '?'}{' '}
                physical cores, {report.hardware.logical_cpus} logical CPUs)
              </p>
              <p>
                <strong>Memory:</strong> {report.hardware.total_ram_mb} MiB total ·{' '}
                {report.hardware.worker_ram_budget_mb} MiB/worker budget
              </p>
              <p>
                <strong>Runtime:</strong> Python {report.hardware.python_version} · OpenCV{' '}
                {report.hardware.opencv_version} (1 thread/worker)
              </p>
              <p className="text-slate-600 pt-1">{report.cpu_normalization_note}</p>
              <p className="text-slate-600">{report.ram_unit_note}</p>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-4 text-xs text-slate-700">
              <h4 className="text-sm font-semibold text-slate-800 mb-2">
                Experimental Scope & Limitations
              </h4>
              <ul className="list-disc pl-4 space-y-1 text-slate-600">
                {report.limitations.map((lim, i) => (
                  <li key={i}>{lim}</li>
                ))}
              </ul>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
