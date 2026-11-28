import {
  clearSession,
  fetchCsrfToken,
  getCredentialsForRequest,
  getSessionState,
  refreshSession,
} from "./auth.ts";
import { getApiBaseUrl, getAuthMode, getCapabilities, isRelativeUrl } from "./config.ts";
import type {
  ContractItem,
  FieldErrorItem,
  InvoiceFiscalDataResponse,
  InvoiceFiscalDataUpdatePayload,
  InvoiceItem,
  InvoiceUploadResponse,
  RegisterPayload,
  ReportItem,
  ServiceOrderItem,
  TenantFiscalSettings,
  TenantFiscalSettingsUpdatePayload,
  UserProfile,
} from "./types.ts";
import {
  formatContractStartDateIso,
  parseApiErrorDetail,
  validateInvoiceUploadFile,
  validateServiceOrderAttachmentFile,
} from "./validators.ts";

export class ApiError extends Error {
  status: number;
  fieldErrors: Record<string, string>;
  errors: FieldErrorItem[];
  rawDetail: unknown;
  isCorsOrNetworkError: boolean;

  constructor(
    status: number,
    message: string,
    options?: {
      fieldErrors?: Record<string, string>;
      errors?: FieldErrorItem[];
      rawDetail?: unknown;
      isCorsOrNetworkError?: boolean;
    },
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.fieldErrors = options?.fieldErrors ?? {};
    this.errors = options?.errors ?? [];
    this.rawDetail = options?.rawDetail;
    this.isCorsOrNetworkError = Boolean(options?.isCorsOrNetworkError);
  }
}

const MUTATING_METHODS = new Set(["POST", "PUT", "PATCH", "DELETE"]);

function buildUrl(path: string): string {
  const base = getApiBaseUrl();
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  return `${base}${normalizedPath}`;
}

export async function apiFetch(
  path: string,
  init: RequestInit = {},
  options: { retryOnUnauthorized?: boolean; skipAuth?: boolean } = {},
): Promise<Response> {
  const mode = getAuthMode();
  const url = buildUrl(path);
  const method = (init.method || "GET").toUpperCase();
  const retryOnUnauthorized = options.retryOnUnauthorized ?? true;

  const prepareHeaders = async (): Promise<Headers> => {
    const headers = new Headers(init.headers);
    if (!options.skipAuth) {
      if (mode === "bearer") {
        const { accessToken } = getSessionState();
        if (accessToken) {
          headers.set("Authorization", `Bearer ${accessToken}`);
        }
        headers.delete("X-CSRF-Token");
      } else if (MUTATING_METHODS.has(method)) {
        let { csrfToken } = getSessionState();
        if (!csrfToken) {
          csrfToken = await fetchCsrfToken();
        }
        if (csrfToken) {
          headers.set("X-CSRF-Token", csrfToken);
        }
      }
    }
    return headers;
  };

  const execute = async (): Promise<Response> => {
    const headers = await prepareHeaders();
    try {
      return await fetch(url, {
        ...init,
        method,
        headers,
        credentials: getCredentialsForRequest(url),
      });
    } catch {
      if (mode === "bearer" && method === "PATCH" && !isRelativeUrl(url)) {
        throw new ApiError(
          0,
          "Falha de CORS/rede ao executar PATCH diretamente no backend Java. Configure BACKEND_PROXY_TARGET (ex.: http://localhost:8080) e NEXT_PUBLIC_API_URL=/api/backend/api/v1 para usar o proxy same-origin do Next.js.",
          { isCorsOrNetworkError: true },
        );
      }
      throw new ApiError(0, "Erro na conexão com o servidor.", { isCorsOrNetworkError: true });
    }
  };

  let res = await execute();

  if (res.status === 401 && !options.skipAuth) {
    if (mode === "cookie" && retryOnUnauthorized) {
      const refreshed = await refreshSession();
      if (refreshed) {
        res = await execute();
      }
    } else if (mode === "bearer") {
      clearSession();
    }
  }

  return res;
}

async function throwResponseApiError(res: Response, fallbackMessage: string): Promise<never> {
  const contentType = res.headers.get("content-type") || "";
  let detail: unknown = undefined;
  if (contentType.includes("application/json")) {
    const data = (await res.json().catch(() => ({}))) as Record<string, unknown>;
    detail = data.detail ?? data.message ?? data;
  } else {
    const text = (await res.text().catch(() => "")).trim();
    if (text) {
      try {
        const parsedJson = JSON.parse(text) as Record<string, unknown>;
        detail = parsedJson.detail ?? parsedJson.message ?? parsedJson;
      } catch {
        detail = text;
      }
    }
  }
  const parsed = parseApiErrorDetail(detail, fallbackMessage);
  throw new ApiError(res.status, parsed.message, {
    fieldErrors: parsed.fieldErrors,
    errors: parsed.errors,
    rawDetail: detail,
  });
}

