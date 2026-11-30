import { useEffect, useState, type FormEvent } from "react";
import { isFinished, startIngest, watchJob, type IngestJob, type JobStatus } from "./api";

const LABELS: Record<JobStatus, string> = {
  queued: "Queued",
  running: "Ingesting…",
  succeeded: "Complete",
  failed: "Failed",
};

export default function App() {
  const [objectKey, setObjectKey] = useState("instruments/bonds_100.jsonl");
  const [source, setSource] = useState("VENDOR_A");
  const [jobId, setJobId] = useState<string | null>(null);
  const [job, setJob] = useState<IngestJob | null>(null);
  const [requestError, setRequestError] = useState<string | null>(null);

  // Watch the current job; the cleanup closes the stream when the job id
  // changes or the page goes away.
  useEffect(() => (jobId ? watchJob(jobId, setJob) : undefined), [jobId]);

  async function start(event: FormEvent) {
    event.preventDefault();
    setRequestError(null);
    setJob(null);
    try {
      setJobId(await startIngest(objectKey, source));
    } catch (error) {
      setRequestError((error as Error).message);
    }
  }

  const busy = jobId !== null && (job === null || !isFinished(job.status));
  const total = job?.rows_total ?? null;
  const percent = total ? Math.round((100 * job!.rows_processed) / total) : 0;

  return (
    <main>
      <h1>Ingest instruments</h1>
      <form onSubmit={start}>
        <label>
          Object key
          <input value={objectKey} onChange={(e) => setObjectKey(e.target.value)} />
        </label>
        <label>
          Source
          <input value={source} onChange={(e) => setSource(e.target.value)} />
        </label>
        <button type="submit" disabled={busy}>
          Start
        </button>
      </form>

      {requestError && <p className="error">{requestError}</p>}

      {job && (
        <section className={`job ${job.status}`}>
          <p className="status">
            <strong>{LABELS[job.status]}</strong>
            {total !== null && ` ${job.rows_processed} / ${total} rows (${percent}%)`}
          </p>
          {/* No value while the total is unknown: the bar shows "busy". */}
          <progress max={total ?? undefined} value={total === null ? undefined : job.rows_processed} />
          {job.error && <p className="error">{job.error}</p>}
        </section>
      )}
    </main>
  );
}
