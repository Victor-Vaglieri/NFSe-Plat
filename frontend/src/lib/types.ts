export type AuthMode = "cookie" | "bearer";

export interface Capabilities {
  canRegister: boolean;
  canToggleContractStatus: boolean;
  canAdvanceOsStatus: boolean;
}

export interface UserProfile {
  id: number | null;
  email: string;
  full_name?: string | null;
  tenant_id: number | null;
  role: string;
  is_superuser: boolean;
  is_active?: boolean;
}

export interface AuthSession {
  mode: AuthMode;
  user: UserProfile | null;
  csrfToken: string | null;
  accessToken: string | null;
}

export interface JwtPayloadHint {
  sub?: string | number;
  tenant_id?: number;
  role?: string;
  exp?: number;
}

export interface FieldErrorItem {
  field: string;
  reason: string;
}

export interface ParsedApiError {
  message: string;
  fieldErrors: Record<string, string>;
  errors: FieldErrorItem[];
}

export interface ContractItem {
  id: number;
  tenant_id?: number;
  client_name: string;
  client_cnpj: string;
  start_date: string;
  end_date?: string | null;
  total_value?: number | null;
  status: string;
  created_at?: string;
}

export interface ServiceOrderItem {
  id: number;
  tenant_id?: number;
  contract_id: number;
  description: string;
  execution_date: string;
  value: number;
  status: string;
  file_path?: string | null;
  created_at?: string;
}

export interface InvoiceItem {
  id: number;
  tenant_id?: number;
  document_type?: string | null;
  invoice_number?: string | null;
  issuer_cnpj?: string | null;
  issuer_name?: string | null;
  recipient_cnpj?: string | null;
  recipient_name?: string | null;
  recipient_cod_pais?: string | null;
  recipient_cod_mun?: string | null;
  recipient_address?: string | null;
  description?: string | null;
  total_value?: number | null;
  issue_date?: string | null;
  status?: string | null;
  is_simulated?: boolean | null;
  environment?: string | null;
  file_path?: string | null;
  xml_file_path?: string | null;
  cst_pis?: string | null;
  cst_cofins?: string | null;
  aliq_pis?: number | null;
  aliq_cofins?: number | null;
  vl_bc_pis?: number | null;
  vl_bc_cofins?: number | null;
  vl_iss?: number | null;
  cod_item?: string | null;
  cod_lst?: string | null;
  nat_rec?: string | null;
  service_order_id?: number | null;
  created_at?: string | null;
}

export interface InvoiceUploadResponse {
  message: string;
  invoice_id: number;
  download_url: string;
  extracted_data?: {
    invoice_number?: string | null;
    issuer_cnpj?: string | null;
    total_value?: number | null;
    status?: string | null;
  };
}

export interface ReportItem {
  id: number;
  tenant_id?: number;
  reference_month: string;
  status: string;
  file_path?: string | null;
  created_at?: string;
}

export interface TenantFiscalSettings {
  id: number;
  name?: string | null;
  cnpj?: string | null;
  uf?: string | null;
  cod_mun?: string | null;
  inscricao_municipal?: string | null;
  inscricao_estadual?: string | null;
  suframa?: string | null;
  tax_regime?: string | null;
  ind_ativ?: string | null;
  cprb_enabled?: boolean | null;
  accountant_name?: string | null;
  accountant_cpf?: string | null;
  accountant_crc?: string | null;
  accountant_cnpj?: string | null;
  accountant_phone?: string | null;
  accountant_email?: string | null;
  accountant_cod_mun?: string | null;
  pis_darf_cod_rec?: string | null;
  cofins_darf_cod_rec?: string | null;
}

export interface TenantFiscalSettingsUpdatePayload {
  uf: string;
  cod_mun: string;
  inscricao_municipal: string | null;
  inscricao_estadual: string | null;
  suframa: string | null;
  tax_regime: string;
  ind_ativ: string;
  cprb_enabled: boolean;
  is_financial_institution: boolean;
  accountant_name: string;
  accountant_cpf: string;
  accountant_crc: string;
  accountant_cnpj: string | null;
  accountant_phone: string | null;
  accountant_email: string | null;
  accountant_cod_mun: string | null;
  pis_darf_cod_rec: string | null;
  cofins_darf_cod_rec: string | null;
}

export interface TenantFiscalSettingsFormInput {
  uf: string;
  cod_mun: string;
  inscricao_municipal: string;
  inscricao_estadual: string;
  suframa: string;
  tax_regime: string;
  ind_ativ: string;
  cprb_enabled: boolean;
  is_financial_institution: boolean;
  accountant_name: string;
  accountant_cpf: string;
  accountant_crc: string;
  accountant_cnpj: string;
  accountant_phone: string;
  accountant_email: string;
  accountant_cod_mun: string;
  pis_darf_cod_rec: string;
  cofins_darf_cod_rec: string;
}

export interface InvoiceFiscalDataUpdatePayload {
  issue_date?: string | null;
  recipient_cnpj?: string | null;
  recipient_name?: string | null;
  recipient_cod_pais?: string | null;
  recipient_cod_mun?: string | null;
  recipient_address?: string | null;
  cst_pis?: string | null;
  cst_cofins?: string | null;
  aliq_pis?: number | null;
  aliq_cofins?: number | null;
  vl_bc_pis?: number | null;
  vl_bc_cofins?: number | null;
  vl_iss?: number | null;
  cod_item?: string | null;
  cod_lst?: string | null;
  nat_rec?: string | null;
}

export interface InvoiceFiscalDataFormInput {
  issue_date?: string;
  recipient_cnpj?: string;
  recipient_name?: string;
  recipient_cod_pais?: string;
  recipient_cod_mun?: string;
  recipient_address?: string;
  cst_pis?: string;
  cst_cofins?: string;
  aliq_pis?: string;
  aliq_cofins?: string;
  vl_bc_pis?: string;
  vl_bc_cofins?: string;
  vl_iss?: string;
  cod_item?: string;
  cod_lst?: string;
  nat_rec?: string;
}

export interface InvoiceFiscalDataResponse extends InvoiceFiscalDataUpdatePayload {
  id: number;
  tenant_id: number;
  invoice_number?: string | null;
  status?: string | null;
}

export interface RegisterPayload {
  full_name: string;
  email: string;
  password: string;
  tenant_name?: string;
  tenant_cnpj?: string;
  invite_token?: string;
}
