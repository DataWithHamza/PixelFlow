import React, { useState } from 'react';
import {
  ArrowDown,
  ArrowUp,
  Lock,
  Play,
  Plus,
  RotateCcw,
  Save,
  Trash2,
} from 'lucide-react';
import {
  BUILTIN_PRESETS,
  createDefaultPipeline,
  createStep,
  FILTER_DEFINITIONS,
} from '../presets';
import {
  FilterStep,
  FilterType,
  JobMode,
  NamedPreset,
  PipelineConfig,
} from '../types';

interface PipelineSettingsPanelProps {
  pipeline: PipelineConfig;
  customPresets: NamedPreset[];
  mode: 'serial' | 'parallel';
  workers: number;
  logicalCpus: number;
  maxRecommendedWorkers: number;
  hasValidImages: boolean;
  isJobRunning: boolean;
  onChangePipeline: (next: PipelineConfig) => void;
  onSaveCustomPreset: (name: string) => void;
  onDeleteCustomPreset: (id: string) => void;
  onChangeMode: (mode: 'serial' | 'parallel') => void;
  onChangeWorkers: (w: number) => void;
  onRunBatch: (mode: JobMode) => void;
}

export const PipelineSettingsPanel: React.FC<PipelineSettingsPanelProps> = ({
  pipeline,
  customPresets,
  mode,
  workers,
  logicalCpus,
  maxRecommendedWorkers,
  hasValidImages,
  isJobRunning,
  onChangePipeline,
  onSaveCustomPreset,
  onDeleteCustomPreset,
  onChangeMode,
  onChangeWorkers,
  onRunBatch,
}) => {
  const [newStepType, setNewStepType] = useState<FilterType>('gaussian_blur');
  const [presetName, setPresetName] = useState('');

  const allPresets = [...BUILTIN_PRESETS, ...customPresets];

  const updateStep = (idx: number, patch: Partial<FilterStep>) => {
    const next = [...pipeline.steps];
    next[idx] = { ...next[idx], ...patch };
    onChangePipeline({ ...pipeline, steps: next });
  };

  const updateParam = (idx: number, key: string, val: number | boolean) => {
    const step = pipeline.steps[idx];
    const nextParams = { ...step.params, [key]: val };

    // Enforce odd positive kernel for gaussian_blur
    if (step.type === 'gaussian_blur' && key === 'kernel_size') {
      let k = Math.max(1, Math.min(31, Math.round(Number(val))));
      if (k % 2 === 0) k += 1;
      nextParams.kernel_size = Math.min(31, k);
    }

    // Enforce ordered thresholds for Canny (low < high)
    if (step.type === 'canny') {
      let low = Number(nextParams.low_threshold ?? 50);
      let high = Number(nextParams.high_threshold ?? 150);
      if (key === 'low_threshold' && low >= high) {
        high = Math.min(255, low + 1);
        if (low >= high) low = 254;
      } else if (key === 'high_threshold' && high <= low) {
        low = Math.max(0, high - 1);
        if (high <= low) high = 1;
      }
      nextParams.low_threshold = low;
      nextParams.high_threshold = high;
    }

    updateStep(idx, { params: nextParams });
  };

  const moveStep = (idx: number, dir: -1 | 1) => {
    const target = idx + dir;
    if (target < 0 || target >= pipeline.steps.length) return;
    const next = [...pipeline.steps];
    const [removed] = next.splice(idx, 1);
    next.splice(target, 0, removed);
    onChangePipeline({ ...pipeline, steps: next });
  };

  const resetStep = (idx: number) => {
    const step = pipeline.steps[idx];
    updateStep(idx, {
      params: { ...FILTER_DEFINITIONS[step.type].defaultParams },
    });
  };

  const removeStep = (idx: number) => {
    const next = pipeline.steps.filter((_, i) => i !== idx);
    onChangePipeline({ ...pipeline, steps: next });
  };

  const addStep = () => {
    onChangePipeline({
      ...pipeline,
      steps: [...pipeline.steps, createStep(newStepType, undefined, true)],
    });
  };

  const applyPreset = (preset: NamedPreset) => {
    // Deep clone steps with fresh IDs so presets remain editable independently
    const clonedSteps = preset.pipeline.steps.map((s) => ({
      ...s,
      id: `${s.type}_${Math.random().toString(36).slice(2, 8)}`,
      params: { ...s.params },
    }));
    onChangePipeline({
      steps: clonedSteps,
      export: { ...preset.pipeline.export },
    });
  };

  const workerOptions = Array.from(
    new Set([1, 2, 4, 8, maxRecommendedWorkers].filter((w) => w >= 1 && w <= Math.max(8, logicalCpus)))
  ).sort((a, b) => a - b);

  return (
    <aside className="w-full lg:w-[360px] shrink-0 flex flex-col rounded-xl border border-slate-200 bg-white shadow-sm overflow-hidden">
      <div className="px-4 py-3 border-b border-slate-200 bg-slate-50 flex items-center justify-between">
        <div>
          <h2 className="text-sm font-semibold text-slate-800">Pipeline & Export</h2>
          <p className="text-xs text-slate-500">Ordered filters · Frozen when run starts</p>
        </div>
        <button
          type="button"
          onClick={() => onChangePipeline(createDefaultPipeline())}
          title="Reset entire pipeline to defaults"
          className="inline-flex items-center gap-1 px-2 py-1 text-xs rounded border border-slate-300 bg-white text-slate-600 hover:bg-slate-100"
        >
          <RotateCcw className="w-3 h-3" />
          Reset All
        </button>
      </div>

      <div className="flex-1 overflow-y-auto p-3 space-y-4 max-h-[620px]">
        {/* Presets */}
        <section className="rounded-lg border border-slate-200 p-2.5 bg-slate-50/70">
          <div className="flex items-center justify-between mb-2">
            <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-600">
              Editable Presets
            </h3>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {allPresets.map((p) => (
              <div key={p.id} className="inline-flex items-center rounded-md border border-slate-300 bg-white overflow-hidden">
                <button
                  type="button"
                  onClick={() => applyPreset(p)}
                  title={p.description}
                  className="px-2 py-1 text-xs font-medium text-slate-700 hover:bg-teal-50 hover:text-teal-800"
                >
                  {p.name}
                </button>
                {!p.builtin && (
                  <button
                    type="button"
                    onClick={() => onDeleteCustomPreset(p.id)}
                    aria-label={`Delete preset ${p.name}`}
                    className="px-1.5 py-1 text-slate-400 hover:text-rose-600 border-l border-slate-200"
                  >
                    <Trash2 className="w-3 h-3" />
                  </button>
                )}
              </div>
            ))}
          </div>

          <div className="mt-2.5 flex gap-1.5">
            <input
              type="text"
              value={presetName}
              onChange={(e) => setPresetName(e.target.value)}
              placeholder="Save current settings as..."
              className="flex-1 rounded border border-slate-300 bg-white px-2 py-1 text-xs text-slate-800 focus:border-teal-600 focus:outline-none"
            />
            <button
              type="button"
              disabled={!presetName.trim()}
              onClick={() => {
                onSaveCustomPreset(presetName.trim());
                setPresetName('');
              }}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-slate-800 text-white text-xs font-medium hover:bg-slate-900 disabled:opacity-40"
            >
              <Save className="w-3 h-3" />
              Save
            </button>
          </div>
        </section>

        {/* Ordered Filter Steps */}
        <section className="space-y-2">
          <div className="flex items-center justify-between">
            <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-600">
              Filter Steps ({pipeline.steps.filter((s) => s.enabled).length} active)
            </h3>
            <div className="flex items-center gap-1">
              <select
                value={newStepType}
                onChange={(e) => setNewStepType(e.target.value as FilterType)}
                className="rounded border border-slate-300 bg-white px-1.5 py-1 text-xs text-slate-700"
              >
                {Object.values(FILTER_DEFINITIONS).map((def) => (
                  <option key={def.type} value={def.type}>
                    {def.label}
                  </option>
                ))}
              </select>
              <button
                type="button"
                onClick={addStep}
                className="inline-flex items-center gap-0.5 px-2 py-1 rounded bg-teal-600 text-white text-xs font-medium hover:bg-teal-700"
              >
                <Plus className="w-3 h-3" />
                Add
              </button>
            </div>
          </div>

          {pipeline.steps.map((step, idx) => {
            const def = FILTER_DEFINITIONS[step.type];
            return (
              <div
                key={step.id}
                className={`rounded-lg border p-2.5 transition ${
                  step.enabled ? 'border-slate-300 bg-white' : 'border-slate-200 bg-slate-50 opacity-75'
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <label className="flex items-center gap-2 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={step.enabled}
                      onChange={(e) => updateStep(idx, { enabled: e.target.checked })}
                      className="rounded border-slate-300 text-teal-600 focus:ring-teal-500"
                    />
                    <span className="text-xs font-semibold text-slate-800">
                      {idx + 1}. {def.label}
                    </span>
                  </label>

                  <div className="flex items-center gap-1">
                    <button
                      type="button"
                      onClick={() => moveStep(idx, -1)}
                      disabled={idx === 0}
                      title="Move up"
                      className="p-1 rounded text-slate-500 hover:bg-slate-100 disabled:opacity-30"
                    >
                      <ArrowUp className="w-3.5 h-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => moveStep(idx, 1)}
                      disabled={idx === pipeline.steps.length - 1}
                      title="Move down"
                      className="p-1 rounded text-slate-500 hover:bg-slate-100 disabled:opacity-30"
                    >
                      <ArrowDown className="w-3.5 h-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => resetStep(idx)}
                      title="Reset step parameters"
                      className="p-1 rounded text-slate-500 hover:bg-slate-100"
                    >
                      <RotateCcw className="w-3.5 h-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => removeStep(idx)}
                      title="Remove step"
                      className="p-1 rounded text-slate-400 hover:text-rose-600 hover:bg-rose-50"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>

                {step.enabled && (
                  <div className="mt-2 pt-2 border-t border-slate-100 space-y-2">
                    <p className="text-[11px] text-slate-500">{def.description}</p>

                    {step.type === 'gaussian_blur' && (
                      <>
                        <div>
                          <div className="flex justify-between text-[11px] text-slate-700">
                            <span>Kernel Size (odd 1–31)</span>
                            <span className="font-mono font-semibold">
                              {String(step.params.kernel_size)} px
                            </span>
                          </div>
                          <input
                            type="range"
                            min={1}
                            max={31}
                            step={2}
                            value={Number(step.params.kernel_size)}
                            onChange={(e) =>
                              updateParam(idx, 'kernel_size', Number(e.target.value))
                            }
                            className="w-full accent-teal-600"
                          />
                        </div>
                        <div>
                          <div className="flex justify-between text-[11px] text-slate-700">
                            <span>Sigma (0 = auto)</span>
                            <span className="font-mono font-semibold">
                              {Number(step.params.sigma).toFixed(1)}
                            </span>
                          </div>
                          <input
                            type="range"
                            min={0}
                            max={10}
                            step={0.5}
                            value={Number(step.params.sigma)}
                            onChange={(e) => updateParam(idx, 'sigma', Number(e.target.value))}
                            className="w-full accent-teal-600"
                          />
                        </div>
                      </>
                    )}

                    {step.type === 'sharpen' && (
                      <div>
                        <div className="flex justify-between text-[11px] text-slate-700">
                          <span>Strength (0.0–3.0)</span>
                          <span className="font-mono font-semibold">
                            {Number(step.params.amount).toFixed(1)}
                          </span>
                        </div>
                        <input
                          type="range"
                          min={0}
                          max={3}
                          step={0.1}
                          value={Number(step.params.amount)}
                          onChange={(e) => updateParam(idx, 'amount', Number(e.target.value))}
                          className="w-full accent-teal-600"
                        />
                      </div>
                    )}

                    {step.type === 'canny' && (
                      <>
                        <div>
                          <div className="flex justify-between text-[11px] text-slate-700">
                            <span>Low Threshold (0–254)</span>
                            <span className="font-mono font-semibold">
                              {String(step.params.low_threshold)}
                            </span>
                          </div>
                          <input
                            type="range"
                            min={0}
                            max={254}
                            step={1}
                            value={Number(step.params.low_threshold)}
                            onChange={(e) =>
                              updateParam(idx, 'low_threshold', Number(e.target.value))
                            }
                            className="w-full accent-teal-600"
                          />
                        </div>
                        <div>
                          <div className="flex justify-between text-[11px] text-slate-700">
                            <span>High Threshold (1–255, &gt; Low)</span>
                            <span className="font-mono font-semibold">
                              {String(step.params.high_threshold)}
                            </span>
                          </div>
                          <input
                            type="range"
                            min={1}
                            max={255}
                            step={1}
                            value={Number(step.params.high_threshold)}
                            onChange={(e) =>
                              updateParam(idx, 'high_threshold', Number(e.target.value))
                            }
                            className="w-full accent-teal-600"
                          />
                        </div>
                      </>
                    )}

                    {step.type === 'brightness' && (
                      <div>
                        <div className="flex justify-between text-[11px] text-slate-700">
                          <span>Delta (-100 to +100)</span>
                          <span className="font-mono font-semibold">
                            {Number(step.params.delta) > 0
                              ? `+${step.params.delta}`
                              : String(step.params.delta)}
                          </span>
                        </div>
                        <input
                          type="range"
                          min={-100}
                          max={100}
                          step={1}
                          value={Number(step.params.delta)}
                          onChange={(e) => updateParam(idx, 'delta', Number(e.target.value))}
                          className="w-full accent-teal-600"
                        />
                      </div>
                    )}

                    {step.type === 'contrast' && (
                      <div>
                        <div className="flex justify-between text-[11px] text-slate-700">
                          <span>Factor (0.2x–3.0x)</span>
                          <span className="font-mono font-semibold">
                            {Number(step.params.factor).toFixed(2)}x
                          </span>
                        </div>
                        <input
                          type="range"
                          min={0.2}
                          max={3.0}
                          step={0.05}
                          value={Number(step.params.factor)}
                          onChange={(e) => updateParam(idx, 'factor', Number(e.target.value))}
                          className="w-full accent-teal-600"
                        />
                      </div>
                    )}

                    {step.type === 'resize' && (
                      <div className="space-y-2">
                        <div className="grid grid-cols-2 gap-2">
                          <label className="text-[11px] text-slate-700">
                            Max Width (px)
                            <input
                              type="number"
                              min={1}
                              max={12000}
                              value={Number(step.params.width)}
                              onChange={(e) =>
                                updateParam(
                                  idx,
                                  'width',
                                  Math.max(1, Math.min(12000, Number(e.target.value) || 1))
                                )
                              }
                              className="mt-0.5 w-full rounded border border-slate-300 px-2 py-1 text-xs font-mono"
                            />
                          </label>
                          <label className="text-[11px] text-slate-700">
                            Max Height (px)
                            <input
                              type="number"
                              min={1}
                              max={12000}
                              value={Number(step.params.height)}
                              onChange={(e) =>
                                updateParam(
                                  idx,
                                  'height',
                                  Math.max(1, Math.min(12000, Number(e.target.value) || 1))
                                )
                              }
                              className="mt-0.5 w-full rounded border border-slate-300 px-2 py-1 text-xs font-mono"
                            />
                          </label>
                        </div>
                        <div className="flex items-center gap-4 text-xs text-slate-700">
                          <label className="inline-flex items-center gap-1.5">
                            <input
                              type="checkbox"
                              checked={Boolean(step.params.lock_aspect)}
                              onChange={(e) =>
                                updateParam(idx, 'lock_aspect', e.target.checked)
                              }
                              className="rounded border-slate-300 text-teal-600"
                            />
                            Lock aspect
                          </label>
                          <label className="inline-flex items-center gap-1.5">
                            <input
                              type="checkbox"
                              checked={Boolean(step.params.no_upscale)}
                              onChange={(e) =>
                                updateParam(idx, 'no_upscale', e.target.checked)
                              }
                              className="rounded border-slate-300 text-teal-600"
                            />
                            No upscale
                          </label>
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </section>

        {/* Export Configuration */}
        <section className="rounded-lg border border-slate-200 p-2.5 bg-slate-50/70 space-y-2">
          <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-600">
            Export Format
          </h3>
          <div className="grid grid-cols-2 gap-2">
            {(['png', 'jpeg'] as const).map((fmt) => (
              <button
                key={fmt}
                type="button"
                onClick={() =>
                  onChangePipeline({
                    ...pipeline,
                    export: { ...pipeline.export, format: fmt },
                  })
                }
                className={`py-1.5 rounded-md border text-xs font-semibold uppercase transition ${
                  pipeline.export.format === fmt
                    ? 'border-teal-600 bg-teal-600 text-white'
                    : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-100'
                }`}
              >
                {fmt}
              </button>
            ))}
          </div>

          {pipeline.export.format === 'jpeg' ? (
            <div className="space-y-1.5">
              <div className="flex justify-between text-[11px] text-slate-700">
                <span>JPEG Quality (1–100)</span>
                <span className="font-mono font-semibold">{pipeline.export.jpeg_quality}</span>
              </div>
              <input
                type="range"
                min={1}
                max={100}
                value={pipeline.export.jpeg_quality}
                onChange={(e) =>
                  onChangePipeline({
                    ...pipeline,
                    export: {
                      ...pipeline.export,
                      jpeg_quality: Number(e.target.value),
                    },
                  })
                }
                className="w-full accent-teal-600"
              />
              <p className="text-[11px] text-amber-800 bg-amber-50 border border-amber-200 rounded p-1.5">
                JPEG has no alpha channel: transparent pixels are flattened onto solid white (#FFFFFF)
                via alpha compositing.
              </p>
            </div>
          ) : (
            <p className="text-[11px] text-slate-500">
              PNG preserves the alpha channel separately across all spatial operations.
            </p>
          )}
        </section>

        {/* Execution Controls */}
        <section className="rounded-lg border border-teal-200 bg-teal-50/50 p-3 space-y-2.5">
          <h3 className="text-xs font-semibold uppercase tracking-wide text-teal-900">
            Execution Mode
          </h3>
          <div className="grid grid-cols-2 gap-2">
            <button
              type="button"
              onClick={() => onChangeMode('parallel')}
              className={`py-1.5 px-2 rounded-md border text-xs font-semibold transition ${
                mode === 'parallel'
                  ? 'border-teal-600 bg-teal-600 text-white'
                  : 'border-slate-300 bg-white text-slate-700'
              }`}
            >
              Parallel Pool
            </button>
            <button
              type="button"
              onClick={() => onChangeMode('serial')}
              className={`py-1.5 px-2 rounded-md border text-xs font-semibold transition ${
                mode === 'serial'
                  ? 'border-teal-600 bg-teal-600 text-white'
                  : 'border-slate-300 bg-white text-slate-700'
              }`}
            >
              Serial Loop
            </button>
          </div>

          {mode === 'parallel' && (
            <div>
              <label className="flex justify-between text-[11px] text-slate-700 mb-1">
                <span>Worker Processes</span>
                <span className="font-mono">max rec: {maxRecommendedWorkers} / {logicalCpus} CPUs</span>
              </label>
              <div className="flex flex-wrap gap-1.5">
                {workerOptions.map((w) => (
                  <button
                    key={w}
                    type="button"
                    onClick={() => onChangeWorkers(w)}
                    className={`px-2.5 py-1 rounded text-xs font-mono font-semibold border ${
                      workers === w
                        ? 'border-teal-600 bg-teal-600 text-white'
                        : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-100'
                    }`}
                  >
                    {w}
                  </button>
                ))}
              </div>
            </div>
          )}

          <button
            type="button"
            disabled={!hasValidImages || isJobRunning}
            onClick={() => onRunBatch(mode)}
            className="w-full inline-flex items-center justify-center gap-2 py-2 px-3 rounded-lg bg-teal-600 text-white text-sm font-semibold hover:bg-teal-700 disabled:opacity-50 transition shadow-sm"
          >
            {isJobRunning ? (
              <>
                <Lock className="w-4 h-4" />
                Job Running (Settings Frozen)
              </>
            ) : (
              <>
                <Play className="w-4 h-4" />
                Run{' '}
                {mode === 'serial'
                  ? 'Serial Baseline'
                  : `Parallel (${workers} ${workers === 1 ? 'Worker' : 'Workers'})`}
              </>
            )}
          </button>
        </section>
      </div>
    </aside>
  );
};
