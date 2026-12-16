/** Zero-PHI typed HTTP client with automatic 401/403/404 session & cache cleanup. */

import {
  clearPatientCaches,
  clearSession,
  getAccessToken,
  setAccessToken,
  setCachedUser,
  type AuthUser,
} from "./auth";

const API_BASE = (
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1"
).replace(/\/+$/, "");

export class ApiError extends Error {
  status: number;
  errorCode: string | null;

  constructor(status: number, message: string, errorCode: string | null = null) {
    super(message);
    this.status = status;
    this.errorCode = errorCode;
  }
}

function redirectToLogin(): void {
  if (typeof window !== "undefined" && window.location.pathname !== "/login") {
    window.location.replace("/login");
  }
}

export async function apiFetch<T>(
  path: string,
  options: RequestInit & { patientId?: string; skipAuth?: boolean } = {},
): Promise<T> {
  const { patientId, skipAuth = false, headers: customHeaders, ...rest } = options;
  const headers = new Headers(customHeaders);
  if (!headers.has("Content-Type") && rest.body && typeof rest.body === "string") {
    headers.set("Content-Type", "application/json");
  }

  if (!skipAuth) {
    const token = getAccessToken();
    if (token) {
      headers.set("Authorization", `Bearer ${token}`);
    }
  }

  const resp = await fetch(`${API_BASE}${path}`, {
    ...rest,
    headers,
  });

  if (resp.status === 401) {
    clearSession();
    redirectToLogin();
    throw new ApiError(401, "Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.");
  }

  if ((resp.status === 403 || resp.status === 404) && patientId) {
    clearPatientCaches(patientId);
  }

  if (!resp.ok) {
    let message = "Không thể thực hiện yêu cầu.";
    let errorCode: string | null = null;
    try {
      const errBody = (await resp.json()) as {
        detail?: string | { message?: string; error_code?: string };
      };
      if (typeof errBody.detail === "string") {
        message = errBody.detail;
      } else if (errBody.detail && typeof errBody.detail === "object") {
        message = errBody.detail.message || message;
        errorCode = errBody.detail.error_code || null;
      }
    } catch {
      // Ignore non-JSON error payloads
    }
    throw new ApiError(resp.status, message, errorCode);
  }

  if (resp.status === 204) {
    return undefined as T;
  }

  return (await resp.json()) as T;
}

// ---- Auth ----
export async function login(username: string, password: string): Promise<AuthUser> {
  const tokenRes = await apiFetch<{ access_token: string; token_type: string }>("/auth/login", {
    method: "POST",
    skipAuth: true,
    body: JSON.stringify({ username, password }),
  });
  setAccessToken(tokenRes.access_token);
  const me = await fetchCurrentUser();
  setCachedUser(me);
  return me;
}

export async function fetchCurrentUser(): Promise<AuthUser> {
  const user = await apiFetch<AuthUser>("/auth/me");
  setCachedUser(user);
  return user;
}

export async function logout(): Promise<void> {
  try {
    if (getAccessToken()) {
      await apiFetch<void>("/auth/logout", { method: "POST" });
    }
  } catch {
    // Always clear local session even if token already expired
  } finally {
    clearSession();
  }
}

// ---- Doctor Portal Types & Calls ----
export interface PatientListItem {
  id: string;
  full_name: string | null;
  gender: string | null;
  birth_date: string | null;
  summary_status: "none" | "unseen" | "confirmed";
  can_approve: boolean;
  expires_at: string | null;
  access_source: "assignment" | "break_glass";
  break_glass_active: boolean;
}

export interface EncounterOut {
  id: string;
  status: string | null;
  effective_at: string | null;
  code_text: string | null;
}

export interface PatientDetail extends PatientListItem {
  resource_counts: Record<string, number>;
  encounters: EncounterOut[];
}

export interface ResourceOut {
  patient_id: string;
  resource_type: string;
  resource_id: string;
  version_id: number;
  encounter_id: string | null;
  effective_at: string | null;
  status: string | null;
  code_system: string | null;
  code: string | null;
  code_text: string | null;
  last_updated: string | null;
  subject_mismatch: boolean;
}