export async function apiJson<T>(
  path: string,
  init: RequestInit = {},
  options: { fallbackError?: string; skipAuth?: boolean } = {},
): Promise<{ data: T; headers: Headers; status: number }> {
  const res = await apiFetch(path, init, { skipAuth: options.skipAuth });
  if (!res.ok) {
    await throwResponseApiError(res, options.fallbackError || "Erro na requisição.");
  }
  const data = (await res.json()) as T;
  return { data, headers: res.headers, status: res.status };
}

function parseFilenameFromContentDisposition(headerValue: string | null, fallback: string): string {
  if (!headerValue) return fallback;
  const utf8Match = /filename\*=UTF-8''([^;]+)/i.exec(headerValue);
  if (utf8Match?.[1]) {
    try {
      return decodeURIComponent(utf8Match[1].replace(/["']/g, ""));
    } catch {
      return utf8Match[1].replace(/["']/g, "");
    }
  }
  const asciiMatch = /filename="?([^";]+)"?/i.exec(headerValue);
  if (asciiMatch?.[1]) {
    return asciiMatch[1].trim();
  }
  return fallback;
}

function inferExtensionFromContentType(contentType: string): string {
  const normalized = contentType.split(";")[0].trim().toLowerCase();
  switch (normalized) {
    case "application/pdf":
      return ".pdf";
    case "image/png":
      return ".png";
    case "image/jpeg":
    case "image/jpg":
      return ".jpg";
    case "application/xml":
    case "text/xml":
      return ".xml";
    case "text/plain":
      return ".txt";
    default:
      return ".bin";
  }
}

export async function apiBlobDownload(
  path: string,
  fallbackFilename: string,
): Promise<{ blob: Blob; filename: string; contentType: string }> {
  const res = await apiFetch(path, { method: "GET" });
  if (!res.ok) {
    await throwResponseApiError(res, "Não foi possível baixar o arquivo.");
  }
  const blob = await res.blob();
  const contentType = res.headers.get("content-type") || blob.type || "application/octet-stream";
  const resolvedFallback = /\.[a-z0-9]{1,8}$/i.test(fallbackFilename)
    ? fallbackFilename
    : `${fallbackFilename}${inferExtensionFromContentType(contentType)}`;
  const filename = parseFilenameFromContentDisposition(
    res.headers.get("content-disposition"),
    resolvedFallback,
  );
  return { blob, filename, contentType };
}

export function triggerBlobDownload(blob: Blob, filename: string, openInNewTab = false): void {
  const objectUrl = URL.createObjectURL(blob);
  try {
    if (openInNewTab) {
      window.open(objectUrl, "_blank", "noopener,noreferrer");
    } else {
      const link = document.createElement("a");
      link.href = objectUrl;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
    }
  } finally {
    setTimeout(() => URL.revokeObjectURL(objectUrl), 15_000);
  }
}

// --- Domain API Helpers ---

export async function registerAccount(payload: RegisterPayload): Promise<UserProfile> {
  if (!getCapabilities().canRegister) {
    throw new ApiError(
      405,
      "Cadastro self-service não está disponível no backend Java (modo Bearer). Solicite acesso ao administrador.",
    );
  }
  const { data } = await apiJson<UserProfile>(
    "/auth/register",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
    { fallbackError: "Erro ao concluir cadastro.", skipAuth: true },
  );
  return data;
}

export async function listInvoices(
  limit = 50,
  offset = 0,
): Promise<{ items: InvoiceItem[]; totalCount: number }> {
  const { data, headers } = await apiJson<InvoiceItem[]>(
    `/invoices/?limit=${encodeURIComponent(limit)}&offset=${encodeURIComponent(offset)}`,
    { method: "GET" },
    { fallbackError: "Erro ao carregar notas fiscais." },
  );
  const rawTotal = headers.get("x-total-count")?.trim() ?? "";
  const parsedTotal = /^\d+$/.test(rawTotal) ? Number.parseInt(rawTotal, 10) : Number.NaN;
  const totalCount = Number.isFinite(parsedTotal) && parsedTotal >= 0 ? parsedTotal : data.length;
  return { items: data, totalCount };
}

export async function uploadInvoicePdf(
  file: File,
  serviceOrderId?: string | number | null,
): Promise<InvoiceUploadResponse> {
  const validation = validateInvoiceUploadFile(file);
  if (!validation.ok) {
    throw new ApiError(415, validation.error || "Arquivo PDF inválido.");
  }
  const formData = new FormData();
  formData.append("file", file);
  if (serviceOrderId !== undefined && serviceOrderId !== null && String(serviceOrderId).trim() !== "") {
    formData.append("service_order_id", String(serviceOrderId));
  }
  const { data } = await apiJson<InvoiceUploadResponse>(
    "/invoices/upload",
    {
      method: "POST",
      body: formData,
    },
    { fallbackError: "Falha ao processar o upload da nota fiscal em PDF." },
  );
  return data;
}

export async function downloadInvoicePdf(invoiceId: number) {
  return apiBlobDownload(`/invoices/${invoiceId}/file`, `invoice_${invoiceId}.pdf`);
}

export async function downloadInvoiceXml(invoiceId: number) {
  return apiBlobDownload(`/invoices/${invoiceId}/xml`, `invoice_${invoiceId}.xml`);
}

export async function patchInvoiceFiscalData(
  invoiceId: number,
  payload: InvoiceFiscalDataUpdatePayload,
): Promise<InvoiceFiscalDataResponse> {
  const { data } = await apiJson<InvoiceFiscalDataResponse>(
    `/invoices/${invoiceId}/fiscal-data`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
    { fallbackError: "Erro ao salvar dados fiscais da nota." },
  );
  return data;
}

export async function getTenantFiscalSettings(): Promise<TenantFiscalSettings> {
  const { data } = await apiJson<TenantFiscalSettings>(
    "/tenant/fiscal-settings",
    { method: "GET" },
    { fallbackError: "Erro ao carregar configurações fiscais da organização." },
  );
  return data;
}

export async function putTenantFiscalSettings(
  payload: TenantFiscalSettingsUpdatePayload,
): Promise<TenantFiscalSettings> {
  const { data } = await apiJson<TenantFiscalSettings>(
    "/tenant/fiscal-settings",
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
    { fallbackError: "Erro ao salvar configurações fiscais da organização." },
  );
  return data;
}

export async function listContracts(): Promise<ContractItem[]> {
  const { data } = await apiJson<ContractItem[]>(
    "/contracts/",
    { method: "GET" },
    { fallbackError: "Erro ao carregar contratos." },
  );
  return data;
}

export async function createContract(input: {
  client_name: string;
  client_cnpj: string;
  total_value: number | null;
  start_date?: string;
}): Promise<ContractItem> {
  const { data } = await apiJson<ContractItem>(
    "/contracts/",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        client_name: input.client_name.trim(),
        client_cnpj: input.client_cnpj.trim(),
        total_value: input.total_value,
        start_date: formatContractStartDateIso(input.start_date),
      }),
    },
    { fallbackError: "Erro ao criar contrato." },
  );
  return data;
}

