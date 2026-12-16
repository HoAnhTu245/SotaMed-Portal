import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, resolve } from "node:path";
import test from "node:test";

function walkTsxFiles(dir) {
  const results = [];
  for (const entry of readdirSync(dir)) {
    const full = join(dir, entry);
    if (statSync(full).isDirectory()) {
      results.push(...walkTsxFiles(full));
    } else if (full.endsWith(".tsx")) {
      results.push(full);
    }
  }
  return results;
}

const FORBIDDEN_SPEC_CODES = [
  /\bBR-\d+/i,
  /\bADM-\d+/i,
  /\bEX-\d+/i,
  /\bHITL\b/,
  /\bFAILED\b/,
  /\bREAD_ONLY\b/,
  /\bMVP\b/,
];

const FORBIDDEN_DOCTOR_ACRONYMS = [
  /\bEHR\b/,
  /\bPHI\b/,
  /\bFHIR\b/,
  /\bOCR\b/,
  /\bBHYT\b/,
  /\bCCCD\b/,
  /\bSĐT\b/,
  /\bBMI\b/,
  /\bHbA1c\b/,
  /\beGFR\b/,
  /\bUACR\b/,
  /\bAI\b/,
];

test("package.json excludes external UI, icon, and animation libraries", () => {
  const pkgPath = resolve(import.meta.dirname, "..", "package.json");
  const pkg = JSON.parse(readFileSync(pkgPath, "utf8"));
  const allDeps = { ...(pkg.dependencies ?? {}), ...(pkg.devDependencies ?? {}) };
  for (const forbidden of ["lucide-react", "framer-motion", "@mui/material", "antd", "shadcn"]) {
    assert.equal(
      Object.hasOwn(allDeps, forbidden),
      false,
      `Forbidden package installed: ${forbidden}`,
    );
  }
});

test("UI TSX components exclude internal spec codes and Doctor Portal excludes clinical acronyms", () => {
  const srcRoot = resolve(import.meta.dirname, "..", "src");
  const files = walkTsxFiles(srcRoot);
  assert.ok(files.length > 0);

  for (const file of files) {
    const content = readFileSync(file, "utf8");
    // Strip import statements & className/attribute identifiers when checking user-facing copy
    const lines = content
      .split("\n")
      .filter((line) => !line.trim().startsWith("import "))
      .join("\n");

    for (const pat of FORBIDDEN_SPEC_CODES) {
      assert.equal(
        pat.test(lines),
        false,
        `Forbidden spec/status code ${pat} found in ${file}`,
      );
    }

    // Extract JSX text content between >...< to check Doctor Portal visible copy
    const jsxTextMatches = Array.from(lines.matchAll(/>([^<>{}]+)</g)).map((m) => m[1]);
    const visibleText = jsxTextMatches.join(" ");
    for (const pat of FORBIDDEN_DOCTOR_ACRONYMS) {
      assert.equal(
        pat.test(visibleText),
        false,
        `Forbidden clinical acronym ${pat} found in visible JSX copy of ${file}`,
      );
    }
  }
});
