import type {
  FieldErrorItem,
  InvoiceFiscalDataFormInput,
  InvoiceFiscalDataUpdatePayload,
  InvoiceItem,
  ParsedApiError,
  TenantFiscalSettings,
  TenantFiscalSettingsFormInput,
  TenantFiscalSettingsUpdatePayload,
} from "./types.ts";

export const MAX_UPLOAD_BYTES = 10 * 1024 * 1024; // 10 MiB
export const MAX_PDF_PAGES = 20;

export const ALLOWED_INVOICE_EXTENSIONS = [".pdf"] as const;
export const ALLOWED_INVOICE_MIMES = ["application/pdf"] as const;

export const ALLOWED_OS_EXTENSIONS = [".pdf", ".png", ".jpg", ".jpeg"] as const;
export const ALLOWED_OS_MIMES = ["application/pdf", "image/png", "image/jpeg"] as const;

export const VALID_BRAZILIAN_UFS = [
  "AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS",
  "MG", "PA", "PB", "PR", "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC",
  "SP", "SE", "TO",
] as const;

export const VALID_REVENUE_CSTS = [
  { code: "01", label: "01 — Tributável (alíquota básica)" },
  { code: "02", label: "02 — Tributável (alíquota diferenciada)" },
  { code: "04", label: "04 — Monofásica / revenda alíquota zero (M400)" },
  { code: "06", label: "06 — Alíquota zero (M400)" },
  { code: "07", label: "07 — Isenta da contribuição (M400)" },
  { code: "08", label: "08 — Sem incidência da contribuição (M400)" },
  { code: "09", label: "09 — Com suspensão da contribuição (M400)" },
  { code: "49", label: "49 — Outras operações de saída" },
] as const;

export const VALID_REVENUE_CST_SET = new Set<string>(VALID_REVENUE_CSTS.map((c) => c.code));
export const NON_TAXED_M400_CSTS = new Set<string>(["04", "06", "07", "08", "09"]);
export const BRAZIL_BACEN_COD_PAIS = "01058";
export const SUPPORTED_TAX_REGIME = "LUCRO_PRESUMIDO";
export const SUPPORTED_IND_ATIV = "1";

const VALID_UF_SET = new Set<string>(VALID_BRAZILIAN_UFS);
const EMAIL_REGEX = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const ISO_DATE_ONLY_REGEX = /^\d{4}-\d{2}-\d{2}$/;
const ISO_DATETIME_REGEX = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?$/i;

export function digitsOnly(value: string | null | undefined): string {
  return (value ?? "").replace(/\D/g, "");
}

export function sanitizePipeText(value: string | null | undefined, maxLen?: number): string {
  if (value == null) return "";
  const cleaned = String(value)
    .replace(/[\r\n\t]/g, " ")
    .replace(/\|/g, "-")
    .replace(/\s+/g, " ")
    .trim();
  if (maxLen !== undefined) {
    return cleaned.slice(0, maxLen);
  }
  return cleaned;
}

export function validateCpf(value: string | null | undefined): string | null {
  const digits = digitsOnly(value);
  if (digits.length !== 11) return null;
  if (/^(\d)\1{10}$/.test(digits)) return null;

  const calcDigit = (base: string): string => {
    const weight = base.length + 1;
    let total = 0;
    for (let i = 0; i < base.length; i += 1) {
      total += Number(base[i]) * (weight - i);
    }
    const rem = (total * 10) % 11;
    return rem === 10 ? "0" : String(rem);
  };

  const d1 = calcDigit(digits.slice(0, 9));
  const d2 = calcDigit(digits.slice(0, 9) + d1);
  return digits.slice(9) === d1 + d2 ? digits : null;
}

export function validateCnpj(value: string | null | undefined): string | null {
  const digits = digitsOnly(value);
  if (digits.length !== 14) return null;
  if (/^(\d)\1{13}$/.test(digits)) return null;

  const calcDigit = (base: string, weights: number[]): string => {
    let total = 0;
    for (let i = 0; i < base.length; i += 1) {
      total += Number(base[i]) * weights[i];
    }
    const rem = total % 11;
    return rem < 2 ? "0" : String(11 - rem);
  };

  const w1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2];
  const w2 = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2];
  const d1 = calcDigit(digits.slice(0, 12), w1);
  const d2 = calcDigit(digits.slice(0, 12) + d1, w2);
  return digits.slice(12) === d1 + d2 ? digits : null;
}