export async function updateContractStatus(
  contractId: number,
  status: string,
): Promise<ContractItem> {
  if (!getCapabilities().canToggleContractStatus) {
    throw new ApiError(
      405,
      "Alteração de status de contrato não está disponível no backend Java (modo Bearer).",
    );
  }
  const { data } = await apiJson<ContractItem>(
    `/contracts/${contractId}/status`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status }),
    },
    { fallbackError: "Erro ao atualizar status do contrato." },
  );
  return data;
}

export async function listServiceOrders(): Promise<ServiceOrderItem[]> {
  const { data } = await apiJson<ServiceOrderItem[]>(
    "/service-orders/",
    { method: "GET" },
    { fallbackError: "Erro ao carregar Ordens de Serviço." },
  );
  return data;
}

export async function createServiceOrder(input: {
  contract_id: number;
  description: string;
  value: number;
  file?: File | null;
}): Promise<ServiceOrderItem> {
  if (input.file) {
    const check = validateServiceOrderAttachmentFile(input.file);
    if (!check.ok) {
      throw new ApiError(415, check.error || "Anexo inválido.");
    }
  }
  const formData = new FormData();
  formData.append("contract_id", String(input.contract_id));
  formData.append("description", input.description.trim());
  formData.append("value", String(input.value));
  if (input.file) {
    formData.append("file", input.file);
  }
  const { data } = await apiJson<ServiceOrderItem>(
    "/service-orders/",
    {
      method: "POST",
      body: formData,
    },
    { fallbackError: "Erro ao criar Ordem de Serviço." },
  );
  return data;
}

export async function downloadServiceOrderFile(serviceOrderId: number) {
  return apiBlobDownload(`/service-orders/${serviceOrderId}/file`, `service_order_${serviceOrderId}`);
}

export async function requestReport(referenceMonth: string): Promise<ReportItem> {
  const { data } = await apiJson<ReportItem>(
    "/reports/",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reference_month: referenceMonth }),
    },
    { fallbackError: "Erro ao solicitar relatório gerencial." },
  );
  return data;
}

export async function listReports(): Promise<ReportItem[]> {
  const { data } = await apiJson<ReportItem[]>(
    "/reports/",
    { method: "GET" },
    { fallbackError: "Erro ao listar relatórios." },
  );
  return data;
}

export async function downloadReportPdf(reportId: number) {
  return apiBlobDownload(`/reports/${reportId}/download`, `report_${reportId}.pdf`);
}

export async function downloadSped(referenceMonth: string) {
  return apiBlobDownload(`/reports/sped/${encodeURIComponent(referenceMonth)}`, `SPED_${referenceMonth}.txt`);
}