export interface ResourceDetail extends ResourceOut {
  available_versions: number[];
  content_text: string | null;
  raw: Record<string, unknown>;
}

export interface DocumentLink {
  id: number;
  title: string;
  form_key: string;
  effective_at: string | null;
  stale: boolean;
  size_bytes: number;
}

export interface SummaryView {
  id: number;
  summary_code: string;
  patient_id: string;
  schema_version: string;
  status: string;
  payload: Record<string, unknown>;
  cache_hit?: boolean;
  ai_job_id: number | null;
  generated_by: number;
  generated_at: string;
  confirmed_by: number | null;
  confirmed_by_name: string | null;
  confirmed_at: string | null;
}

export interface PhiRequestOut {
  id: number;
  incident_code: string;
  patient_id: string;
  requester_id: number;
  requester_username: string | null;
  requester_role: string | null;
  reason: string;
  resources: string[];
  duration_minutes: number;
  status: string;
  decided_by: number | null;
  decision_note: string | null;
  decided_at: string | null;
  expires_at: string | null;
  revoked_at: string | null;
  created_at: string;
}

export interface AssistantReply {
  answer: string;
  citations: Array<Record<string, unknown>>;
  steps: Array<Record<string, unknown>>;
  blocked: boolean;
  reason: string | null;
  seconds: number;
}

export interface ExchangeView {
  id: number;
  patient_id: string;
  question: string;
  reply: AssistantReply;
  steps: Array<Record<string, unknown>>;
  seconds: number;
  created_at: string;
}

export interface CustomBlockData {
  type: "chart" | "table";
  title: string;
  data?: unknown;
}

export interface BlockView {
  block: CustomBlockData | null;
  created_at: string | null;
}

export interface ExternalRxLine {
  drug?: string;
  dose?: string;
  duration?: string;
  uncertain?: boolean;
  [key: string]: unknown;
}

export interface ExternalRxScanResult {
  scan_id: number;
  status: string;
  facility: string | null;
  rx_date: string | null;
  prescription_code: string | null;
  patient_check: "match" | "mismatch" | "missing";
  leak: boolean;
  lines: ExternalRxLine[];
  duration_ms: number;
}

export interface ExternalRxOut {
  id: number;
  patient_id: string;
  doctor_id: number;
  scan_id: number | null;
  created_at: string;
  rx_date: string | null;
  facility: string | null;
  prescription_code: string | null;
  patient_confirmed: boolean;
  lines: ExternalRxLine[];
}

