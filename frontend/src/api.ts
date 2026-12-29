import {
  BatchUploadResponse,
  HealthResponse,
  JobMode,
  JobResponse,
  JobSummary,
  PipelineConfig,
  PreviewResponse,
} from './types';

export const API_BASE =
  import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000';
export const WS_BASE =
  import.meta.env.VITE_WS_BASE_URL || 'ws://127.0.0.1:8000';

export function apiUrl(path: string): string {
  if (path.startsWith('http://') || path.startsWith('https://')) {
    return path;
  }
  return `${API_BASE}${path.startsWith('/') ? '' : '/'}${path}`;
}

async function handleJson<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (typeof body.detail === 'string') {
        msg = body.detail;
      } else if (Array.isArray(body.detail)) {
        msg = body.detail.map((d: any) => d.msg || JSON.stringify(d)).join('; ');
      }
    } catch {
      // ignore json parse error
    }
    throw new Error(msg);
  }
  return (await res.json()) as T;
}

export async function fetchHealth(): Promise<HealthResponse> {
  const res = await fetch(apiUrl('/health'));
  return handleJson<HealthResponse>(res);
}

export async function uploadBatchFiles(files: File[]): Promise<BatchUploadResponse> {
  const form = new FormData();
  for (const file of files) {
    form.append('files', file);
  }
  const res = await fetch(apiUrl('/batches'), {
    method: 'POST',
    body: form,
  });
  return handleJson<BatchUploadResponse>(res);
}

export async function fetchPreview(
  batchId: string,
  itemId: string,
  pipeline: PipelineConfig,
  signal?: AbortSignal
): Promise<PreviewResponse> {
  const res = await fetch(apiUrl('/preview'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ batch_id: batchId, item_id: itemId, pipeline }),
    signal,
  });
  return handleJson<PreviewResponse>(res);
}

export async function createJob(params: {
  batch_id: string;
  mode: JobMode;
  workers: number;
  pipeline: PipelineConfig;
  benchmark?: { worker_counts: number[]; trials: number; warmup: boolean };
}): Promise<JobResponse> {
  const res = await fetch(apiUrl('/jobs'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  });
  return handleJson<JobResponse>(res);
}

export async function fetchJob(jobId: string): Promise<JobResponse> {
  const res = await fetch(apiUrl(`/jobs/${jobId}`));
  return handleJson<JobResponse>(res);
}

export async function fetchJobs(): Promise<JobSummary[]> {
  const res = await fetch(apiUrl('/jobs'));
  return handleJson<JobSummary[]>(res);
}

export async function cancelJob(jobId: string): Promise<void> {
  const res = await fetch(apiUrl(`/jobs/${jobId}/cancel`), { method: 'POST' });
  await handleJson(res);
}

export async function retryJob(jobId: string): Promise<JobResponse> {
  const res = await fetch(apiUrl(`/jobs/${jobId}/retry`), { method: 'POST' });
  return handleJson<JobResponse>(res);
}

export async function deleteJob(jobId: string): Promise<void> {
  const res = await fetch(apiUrl(`/jobs/${jobId}`), { method: 'DELETE' });
  await handleJson(res);
}
