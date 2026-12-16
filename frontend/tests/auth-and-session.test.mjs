import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, resolve } from "node:path";
import test from "node:test";

import {
  clearPatientCaches,
  clearSession,
  getAccessToken,
  getCachedUser,
  getPatientCache,
  getRoleDisplayLabel,
  setAccessToken,
  setCachedUser,
  setPatientCache,
} from "../src/lib/auth.ts";

function installMockSessionStorage() {
  const store = new Map();
  globalThis.sessionStorage = {
    get length() {
      return store.size;
    },
    clear() {
      store.clear();
    },
    getItem(key) {
      return store.has(key) ? store.get(key) : null;
    },
    key(index) {
      return Array.from(store.keys())[index] ?? null;
    },
    removeItem(key) {
      store.delete(key);
    },
    setItem(key, value) {
      store.set(key, String(value));
    },
  };
  return store;
}

function walkFiles(dir) {
  const results = [];
  for (const entry of readdirSync(dir)) {
    const full = join(dir, entry);
    if (statSync(full).isDirectory()) {
      results.push(...walkFiles(full));
    } else if (full.endsWith(".ts") || full.endsWith(".tsx")) {
      results.push(full);
    }
  }
  return results;
}

test("auth session stores strictly in sessionStorage and clears PHI caches", () => {
  const store = installMockSessionStorage();
  clearSession();

  setAccessToken("jwt-token-123");
  setCachedUser({
    id: 2,
    username: "bs.hang",
    full_name: "BS. Hằng",
    role: "DOCTOR",
    practitioner_id: "pr-hang",
    is_active: true,
  });
  setPatientCache("SYN-001", { summary_status: "unseen" });

  assert.equal(getAccessToken(), "jwt-token-123");
  assert.equal(getCachedUser()?.username, "bs.hang");
  assert.deepEqual(getPatientCache("SYN-001"), { summary_status: "unseen" });
  assert.equal(store.get("access_token"), "jwt-token-123");

  clearPatientCaches("SYN-001");
  assert.equal(getPatientCache("SYN-001"), null);

  setPatientCache("SYN-002", { summary_status: "confirmed" });
  clearSession();
  assert.equal(getAccessToken(), null);
  assert.equal(getCachedUser(), null);
  assert.equal(getPatientCache("SYN-002"), null);
  assert.equal(store.size, 0);
});

test("getRoleDisplayLabel avoids duplicating role when full_name equals role label", () => {
  assert.equal(
    getRoleDisplayLabel({ role: "DOCTOR", full_name: "BS. Hằng", username: "bs.hang" }),
    "Bác sĩ",
  );
  assert.equal(
    getRoleDisplayLabel({ role: "ADMIN", full_name: "Quản trị viên", username: "admin" }),
    "admin",
  );
});

test("frontend source never references localStorage", () => {
  const srcRoot = resolve(import.meta.dirname, "..", "src");
  for (const file of walkFiles(srcRoot)) {
    const content = readFileSync(file, "utf8");
    assert.equal(
      content.includes("localStorage"),
      false,
      `Forbidden localStorage usage found in ${file}`,
    );
  }
});
