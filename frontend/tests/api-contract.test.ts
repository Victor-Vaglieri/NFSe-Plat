import assert from "node:assert/strict";
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { after, before, beforeEach, describe, it } from "node:test";
import { fileURLToPath } from "node:url";

import {
  buildNextRewrites,
  getApiBaseUrl,
  getAuthMode,
  getCapabilities,
} from "../src/lib/config.ts";
import {
  clearSession,
  decodeJwtPayload,
  ensureSession,
  getSessionState,
  login,
  logout,
} from "../src/lib/auth.ts";
import {
  ApiError,
  createContract,
  createServiceOrder,
  downloadInvoicePdf,
  downloadInvoiceXml,
  downloadReportPdf,
  downloadServiceOrderFile,
  downloadSped,
  getTenantFiscalSettings,
  listInvoices,
  patchInvoiceFiscalData,
  putTenantFiscalSettings,
  registerAccount,
  updateContractStatus,
  uploadInvoicePdf,
} from "../src/lib/api.ts";
import {
  buildFiscalSettingsFormState,
  buildInvoiceFiscalDataPatch,
  formatContractStartDateIso,
  getIndAtivSelectOptions,
  getTaxRegimeSelectOptions,
  isSimulatedInvoice,
  parseApiErrorDetail,
  validateAndNormalizeTenantFiscalSettings,
  validateCnpj,
  validateCpf,
  validateInvoiceUploadFile,
  validateServiceOrderAttachmentFile,
} from "../src/lib/validators.ts";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const contractPath = path.resolve(__dirname, "../../contracts/api-contract.json");
const contract = JSON.parse(fs.readFileSync(contractPath, "utf-8"));

function makeUnsignedJwt(payload: Record<string, unknown>): string {
  const header = Buffer.from(JSON.stringify({ alg: "HS256", typ: "JWT" })).toString("base64url");
  const body = Buffer.from(JSON.stringify(payload)).toString("base64url");
  return `${header}.${body}.sig`;
}

function createStorageTrap() {
  const calls: string[] = [];
  const storage = {
    getItem(key: string) {
      calls.push(`get:${key}`);
      return null;
    },
    setItem(key: string, value: string) {
      calls.push(`set:${key}=${value}`);
    },
    removeItem(key: string) {
      calls.push(`remove:${key}`);
    },
    clear() {
      calls.push("clear");
    },
  };
  return { storage, calls };
}

function createCookieFetchWrapper(baseFetch: typeof fetch) {
  const cookieJar = new Map<string, string>();
  const recorded: Array<{ url: string; method: string; credentials?: RequestCredentials; headers: Record<string, string> }> = [];

  const wrapped: typeof fetch = async (input, init) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
    const headers = new Headers(init?.headers);
    const plainHeaders: Record<string, string> = {};
    headers.forEach((v, k) => {
      plainHeaders[k.toLowerCase()] = v;
    });

    recorded.push({
      url,
      method: (init?.method || "GET").toUpperCase(),
      credentials: init?.credentials,
      headers: plainHeaders,
    });

    if (init?.credentials === "include" && cookieJar.size > 0) {
      const cookieHeader = Array.from(cookieJar.entries())
        .map(([k, v]) => `${k}=${v}`)
        .join("; ");
      headers.set("cookie", cookieHeader);
    }

    const res = await baseFetch(url, { ...init, headers });
    const setCookies = typeof res.headers.getSetCookie === "function" ? res.headers.getSetCookie() : [];
    for (const sc of setCookies) {
      const [pair] = sc.split(";");
      const eqIdx = pair.indexOf("=");
      if (eqIdx > 0) {
        const k = pair.slice(0, eqIdx).trim();
        const v = pair.slice(eqIdx + 1).trim();
        if (sc.toLowerCase().includes("max-age=0") || v === "") {
          cookieJar.delete(k);
        } else {
          cookieJar.set(k, v);
        }
      }
    }
    return res;
  };

  return { wrapped, cookieJar, recorded };
}

describe("Shared API Contract fixture & Config/Capabilities", () => {
  it("loads canonical root contracts/api-contract.json and matches config capabilities", () => {
    assert.equal(contract.authModes.cookie.webStorageTokens, false);
    assert.equal(contract.authModes.bearer.webStorageTokens, false);
    assert.equal(contract.authModes.bearer.inMemoryOnly, true);
    assert.equal(contract.uploads.invoice.path, "/api/v1/invoices/upload");

    assert.deepEqual(getCapabilities("cookie"), contract.authModes.cookie.capabilities);
    assert.deepEqual(getCapabilities("bearer"), contract.authModes.bearer.capabilities);
  });

  it("normalizes API base URL and builds optional same-origin Next.js proxy rewrites", () => {
    process.env.NEXT_PUBLIC_API_URL = "http://localhost:8000/api/v1/";
    assert.equal(getApiBaseUrl(), "http://localhost:8000/api/v1");

    process.env.NEXT_PUBLIC_API_URL = "/api/backend/api/v1/";
    assert.equal(getApiBaseUrl(), "/api/backend/api/v1");

    assert.deepEqual(buildNextRewrites(undefined), []);
    assert.deepEqual(buildNextRewrites("   "), []);
    assert.deepEqual(buildNextRewrites("http://localhost:8080/"), [
      {
        source: "/api/backend/:path*",
        destination: "http://localhost:8080/:path*",
      },
    ]);
  });

  it("defaults auth mode to cookie and recognizes bearer case-insensitively", () => {
    delete process.env.NEXT_PUBLIC_AUTH_MODE;
    assert.equal(getAuthMode(), "cookie");
    process.env.NEXT_PUBLIC_AUTH_MODE = "BEARER";
    assert.equal(getAuthMode(), "bearer");
  });
});

