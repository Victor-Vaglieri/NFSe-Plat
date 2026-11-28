import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const frontendRoot = path.resolve(__dirname, "..");
const repoRoot = path.resolve(frontendRoot, "..");
const srcRoot = path.join(frontendRoot, "src");

function listSourceFiles(dir: string): string[] {
  const results: string[] = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const fullPath = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      results.push(...listSourceFiles(fullPath));
    } else if (/\.(ts|tsx|js|jsx)$/.test(entry.name)) {
      results.push(fullPath);
    }
  }
  return results;
}

describe("Static Source & Documentation Guardrails", () => {
  it("contains zero forbidden legacy patterns in frontend/src/**", () => {
    const files = listSourceFiles(srcRoot);
    assert.ok(files.length > 0, "Expected frontend/src files to exist");

    const forbiddenPatterns: Array<{ label: string; regex: RegExp }> = [
      { label: 'accept=".xml"', regex: /accept=["']\.xml["']/i },
      { label: "/invoices/upload/ (trailing slash)", regex: /\/invoices\/upload\// },
      { label: "/uploads/ direct public link", regex: /\/uploads\// },
      { label: "file_path direct URL interpolation", regex: /file_path\.replace\(/ },
      { label: 'localStorage.getItem("token")', regex: /localStorage\.getItem\(\s*["']token["']\s*\)/ },
      { label: 'localStorage.setItem("token"', regex: /localStorage\.setItem\(\s*["']token["']/ },
      { label: 'sessionStorage.setItem("token"', regex: /sessionStorage\.setItem\(\s*["']token["']/ },
      { label: "dead service-orders status patch route", regex: /service-orders\/[^"'`]+\/status/ },
    ];

    const violations: string[] = [];
    for (const filePath of files) {
      const content = fs.readFileSync(filePath, "utf-8");
      const rel = path.relative(frontendRoot, filePath);
      for (const rule of forbiddenPatterns) {
        if (rule.regex.test(content)) {
          violations.push(`${rel}: matched forbidden pattern ${rule.label}`);
        }
      }
    }

    assert.deepEqual(violations, [], `Found forbidden legacy frontend patterns:\n${violations.join("\n")}`);
  });

  it("contains zero literal markdown backticks in JSX visible text and resets file inputs after upload", () => {
    const tsxFiles = listSourceFiles(srcRoot).filter((f) => f.endsWith(".tsx"));
    const backtickViolations: string[] = [];
    const literalMarkdownCodeInJsx = /`[A-Za-z0-9_.=-]+`|`\{[A-Za-z0-9_.]+\}`/;

    for (const filePath of tsxFiles) {
      const lines = fs.readFileSync(filePath, "utf-8").split(/\r?\n/);
      const rel = path.relative(frontendRoot, filePath);
      lines.forEach((line, idx) => {
        const trimmed = line.trim();
        // Skip JS template literals in expressions/attributes/assignments
        if (trimmed.includes("className={`") || trimmed.includes("__html:") || trimmed.includes("return `")) {
          return;
        }
        if (literalMarkdownCodeInJsx.test(trimmed)) {
          backtickViolations.push(`${rel}:${idx + 1}: ${trimmed}`);
        }
      });
    }

    assert.deepEqual(
      backtickViolations,
      [],
      `Found literal backticks in JSX text:\n${backtickViolations.join("\n")}`,
    );

    const dashboardSrc = fs.readFileSync(path.join(srcRoot, "app", "dashboard", "page.tsx"), "utf-8");
    assert.match(dashboardSrc, /\.current\.value\s*=\s*""/, "dashboard/page.tsx must clear DOM file input after upload");

    const osSrc = fs.readFileSync(path.join(srcRoot, "app", "service-orders", "page.tsx"), "utf-8");
    assert.match(osSrc, /\.current\.value\s*=\s*""/, "service-orders/page.tsx must clear DOM file input after upload");
  });

  it("uses canonical root contracts/api-contract.json, fiscal-settings page, .env.example, and updated README", () => {
    assert.equal(
      fs.existsSync(path.join(repoRoot, "contracts", "api-contract.json")),
      true,
      "Root contracts/api-contract.json must exist",
    );
    assert.equal(
      fs.existsSync(path.join(frontendRoot, "contracts", "api-contract.json")),
      false,
      "Duplicate frontend/contracts/api-contract.json must not exist",
    );

    assert.equal(
      fs.existsSync(path.join(srcRoot, "app", "fiscal-settings", "page.tsx")),
      true,
      "frontend/src/app/fiscal-settings/page.tsx must exist",
    );

    const envExamplePath = path.join(frontendRoot, ".env.example");
    assert.equal(fs.existsSync(envExamplePath), true, "frontend/.env.example must exist");
    const envText = fs.readFileSync(envExamplePath, "utf-8");
    assert.match(envText, /NEXT_PUBLIC_API_URL=/);
    assert.match(envText, /NEXT_PUBLIC_AUTH_MODE=/);
    assert.match(envText, /BACKEND_PROXY_TARGET=/);

    const readmeText = fs.readFileSync(path.join(repoRoot, "README.md"), "utf-8");
    assert.doesNotMatch(readmeText, /Next\.js 14/);
    assert.match(readmeText, /Next\.js 16/);
    assert.match(readmeText, /NEXT_PUBLIC_API_URL/);
    assert.match(readmeText, /NEXT_PUBLIC_AUTH_MODE/);
    assert.match(readmeText, /BACKEND_PROXY_TARGET/);
    assert.match(readmeText, /\/fiscal-settings/);
    assert.match(readmeText, /contracts\/api-contract\.json/);
  });
});
