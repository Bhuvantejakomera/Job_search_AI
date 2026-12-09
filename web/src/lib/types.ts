export interface Contact {
  job_key?: string;
  company?: string;
  name: string;
  title: string;
  email: string;
  linkedin_url?: string;
  source?: string;
  confidence?: number | string;
  fetched_on?: string;
}

export interface SerpApiUsage {
  configured: boolean;
  month: string;
  used: number;
  budget: number;
  remaining: number;
  job_syncs: number;
  contact_lookups: number;
  last_job_sync: string | null;
  cooldown_hours: number;
  cooldown_active: boolean;
  minutes_until_next_sync: number;
}

export interface Job {
  job_key: string;
  role: string;
  company: string;
  location: string;
  portal: string;
  posted_date: string;
  status: string;
  job_link: string;
  recruiters_contacts: string;
  added_on: string;
  relevance_score?: number;
  days_remaining?: number;
  expires_on?: string;
  is_expired?: boolean;
  cv_file?: string;
  has_resume?: boolean;
  contacts: Contact[];
}

export interface GenerateResumeResponse {
  job_key: string;
  company: string;
  role: string;
  track: string;
  tailor_mode?: "ollama" | "jd_keyword" | "title_track";
  ollama_model?: string | null;
  jd_fetched?: boolean;
  jd_source?: string;
  matched_keywords?: string[];
  source_resumes: string[];
  tex_path: string;
  pdf_path: string;
  cv_file: string;
  pages: number;
  download_url: string;
  job: Job | null;
}

export interface JobDescriptionResponse {
  job_key: string;
  company: string;
  role: string;
  location: string;
  portal: string;
  job_link: string;
  source: string;
  cached: boolean;
  description: string;
  skills: string[];
  matched_keywords: string[];
  char_count: number;
}

export type SortOption = "newest" | "relevant" | "oldest";

export interface JobsResponse {
  total: number;
  feed_count?: number;
  applications_count?: number;
  filtered: number;
  contacts_fetched_jobs?: number;
  contacts_fetched_total?: number;
  serpapi_usage?: SerpApiUsage;
  jobs: Job[];
}

export type JobBucket = "feed" | "applications";

export interface SyncResponse {
  added_count: number;
  added_keys: string[];
  fetched_raw: number;
  portal_counts: Record<string, number>;
  skipped: {
    already_seen: number;
    already_applied: number;
    repeated_in_batch: number;
    invalid: number;
  };
  warnings: string[];
  excel_path: string;
}

export interface FetchContactsResponse {
  job_key: string;
  company: string;
  domain: string;
  provider?: string;
  fallback_reason?: string | null;
  cached: boolean;
  contacts_count: number;
  contacts: Contact[];
  formatted: string;
  fetched_on: string;
  serpapi_usage?: SerpApiUsage;
  job: Job | null;
}

export type ToastKind = "success" | "info" | "error";

export interface ToastMessage {
  id: string;
  kind: ToastKind;
  title: string;
  description?: string;
}
