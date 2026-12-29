import React, { useRef, useState } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  Clock,
  Download,
  Loader2,
  UploadCloud,
  XCircle,
} from 'lucide-react';
import { apiUrl } from '../api';
import { JobItemInfo, UploadedImageMeta } from '../types';

interface ThumbnailQueueProps {
  items: UploadedImageMeta[];
  jobItems: JobItemInfo[] | null;
  selectedItemId: string | null;
  uploading: boolean;
  uploadError: string | null;
  onSelectItem: (itemId: string) => void;
  onUploadFiles: (files: File[]) => void;
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export const ThumbnailQueue: React.FC<ThumbnailQueueProps> = ({
  items,
  jobItems,
  selectedItemId,
  uploading,
  uploadError,
  onSelectItem,
  onUploadFiles,
}) => {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [dragActive, setDragActive] = useState(false);

  const jobItemMap = new Map<string, JobItemInfo>();
  if (jobItems) {
    for (const ji of jobItems) {
      jobItemMap.set(ji.item_id, ji);
    }
  }

  const handleFiles = (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0) return;
    onUploadFiles(Array.from(fileList));
  };

  return (
    <aside className="w-full lg:w-72 shrink-0 flex flex-col rounded-xl border border-slate-200 bg-white shadow-sm overflow-hidden">
      <div className="px-4 py-3 border-b border-slate-200 bg-slate-50 flex items-center justify-between">
        <div>
          <h2 className="text-sm font-semibold text-slate-800">Input Queue</h2>
          <p className="text-xs text-slate-500">
            {items.length} file{items.length === 1 ? '' : 's'} · upload order preserved
          </p>
        </div>
        <button
          type="button"
          onClick={() => inputRef.current?.click()}
          disabled={uploading}
          className="px-2.5 py-1.5 rounded-lg bg-teal-600 text-white text-xs font-medium hover:bg-teal-700 disabled:opacity-50 transition"
        >
          Add Images
        </button>
      </div>

      {/* Dropzone */}
      <div className="p-3 border-b border-slate-200">
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDragActive(true);
          }}
          onDragLeave={() => setDragActive(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragActive(false);
            handleFiles(e.dataTransfer.files);
          }}
          onClick={() => inputRef.current?.click()}
          role="button"
          tabIndex={0}
          onKeyDown={(e) => {
            if (e.key === 'Enter' || e.key === ' ') {
              e.preventDefault();
              inputRef.current?.click();
            }
          }}
          className={`rounded-lg border-2 border-dashed p-3 text-center cursor-pointer transition ${
            dragActive
              ? 'border-teal-600 bg-teal-50'
              : 'border-slate-300 hover:border-teal-500 bg-slate-50'
          }`}
        >
          <input
            ref={inputRef}
            type="file"
            multiple
            accept=".jpg,.jpeg,.png,.webp,image/jpeg,image/png,image/webp"
            className="hidden"
            onChange={(e) => {
              handleFiles(e.target.files);
              e.target.value = '';
            }}
          />
          {uploading ? (
            <div className="flex items-center justify-center gap-2 text-xs text-teal-700 py-1">
              <Loader2 className="w-4 h-4 animate-spin" />
              Inspecting uploads...
            </div>
          ) : (
            <div className="flex flex-col items-center gap-1 py-1">
              <UploadCloud className="w-5 h-5 text-teal-600" />
              <span className="text-xs font-medium text-slate-700">
                Drop JPEG, PNG, or WebP files
              </span>
              <span className="text-[11px] text-slate-500">Originals remain untouched</span>
            </div>
          )}
        </div>

        {uploadError && (
          <div className="mt-2 rounded border border-rose-200 bg-rose-50 p-2 text-xs text-rose-700">
            {uploadError}
          </div>
        )}
      </div>

      {/* Scrollable Thumbnail List */}
      <div className="flex-1 overflow-y-auto p-2 space-y-2 max-h-[540px]">
        {items.length === 0 && (
          <p className="text-xs text-slate-400 text-center py-8 px-3">
            No images queued yet.
          </p>
        )}

        {items.map((item) => {
          const isSelected = item.item_id === selectedItemId;
          const ji = jobItemMap.get(item.item_id);
          return (
            <div
              key={item.item_id}
              onClick={() => onSelectItem(item.item_id)}
              className={`rounded-lg border p-2 cursor-pointer transition flex gap-2.5 items-start ${
                isSelected
                  ? 'border-teal-600 bg-teal-50/60 ring-1 ring-teal-500'
                  : item.valid
                  ? 'border-slate-200 hover:border-slate-300 bg-white'
                  : 'border-rose-200 bg-rose-50/70'
              }`}
            >
              <div className="w-12 h-12 rounded bg-slate-100 border border-slate-200 shrink-0 overflow-hidden flex items-center justify-center">
                {item.thumbnail_url ? (
                  <img
                    src={apiUrl(item.thumbnail_url)}
                    alt={item.original_filename}
                    className="w-full h-full object-cover"
                  />
                ) : (
                  <AlertCircle className="w-5 h-5 text-rose-500" />
                )}
              </div>

              <div className="min-w-0 flex-1">
                <div className="flex items-center justify-between gap-1">
                  <p className="text-xs font-semibold text-slate-800 truncate">
                    #{item.order_index + 1} {item.original_filename}
                  </p>
                  {ji && (
                    <span className="shrink-0">
                      {ji.status === 'completed' && (
                        <CheckCircle2 className="w-3.5 h-3.5 text-teal-600" />
                      )}
                      {ji.status === 'active' && (
                        <Loader2 className="w-3.5 h-3.5 text-teal-600 animate-spin" />
                      )}
                      {ji.status === 'pending' && (
                        <Clock className="w-3.5 h-3.5 text-slate-400" />
                      )}
                      {(ji.status === 'failed' || ji.status === 'cancelled') && (
                        <XCircle className="w-3.5 h-3.5 text-rose-600" />
                      )}
                    </span>
                  )}
                </div>

                <div className="text-[11px] text-slate-500 mt-0.5 flex flex-wrap gap-x-2">
                  <span>{item.format || 'Unknown'}</span>
                  {item.width && item.height && (
                    <span>
                      {item.width}x{item.height}
                    </span>
                  )}
                  <span>{formatBytes(item.size_bytes)}</span>
                </div>

                {item.error && (
                  <p className="text-[11px] text-rose-700 mt-1 leading-snug">{item.error}</p>
                )}

                {ji && ji.status === 'completed' && (
                  <div className="mt-1 flex items-center justify-between text-[11px] text-slate-600">
                    <span className="font-mono">
                      PID {ji.worker_pid ?? '-'} · {ji.duration_ms?.toFixed(0) ?? '-'} ms
                    </span>
                    {ji.download_url && (
                      <a
                        href={apiUrl(ji.download_url)}
                        download={ji.output_filename}
                        onClick={(e) => e.stopPropagation()}
                        title={`Download ${ji.output_filename}`}
                        className="inline-flex items-center gap-0.5 text-teal-700 hover:text-teal-900 font-medium"
                      >
                        <Download className="w-3 h-3" />
                        Save
                      </a>
                    )}
                  </div>
                )}

                {ji && ji.status === 'failed' && ji.error && (
                  <p className="text-[11px] text-rose-700 mt-1">{ji.error}</p>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </aside>
  );
};
