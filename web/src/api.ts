// The API's ingest-job contract. Same origin: nginx serves this page and
// forwards /ingest to the API, so there is no CORS and no host name here.

export type JobStatus = "queued" | "running" | "succeeded" | "failed";

export interface IngestJob {
  job_id: string;
  source: string;
  object_key: string; // where the file is in the vendor-file store
  status: JobStatus;
  rows_total: number | null; // null until the file has been parsed
  rows_processed: number;
  error: string | null;
  created_at: string;
}

export const isFinished = (status: JobStatus) =>
  status === "succeeded" || status === "failed";

/** POST /ingest. Resolves to the new job's id; rejects with the API's detail. */
export async function startIngest(objectKey: string, source: string): Promise<string> {
  const response = await fetch("/ingest", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ object_key: objectKey, source }),
  });
  const body = await response.json();
  if (!response.ok) {
    // Domain errors have a string detail; validation errors a list.
    throw new Error(typeof body.detail === "string" ? body.detail : `HTTP ${response.status}`);
  }
  return body.job_id;
}

/**
 * Follow a job over Server-Sent Events. Every event is the job's full,
 * current state (the server re-reads the database), so the latest one is
 * always right. Returns a function that stops watching.
 */
export function watchJob(jobId: string, onUpdate: (job: IngestJob) => void): () => void {
  const events = new EventSource(`/ingest/jobs/${jobId}/events`);
  events.onmessage = (message) => {
    const job: IngestJob = JSON.parse(message.data);
    onUpdate(job);
    // The server ends the stream when the job is done; closing here stops
    // EventSource from reconnecting automatically.
    if (isFinished(job.status)) events.close();
  };
  return () => events.close();
}
