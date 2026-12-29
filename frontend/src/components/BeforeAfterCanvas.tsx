import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Columns2, Eye, Info, Loader2 } from 'lucide-react';
import { PreviewResponse, UploadedImageMeta } from '../types';

interface BeforeAfterCanvasProps {
  selectedItem: UploadedImageMeta | null;
  preview: PreviewResponse | null;
  previewLoading: boolean;
  previewError: string | null;
}

type ViewMode = 'split' | 'before' | 'after';

export const BeforeAfterCanvas: React.FC<BeforeAfterCanvasProps> = ({
  selectedItem,
  preview,
  previewLoading,
  previewError,
}) => {
  const [viewMode, setViewMode] = useState<ViewMode>('split');
  const [dividerPct, setDividerPct] = useState<number>(50);
  const [dragging, setDragging] = useState<boolean>(false);
  const containerRef = useRef<HTMLDivElement | null>(null);

  const cycleViewMode = useCallback(() => {
    setViewMode((prev) => (prev === 'split' ? 'after' : prev === 'after' ? 'before' : 'split'));
  }, []);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
      if (e.key === 'b' || e.key === 'B') {
        e.preventDefault();
        cycleViewMode();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [cycleViewMode]);

  const updateDividerFromClientX = useCallback((clientX: number) => {
    const el = containerRef.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    if (rect.width <= 0) return;
    const pct = Math.max(0, Math.min(100, ((clientX - rect.left) / rect.width) * 100));
    setDividerPct(Math.round(pct * 10) / 10);
  }, []);

  useEffect(() => {
    if (!dragging) return;
    const onMove = (e: PointerEvent) => updateDividerFromClientX(e.clientX);
    const onUp = () => setDragging(false);
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
    return () => {
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
    };
  }, [dragging, updateDividerFromClientX]);

  const handleSliderKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    const step = e.shiftKey ? 1 : 5;
    if (e.key === 'ArrowLeft') {
      e.preventDefault();
      setDividerPct((p) => Math.max(0, p - step));
    } else if (e.key === 'ArrowRight') {
      e.preventDefault();
      setDividerPct((p) => Math.min(100, p + step));
    } else if (e.key === 'Home') {
      e.preventDefault();
      setDividerPct(0);
    } else if (e.key === 'End') {
      e.preventDefault();
      setDividerPct(100);
    }
  };

  if (!selectedItem) {
    return (
      <div className="flex-1 flex flex-col items-center justify-center rounded-xl border-2 border-dashed border-slate-300 bg-white p-10 text-center min-h-[480px]">
        <Columns2 className="w-12 h-12 text-teal-600 mb-3" />
        <h2 className="text-lg font-semibold text-slate-800">Active Image Workspace</h2>
        <p className="text-sm text-slate-500 max-w-md mt-1">
          Upload JPEG, PNG, or WebP images using the queue on the left. Select any valid image to
          inspect live before/after filter previews before running a serial, parallel, or benchmark job.
        </p>
      </div>
    );
  }

  if (!selectedItem.valid) {
    return (
      <div className="flex-1 flex flex-col items-center justify-center rounded-xl border border-rose-200 bg-rose-50 p-10 text-center min-h-[480px]">
        <p className="text-base font-semibold text-rose-800">{selectedItem.original_filename}</p>
        <p className="text-sm text-rose-700 mt-2">{selectedItem.error || 'Invalid image file.'}</p>
      </div>
    );
  }

  return (
    <div className="flex-1 flex flex-col rounded-xl border border-slate-200 bg-white shadow-sm overflow-hidden min-h-[520px]">
      {/* Canvas toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-2.5 border-b border-slate-200 bg-slate-50">
        <div className="flex items-center gap-2 min-w-0">
          <span className="font-semibold text-sm text-slate-800 truncate max-w-[220px]">
            {selectedItem.original_filename}
          </span>
          {preview && (
            <span className="text-xs px-2 py-0.5 rounded bg-slate-200 text-slate-700 font-mono">
              Preview {preview.preview_output_width}x{preview.preview_output_height} · Original{' '}
              {preview.original_width}x{preview.original_height}
            </span>
          )}
          {selectedItem.has_alpha && (
            <span className="text-xs px-2 py-0.5 rounded bg-teal-50 text-teal-700 border border-teal-200">
              Alpha
            </span>
          )}
          {selectedItem.exif_rotated && (
            <span className="text-xs px-2 py-0.5 rounded bg-amber-50 text-amber-800 border border-amber-200">
              EXIF Oriented
            </span>
          )}
        </div>

        <div className="flex items-center gap-2">
          {previewLoading && (
            <span className="inline-flex items-center gap-1 text-xs text-teal-700 font-medium">
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
              Updating preview...
            </span>
          )}

          <div className="inline-flex rounded-lg border border-slate-300 bg-white p-0.5">
            {(['split', 'before', 'after'] as ViewMode[]).map((mode) => (
              <button
                key={mode}
                type="button"
                onClick={() => setViewMode(mode)}
                className={`px-2.5 py-1 text-xs font-medium rounded-md capitalize transition ${
                  viewMode === mode
                    ? 'bg-teal-600 text-white'
                    : 'text-slate-600 hover:bg-slate-100'
                }`}
              >
                {mode}
              </button>
            ))}
          </div>

          <button
            type="button"
            onClick={cycleViewMode}
            title="Cycle Split / After / Before (Shortcut: B)"
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 text-xs font-medium rounded-lg border border-slate-300 bg-white text-slate-700 hover:bg-slate-100 focus:outline-none focus:ring-2 focus:ring-teal-500"
          >
            <Eye className="w-3.5 h-3.5 text-teal-600" />
            Toggle (B)
          </button>
        </div>
      </div>

      {/* Main Image Viewport */}
      <div className="flex-1 relative flex items-center justify-center p-4 bg-slate-100 overflow-hidden min-h-[420px]">
        {previewError && (
          <div className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
            {previewError}
          </div>
        )}

        {!previewError && !preview && (
          <div className="flex items-center gap-2 text-sm text-slate-500">
            <Loader2 className="w-5 h-5 animate-spin text-teal-600" />
            Rendering backend preview...
          </div>
        )}

        {!previewError && preview && (
          <div
            ref={containerRef}
            className="relative select-none max-w-full max-h-[62vh] alpha-checkerboard rounded-lg overflow-hidden shadow border border-slate-300"
            onPointerDown={(e) => {
              if (viewMode !== 'split') return;
              setDragging(true);
              updateDividerFromClientX(e.clientX);
            }}
          >
            {/* After image (base layer) */}
            <img
              src={viewMode === 'before' ? preview.before_data_url : preview.after_data_url}
              alt={viewMode === 'before' ? 'Before processing' : 'After processing'}
              draggable={false}
              className="block max-w-full max-h-[60vh] object-contain"
            />

            {/* Before image clipped to divider percentage in split mode */}
            {viewMode === 'split' && (
              <>
                <img
                  src={preview.before_data_url}
                  alt="Before processing"
                  draggable={false}
                  style={{
                    clipPath: `inset(0 ${100 - dividerPct}% 0 0)`,
                  }}
                  className="absolute inset-0 w-full h-full object-contain pointer-events-none"
                />

                {/* Draggable Divider Line & Accessible Handle */}
                <div
                  role="slider"
                  tabIndex={0}
                  aria-label="Before and after comparison divider"
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-valuenow={Math.round(dividerPct)}
                  onKeyDown={handleSliderKeyDown}
                  onPointerDown={(e) => {
                    e.stopPropagation();
                    setDragging(true);
                  }}
                  style={{ left: `${dividerPct}%` }}
                  className="absolute top-0 bottom-0 -translate-x-1/2 w-6 flex items-center justify-center cursor-ew-resize focus:outline-none group"
                >
                  <div className="w-0.5 h-full bg-teal-600 shadow-[0_0_0_1px_rgba(255,255,255,0.8)]" />
                  <div className="absolute w-7 h-7 rounded-full bg-teal-600 text-white shadow-md border-2 border-white flex items-center justify-center text-[10px] font-bold group-focus:ring-2 group-focus:ring-teal-400">
                    ↔
                  </div>
                </div>

                {/* Corner labels */}
                <span className="absolute top-2 left-2 px-2 py-0.5 text-[11px] font-semibold rounded bg-slate-900/75 text-white pointer-events-none">
                  Before
                </span>
                <span className="absolute top-2 right-2 px-2 py-0.5 text-[11px] font-semibold rounded bg-teal-700/85 text-white pointer-events-none">
                  After
                </span>
              </>
            )}
          </div>
        )}
      </div>

      {/* Footer note */}
      {preview && (
        <div className="px-4 py-2 border-t border-slate-200 bg-slate-50 flex items-center gap-2 text-xs text-slate-600">
          <Info className="w-3.5 h-3.5 text-teal-600 shrink-0" />
          <span>{preview.scale_note}</span>
        </div>
      )}
    </div>
  );
};
