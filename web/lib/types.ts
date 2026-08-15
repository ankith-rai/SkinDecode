/**
 * API response types.
 *
 * These mirror `api/app/schemas/`. Patient-facing *copy* is deliberately absent:
 * labels, disclaimers, limitations, and hint text all arrive from the API, which
 * serves them from the single claims file. Duplicating that wording here would be
 * the one change most likely to let the frontend and backend drift apart on what
 * the product claims.
 */

export type MetricKey =
  | "pigmentation"
  | "redness"
  | "texture"
  | "pores"
  | "wrinkles"
  | "skin_age";

export type ConfidenceBandKey = "high" | "moderate" | "low";

export type ConsentScopeKey = "analysis" | "photo_storage" | "progress_tracking";

export interface ConfidenceBand {
  key: ConfidenceBandKey;
  label: string;
  guidance: string;
}

export interface RegionScore {
  region: string;
  label: string;
  score: number;
  confidence: number;
  raw_value: number | null;
}

export interface MetricScore {
  metric: MetricKey;
  label: string;
  what_it_measures: string;
  how_to_read: string;
  unit: string;
  score: number;
  confidence: number;
  confidence_band: ConfidenceBand;
  regions: RegionScore[];
  overlay_available: boolean;
}

export interface AppearanceRange {
  low: number;
  high: number;
  confidence: number;
  note: string;
}

export interface Quality {
  signals: Record<string, number>;
  hints: string[];
  hint_messages: string[];
}

export type ScanStatus = "pending" | "analyzing" | "complete" | "failed" | "rejected";

export interface Scan {
  id: string;
  patient_id: string;
  status: ScanStatus;
  captured_at: string;
  image_retained: boolean;
  retention_expires_at: string | null;
  overall_confidence: number;
  confidence_band: ConfidenceBand;
  quality: Quality;
  metrics: MetricScore[];
  appearance_range: AppearanceRange | null;
  landmark_backend: string | null;
  pipeline_version: string | null;
  claims_version: string | null;
  disclaimer: string;
  limitations: string[];
}

export interface ScanListItem {
  id: string;
  captured_at: string;
  status: ScanStatus;
  overall_confidence: number | null;
  image_retained: boolean;
}

export interface Suggestion {
  key: string;
  title: string;
  detail: string;
  slot: "morning" | "evening" | "either";
  related_metrics: string[];
  caution: string | null;
}

export interface Report {
  scan: Scan;
  narrative: string;
  narrative_provider: string;
  narrative_model: string | null;
  suggestions: Suggestion[];
  skipped_low_confidence: string[];
  disclaimers: {
    primary: string;
    badge: string;
    report_footer: string;
  };
  limitations: string[];
  claims_version: string;
  generated_at: string;
}

export interface Patient {
  id: string;
  display_name: string;
  clinic_reference: string | null;
  date_of_birth: string | null;
  fitzpatrick_type: number | null;
  created_at: string;
}

export interface PatientListItem extends Patient {
  scan_count: number;
  last_scan_at: string | null;
  has_active_consent: boolean;
}

export interface ConsentSection {
  scope: ConsentScopeKey;
  title: string;
  body: string;
  required: boolean;
}

export interface ConsentForm {
  version: string;
  sections: ConsentSection[];
  withdrawal_notice: string;
  disclaimer: string;
  capture_notice: string;
  default_retention_days: number;
}

export interface Consent {
  id: string;
  patient_id: string;
  version: string;
  scopes: string[];
  retention_days: number;
  granted_at: string;
  withdrawn_at: string | null;
  is_active: boolean;
}

export interface TrendPoint {
  scan_id: string;
  captured_at: string;
  score: number;
  confidence: number;
}

export interface TrendSeries {
  metric: MetricKey;
  label: string;
  points: TrendPoint[];
}

export interface Progress {
  patient_id: string;
  series: TrendSeries[];
  comparability_note: string;
  limitations: string[];
}

export interface Staff {
  id: string;
  email: string;
  full_name: string;
  role: "admin" | "clinician" | "assistant";
  is_active: boolean;
  last_login_at: string | null;
}

/** Payload of `GET /meta/claims` — the single source for all patient-facing copy. */
export interface Claims {
  claims_version: string;
  consent_version: string;
  pipeline_version: string;
  disclaimers: {
    primary: string;
    badge: string;
    report_footer: string;
    capture_notice: string;
    low_confidence: string;
  };
  limitations: string[];
  metrics: Array<{
    key: MetricKey;
    label: string;
    what_it_measures: string;
    how_to_read: string;
  }>;
  confidence_bands: ConfidenceBand[];
  capture_hints: Record<string, string>;
}
