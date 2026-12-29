import React from 'react';
import { Download, ExternalLink, RefreshCw, Trash2 } from 'lucide-react';
import { apiUrl } from '../api';
import { JobSummary } from '../types';

interface HistoryViewProps {
  jobs: JobSummary[];
  loading: boolean;
  onRefresh: () => void;
  onOpenJob: (jobId: string, mode: string) => void;
  onDeleteJob: (jobId: string) => void;
}

const STATUS_BADGES: Record<string, string> = {
  completed: 'bg-teal-50 text-teal-800 border-teal-200',
  running: 'bg-sky-50 text-sky-800 border-sky-200',
  queued: 'bg-slate-100 text-slate-700 border-slate-200',
  failed: 'bg-rose-50 text-rose-800 border-rose-200',
  cancelled: 'bg-amber-50 text-amber-800 border-amber-200',
  interrupted: 'bg-amber-50 text-amber-800 border-amber-200',
};

export const HistoryView: React.FC<HistoryViewProps> = ({
  jobs,
  loading,
  onRefresh,
  onOpenJob,
  onDeleteJob,
}) => {
  return (
    <div className="rounded-xl border border-slate-200 bg-white shadow-sm overflow-hidden">
      <div className="px-4 py-3 border-b border-slate-200 bg-slate-50 flex items-center justify-between">
        <div>
          <h2 className="text-base font-semibold text-slate-800">Job History</h2>
          <p className="text-xs text-slate-500">
            Persisted in SQLite across browser refreshes · Auto-cleaned after 24 hours
          </p>
        </div>
        <button
          type="button"
          onClick={onRefresh}
          disabled={loading}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-300 bg-white text-xs font-medium text-slate-700 hover:bg-slate-100"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
          Refresh
        </button>
      </div>

      {jobs.length === 0 ? (
        <div className="p-10 text-center text-sm text-slate-500">
          No jobs recorded yet. Run a serial, parallel, or benchmark job to see it here.
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="min-w-full text-xs text-left">
            <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 uppercase">
              <tr>
                <th className="px-4 py-2.5">Job ID</th>
                <th className="px-4 py-2.5">Mode</th>
                <th className="px-4 py-2.5">Status</th>
                <th className="px-4 py-2.5">Workers</th>
                <th className="px-4 py-2.5">Items (Done / Fail)</th>
                <th className="px-4 py-2.5">Filters</th>
                <th className="px-4 py-2.5">Elapsed</th>
                <th className="px-4 py-2.5 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {jobs.map((j) => (
                <tr key={j.job_id} className="hover:bg-slate-50">
                  <td className="px-4 py-2.5 font-mono font-semibold text-slate-800">
                    {j.job_id}
                  </td>
                  <td className="px-4 py-2.5 capitalize">{j.mode}</td>
                  <td className="px-4 py-2.5">
                    <span
                      className={`inline-block px-2 py-0.5 rounded border text-[11px] font-semibold capitalize ${
                        STATUS_BADGES[j.status] || 'bg-slate-100 text-slate-700'
                      }`}
                    >
                      {j.status}
                    </span>
                  </td>
                  <td className="px-4 py-2.5 font-mono">
                    {j.actual_workers} (req {j.requested_workers})
                  </td>
                  <td className="px-4 py-2.5 font-mono">
                    {j.total_items} ({j.completed_count} / {j.failed_count})
                  </td>
                  <td className="px-4 py-2.5 text-slate-600">
                    {j.step_names.length > 0 ? j.step_names.join(' → ') : 'none'} ({j.export_format.toUpperCase()})
                  </td>
                  <td className="px-4 py-2.5 font-mono">
                    {j.elapsed_seconds !== null ? `${j.elapsed_seconds.toFixed(3)} s` : '—'}
                  </td>
                  <td className="px-4 py-2.5">
                    <div className="flex items-center justify-end gap-2">
                      <button
                        type="button"
                        onClick={() => onOpenJob(j.job_id, j.mode)}
                        className="inline-flex items-center gap-1 px-2 py-1 rounded border border-slate-300 bg-white text-slate-700 hover:bg-slate-100"
                      >
                        <ExternalLink className="w-3 h-3 text-teal-600" />
                        Open
                      </button>
                      {j.status === 'completed' && j.mode !== 'benchmark' && j.completed_count > 0 && (
                        <a
                          href={apiUrl(`/jobs/${j.job_id}/download`)}
                          download={`pixelflow_${j.job_id}.zip`}
                          className="inline-flex items-center gap-1 px-2 py-1 rounded border border-teal-200 bg-teal-50 text-teal-800 hover:bg-teal-100"
                        >
                          <Download className="w-3 h-3" />
                          ZIP
                        </a>
                      )}
                      <button
                        type="button"
                        onClick={() => onDeleteJob(j.job_id)}
                        title="Delete job and generated files"
                        className="inline-flex items-center gap-1 px-2 py-1 rounded border border-rose-200 text-rose-700 hover:bg-rose-50"
                      >
                        <Trash2 className="w-3 h-3" />
                        Delete
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};