export function validateInvoiceUploadFile(file: {
  name: string;
  size: number;
  type?: string;
}): { ok: boolean; error?: string } {
  const name = (file.name || "").trim().toLowerCase();
  if (!name.endsWith(".pdf")) {
    return {
      ok: false,
      error: `Arquivo "${file.name}" rejeitado: apenas arquivos PDF (.pdf) são aceitos para upload de NFS-e.`,
    };
  }
  const mime = (file.type || "").trim().toLowerCase();
  if (mime && !ALLOWED_INVOICE_MIMES.includes(mime as (typeof ALLOWED_INVOICE_MIMES)[number])) {
    return {
      ok: false,
      error: `Tipo MIME "${file.type}" não permitido. Envie um arquivo application/pdf.`,
    };
  }
  if (file.size <= 0) {
    return {
      ok: false,
      error: `Arquivo "${file.name}" está vazio.`,
    };
  }
  if (file.size > MAX_UPLOAD_BYTES) {
    return {
      ok: false,
      error: `Arquivo "${file.name}" excede o limite máximo de 10 MiB.`,
    };
  }
  return { ok: true };
}

export function validateServiceOrderAttachmentFile(file: {
  name: string;
  size: number;
  type?: string;
}): { ok: boolean; error?: string } {
  const name = (file.name || "").trim().toLowerCase();
  const hasAllowedExt = ALLOWED_OS_EXTENSIONS.some((ext) => name.endsWith(ext));
  if (!hasAllowedExt) {
    return {
      ok: false,
      error: `Anexo "${file.name}" inválido. Formatos aceitos: PDF, PNG ou JPG/JPEG.`,
    };
  }
  const mime = (file.type || "").trim().toLowerCase();
  if (mime && !ALLOWED_OS_MIMES.includes(mime as (typeof ALLOWED_OS_MIMES)[number])) {
    return {
      ok: false,
      error: `Tipo MIME "${file.type}" não permitido para anexo de OS (use PDF, PNG ou JPG).`,
    };
  }
  if (file.size <= 0) {
    return { ok: false, error: `Anexo "${file.name}" está vazio.` };
  }
  if (file.size > MAX_UPLOAD_BYTES) {
    return { ok: false, error: `Anexo "${file.name}" excede o limite máximo de 10 MiB.` };
  }
  return { ok: true };
}