describe("Validators, Normalizers, Legacy Fiscal Options & Error Parsers", () => {
  it("validates CPF and CNPJ check digits and rejects repeated digits", () => {
    assert.equal(validateCpf("52998224725"), "52998224725");
    assert.equal(validateCpf("529.982.247-25"), "52998224725");
    assert.equal(validateCpf("11111111111"), null);
    assert.equal(validateCpf("52998224726"), null);

    assert.equal(validateCnpj("11.222.333/0001-81"), "11222333000181");
    assert.equal(validateCnpj("00000000000000"), null);
    assert.equal(validateCnpj("11222333000182"), null);
  });

  it("validates invoice PDF uploads and OS attachment uploads", () => {
    assert.equal(
      validateInvoiceUploadFile({ name: "nfse.xml", size: 512, type: "application/xml" }).ok,
      false,
    );
    assert.equal(
      validateInvoiceUploadFile({ name: "huge.pdf", size: 10 * 1024 * 1024 + 1, type: "application/pdf" }).ok,
      false,
    );
    assert.equal(
      validateInvoiceUploadFile({ name: "empty.pdf", size: 0, type: "application/pdf" }).ok,
      false,
    );
    assert.equal(
      validateInvoiceUploadFile({ name: "nota.pdf", size: 2048, type: "application/pdf" }).ok,
      true,
    );

    assert.equal(
      validateServiceOrderAttachmentFile({ name: "doc.pdf", size: 1024, type: "application/pdf" }).ok,
      true,
    );
    assert.equal(
      validateServiceOrderAttachmentFile({ name: "foto.jpg", size: 1024, type: "image/jpeg" }).ok,
      true,
    );
    assert.equal(
      validateServiceOrderAttachmentFile({ name: "foto.png", size: 1024, type: "image/png" }).ok,
      true,
    );
    assert.equal(
      validateServiceOrderAttachmentFile({ name: "script.exe", size: 1024, type: "application/octet-stream" }).ok,
      false,
    );
  });

  it("formats contract start_date as ISO LocalDateTime compatible with Java & Python", () => {
    assert.match(formatContractStartDateIso("2026-05-10"), /^2026-05-10T00:00:00$/);
    assert.match(formatContractStartDateIso(), /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$/);
  });

  it("preserves legacy unsupported tax_regime and ind_ativ without silent replacement and offers supported options without trapping", () => {
    const legacyState = buildFiscalSettingsFormState({
      id: 10,
      name: "Legado Ltda",
      cnpj: "11222333000181",
      tax_regime: "SIMPLES_NACIONAL",
      ind_ativ: "3",
      cprb_enabled: true,
    });
    assert.equal(legacyState.tax_regime, "SIMPLES_NACIONAL");
    assert.equal(legacyState.ind_ativ, "3");
    assert.equal(legacyState.cprb_enabled, true);

    const regimeOpts = getTaxRegimeSelectOptions(legacyState.tax_regime);
    assert.equal(regimeOpts.some((o) => o.value === "SIMPLES_NACIONAL" && o.isLegacyUnsupported), true);
    assert.equal(regimeOpts.some((o) => o.value === "LUCRO_PRESUMIDO" && !o.isLegacyUnsupported), true);

    const ativOpts = getIndAtivSelectOptions(legacyState.ind_ativ);
    assert.equal(ativOpts.some((o) => o.value === "3" && o.isLegacyUnsupported), true);
    assert.equal(ativOpts.some((o) => o.value === "1" && !o.isLegacyUnsupported), true);

    // Unset values remain empty string (not silently overwritten) until user chooses supported option
    const unsetState = buildFiscalSettingsFormState({ id: 11, tax_regime: null, ind_ativ: null });
    assert.equal(unsetState.tax_regime, "");
    assert.equal(unsetState.ind_ativ, "");
    assert.equal(getTaxRegimeSelectOptions("").some((o) => o.value === "LUCRO_PRESUMIDO"), true);
    assert.equal(getIndAtivSelectOptions("").some((o) => o.value === "1"), true);
  });

  it("validates and normalizes tenant fiscal settings with H2 scope and zero tenant_id", () => {
    const valid = validateAndNormalizeTenantFiscalSettings({
      uf: "sp",
      cod_mun: "355030-8",
      inscricao_municipal: "  12345  ",
      inscricao_estadual: "   ",
      suframa: "",
      tax_regime: "LUCRO_PRESUMIDO",
      ind_ativ: "1",
      cprb_enabled: false,
      is_financial_institution: false,
      accountant_name: "Maria Contadora",
      accountant_cpf: "529.982.247-25",
      accountant_crc: "1SP123456/O-1",
      accountant_cnpj: "11.222.333/0001-81",
      accountant_phone: "(11) 98765-4321",
      accountant_email: "maria@contabil.com.br",
      accountant_cod_mun: "3550308",
      pis_darf_cod_rec: "8109-02",
      cofins_darf_cod_rec: "217201",
    });

    assert.equal(Object.keys(valid.errors).length, 0);
    assert.equal(valid.payload.uf, "SP");
    assert.equal(valid.payload.cod_mun, "3550308");
    assert.equal(valid.payload.inscricao_municipal, "12345");
    assert.equal(valid.payload.inscricao_estadual, null);
    assert.equal(valid.payload.suframa, null);
    assert.equal(valid.payload.accountant_cpf, "52998224725");
    assert.equal(valid.payload.accountant_cnpj, "11222333000181");
    assert.equal(valid.payload.accountant_phone, "11987654321");
    assert.equal(valid.payload.pis_darf_cod_rec, "810902");
    assert.equal("tenant_id" in (valid.payload as unknown as Record<string, unknown>), false);

    const invalidH2 = validateAndNormalizeTenantFiscalSettings({
      uf: "XX",
      cod_mun: "123",
      inscricao_municipal: "",
      inscricao_estadual: "",
      suframa: "",
      tax_regime: "SIMPLES_NACIONAL",
      ind_ativ: "3",
      cprb_enabled: true,
      is_financial_institution: true,
      accountant_name: "",
      accountant_cpf: "11111111111",
      accountant_crc: "",
      accountant_cnpj: "11111111111111",
      accountant_phone: "1234567890123",
      accountant_email: "a".repeat(45) + "@example.com",
      accountant_cod_mun: "123",
      pis_darf_cod_rec: "123",
      cofins_darf_cod_rec: "12345",
    });
    assert.ok(invalidH2.errors.uf);
    assert.ok(invalidH2.errors.cod_mun);
    assert.ok(invalidH2.errors.tax_regime);
    assert.ok(invalidH2.errors.ind_ativ);
    assert.ok(invalidH2.errors.cprb_enabled);
    assert.ok(invalidH2.errors.is_financial_institution);
    assert.ok(invalidH2.errors.accountant_cpf);
    assert.ok(invalidH2.errors.accountant_cnpj);
    assert.ok(invalidH2.errors.accountant_email);
    assert.ok(invalidH2.errors.pis_darf_cod_rec);
    assert.ok(invalidH2.errors.cofins_darf_cod_rec);
  });

  it("builds partial invoice fiscal PATCH without inventing tax defaults, enforces B2B 0150 & SIMULADA guard", () => {
    const simulated = { id: 1, status: "SIMULADA", is_simulated: true };
    assert.equal(isSimulatedInvoice(simulated), true);
    const simRes = buildInvoiceFiscalDataPatch(simulated, { cst_pis: "01" });
    assert.ok(simRes.errors.status);

    const original = {
      id: 2,
      status: "PROCESSADO",
      is_simulated: false,
      cst_pis: null,
      cst_cofins: null,
      aliq_pis: null,
      aliq_cofins: null,
      vl_bc_pis: null,
      vl_bc_cofins: null,
      vl_iss: null,
      cod_item: null,
      cod_lst: null,
      nat_rec: null,
      issue_date: null,
      recipient_cnpj: null,
      recipient_name: null,
      recipient_cod_pais: null,
      recipient_cod_mun: null,
      recipient_address: null,
    };

    const partial = buildInvoiceFiscalDataPatch(original, {
      cst_pis: "01",
      aliq_pis: "0.65",
      cod_item: "SERV|CONSULTORIA",
    });
    assert.equal(Object.keys(partial.errors).length, 0);
    assert.deepEqual(partial.payload, {
      cst_pis: "01",
      aliq_pis: 0.65,
      cod_item: "SERV-CONSULTORIA",
    });
    assert.equal("cst_cofins" in partial.payload, false);
    assert.equal("nat_rec" in partial.payload, false);

    const bad = buildInvoiceFiscalDataPatch(original, {
      cst_pis: "99",
      aliq_pis: "-1",
      nat_rec: "12",
      recipient_cnpj: "11.222.333/0001-81",
      recipient_cod_pais: "99999",
    });
    assert.ok(bad.errors.cst_pis);
    assert.ok(bad.errors.aliq_pis);
    assert.ok(bad.errors.nat_rec);
    assert.ok(bad.errors.recipient_name);
    assert.ok(bad.errors.recipient_cod_pais);
    assert.ok(bad.errors.recipient_cod_mun);
    assert.ok(bad.errors.recipient_address);

    const withB2b = {
      ...original,
      recipient_cnpj: "11222333000181",
      recipient_name: "Tomador Ltda",
      recipient_cod_pais: "01058",
      recipient_cod_mun: "3550308",
      recipient_address: "Av Paulista 1000",
    };
    const cleared = buildInvoiceFiscalDataPatch(withB2b, {
      recipient_cnpj: "",
      recipient_name: "",
      recipient_cod_pais: "",
      recipient_cod_mun: "",
      recipient_address: "",
    });
    assert.equal(Object.keys(cleared.errors).length, 0);
    assert.equal(cleared.payload.recipient_cnpj, null);
    assert.equal(cleared.payload.recipient_name, null);
    assert.equal(cleared.payload.recipient_cod_pais, null);
    assert.equal(cleared.payload.recipient_cod_mun, null);
    assert.equal(cleared.payload.recipient_address, null);
  });

  it("parses string, FastAPI Pydantic array, and H2 structured object error envelopes", () => {
    const strErr = parseApiErrorDetail("Acesso negado.", "Erro");
    assert.equal(strErr.message, "Acesso negado.");

    const pydanticErr = parseApiErrorDetail(
      [{ loc: ["body", "accountant_cpf"], msg: "CPF inválido." }],
      "Erro",
    );
    assert.equal(pydanticErr.fieldErrors.accountant_cpf, "CPF inválido.");

    const h2Err = parseApiErrorDetail(
      {
        message: "Dados fiscais inválidos.",
        errors: [
          { field: "tax_regime", reason: "Apenas LUCRO_PRESUMIDO é suportado." },
          { field: "nat_rec", reason: "nat_rec deve conter exatamente 3 dígitos." },
        ],
      },
      "Erro",
    );
    assert.equal(h2Err.message, "Dados fiscais inválidos.");
    assert.equal(h2Err.fieldErrors.tax_regime, "Apenas LUCRO_PRESUMIDO é suportado.");
    assert.equal(h2Err.fieldErrors.nat_rec, "nat_rec deve conter exatamente 3 dígitos.");
  });
});

