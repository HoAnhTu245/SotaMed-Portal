/** Session and theme storage strictly via in-memory cache + sessionStorage. */

export type UserRole = "DOCTOR" | "ADMIN";
export type ThemeMode = "light" | "dark";

export interface AuthUser {
  id: number;
  username: string;
  full_name: string;
  role: UserRole;
  practitioner_id: string | null;
  is_active: boolean;
}

const ACCESS_TOKEN_KEY = "access_token";
const AUTH_USER_KEY = "auth_user";
const THEME_KEY = "sotamed-theme";
const PATIENT_CACHE_PREFIX = "sotamed_patient_";

let memoryToken: string | null = null;
let memoryUser: AuthUser | null = null;

function getStorage(): Storage | null {
  if (typeof globalThis === "undefined") {
    return null;
  }
  const candidate = (globalThis as { sessionStorage?: Storage }).sessionStorage;
  return candidate ?? null;
}

export function getAccessToken(): string | null {
  if (memoryToken) {
    return memoryToken;
  }
  const storage = getStorage();
  const stored = storage?.getItem(ACCESS_TOKEN_KEY) ?? null;
  memoryToken = stored;
  return stored;
}

export function setAccessToken(token: string | null): void {
  memoryToken = token;
  const storage = getStorage();
  if (!storage) {
    return;
  }
  if (token) {
    storage.setItem(ACCESS_TOKEN_KEY, token);
  } else {
    storage.removeItem(ACCESS_TOKEN_KEY);
  }
}

export function getCachedUser(): AuthUser | null {
  if (memoryUser) {
    return memoryUser;
  }
  const storage = getStorage();
  const raw = storage?.getItem(AUTH_USER_KEY);
  if (!raw) {
    return null;
  }
  try {
    const parsed = JSON.parse(raw) as AuthUser;
    memoryUser = parsed;
    return parsed;
  } catch {
    return null;
  }
}

export function setCachedUser(user: AuthUser | null): void {
  memoryUser = user;
  const storage = getStorage();
  if (!storage) {
    return;
  }
  if (user) {
    storage.setItem(AUTH_USER_KEY, JSON.stringify(user));
  } else {
    storage.removeItem(AUTH_USER_KEY);
  }
}

export function clearPatientCaches(patientId?: string): void {
  const storage = getStorage();
  if (!storage) {
    return;
  }
  if (patientId) {
    storage.removeItem(`${PATIENT_CACHE_PREFIX}${patientId}`);
    return;
  }
  const keysToRemove: string[] = [];
  for (let idx = 0; idx < storage.length; idx += 1) {
    const key = storage.key(idx);
    if (key && key.startsWith(PATIENT_CACHE_PREFIX)) {
      keysToRemove.push(key);
    }
  }
  for (const key of keysToRemove) {
    storage.removeItem(key);
  }
}

export function setPatientCache(patientId: string, value: unknown): void {
  const storage = getStorage();
  if (!storage) {
    return;
  }
  try {
    storage.setItem(`${PATIENT_CACHE_PREFIX}${patientId}`, JSON.stringify(value));
  } catch {
    // Ignore storage quota errors
  }
}

export function getPatientCache<T>(patientId: string): T | null {
  const storage = getStorage();
  const raw = storage?.getItem(`${PATIENT_CACHE_PREFIX}${patientId}`);
  if (!raw) {
    return null;
  }
  try {
    return JSON.parse(raw) as T;
  } catch {
    return null;
  }
}

export function clearSession(): void {
  memoryToken = null;
  memoryUser = null;
  const storage = getStorage();
  if (!storage) {
    return;
  }
  storage.removeItem(ACCESS_TOKEN_KEY);
  storage.removeItem(AUTH_USER_KEY);
  clearPatientCaches();
}

export function getRoleDisplayLabel(user: Pick<AuthUser, "role" | "full_name" | "username">): string {
  const roleLabel = user.role === "ADMIN" ? "Quản trị viên" : "Bác sĩ";
  const displayName = (user.full_name || user.username || "").trim().toLowerCase();
  if (displayName === roleLabel.toLowerCase()) {
    return user.username;
  }
  return roleLabel;
}

export function getSavedTheme(): ThemeMode | null {
  const storage = getStorage();
  const raw = storage?.getItem(THEME_KEY);
  return raw === "light" || raw === "dark" ? raw : null;
}

export function saveTheme(theme: ThemeMode): void {
  const storage = getStorage();
  storage?.setItem(THEME_KEY, theme);
  if (typeof document !== "undefined") {
    document.documentElement.setAttribute("data-theme", theme);
  }
}
