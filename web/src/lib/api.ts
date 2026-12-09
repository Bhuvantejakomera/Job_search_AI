import type {
  FetchContactsResponse,
  GenerateResumeResponse,
  Job,
  JobDescriptionResponse,
  JobsResponse,
  SyncResponse,
} from "./types";

export const API_BASE =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/+$/, "") ||
  "http://localhost:8000";

async function parseErrorMessage(res: Response): Promise<string> {
  try {
    const data = await res.json();
    if (typeof data?.detail === "string") return data.detail;
    if (typeof data?.error === "string") return data.error;
    if (typeof data?.message === "string") return data.message;
  } catch {
    // fall through
  }
  return `Request failed (${res.status} ${res.statusText})`;
}

export async function fetchJobs(params?: {
  search?: string;
  status?: string;
  portal?: string;
  sort?: string;
  bucket?: "feed" | "applications";
}): Promise<JobsResponse> {
  const query = new URLSearchParams();
  if (params?.search?.trim()) query.set("search", params.search.trim());
  if (params?.status && params.status !== "All")
    query.set("status", params.status);
  if (params?.portal && params.portal !== "All")
    query.set("portal", params.portal);
  if (params?.sort) query.set("sort", params.sort);
  if (params?.bucket) query.set("bucket", params.bucket);

  const qs = query.toString();
  const res = await fetch(`${API_BASE}/api/jobs${qs ? `?${qs}` : ""}`, {
    cache: "no-store",
  });
  if (!res.ok) {
    throw new Error(await parseErrorMessage(res));
  }
  return res.json();
}

export async function syncPast2Days(): Promise<SyncResponse> {
  const res = await fetch(`${API_BASE}/api/jobs/sync`, {
    method: "POST",
  });
  if (!res.ok) {
    throw new Error(await parseErrorMessage(res));
  }
  return res.json();
}

export async function updateJobStatus(
  jobKey: string,
  status: string,
): Promise<Job> {
  const res = await fetch(
    `${API_BASE}/api/jobs/${encodeURIComponent(jobKey)}`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status }),
    },
  );
  if (!res.ok) {
    throw new Error(await parseErrorMessage(res));
  }
  const data = await res.json();
  return data.job as Job;
}

export async function fetchJobContacts(
  jobKey: string,
  opts?: { domain?: string; forceRefresh?: boolean },
): Promise<FetchContactsResponse> {
  const res = await fetch(
    `${API_BASE}/api/jobs/${encodeURIComponent(jobKey)}/fetch-contacts`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        domain: opts?.domain || null,
        force_refresh: opts?.forceRefresh ?? false,
      }),
    },
  );
  if (!res.ok) {
    throw new Error(await parseErrorMessage(res));
  }
  return res.json();
}

export async function fetchJobDescription(
  jobKey: string,
  refresh = false,
): Promise<JobDescriptionResponse> {
  const qs = refresh ? "?refresh=true" : "";
  const res = await fetch(
    `${API_BASE}/api/jobs/${encodeURIComponent(jobKey)}/jd${qs}`,
    {
      cache: "no-store",
    },
  );
  if (!res.ok) {
    throw new Error(await parseErrorMessage(res));
  }
  return res.json();
}

export async function generateJobResume(
  jobKey: string,
): Promise<GenerateResumeResponse> {
  const res = await fetch(
    `${API_BASE}/api/jobs/${encodeURIComponent(jobKey)}/generate-resume`,
    {
      method: "POST",
    },
  );
  if (!res.ok) {
    throw new Error(await parseErrorMessage(res));
  }
  return res.json();
}

export function getJobResumeUrl(jobKey: string): string {
  return `${API_BASE}/api/jobs/${encodeURIComponent(jobKey)}/resume`;
}

export async function downloadExcelExport(): Promise<void> {
  const res = await fetch(`${API_BASE}/api/export/excel`, {
    method: "GET",
  });
  if (!res.ok) {
    throw new Error(await parseErrorMessage(res));
  }
  const blob = await res.blob();
  const objectUrl = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = objectUrl;
  anchor.download = "aiml_fresher_jobs.xlsx";
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  setTimeout(() => URL.revokeObjectURL(objectUrl), 1500);
}