describe("Python Cookie + CSRF Mode Contract (real HTTP mock server)", () => {
  let server: http.Server;
  let baseUrl = "";
  let refreshCount = 0;
  let accessExpired = false;
  let logoutCalled = false;
  let lastUploadPath = "";
  let lastContractBody: Record<string, unknown> | null = null;
  let lastOsContentType = "";
  let nextTotalCountHeader: string | null | undefined = "42";
  let originalFetch: typeof fetch;
  let cookieHarness: ReturnType<typeof createCookieFetchWrapper>;
  let localTrap: ReturnType<typeof createStorageTrap>;
  let sessionTrap: ReturnType<typeof createStorageTrap>;

  before(async () => {
    originalFetch = globalThis.fetch;
    server = http.createServer(async (req, res) => {
      const url = new URL(req.url || "/", "http://127.0.0.1");
      const method = req.method || "GET";
      const cookieHeader = req.headers.cookie || "";
      const cookies = Object.fromEntries(
        cookieHeader
          .split(";")
          .map((p) => p.trim())
          .filter(Boolean)
          .map((p) => {
            const idx = p.indexOf("=");
            return [p.slice(0, idx), p.slice(idx + 1)];
          }),
      );
      const csrfHeader = req.headers["x-csrf-token"];

      const chunks: Buffer[] = [];
      for await (const chunk of req) {
        chunks.push(Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk));
      }
      const rawBody = Buffer.concat(chunks);

      const sendJson = (status: number, body: unknown, extraHeaders: Record<string, string | string[]> = {}) => {
        res.writeHead(status, { "Content-Type": "application/json", ...extraHeaders });
        res.end(JSON.stringify(body));
      };

      const isMutating = ["POST", "PUT", "PATCH", "DELETE"].includes(method);
      const isPublic =
        url.pathname === "/api/v1/auth/login" ||
        url.pathname === "/api/v1/auth/register" ||
        url.pathname === "/api/v1/auth/csrf";

      if (url.pathname === "/api/v1/auth/csrf" && method === "GET") {
        const token = cookies.csrf_token || "csrf-boot-1";
        return sendJson(200, { csrf_token: token }, {
          "Set-Cookie": [`csrf_token=${token}; Path=/; SameSite=Lax`],
        });
      }

      if (url.pathname === "/api/v1/auth/login" && method === "POST") {
        return sendJson(
          200,
          {
            user: {
              id: 1,
              email: "admin@empresa.com",
              full_name: "Admin",
              tenant_id: 10,
              role: "TENANT_ADMIN",
              is_superuser: false,
              is_active: true,
            },
            csrf_token: "csrf-login-1",
            expires_in: 900,
          },
          {
            "Set-Cookie": [
              "access_token=py-access-1; HttpOnly; Path=/",
              "refresh_token=py-refresh-1; HttpOnly; Path=/",
              "csrf_token=csrf-login-1; Path=/",
            ],
          },
        );
      }

      if (url.pathname === "/api/v1/auth/refresh" && method === "POST") {
        if (!csrfHeader || csrfHeader !== cookies.csrf_token) {
          return sendJson(403, { detail: "CSRF token missing or invalid." });
        }
        refreshCount += 1;
        await new Promise((r) => setTimeout(r, 25));
        accessExpired = false;
        const newCsrf = `csrf-refreshed-${refreshCount}`;
        return sendJson(
          200,
          {
            user: {
              id: 1,
              email: "admin@empresa.com",
              full_name: "Admin",
              tenant_id: 10,
              role: "TENANT_ADMIN",
              is_superuser: false,
              is_active: true,
            },
            csrf_token: newCsrf,
            expires_in: 900,
          },
          {
            "Set-Cookie": [
              `access_token=py-access-${refreshCount + 1}; HttpOnly; Path=/`,
              `refresh_token=py-refresh-${refreshCount + 1}; HttpOnly; Path=/`,
              `csrf_token=${newCsrf}; Path=/`,
            ],
          },
        );
      }

      if (url.pathname === "/api/v1/auth/logout" && method === "POST") {
        if (!csrfHeader || csrfHeader !== cookies.csrf_token) {
          return sendJson(403, { detail: "CSRF token missing or invalid." });
        }
        logoutCalled = true;
        return sendJson(200, { message: "Logged out successfully" }, {
          "Set-Cookie": [
            "access_token=; Max-Age=0; Path=/",
            "refresh_token=; Max-Age=0; Path=/",
            "csrf_token=; Max-Age=0; Path=/",
          ],
        });
      }

      if (url.pathname === "/api/v1/auth/register" && method === "POST") {
        const body = JSON.parse(rawBody.toString("utf-8"));
        if (!body.full_name || (!body.invite_token && (!body.tenant_name || !body.tenant_cnpj))) {
          return sendJson(422, { detail: [{ loc: ["body", "tenant_cnpj"], msg: "tenant_cnpj obrigatório" }] });
        }
        return sendJson(201, {
          id: 2,
          email: body.email,
          full_name: body.full_name,
          tenant_id: 11,
          role: "TENANT_ADMIN",
          is_superuser: false,
        });
      }

      if (!isPublic) {
        if (!cookies.access_token || accessExpired) {
          return sendJson(401, { detail: "Not authenticated" });
        }
        if (isMutating && (!csrfHeader || csrfHeader !== cookies.csrf_token)) {
          return sendJson(403, { detail: "CSRF token missing or invalid." });
        }
      }

      if (url.pathname === "/api/v1/auth/me" && method === "GET") {
        return sendJson(200, {
          user: {
            id: 1,
            email: "admin@empresa.com",
            full_name: "Admin",
            tenant_id: 10,
            role: "TENANT_ADMIN",
            is_superuser: false,
            is_active: true,
          },
          csrf_token: cookies.csrf_token || "csrf-login-1",
          expires_in: 900,
        });
      }

      if (url.pathname === "/api/v1/invoices/" && method === "GET") {
        const extraHeaders: Record<string, string> = {};
        if (nextTotalCountHeader !== null && nextTotalCountHeader !== undefined) {
          extraHeaders["X-Total-Count"] = nextTotalCountHeader;
        }
        return sendJson(
          200,
          [
            { id: 101, invoice_number: "NF-1", total_value: 1500, status: "PROCESSADO", is_simulated: false },
            { id: 102, invoice_number: "NF-2", total_value: 800, status: "PROCESSADO", is_simulated: false },
          ],
          extraHeaders,
        );
      }

      if (url.pathname === "/api/v1/invoices/upload/" && method === "POST") {
        lastUploadPath = url.pathname;
        return sendJson(404, { detail: "Trailing slash rejected" });
      }

      if (url.pathname === "/api/v1/invoices/upload" && method === "POST") {
        lastUploadPath = url.pathname;
        return sendJson(200, {
          message: "Nota fiscal processada com sucesso!",
          invoice_id: 102,
          download_url: "/api/v1/invoices/102/file",
        });
      }

      if (url.pathname === "/api/v1/contracts/" && method === "POST") {
        lastContractBody = JSON.parse(rawBody.toString("utf-8"));
        return sendJson(200, { id: 5, ...lastContractBody, status: "ACTIVE" });
      }

      if (url.pathname === "/api/v1/contracts/5/status" && method === "PATCH") {
        const b = JSON.parse(rawBody.toString("utf-8"));
        return sendJson(200, { id: 5, status: b.status });
      }

      if (url.pathname === "/api/v1/service-orders/" && method === "POST") {
        lastOsContentType = String(req.headers["content-type"] || "");
        return sendJson(200, {
          id: 8,
          contract_id: 5,
          description: "Servico",
          value: 500,
          status: "PENDING",
          file_path: "10/service_orders/a.pdf",
        });
      }

      if (url.pathname === "/api/v1/tenant/fiscal-settings" && method === "GET") {
        return sendJson(200, {
          id: 10,
          name: "Empresa Teste",
          cnpj: "11222333000181",
          uf: "SP",
          cod_mun: "3550308",
          tax_regime: "LUCRO_PRESUMIDO",
          ind_ativ: "1",
          cprb_enabled: false,
        });
      }

      if (url.pathname === "/api/v1/tenant/fiscal-settings" && method === "PUT") {
        const body = JSON.parse(rawBody.toString("utf-8"));
        return sendJson(200, { id: 10, name: "Empresa Teste", cnpj: "11222333000181", ...body });
      }

      if (url.pathname === "/api/v1/invoices/101/fiscal-data" && method === "PATCH") {
        const body = JSON.parse(rawBody.toString("utf-8"));
        return sendJson(200, { id: 101, tenant_id: 10, ...body });
      }

      if (url.pathname === "/api/v1/invoices/999/fiscal-data" && method === "PATCH") {
        return sendJson(404, { detail: "Nota fiscal não encontrada." });
      }

      if (url.pathname === "/api/v1/invoices/101/file" && method === "GET") {
        res.writeHead(200, {
          "Content-Type": "application/pdf",
          "Content-Disposition": 'inline; filename="invoice_101.pdf"',
          "X-Content-Type-Options": "nosniff",
        });
        return res.end("%PDF-1.4\n");
      }

      if (url.pathname === "/api/v1/invoices/101/xml" && method === "GET") {
        res.writeHead(200, {
          "Content-Type": "application/xml",
          "Content-Disposition": 'attachment; filename="invoice_101.xml"',
          "X-Content-Type-Options": "nosniff",
        });
        return res.end("<nfse/>");
      }

      if (url.pathname === "/api/v1/reports/3/download" && method === "GET") {
        res.writeHead(200, {
          "Content-Type": "application/pdf",
          "Content-Disposition": 'attachment; filename="report_2026-05_3.pdf"',
          "X-Content-Type-Options": "nosniff",
        });
        return res.end("%PDF-1.4\n");
      }

      if (url.pathname === "/api/v1/service-orders/8/file" && method === "GET") {
        res.writeHead(200, {
          "Content-Type": "application/pdf",
          "Content-Disposition": 'attachment; filename="service_order_8.pdf"',
          "X-Content-Type-Options": "nosniff",
        });
        return res.end("%PDF-1.4\n");
      }

      if (url.pathname === "/api/v1/service-orders/9/file" && method === "GET") {
        // Simulates missing Content-Disposition header (e.g., cross-origin Java without exposedHeaders) with image/png
        res.writeHead(200, {
          "Content-Type": "image/png",
          "X-Content-Type-Options": "nosniff",
        });
        return res.end(Buffer.from([0x89, 0x50, 0x4e, 0x47]));
      }

      if (url.pathname === "/api/v1/service-orders/10/file" && method === "GET") {
        res.writeHead(200, {
          "Content-Type": "image/jpeg; charset=binary",
          "X-Content-Type-Options": "nosniff",
        });
        return res.end(Buffer.from([0xff, 0xd8, 0xff]));
      }

      if (url.pathname === "/api/v1/reports/sped/2027-01" && method === "GET") {
        return sendJson(422, {
          detail: {
            message: "Competência 2027-01 não suportada (NT RFB 13/2026).",
            errors: [{ field: "reference_month", reason: "Apenas competências até 2026-12 são suportadas." }],
          },
        });
      }

      if (url.pathname === "/api/v1/reports/sped/2026-05" && method === "GET") {
        res.writeHead(200, {
          "Content-Type": "text/plain",
          "Content-Disposition": 'attachment; filename="SPED_10_2026-05.txt"',
          "X-Content-Type-Options": "nosniff",
        });
        return res.end("|0000|006|\n");
      }

      return sendJson(404, { detail: `Not found: ${method} ${url.pathname}` });
    });

    await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
    const addr = server.address();
    if (!addr || typeof addr === "string") throw new Error("Failed to bind server");
    baseUrl = `http://127.0.0.1:${addr.port}/api/v1`;
  });

  after(async () => {
    globalThis.fetch = originalFetch;
    await new Promise<void>((resolve) => server.close(() => resolve()));
  });

  beforeEach(() => {
    refreshCount = 0;
    accessExpired = false;
    logoutCalled = false;
    lastUploadPath = "";
    lastContractBody = null;
    lastOsContentType = "";
    nextTotalCountHeader = "42";
    clearSession();
    process.env.NEXT_PUBLIC_AUTH_MODE = "cookie";
    process.env.NEXT_PUBLIC_API_URL = baseUrl;

    cookieHarness = createCookieFetchWrapper(originalFetch);
    globalThis.fetch = cookieHarness.wrapped;

    localTrap = createStorageTrap();
    sessionTrap = createStorageTrap();
    Object.defineProperty(globalThis, "localStorage", { value: localTrap.storage, configurable: true });
    Object.defineProperty(globalThis, "sessionStorage", { value: sessionTrap.storage, configurable: true });
  });

  it("falls back to data.length when X-Total-Count header is missing, empty, whitespace, or invalid", async () => {
    await login("admin@empresa.com", "secret123");

    for (const badHeader of [null, "", "   ", "abc", "-5", "12.5"]) {
      nextTotalCountHeader = badHeader;
      const res = await listInvoices(50, 0);
      assert.equal(
        res.totalCount,
        2,
        `Expected fallback totalCount=2 for X-Total-Count=${JSON.stringify(badHeader)}, got ${res.totalCount}`,
      );
    }

    nextTotalCountHeader = "0";
    const zeroRes = await listInvoices(50, 0);
    assert.equal(zeroRes.totalCount, 0);

    nextTotalCountHeader = "42";
    const validRes = await listInvoices(50, 0);
    assert.equal(validRes.totalCount, 42);
  });

  it("infers OS attachment fallback file extension from Content-Type when Content-Disposition is absent", async () => {
    await login("admin@empresa.com", "secret123");

    const pngDownload = await downloadServiceOrderFile(9);
    assert.equal(pngDownload.filename, "service_order_9.png");

    const jpgDownload = await downloadServiceOrderFile(10);
    assert.equal(jpgDownload.filename, "service_order_10.jpg");
  });

  it("logs in with credentials:include, zero web storage, double-submit CSRF, single-flight refresh, and server logout", async () => {
    const session = await login("admin@empresa.com", "secret123");
    assert.equal(session.user?.role, "TENANT_ADMIN");
    assert.equal(localTrap.calls.length, 0);
    assert.equal(sessionTrap.calls.length, 0);
    assert.equal(cookieHarness.recorded[0]?.credentials, "include");

    accessExpired = true;
    const [r1, r2, r3] = await Promise.all([
      listInvoices(50, 0),
      getTenantFiscalSettings(),
      patchInvoiceFiscalData(101, { cst_pis: "01" }),
    ]);
    assert.equal(refreshCount, 1, "Concurrent 401s MUST trigger single-flight refresh exactly once");
    assert.equal(r1.totalCount, 42);
    assert.equal(r2.uf, "SP");
    assert.equal(r3.cst_pis, "01");

    const pdfFile = new File(["%PDF-1.4\n"], "nota.pdf", { type: "application/pdf" });
    const upRes = await uploadInvoicePdf(pdfFile);
    assert.equal(lastUploadPath, "/api/v1/invoices/upload");
    assert.equal(upRes.invoice_id, 102);

    await createContract({
      client_name: "ACME",
      client_cnpj: "11222333000181",
      total_value: 2000,
      start_date: "2026-05-10",
    });
    assert.equal(lastContractBody?.start_date, "2026-05-10T00:00:00");
    const toggled = await updateContractStatus(5, "INACTIVE");
    assert.equal(toggled.status, "INACTIVE");

    await createServiceOrder({
      contract_id: 5,
      description: "Consultoria",
      value: 500,
      file: new File(["%PDF-1.4\n"], "os.pdf", { type: "application/pdf" }),
    });
    assert.match(lastOsContentType, /^multipart\/form-data/);

    const reg = await registerAccount({
      full_name: "Novo Admin",
      email: "novo@empresa.com",
      password: "password123",
      tenant_name: "Nova Org",
      tenant_cnpj: "11.222.333/0001-81",
    });
    assert.equal(reg.role, "TENANT_ADMIN");

    const invPdf = await downloadInvoicePdf(101);
    assert.equal(invPdf.filename, "invoice_101.pdf");
    const invXml = await downloadInvoiceXml(101);
    assert.equal(invXml.filename, "invoice_101.xml");
    const repPdf = await downloadReportPdf(3);
    assert.equal(repPdf.filename, "report_2026-05_3.pdf");
    const osFile = await downloadServiceOrderFile(8);
    assert.equal(osFile.filename, "service_order_8.pdf");
    const spedOk = await downloadSped("2026-05");
    assert.equal(spedOk.filename, "SPED_10_2026-05.txt");

    await assert.rejects(
      () => downloadSped("2027-01"),
      (err: unknown) => {
        assert.ok(err instanceof ApiError);
        assert.equal(err.status, 422);
        assert.equal(err.fieldErrors.reference_month, "Apenas competências até 2026-12 são suportadas.");
        return true;
      },
    );

    await assert.rejects(
      () => patchInvoiceFiscalData(999, { cst_pis: "01" }),
      (err: unknown) => err instanceof ApiError && err.status === 404,
    );

    const updatedSettings = await putTenantFiscalSettings({
      uf: "SP",
      cod_mun: "3550308",
      inscricao_municipal: null,
      inscricao_estadual: null,
      suframa: null,
      tax_regime: "LUCRO_PRESUMIDO",
      ind_ativ: "1",
      cprb_enabled: false,
      is_financial_institution: false,
      accountant_name: "Maria",
      accountant_cpf: "52998224725",
      accountant_crc: "CRC123",
      accountant_cnpj: null,
      accountant_phone: null,
      accountant_email: null,
      accountant_cod_mun: null,
      pis_darf_cod_rec: null,
      cofins_darf_cod_rec: null,
    });
    assert.equal(updatedSettings.uf, "SP");

    await logout();
    assert.equal(logoutCalled, true);
    assert.equal(getSessionState().user, null);
    assert.equal(localTrap.calls.length, 0);
    assert.equal(sessionTrap.calls.length, 0);
  });
});

