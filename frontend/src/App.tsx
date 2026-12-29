import { useCallback, useEffect, useRef, useState } from 'react';
import {
  Activity,
  Cpu,
  Download,
  History as HistoryIcon,
  Layers,
  RotateCcw,
  Square,
} from 'lucide-react';
import {
  apiUrl,
  cancelJob,
  createJob,
  deleteJob,
  fetchHealth,
  fetchJob,
  fetchJobs,
  fetchPreview,
  retryJob,
  uploadBatchFiles,
  WS_BASE,
} from './api';
import { BeforeAfterCanvas } from './components/BeforeAfterCanvas';
import { BenchmarksView } from './components/BenchmarksView';
import { HistoryView } from './components/HistoryView';
import { PipelineSettingsPanel } from './components/PipelineSettingsPanel';
import { ThumbnailQueue } from './components/ThumbnailQueue';
import {
  ACTIVE_BATCH_KEY,
  ACTIVE_JOB_KEY,
  createDefaultPipeline,
  CUSTOM_PRESETS_KEY,
} from './presets';
import {
  BatchUploadResponse,
  HealthResponse,
  JobMode,
  JobResponse,
  JobSummary,
  NamedPreset,
  PipelineConfig,
  PreviewResponse,
} from './types';

type Tab = 'editor' | 'benchmarks' | 'history';