export function formatContractStartDateIso(dateStr?: string): string {
  const trimmed = (dateStr || "").trim();
  if (ISO_DATE_ONLY_REGEX.test(trimmed)) {
    return `${trimmed}T00:00:00`;
  }
  if (ISO_DATETIME_REGEX.test(trimmed)) {
    return trimmed.slice(0, 19);
  }
  const now = new Date();
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}T${pad(now.getHours())}:${pad(now.getMinutes())}:${pad(now.getSeconds())}`;
}

export function isSimulatedInvoice(invoice: Pick<InvoiceItem, "is_simulated" | "status">): boolean {
  return Boolean(invoice.is_simulated) || (invoice.status || "").trim().toUpperCase() === "SIMULADA";
}

export interface FiscalSelectOption {
  value: string;
  label: string;
  isLegacyUnsupported: boolean;
}

export function buildFiscalSettingsFormState(data: TenantFiscalSettings): TenantFiscalSettingsFormInput {
  return {
    uf: data.uf ?? "",
    cod_mun: data.cod_mun ?? "",
    inscricao_municipal: data.inscricao_municipal ?? "",
    inscricao_estadual: data.inscricao_estadual ?? "",
    suframa: data.suframa ?? "",
    // Preserve exact server value (including legacy unsupported or unset) without silent coercion
    tax_regime: (data.tax_regime ?? "").trim(),
    ind_ativ: (data.ind_ativ ?? "").trim(),
    cprb_enabled: Boolean(data.cprb_enabled),
    is_financial_institution: false,
    accountant_name: data.accountant_name ?? "",
    accountant_cpf: data.accountant_cpf ?? "",
    accountant_crc: data.accountant_crc ?? "",
    accountant_cnpj: data.accountant_cnpj ?? "",
    accountant_phone: data.accountant_phone ?? "",
    accountant_email: data.accountant_email ?? "",
    accountant_cod_mun: data.accountant_cod_mun ?? "",
    pis_darf_cod_rec: data.pis_darf_cod_rec ?? "",
    cofins_darf_cod_rec: data.cofins_darf_cod_rec ?? "",
  };
}

export function getTaxRegimeSelectOptions(currentValue: string): FiscalSelectOption[] {
  const normalized = (currentValue || "").trim();
  const options: FiscalSelectOption[] = [];

  if (normalized && normalized.toUpperCase() !== SUPPORTED_TAX_REGIME) {
    options.push({
      value: normalized,
      label: `${normalized} (Valor atual legado — não suportado no escopo H2)`,
      isLegacyUnsupported: true,
    });
  } else if (!normalized) {
    options.push({
      value: "",
      label: "Selecione o regime tributário...",
      isLegacyUnsupported: false,
    });
  }

  options.push({
    value: SUPPORTED_TAX_REGIME,
    label: "LUCRO_PRESUMIDO (Suportado — Cumulativo)",
    isLegacyUnsupported: false,
  });

  return options;
}

export function getIndAtivSelectOptions(currentValue: string): FiscalSelectOption[] {
  const normalized = (currentValue || "").trim();
  const options: FiscalSelectOption[] = [];

  if (normalized && normalized !== SUPPORTED_IND_ATIV) {
    options.push({
      value: normalized,
      label: `${normalized} (Valor atual legado — não suportado no escopo H2)`,
      isLegacyUnsupported: true,
    });
  } else if (!normalized) {
    options.push({
      value: "",
      label: "Selecione o indicador de atividade...",
      isLegacyUnsupported: false,
    });
  }

  options.push({
    value: SUPPORTED_IND_ATIV,
    label: "1 — Prestador de serviços (Suportado)",
    isLegacyUnsupported: false,
  });

  return options;
}

export function validateAndNormalizeTenantFiscalSettings(
  input: TenantFiscalSettingsFormInput,
): { payload: TenantFiscalSettingsUpdatePayload; errors: Record<string, string> } {
  const errors: Record<string, string> = {};

  const uf = (input.uf || "").trim().toUpperCase();
  if (!VALID_UF_SET.has(uf)) {
    errors.uf = "Selecione uma UF brasileira válida (2 letras).";
  }

  const codMun = digitsOnly(input.cod_mun);
  if (codMun.length !== 7) {
    errors.cod_mun = "Código do município (IBGE) deve conter exatamente 7 dígitos numéricos.";
  }

  const normalizeOptionalText = (raw: string, field: string, maxLen: number): string | null => {
    const trimmed = (raw || "").trim();
    if (!trimmed) return null;
    if (trimmed.length > maxLen) {
      errors[field] = `Máximo de ${maxLen} caracteres.`;
      return null;
    }
    return trimmed;
  };

  const inscricaoMunicipal = normalizeOptionalText(input.inscricao_municipal, "inscricao_municipal", 20);
  const inscricaoEstadual = normalizeOptionalText(input.inscricao_estadual, "inscricao_estadual", 20);
  const suframa = normalizeOptionalText(input.suframa, "suframa", 9);

  const taxRegime = (input.tax_regime || "").trim().toUpperCase();
  if (taxRegime !== SUPPORTED_TAX_REGIME) {
    errors.tax_regime = "Apenas o regime LUCRO_PRESUMIDO é suportado no escopo H2 (EFD-Contribuições).";
  }

  const indAtiv = (input.ind_ativ || "").trim();
  if (indAtiv !== SUPPORTED_IND_ATIV) {
    errors.ind_ativ = "Apenas IND_ATIV=1 (Prestador de serviços) é suportado no escopo H2.";
  }

  if (input.cprb_enabled) {
    errors.cprb_enabled = "Apuração de CPRB (Bloco P / Registro 0145) não é suportada.";
  }

  if (input.is_financial_institution) {
    errors.is_financial_institution = "Instituição financeira ou equiparada (Bloco I) não é suportada.";
  }

  const accountantName = (input.accountant_name || "").trim();
  if (!accountantName || accountantName.length > 100) {
    errors.accountant_name = "Nome do contabilista é obrigatório (máx. 100 caracteres).";
  }

  const validatedCpf = validateCpf(input.accountant_cpf);
  if (!validatedCpf) {
    errors.accountant_cpf = "CPF do contabilista inválido (informe 11 dígitos válidos).";
  }

  const accountantCrc = (input.accountant_crc || "").trim();
  if (!accountantCrc || accountantCrc.length > 15) {
    errors.accountant_crc = "CRC do contabilista é obrigatório (máx. 15 caracteres).";
  }

  let accountantCnpj: string | null = null;
  if ((input.accountant_cnpj || "").trim()) {
    const validatedCnpj = validateCnpj(input.accountant_cnpj);
    if (!validatedCnpj) {
      errors.accountant_cnpj = "CNPJ do escritório contábil inválido (14 dígitos com DV válido).";
    } else {
      accountantCnpj = validatedCnpj;
    }
  }

  let accountantPhone: string | null = null;
  if ((input.accountant_phone || "").trim()) {
    const phoneDigits = digitsOnly(input.accountant_phone);
    if (!phoneDigits || phoneDigits.length > 11) {
      errors.accountant_phone = "Telefone deve conter entre 1 e 11 dígitos numéricos.";
    } else {
      accountantPhone = phoneDigits;
    }
  }

  let accountantEmail: string | null = null;
  if ((input.accountant_email || "").trim()) {
    const cleanedEmail = input.accountant_email.trim();
    if (cleanedEmail.length > 50) {
      errors.accountant_email = "E-mail do contabilista deve ter no máximo 50 caracteres.";
    } else if (!EMAIL_REGEX.test(cleanedEmail)) {
      errors.accountant_email = "Informe um e-mail válido para o contabilista.";
    } else {
      accountantEmail = cleanedEmail;
    }
  }

  let accountantCodMun: string | null = null;
  if ((input.accountant_cod_mun || "").trim()) {
    const munDigits = digitsOnly(input.accountant_cod_mun);
    if (munDigits.length !== 7) {
      errors.accountant_cod_mun = "Código IBGE do contabilista deve conter exatamente 7 dígitos.";
    } else {
      accountantCodMun = munDigits;
    }
  }

  const validateDarf = (raw: string, field: string): string | null => {
    if (!(raw || "").trim()) return null;
    const d = digitsOnly(raw);
    if (d.length !== 6) {
      errors[field] = "Código de receita DARF/DCTF (M205/M605) deve conter exatamente 6 dígitos.";
      return null;
    }
    return d;
  };

  const pisDarf = validateDarf(input.pis_darf_cod_rec, "pis_darf_cod_rec");
  const cofinsDarf = validateDarf(input.cofins_darf_cod_rec, "cofins_darf_cod_rec");

  const payload: TenantFiscalSettingsUpdatePayload = {
    uf,
    cod_mun: codMun,
    inscricao_municipal: inscricaoMunicipal,
    inscricao_estadual: inscricaoEstadual,
    suframa,
    tax_regime: taxRegime,
    ind_ativ: indAtiv,
    cprb_enabled: Boolean(input.cprb_enabled),
    is_financial_institution: Boolean(input.is_financial_institution),
    accountant_name: accountantName,
    accountant_cpf: validatedCpf ?? digitsOnly(input.accountant_cpf),
    accountant_crc: accountantCrc,
    accountant_cnpj: accountantCnpj,
    accountant_phone: accountantPhone,
    accountant_email: accountantEmail,
    accountant_cod_mun: accountantCodMun,
    pis_darf_cod_rec: pisDarf,
    cofins_darf_cod_rec: cofinsDarf,
  };

  return { payload, errors };
}

function normalizeDateInput(raw: string | null | undefined): string | null {
  const trimmed = (raw ?? "").trim();
  if (!trimmed) return null;
  return trimmed;
}

function parseNonNegativeNumber(raw: string): number | null {
  const normalized = raw.trim().replace(",", ".");
  if (!normalized) return null;
  const num = Number(normalized);
  if (!Number.isFinite(num) || num < 0) {
    return Number.NaN;
  }
  return num;
}

export function buildInvoiceFiscalDataPatch(
  original: InvoiceItem,
  formState: InvoiceFiscalDataFormInput,
): { payload: InvoiceFiscalDataUpdatePayload; errors: Record<string, string> } {
  const errors: Record<string, string> = {};
  const payload: InvoiceFiscalDataUpdatePayload = {};

  if (isSimulatedInvoice(original)) {
    errors.status = "Notas fiscais simuladas não aceitam dados fiscais para EFD-Contribuições.";
    return { payload, errors };
  }

  // 1. issue_date
  if (formState.issue_date !== undefined) {
    const nextDate = normalizeDateInput(formState.issue_date);
    const origDate = original.issue_date ? original.issue_date.slice(0, 10) : null;
    if (nextDate !== null && !ISO_DATE_ONLY_REGEX.test(nextDate) && !ISO_DATETIME_REGEX.test(nextDate)) {
      errors.issue_date = "Data de emissão deve estar no formato YYYY-MM-DD ou ISO datetime.";
    } else if ((nextDate ? nextDate.slice(0, 10) : null) !== origDate) {
      payload.issue_date = nextDate;
    }
  }

  // 2. CSTs
  for (const field of ["cst_pis", "cst_cofins"] as const) {
    if (formState[field] !== undefined) {
      const nextVal = sanitizePipeText(formState[field], 2) || null;
      const origVal = original[field] ?? null;
      if (nextVal !== null && !VALID_REVENUE_CST_SET.has(nextVal)) {
        errors[field] = `${field.toUpperCase()} "${nextVal}" inválido para Lucro Presumido.`;
      } else if (nextVal !== origVal) {
        payload[field] = nextVal;
      }
    }
  }

  // 3. Numeric fields
  for (const field of ["aliq_pis", "aliq_cofins", "vl_bc_pis", "vl_bc_cofins", "vl_iss"] as const) {
    if (formState[field] !== undefined) {
      const raw = formState[field] ?? "";
      const parsed = parseNonNegativeNumber(raw);
      const origVal = original[field] ?? null;
      if (Number.isNaN(parsed)) {
        errors[field] = `${field} deve ser um número finito e não negativo (>= 0).`;
      } else if (parsed !== origVal) {
        payload[field] = parsed;
      }
    }
  }

  // 4. nat_rec
  if (formState.nat_rec !== undefined) {
    const nextNat = sanitizePipeText(formState.nat_rec) || null;
    const origNat = original.nat_rec ?? null;
    if (nextNat !== null && !/^\d{3}$/.test(nextNat)) {
      errors.nat_rec = "nat_rec deve conter exatamente 3 dígitos numéricos.";
    } else if (nextNat !== origNat) {
      payload.nat_rec = nextNat;
    }
  }

  // 5. cod_item & cod_lst
  if (formState.cod_item !== undefined) {
    const rawClean = sanitizePipeText(formState.cod_item);
    if (rawClean.length > 60) {
      errors.cod_item = "cod_item deve ter no máximo 60 caracteres.";
    } else {
      const nextVal = rawClean || null;
      if (nextVal !== (original.cod_item ?? null)) {
        payload.cod_item = nextVal;
      }
    }
  }

  if (formState.cod_lst !== undefined) {
    const rawClean = sanitizePipeText(formState.cod_lst);
    if (rawClean.length > 5) {
      errors.cod_lst = "cod_lst deve ter no máximo 5 caracteres.";
    } else {
      const nextVal = rawClean || null;
      if (nextVal !== (original.cod_lst ?? null)) {
        payload.cod_lst = nextVal;
      }
    }
  }

  // 6. B2B Participant (Registro 0150) — all-or-nothing & atomic null-clear
  const b2bKeys = [
    "recipient_cnpj",
    "recipient_name",
    "recipient_cod_pais",
    "recipient_cod_mun",
    "recipient_address",
  ] as const;

  const anyB2bProvided = b2bKeys.some((k) => formState[k] !== undefined);
  if (anyB2bProvided) {
    const rawCnpj =
      formState.recipient_cnpj !== undefined ? formState.recipient_cnpj.trim() : (original.recipient_cnpj ?? "");
    const rawName =
      formState.recipient_name !== undefined ? sanitizePipeText(formState.recipient_name) : (original.recipient_name ?? "");
    const rawPais =
      formState.recipient_cod_pais !== undefined ? digitsOnly(formState.recipient_cod_pais) : (original.recipient_cod_pais ?? "");
    const rawMun =
      formState.recipient_cod_mun !== undefined ? digitsOnly(formState.recipient_cod_mun) : (original.recipient_cod_mun ?? "");
    const rawAddr =
      formState.recipient_address !== undefined ? sanitizePipeText(formState.recipient_address) : (original.recipient_address ?? "");

    const hasAnyDependent = Boolean(rawName || rawPais || rawMun || rawAddr);

    if (!rawCnpj && !hasAnyDependent) {
      // Atomic B2B clear if previously populated or explicitly cleared
      if (
        original.recipient_cnpj ||
        original.recipient_name ||
        original.recipient_cod_pais ||
        original.recipient_cod_mun ||
        original.recipient_address
      ) {
        payload.recipient_cnpj = null;
        payload.recipient_name = null;
        payload.recipient_cod_pais = null;
        payload.recipient_cod_mun = null;
        payload.recipient_address = null;
      }
    } else {
      const validatedCnpj = validateCnpj(rawCnpj);
      if (!rawCnpj) {
        errors.recipient_cnpj = "Informe o CNPJ do tomador B2B ou limpe todos os dados do tomador.";
      } else if (!validatedCnpj) {
        errors.recipient_cnpj = "CNPJ do tomador inválido (14 dígitos com DV válido).";
      }

      if (!rawName) {
        errors.recipient_name = "Nome/Razão Social do tomador é obrigatório quando CNPJ é informado.";
      } else if (rawName.length > 100) {
        errors.recipient_name = "Nome do tomador deve ter no máximo 100 caracteres.";
      }

      if (rawPais !== BRAZIL_BACEN_COD_PAIS) {
        errors.recipient_cod_pais = `Código do país deve ser "${BRAZIL_BACEN_COD_PAIS}" (Brasil) para tomador com CNPJ.`;
      }

      if (rawMun.length !== 7) {
        errors.recipient_cod_mun = "Código do município (IBGE) do tomador deve conter exatamente 7 dígitos.";
      }

      if (!rawAddr) {
        errors.recipient_address = "Endereço do tomador é obrigatório quando CNPJ é informado.";
      } else if (rawAddr.length > 60) {
        errors.recipient_address = "Endereço do tomador deve ter no máximo 60 caracteres.";
      }

      if (
        !errors.recipient_cnpj &&
        !errors.recipient_name &&
        !errors.recipient_cod_pais &&
        !errors.recipient_cod_mun &&
        !errors.recipient_address
      ) {
        if (validatedCnpj !== (original.recipient_cnpj ?? null)) payload.recipient_cnpj = validatedCnpj;
        if (rawName !== (original.recipient_name ?? null)) payload.recipient_name = rawName;
        if (rawPais !== (original.recipient_cod_pais ?? null)) payload.recipient_cod_pais = rawPais;
        if (rawMun !== (original.recipient_cod_mun ?? null)) payload.recipient_cod_mun = rawMun;
        if (rawAddr !== (original.recipient_address ?? null)) payload.recipient_address = rawAddr;
      }
    }
  }

  return { payload, errors };
}

export function parseApiErrorDetail(detail: unknown, fallbackMessage: string): ParsedApiError {
  const fieldErrors: Record<string, string> = {};
  const errors: FieldErrorItem[] = [];

  if (typeof detail === "string" && detail.trim()) {
    return { message: detail.trim(), fieldErrors, errors };
  }

  if (Array.isArray(detail)) {
    const messages: string[] = [];
    for (const item of detail) {
      if (item && typeof item === "object") {
        const rec = item as Record<string, unknown>;
        const msg = typeof rec.msg === "string" ? rec.msg : String(rec.reason || fallbackMessage);
        const loc = Array.isArray(rec.loc) ? rec.loc : [];
        const field = loc.length > 0 ? String(loc[loc.length - 1]) : typeof rec.field === "string" ? rec.field : "";
        if (field && field !== "body") {
          fieldErrors[field] = msg;
        }
        errors.push({ field: field || "geral", reason: msg });
        messages.push(field && field !== "body" ? `${field}: ${msg}` : msg);
      }
    }
    return {
      message: messages[0] || fallbackMessage,
      fieldErrors,
      errors,
    };
  }

  if (detail && typeof detail === "object") {
    const obj = detail as Record<string, unknown>;
    const message = typeof obj.message === "string" && obj.message.trim() ? obj.message.trim() : fallbackMessage;
    if (Array.isArray(obj.errors)) {
      for (const errItem of obj.errors) {
        if (errItem && typeof errItem === "object") {
          const rec = errItem as Record<string, unknown>;
          const field = typeof rec.field === "string" ? rec.field : "geral";
          const reason = typeof rec.reason === "string" ? rec.reason : typeof rec.msg === "string" ? rec.msg : message;
          fieldErrors[field] = fieldErrors[field] ? `${fieldErrors[field]} ${reason}` : reason;
          errors.push({ field, reason });
        }
      }
    }
    return { message, fieldErrors, errors };
  }

  return { message: fallbackMessage, fieldErrors, errors };
}