describe("Java Bearer Mode Contract (strict Java CORS & in-memory-only JWT)", () => {
  let server: http.Server;
  let baseUrl = "";
  let refreshOrLogoutCalled = false;
  let receivedCsrfHeader = false;
  let receivedAuthHeader = "";
  let originalFetch: typeof fetch;
  let localTrap: ReturnType<typeof createStorageTrap>;
  let sessionTrap: ReturnType<typeof createStorageTrap>;

  before(async () => {
    originalFetch = globalThis.fetch;
    server = http.createServer(async (req, res) => {
      const url = new URL(req.url || "/", "http://127.0.0.1");
      const method = req.method || "GET";
      if (req.headers["x-csrf-token"]) {
        receivedCsrfHeader = true;
      }

      const chunks: Buffer[] = [];
      for await (const chunk of req) {
        chunks.push(Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk));
      }
      const rawBody = Buffer.concat(chunks);

      const sendJson = (status: number, body: unknown) => {
        res.writeHead(status, {
          "Content-Type": "application/json",
          "Access-Control-Allow-Origin": "*",
        });
        res.end(JSON.stringify(body));
      };

      if (
        url.pathname === "/api/v1/auth/refresh" ||
        url.pathname === "/api/v1/auth/logout" ||
        url.pathname === "/api/v1/auth/me"
      ) {
        refreshOrLogoutCalled = true;
        return sendJson(401, { detail: "Endpoint not supported in Java" });
      }

      if (url.pathname === "/api/v1/auth/login" && method === "POST") {
        const body = JSON.parse(rawBody.toString("utf-8"));
        const role = body.email.includes("member") ? "MEMBER" : "TENANT_ADMIN";
        const jwt = makeUnsignedJwt({ sub: "7", tenant_id: 10, role });
        return sendJson(200, { access_token: jwt });
      }

      const auth = String(req.headers.authorization || "");
      receivedAuthHeader = auth;
      if (!auth.startsWith("Bearer ")) {
        return sendJson(401, { detail: "Autenticação obrigatória." });
      }

      const decoded = decodeJwtPayload(auth.slice(7));

      if (url.pathname === "/api/v1/tenant/fiscal-settings" && method === "GET") {
        if (decoded?.role !== "TENANT_ADMIN") {
          return sendJson(403, {
            detail: "Apenas administradores da organização podem gerenciar configurações fiscais.",
          });
        }
        return sendJson(200, {
          id: 10,
          name: "Java Corp",
          cnpj: "11222333000181",
          uf: "RJ",
          cod_mun: "3304557",
          tax_regime: "LUCRO_PRESUMIDO",
          ind_ativ: "1",
          cprb_enabled: false,
        });
      }

      if (url.pathname === "/api/v1/invoices/101/fiscal-data" && method === "PATCH") {
        const body = JSON.parse(rawBody.toString("utf-8"));
        return sendJson(200, { id: 101, tenant_id: 10, ...body });
      }

      return sendJson(404, { detail: "Not found" });
    });

    await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
    const addr = server.address();
    if (!addr || typeof addr === "string") throw new Error("Failed to bind Java mock");
    baseUrl = `http://127.0.0.1:${addr.port}/api/v1`;
  });

  after(async () => {
    globalThis.fetch = originalFetch;
    await new Promise<void>((resolve) => server.close(() => resolve()));
  });

  beforeEach(() => {
    refreshOrLogoutCalled = false;
    receivedCsrfHeader = false;
    receivedAuthHeader = "";
    clearSession();
    process.env.NEXT_PUBLIC_AUTH_MODE = "bearer";
    process.env.NEXT_PUBLIC_API_URL = baseUrl;

    globalThis.fetch = async (input, init) => {
      if (init?.credentials === "include") {
        throw new TypeError("CORS error: Access-Control-Allow-Origin is * with credentials: include");
      }
      return originalFetch(input, init);
    };

    localTrap = createStorageTrap();
    sessionTrap = createStorageTrap();
    Object.defineProperty(globalThis, "localStorage", { value: localTrap.storage, configurable: true });
    Object.defineProperty(globalThis, "sessionStorage", { value: sessionTrap.storage, configurable: true });
  });

  it("keeps JWT strictly in memory, decodes role hint, never sends CSRF or credentials:include, and blocks unsupported Java actions", async () => {
    const session = await login("admin@java.com", "secret123");
    assert.equal(session.user?.role, "TENANT_ADMIN");
    assert.equal(localTrap.calls.length, 0);
    assert.equal(sessionTrap.calls.length, 0);

    const settings = await getTenantFiscalSettings();
    assert.equal(settings.uf, "RJ");
    assert.match(receivedAuthHeader, /^Bearer /);
    assert.equal(receivedCsrfHeader, false);

    await assert.rejects(
      () =>
        registerAccount({
          full_name: "X",
          email: "x@x.com",
          password: "password123",
          tenant_name: "Org",
          tenant_cnpj: "11222333000181",
        }),
      (err: unknown) => err instanceof ApiError && err.status === 405,
    );
    await assert.rejects(
      () => updateContractStatus(1, "INACTIVE"),
      (err: unknown) => err instanceof ApiError && err.status === 405,
    );

    clearSession();
    const afterReload = await ensureSession();
    assert.equal(afterReload, null);
    assert.equal(refreshOrLogoutCalled, false);

    await login("member@java.com", "secret123");
    await assert.rejects(
      () => getTenantFiscalSettings(),
      (err: unknown) => err instanceof ApiError && err.status === 403,
    );

    await logout();
    assert.equal(getSessionState().accessToken, null);
    assert.equal(refreshOrLogoutCalled, false);
    assert.equal(localTrap.calls.length, 0);
    assert.equal(sessionTrap.calls.length, 0);
  });

  it("surfaces clear BACKEND_PROXY_TARGET diagnostic when cross-origin PATCH fails in bearer mode", async () => {
    await login("admin@java.com", "secret123");
    globalThis.fetch = async () => {
      throw new TypeError("Failed to fetch");
    };

    await assert.rejects(
      () => patchInvoiceFiscalData(101, { cst_pis: "01" }),
      (err: unknown) => {
        assert.ok(err instanceof ApiError);
        assert.match(err.message, /BACKEND_PROXY_TARGET/);
        return true;
      },
    );
  });
});