export function App() {
  const [tab, setTab] = useState<Tab>('editor');
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);

  const [batch, setBatch] = useState<BatchUploadResponse | null>(() => {
    try {
      const saved = localStorage.getItem(ACTIVE_BATCH_KEY);
      return saved ? (JSON.parse(saved) as BatchUploadResponse) : null;
    } catch {
      return null;
    }
  });
  const [selectedItemId, setSelectedItemId] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);

  const [pipeline, setPipeline] = useState<PipelineConfig>(() => createDefaultPipeline());
  const [customPresets, setCustomPresets] = useState<NamedPreset[]>(() => {
    try {
      const raw = localStorage.getItem(CUSTOM_PRESETS_KEY);
      return raw ? (JSON.parse(raw) as NamedPreset[]) : [];
    } catch {
      return [];
    }
  });

  const [preview, setPreview] = useState<PreviewResponse | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const previewSeqRef = useRef(0);
  const previewAbortRef = useRef<AbortController | null>(null);

  const [execMode, setExecMode] = useState<'serial' | 'parallel'>('parallel');
  const [workers, setWorkers] = useState<number>(4);

  const [activeJob, setActiveJob] = useState<JobResponse | null>(null);
  const [benchmarkProgressMsg, setBenchmarkProgressMsg] = useState<string | null>(null);
  const [wsStatus, setWsStatus] = useState<'idle' | 'ws' | 'polling'>('idle');
  const [jobActionError, setJobActionError] = useState<string | null>(null);

  const [historyJobs, setHistoryJobs] = useState<JobSummary[]>([]);
  const [historyLoading, setHistoryLoading] = useState(false);

  // Load initial health, history, and restore active job after refresh
  const refreshHistory = useCallback(async () => {
    setHistoryLoading(true);
    try {
      const list = await fetchJobs();
      setHistoryJobs(list);
    } catch {
      // ignore
    } finally {
      setHistoryLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchHealth()
      .then((h) => {
        setHealth(h);
        setWorkers(Math.min(4, h.max_recommended_workers || 4));
      })
      .catch((err) => setHealthError(String(err)));

    refreshHistory();

    const savedJobId = localStorage.getItem(ACTIVE_JOB_KEY);
    if (savedJobId) {
      fetchJob(savedJobId)
        .then((job) => setActiveJob(job))
        .catch(() => localStorage.removeItem(ACTIVE_JOB_KEY));
    }
  }, [refreshHistory]);

  // Select first valid item when batch loads
  useEffect(() => {
    if (!batch || batch.items.length === 0) {
      setSelectedItemId(null);
      setPreview(null);
      return;
    }
    if (!selectedItemId || !batch.items.some((i) => i.item_id === selectedItemId)) {
      const firstValid = batch.items.find((i) => i.valid) ?? batch.items[0];
      setSelectedItemId(firstValid.item_id);
    }
  }, [batch, selectedItemId]);

  const selectedItem =
    batch?.items.find((i) => i.item_id === selectedItemId) ?? null;

  // Debounced live preview with stale response cancellation
  useEffect(() => {
    if (!batch || !selectedItem || !selectedItem.valid) {
      setPreview(null);
      setPreviewError(null);
      return;
    }

    const seq = ++previewSeqRef.current;
    const timer = window.setTimeout(async () => {
      if (previewAbortRef.current) {
        previewAbortRef.current.abort();
      }
      const controller = new AbortController();
      previewAbortRef.current = controller;
      setPreviewLoading(true);
      setPreviewError(null);

      try {
        const res = await fetchPreview(
          batch.batch_id,
          selectedItem.item_id,
          pipeline,
          controller.signal
        );
        if (seq === previewSeqRef.current) {
          setPreview(res);
        }
      } catch (err: any) {
        if (err?.name !== 'AbortError' && seq === previewSeqRef.current) {
          setPreviewError(err?.message || 'Preview failed.');
        }
      } finally {
        if (seq === previewSeqRef.current) {
          setPreviewLoading(false);
        }
      }
    }, 220);

    return () => {
      window.clearTimeout(timer);
    };
  }, [batch, selectedItem, pipeline]);

  // Live job tracking via WebSocket with automatic polling fallback
  useEffect(() => {
    if (!activeJob) {
      setWsStatus('idle');
      return;
    }
    localStorage.setItem(ACTIVE_JOB_KEY, activeJob.job_id);

    const terminal = ['completed', 'failed', 'cancelled', 'interrupted'].includes(
      activeJob.status
    );
    if (terminal) {
      setWsStatus('idle');
      setBenchmarkProgressMsg(null);
      refreshHistory();
      return;
    }

    let closed = false;
    let pollTimer: number | null = null;
    let ws: WebSocket | null = null;

    const startPolling = () => {
      if (closed || pollTimer !== null) return;
      setWsStatus('polling');
      pollTimer = window.setInterval(async () => {
        try {
          const latest = await fetchJob(activeJob.job_id);
          if (!closed) setActiveJob(latest);
        } catch {
          // ignore transient poll error
        }
      }, 600);
    };

    try {
      ws = new WebSocket(`${WS_BASE}/ws/jobs/${activeJob.job_id}`);
      ws.onopen = () => {
        if (!closed) setWsStatus('ws');
      };
      ws.onmessage = (ev) => {
        if (closed) return;
        try {
          const payload = JSON.parse(ev.data);
          if (payload.type === 'job_update' && payload.job) {
            setActiveJob(payload.job);
          } else if (payload.type === 'benchmark_progress') {
            setBenchmarkProgressMsg(payload.message);
          }
        } catch {
          // ignore malformed event
        }
      };
      ws.onerror = () => startPolling();
      ws.onclose = () => {
        if (!closed) startPolling();
      };
    } catch {
      startPolling();
    }

    return () => {
      closed = true;
      if (ws && ws.readyState < 2) ws.close();
      if (pollTimer !== null) window.clearInterval(pollTimer);
    };
  }, [activeJob?.job_id, activeJob?.status, refreshHistory]);

  const handleUploadFiles = async (files: File[]) => {
    setUploading(true);
    setUploadError(null);
    setJobActionError(null);
    try {
      const resp = await uploadBatchFiles(files);
      setBatch(resp);
      localStorage.setItem(ACTIVE_BATCH_KEY, JSON.stringify(resp));
      setActiveJob(null);
      localStorage.removeItem(ACTIVE_JOB_KEY);
    } catch (err: any) {
      setUploadError(err?.message || 'Upload failed.');
    } finally {
      setUploading(false);
    }
  };

  const handleSaveCustomPreset = (name: string) => {
    const nextPreset: NamedPreset = {
      id: `custom_${Date.now()}`,
      name,
      description: 'User saved pipeline preset',
      pipeline: JSON.parse(JSON.stringify(pipeline)),
    };
    const nextList = [...customPresets, nextPreset];
    setCustomPresets(nextList);
    localStorage.setItem(CUSTOM_PRESETS_KEY, JSON.stringify(nextList));
  };

  const handleDeleteCustomPreset = (id: string) => {
    const nextList = customPresets.filter((p) => p.id !== id);
    setCustomPresets(nextList);
    localStorage.setItem(CUSTOM_PRESETS_KEY, JSON.stringify(nextList));
  };

  const handleRunJob = async (mode: JobMode) => {
    if (!batch) return;
    setJobActionError(null);
    setBenchmarkProgressMsg(null);
    try {
      const job = await createJob({
        batch_id: batch.batch_id,
        mode,
        workers: mode === 'serial' ? 1 : workers,
        pipeline: JSON.parse(JSON.stringify(pipeline)),
      });
      setActiveJob(job);
    } catch (err: any) {
      setJobActionError(err?.message || 'Failed to start job.');
    }
  };

  const handleRunBenchmark = async (benchmarkCfg: {
    worker_counts: number[];
    trials: number;
    warmup: boolean;
  }) => {
    if (!batch) return;
    setJobActionError(null);
    setBenchmarkProgressMsg('Initializing benchmark worker pools...');
    try {
      const job = await createJob({
        batch_id: batch.batch_id,
        mode: 'benchmark',
        workers: Math.max(...benchmarkCfg.worker_counts),
        pipeline: JSON.parse(JSON.stringify(pipeline)),
        benchmark: benchmarkCfg,
      });
      setActiveJob(job);
    } catch (err: any) {
      setJobActionError(err?.message || 'Failed to start benchmark.');
    }
  };

  const handleCancelJob = async (jobId: string) => {
    try {
      await cancelJob(jobId);
    } catch (err: any) {
      setJobActionError(err?.message || 'Cancel request failed.');
    }
  };

  const handleRetryJob = async (jobId: string) => {
    setJobActionError(null);
    try {
      const job = await retryJob(jobId);
      setActiveJob(job);
    } catch (err: any) {
      setJobActionError(err?.message || 'Retry failed.');
    }
  };

  const handleOpenHistoryJob = async (jobId: string, mode: string) => {
    try {
      const job = await fetchJob(jobId);
      setActiveJob(job);
      setPipeline(job.pipeline);
      setTab(mode === 'benchmark' ? 'benchmarks' : 'editor');
    } catch (err: any) {
      setJobActionError(err?.message || 'Could not load job.');
    }
  };

  const handleDeleteHistoryJob = async (jobId: string) => {
    try {
      await deleteJob(jobId);
      if (activeJob?.job_id === jobId) {
        setActiveJob(null);
        localStorage.removeItem(ACTIVE_JOB_KEY);
      }
      refreshHistory();
    } catch {
      // ignore
    }
  };

  const isJobRunning =
    activeJob?.status === 'queued' || activeJob?.status === 'running';

  return (
    <div className="min-h-screen flex flex-col bg-slate-50 text-slate-800">
      {/* Top Navigation */}
      <header className="no-print border-b border-slate-200 bg-white sticky top-0 z-20">
        <div className="max-w-[1600px] mx-auto px-4 py-2.5 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-6">
            <div className="flex items-center gap-2">
              <div className="w-8 h-8 rounded-lg bg-teal-600 text-white flex items-center justify-center font-bold text-sm shadow-sm">
                PF
              </div>
              <div>
                <h1 className="text-base font-bold text-slate-900 leading-tight">
                  PixelFlow
                </h1>
                <p className="text-[11px] text-slate-500">
                  Parallel Image Processing System
                </p>
              </div>
            </div>

            <nav className="flex items-center gap-1 bg-slate-100 p-1 rounded-lg">
              <button
                type="button"
                onClick={() => setTab('editor')}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-semibold transition ${
                  tab === 'editor'
                    ? 'bg-white text-teal-700 shadow-sm'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                <Layers className="w-3.5 h-3.5" />
                Batch Editor
              </button>
              <button
                type="button"
                onClick={() => setTab('benchmarks')}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-semibold transition ${
                  tab === 'benchmarks'
                    ? 'bg-white text-teal-700 shadow-sm'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                <Activity className="w-3.5 h-3.5" />
                Benchmarks
              </button>
              <button
                type="button"
                onClick={() => {
                  setTab('history');
                  refreshHistory();
                }}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-semibold transition ${
                  tab === 'history'
                    ? 'bg-white text-teal-700 shadow-sm'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                <HistoryIcon className="w-3.5 h-3.5" />
                History
              </button>
            </nav>
          </div>

          <div className="flex items-center gap-2 text-xs">
            {health ? (
              <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border border-slate-200 bg-slate-50 text-slate-700 font-mono">
                <Cpu className="w-3.5 h-3.5 text-teal-600" />
                {health.logical_cpus} CPUs · {(health.total_ram_mb / 1024).toFixed(1)} GB RAM ·
                OpenCV {health.opencv_version}
              </span>
            ) : (
              <span className="px-2.5 py-1 rounded-full border border-rose-200 bg-rose-50 text-rose-700">
                {healthError ? 'Backend disconnected' : 'Connecting...'}
              </span>
            )}
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="flex-1 max-w-[1600px] w-full mx-auto p-4">
        {jobActionError && (
          <div className="no-print mb-3 rounded-lg border border-rose-200 bg-rose-50 px-4 py-2 text-xs text-rose-700">
            {jobActionError}
          </div>
        )}

        {tab === 'editor' && (
          <div className="flex flex-col lg:flex-row gap-4 items-stretch">
            {/* Left: Thumbnail Queue */}
            <ThumbnailQueue
              items={batch?.items ?? []}
              jobItems={activeJob?.items ?? null}
              selectedItemId={selectedItemId}
              uploading={uploading}
              uploadError={uploadError}
              onSelectItem={setSelectedItemId}
              onUploadFiles={handleUploadFiles}
            />

            {/* Center: Largest Element (Active Image Canvas + Job Progress Bar) */}
            <div className="flex-1 min-w-0 flex flex-col gap-3">
              {activeJob && activeJob.mode !== 'benchmark' && (
                <div className="rounded-xl border border-slate-200 bg-white px-4 py-3 shadow-sm">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2 text-xs">
                      <span className="font-mono font-bold text-slate-800">
                        Job {activeJob.job_id}
                      </span>
                      <span className="px-2 py-0.5 rounded bg-slate-100 text-slate-700 capitalize font-medium">
                        {activeJob.mode} ({activeJob.actual_workers} worker
                        {activeJob.actual_workers === 1 ? '' : 's'})
                      </span>
                      <span
                        className={`px-2 py-0.5 rounded font-semibold capitalize ${
                          activeJob.status === 'completed'
                            ? 'bg-teal-50 text-teal-800'
                            : activeJob.status === 'cancelled' || activeJob.status === 'failed'
                            ? 'bg-rose-50 text-rose-700'
                            : 'bg-sky-50 text-sky-800'
                        }`}
                      >
                        {activeJob.status}
                      </span>
                      {wsStatus !== 'idle' && (
                        <span className="text-[11px] text-slate-500 font-mono">
                          ({wsStatus === 'ws' ? 'WS live' : 'Polling'})
                        </span>
                      )}
                      {activeJob.worker_cap_reason && (
                        <span className="text-[11px] text-amber-700">
                          {activeJob.worker_cap_reason}
                        </span>
                      )}
                    </div>

                    <div className="flex items-center gap-2">
                      {isJobRunning && (
                        <button
                          type="button"
                          onClick={() => handleCancelJob(activeJob.job_id)}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-rose-600 text-white text-xs font-semibold hover:bg-rose-700"
                        >
                          <Square className="w-3 h-3" />
                          Cancel
                        </button>
                      )}
                      {!isJobRunning &&
                        (activeJob.failed_count > 0 || activeJob.cancelled_count > 0) && (
                          <button
                            type="button"
                            onClick={() => handleRetryJob(activeJob.job_id)}
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md border border-slate-300 bg-white text-slate-700 text-xs font-semibold hover:bg-slate-100"
                          >
                            <RotateCcw className="w-3 h-3 text-teal-600" />
                            Retry Failed
                          </button>
                        )}
                      {activeJob.zip_download_url && (
                        <a
                          href={apiUrl(activeJob.zip_download_url)}
                          download={`pixelflow_${activeJob.job_id}.zip`}
                          className="inline-flex items-center gap-1.5 px-3 py-1 rounded-md bg-teal-600 text-white text-xs font-semibold hover:bg-teal-700"
                        >
                          <Download className="w-3.5 h-3.5" />
                          Download ZIP
                        </a>
                      )}
                    </div>
                  </div>

                  {/* Counts & Progress Bar */}
                  <div className="mt-2.5 flex flex-wrap items-center gap-4 text-xs text-slate-600">
                    <span>
                      Completed: <strong className="text-teal-700">{activeJob.completed_count}</strong>
                    </span>
                    <span>
                      Active: <strong className="text-sky-700">{activeJob.active_count}</strong>
                    </span>
                    <span>
                      Pending: <strong>{activeJob.pending_count}</strong>
                    </span>
                    <span>
                      Failed: <strong className="text-rose-700">{activeJob.failed_count}</strong>
                    </span>
                    {activeJob.elapsed_seconds !== null && (
                      <span className="font-mono">
                        Elapsed: <strong>{activeJob.elapsed_seconds.toFixed(3)} s</strong>
                      </span>
                    )}
                    {activeJob.pool_startup_seconds !== null &&
                      activeJob.pool_startup_seconds > 0 && (
                        <span className="font-mono text-slate-500">
                          Pool startup: {activeJob.pool_startup_seconds.toFixed(3)} s
                        </span>
                      )}
                  </div>

                  <div className="mt-2 h-1.5 w-full rounded-full bg-slate-100 overflow-hidden">
                    <div
                      className="h-full bg-teal-600 transition-all duration-200"
                      style={{
                        width: `${
                          activeJob.total_items > 0
                            ? ((activeJob.completed_count + activeJob.failed_count) /
                                activeJob.total_items) *
                              100
                            : 0
                        }%`,
                      }}
                    />
                  </div>
                </div>
              )}

              <BeforeAfterCanvas
                selectedItem={selectedItem}
                preview={preview}
                previewLoading={previewLoading}
                previewError={previewError}
              />
            </div>

            {/* Right: Editable Settings */}
            <PipelineSettingsPanel
              pipeline={pipeline}
              customPresets={customPresets}
              mode={execMode}
              workers={workers}
              logicalCpus={health?.logical_cpus ?? 4}
              maxRecommendedWorkers={health?.max_recommended_workers ?? 4}
              hasValidImages={Boolean(batch && batch.valid_files > 0)}
              isJobRunning={Boolean(isJobRunning)}
              onChangePipeline={setPipeline}
              onSaveCustomPreset={handleSaveCustomPreset}
              onDeleteCustomPreset={handleDeleteCustomPreset}
              onChangeMode={setExecMode}
              onChangeWorkers={setWorkers}
              onRunBatch={handleRunJob}
            />
          </div>
        )}

        {tab === 'benchmarks' && (
          <BenchmarksView
            hasBatch={Boolean(batch)}
            validCount={batch?.valid_files ?? 0}
            pipeline={pipeline}
            activeJob={activeJob}
            benchmarkProgressMsg={benchmarkProgressMsg}
            logicalCpus={health?.logical_cpus ?? 4}
            onStartBenchmark={handleRunBenchmark}
            onCancelJob={handleCancelJob}
          />
        )}

        {tab === 'history' && (
          <HistoryView
            jobs={historyJobs}
            loading={historyLoading}
            onRefresh={refreshHistory}
            onOpenJob={handleOpenHistoryJob}
            onDeleteJob={handleDeleteHistoryJob}
          />
        )}
      </main>
    </div>
  );
}

export default App;