export const doctorApi = {
  listPatients: () => apiFetch<PatientListItem[]>("/patients"),
  getPatientDetail: (patientId: string) =>
    apiFetch<PatientDetail>(`/patients/${encodeURIComponent(patientId)}`, { patientId }),
  listResources: (patientId: string, typeFilter?: string) => {
    const query = typeFilter ? `?type=${encodeURIComponent(typeFilter)}` : "";
    return apiFetch<ResourceOut[]>(
      `/patients/${encodeURIComponent(patientId)}/resources${query}`,
      { patientId },
    );
  },
  getResourceDetail: (patientId: string, resourceType: string, resourceId: string, version?: number) => {
    const query = version ? `?version=${version}` : "";
    return apiFetch<ResourceDetail>(
      `/patients/${encodeURIComponent(patientId)}/resources/${encodeURIComponent(resourceType)}/${encodeURIComponent(resourceId)}${query}`,
      { patientId },
    );
  },
  listDocuments: (patientId: string) =>
    apiFetch<DocumentLink[]>(`/patients/${encodeURIComponent(patientId)}/documents`, {
      patientId,
    }),
  getLatestSummary: (patientId: string) =>
    apiFetch<SummaryView>(`/patients/${encodeURIComponent(patientId)}/summary/latest`, {
      patientId,
    }),
  listSummaries: (patientId: string) =>
    apiFetch<SummaryView[]>(`/patients/${encodeURIComponent(patientId)}/summaries`, {
      patientId,
    }),
  generateSummary: (patientId: string) =>
    apiFetch<SummaryView>(`/patients/${encodeURIComponent(patientId)}/summary`, {
      method: "POST",
      patientId,
    }),
  editSummary: (summaryId: number, payload: { version: 1; blocks: unknown[] }) =>
    apiFetch<SummaryView>(`/summaries/${summaryId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  confirmSummary: (summaryId: number) =>
    apiFetch<SummaryView>(`/summaries/${summaryId}/confirm`, {
      method: "POST",
    }),
  listMyPhiRequests: () => apiFetch<PhiRequestOut[]>("/phi-requests"),
  requestBreakGlass: (payload: {
    patient_id: string;
    reason: string;
    resources: string[];
    duration_minutes: number;
  }) =>
    apiFetch<PhiRequestOut>("/phi-requests", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listDoctorPhiRequests: () => apiFetch<PhiRequestOut[]>("/phi-requests/doctor"),
  decidePhiRequest: (requestId: number, approve: boolean, note?: string) =>
    apiFetch<PhiRequestOut>(`/phi-requests/${requestId}/decision`, {
      method: "POST",
      body: JSON.stringify({ approve, note: note || null }),
    }),
  revokePhiRequest: (requestId: number, note?: string) =>
    apiFetch<PhiRequestOut>(`/phi-requests/${requestId}/revoke`, {
      method: "POST",
      body: JSON.stringify({ note: note || null }),
    }),
  askAssistant: (
    patientId: string,
    question: string,
    history: Array<{ role: "user" | "assistant"; content: string }>,
  ) =>
    apiFetch<AssistantReply>(`/patients/${encodeURIComponent(patientId)}/assistant`, {
      method: "POST",
      patientId,
      body: JSON.stringify({ question, history }),
    }),
  getAssistantHistory: (patientId: string) =>
    apiFetch<ExchangeView[]>(`/patients/${encodeURIComponent(patientId)}/assistant/history`, {
      patientId,
    }),
  clearAssistantHistory: (patientId: string) =>
    apiFetch<void>(`/patients/${encodeURIComponent(patientId)}/assistant/history`, {
      method: "DELETE",
      patientId,
    }),
  getAssistantBlock: (patientId: string) =>
    apiFetch<BlockView>(`/patients/${encodeURIComponent(patientId)}/assistant/block`, {
      patientId,
    }),
  signAssistantBlock: (patientId: string, block: CustomBlockData) =>
    apiFetch<{ token: string }>(
      `/patients/${encodeURIComponent(patientId)}/assistant/block/sign`,
      {
        method: "POST",
        patientId,
        body: JSON.stringify({ block }),
      },
    ),
  putAssistantBlock: (
    patientId: string,
    block: CustomBlockData,
    token: string,
    replace: boolean,
  ) =>
    apiFetch<BlockView>(`/patients/${encodeURIComponent(patientId)}/assistant/block`, {
      method: "PUT",
      patientId,
      body: JSON.stringify({ block, token, replace }),
    }),
  deleteAssistantBlock: (patientId: string) =>
    apiFetch<void>(`/patients/${encodeURIComponent(patientId)}/assistant/block`, {
      method: "DELETE",
      patientId,
    }),
  listExternalRx: (patientId: string) =>
    apiFetch<ExternalRxOut[]>(`/patients/${encodeURIComponent(patientId)}/external-rx`, {
      patientId,
    }),
  scanExternalRx: (patientId: string, imageB64: string) =>
    apiFetch<ExternalRxScanResult>(
      `/patients/${encodeURIComponent(patientId)}/external-rx/scan`,
      {
        method: "POST",
        patientId,
        body: JSON.stringify({ image_b64: imageB64 }),
      },
    ),
  saveExternalRx: (
    patientId: string,
    payload: {
      scan_ids: number[];
      rx_date: string | null;
      facility: string | null;
      prescription_code: string | null;
      patient_confirmed: boolean;
      confirm_duplicate: boolean;
      lines: ExternalRxLine[];
    },
  ) =>
    apiFetch<ExternalRxOut>(`/patients/${encodeURIComponent(patientId)}/external-rx`, {
      method: "POST",
      patientId,
      body: JSON.stringify(payload),
    }),
  deleteExternalRx: (patientId: string, rxId: number) =>
    apiFetch<void>(`/patients/${encodeURIComponent(patientId)}/external-rx/${rxId}`, {
      method: "DELETE",
      patientId,
    }),
};
