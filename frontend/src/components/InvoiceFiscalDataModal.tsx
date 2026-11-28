"use client";

import { useState } from "react";
import { ApiError, patchInvoiceFiscalData } from "../lib/api.ts";
import type {
  InvoiceFiscalDataFormInput,
  InvoiceFiscalDataResponse,
  InvoiceItem,
} from "../lib/types.ts";
import {
  BRAZIL_BACEN_COD_PAIS,
  VALID_REVENUE_CSTS,
  buildInvoiceFiscalDataPatch,
  isSimulatedInvoice,
} from "../lib/validators.ts";

interface InvoiceFiscalDataModalProps {
  invoice: InvoiceItem;
  onClose: () => void;
  onSaved: (updated: InvoiceFiscalDataResponse) => void;
  onUnauthorized: () => void;
}

function toInputString(val: string | number | null | undefined): string {
  if (val === null || val === undefined) return "";
  return String(val);
}

export function InvoiceFiscalDataModal({
  invoice,
  onClose,
  onSaved,
  onUnauthorized,
}: InvoiceFiscalDataModalProps) {
  const simulated = isSimulatedInvoice(invoice);

  const [form, setForm] = useState<InvoiceFiscalDataFormInput>({
    issue_date: invoice.issue_date ? invoice.issue_date.slice(0, 10) : "",
    cst_pis: toInputString(invoice.cst_pis),
    cst_cofins: toInputString(invoice.cst_cofins),
    aliq_pis: toInputString(invoice.aliq_pis),
    aliq_cofins: toInputString(invoice.aliq_cofins),
    vl_bc_pis: toInputString(invoice.vl_bc_pis),
    vl_bc_cofins: toInputString(invoice.vl_bc_cofins),
    vl_iss: toInputString(invoice.vl_iss),
    cod_item: toInputString(invoice.cod_item),
    cod_lst: toInputString(invoice.cod_lst),
    nat_rec: toInputString(invoice.nat_rec),
    recipient_cnpj: toInputString(invoice.recipient_cnpj),
    recipient_name: toInputString(invoice.recipient_name),
    recipient_cod_pais: toInputString(invoice.recipient_cod_pais),
    recipient_cod_mun: toInputString(invoice.recipient_cod_mun),
    recipient_address: toInputString(invoice.recipient_address),
  });

  const [saving, setSaving] = useState(false);
  const [summaryError, setSummaryError] = useState("");
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [infoMessage, setInfoMessage] = useState("");

  const setField = (key: keyof InvoiceFiscalDataFormInput, value: string) => {
    setForm((prev) => ({ ...prev, [key]: value }));
    setFieldErrors((prev) => {
      if (!prev[key]) return prev;
      const next = { ...prev };
      delete next[key];
      return next;
    });
    setSummaryError("");
    setInfoMessage("");
  };

  const handleClearB2b = () => {
    setForm((prev) => ({
      ...prev,
      recipient_cnpj: "",
      recipient_name: "",
      recipient_cod_pais: "",
      recipient_cod_mun: "",
      recipient_address: "",
    }));
    setFieldErrors((prev) => {
      const next = { ...prev };
      delete next.recipient_cnpj;
      delete next.recipient_name;
      delete next.recipient_cod_pais;
      delete next.recipient_cod_mun;
      delete next.recipient_address;
      return next;
    });
    setInfoMessage("Campos do tomador B2B limpos. Clique em Salvar para persistir a remoção.");
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSummaryError("");
    setInfoMessage("");

    const { payload, errors } = buildInvoiceFiscalDataPatch(invoice, form);
    if (Object.keys(errors).length > 0) {
      setFieldErrors(errors);
      setSummaryError(errors.status || "Revise os campos destacados antes de salvar.");
      return;
    }

    if (Object.keys(payload).length === 0) {
      setInfoMessage("Nenhuma alteração detectada nos dados fiscais.");
      return;
    }

    setSaving(true);
    try {
      const updated = await patchInvoiceFiscalData(invoice.id, payload);
      onSaved(updated);
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 401) {
          onUnauthorized();
          return;
        }
        setSummaryError(err.message);
        if (Object.keys(err.fieldErrors).length > 0) {
          setFieldErrors(err.fieldErrors);
        }
      } else {
        setSummaryError("Erro inesperado ao atualizar os dados fiscais da nota.");
      }
    } finally {
      setSaving(false);
    }
  };

  const inputClass = (field: string) =>
    `w-full px-4 py-2.5 rounded-2xl border bg-gray-50 dark:bg-[#25262b] text-gray-900 dark:text-white text-sm font-medium outline-none transition-all ${
      fieldErrors[field]
        ? "border-red-400 focus:ring-2 focus:ring-red-500/20"
        : "border-gray-200 dark:border-gray-700 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20"
    }`;

  return (
    <div className="fixed inset-0 bg-black/50 backdrop-blur-sm flex items-center justify-center z-50 p-4 overflow-y-auto">
      <div className="bg-white dark:bg-[#1a1b1e] rounded-[2rem] w-full max-w-3xl p-6 md:p-8 shadow-2xl border border-gray-100 dark:border-white/10 max-h-[90vh] overflow-y-auto">
        <div className="flex items-start justify-between gap-4 mb-6">
          <div>
            <h3 className="text-xl font-black text-gray-900 dark:text-white">
              Dados Fiscais (EFD-Contribuições) — Nota #{invoice.invoice_number || invoice.id}
            </h3>
            <p className="text-xs font-medium text-gray-500 dark:text-gray-400 mt-1">
              Campos vazios não são preenchidos automaticamente (regra H2: zero alíquotas ou CSTs inventados).
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="px-3 py-1.5 rounded-full text-xs font-bold text-gray-500 hover:bg-gray-100 dark:hover:bg-[#25262b]"
          >
            Fechar
          </button>
        </div>

        {simulated && (
          <div className="mb-5 p-4 rounded-2xl bg-amber-50 dark:bg-amber-900/20 border border-amber-200 dark:border-amber-700/40 text-amber-800 dark:text-amber-300 text-sm font-bold">
            Notas simuladas não entram na EFD-Contribuições e não podem receber dados fiscais.
          </div>
        )}

        {summaryError && (
          <div className="mb-5 p-4 rounded-2xl bg-red-50 dark:bg-red-500/10 border border-red-200 dark:border-red-500/20 text-red-700 dark:text-red-300 text-sm font-bold">
            {summaryError}
          </div>
        )}

        {infoMessage && (
          <div className="mb-5 p-4 rounded-2xl bg-blue-50 dark:bg-blue-500/10 border border-blue-200 dark:border-blue-500/20 text-blue-700 dark:text-blue-300 text-sm font-bold">
            {infoMessage}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-6">
          {/* Emissão */}
          <section className="space-y-3">
            <h4 className="text-xs font-bold uppercase tracking-widest text-gray-500 dark:text-gray-400">
              1. Emissão
            </h4>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label className="block text-xs font-bold text-gray-700 dark:text-gray-300 mb-1.5">
                  Data de Emissão (YYYY-MM-DD)
                </label>
                <input
                  type="date"
                  disabled={simulated}
                  value={form.issue_date ?? ""}
                  onChange={(e) => setField("issue_date", e.target.value)}
                  className={inputClass("issue_date")}
                />
                {fieldErrors.issue_date && (
                  <p className="text-xs text-red-600 dark:text-red-400 mt-1 font-semibold">{fieldErrors.issue_date}</p>
                )}
              </div>
            </div>
          </section>

          {/* Tributação PIS/COFINS/ISS */}
          <section className="space-y-3">
            <h4 className="text-xs font-bold uppercase tracking-widest text-gray-500 dark:text-gray-400">
              2. Tributação PIS / COFINS / ISS (Lucro Presumido)
            </h4>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label className="block text-xs font-bold text-gray-700 dark:text-gray-300 mb-1.5">
                  CST PIS
                </label>
                <select
                  disabled={simulated}
                  value={form.cst_pis ?? ""}
                  onChange={(e) => setField("cst_pis", e.target.value)}
                  className={inputClass("cst_pis")}
                >
                  <option value="">Não informado</option>
                  {VALID_REVENUE_CSTS.map((cst) => (
                    <option key={cst.code} value={cst.code}>
                      {cst.label}
                    </option>
                  ))}
                </select>
                {fieldErrors.cst_pis && (
                  <p className="text-xs text-red-600 dark:text-red-400 mt-1 font-semibold">{fieldErrors.cst_pis}</p>
                )}
              </div>

              <div>
                <label className="block text-xs font-bold text-gray-700 dark:text-gray-300 mb-1.5">
                  CST COFINS
                </label>
                <select
                  disabled={simulated}
                  value={form.cst_cofins ?? ""}
                  onChange={(e) => setField("cst_cofins", e.target.value)}
                  className={inputClass("cst_cofins")}
                >
                  <option value="">Não informado</option>
                  {VALID_REVENUE_CSTS.map((cst) => (
                    <option key={cst.code} value={cst.code}>
                      {cst.label}
                    </option>
                  ))}
                </select>
                {fieldErrors.cst_cofins && (
                  <p className="text-xs text-red-600 dark:text-red-400 mt-1 font-semibold">{fieldErrors.cst_cofins}</p>
                )}
              </div>

              <div>
                <label className="block text-xs font-bold text-gray-700 dark:text-gray-300 mb-1.5">
                  Alíquota PIS (%)
                </label>
                <input
                  type="number"
                  step="0.0001"
                  min="0"
                  disabled={simulated}
                  placeholder="Ex.: 0.65"
                  value={form.aliq_pis ?? ""}
                  onChange={(e) => setField("aliq_pis", e.target.value)}
                  className={inputClass("aliq_pis")}
                />
                {fieldErrors.aliq_pis && (
                  <p className="text-xs text-red-600 dark:text-red-400 mt-1 font-semibold">{fieldErrors.aliq_pis}</p>
                )}
              </div>

              <div>
                <label className="block text-xs font-bold text-gray-700 dark:text-gray-300 mb-1.5">
                  Alíquota COFINS (%)
                </label>
                <input
                  type="number"
                  step="0.0001"
                  min="0"
                  disabled={simulated}
                  placeholder="Ex.: 3.00"
                  value={form.aliq_cofins ?? ""}
                  onChange={(e) => setField("aliq_cofins", e.target.value)}
                  className={inputClass("aliq_cofins")}
                />
                {fieldErrors.aliq_cofins && (
                  <p className="text-xs text-red-600 dark:text-red-400 mt-1 font-semibold">{fieldErrors.aliq_cofins}</p>
                )}
              </div>

              <div>
                <label className="block text-xs font-bold text-gray-700 dark:text-gray-300 mb-1.5">
                  Base de Cálculo PIS (R$)
                </label>
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  disabled={simulated}
                  value={form.vl_bc_pis ?? ""}
                  onChange={(e) => setField("vl_bc_pis", e.target.value)}
                  className={inputClass("vl_bc_pis")}
                />
                {fieldErrors.vl_bc_pis && (
                  <p className="text-xs text-red-600 dark:text-red-400 mt-1 font-semibold">{fieldErrors.vl_bc_pis}</p>
                )}
              </div>

              <div>
                <label className="block text-xs font-bold text-gray-700 dark:text-gray-300 mb-1.5">
                  Base de Cálculo COFINS (R$)
                </label>
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  disabled={simulated}
                  value={form.vl_bc_cofins ?? ""}
                  onChange={(e) => setField("vl_bc_cofins", e.target.value)}
                  className={inputClass("vl_bc_cofins")}
                />
                {fieldErrors.vl_bc_cofins && (
                  <p className="text-xs text-red-600 dark:text-red-400 mt-1 font-semibold">{fieldErrors.vl_bc_cofins}</p>
                )}
              </div>

              <div>
                <label className="block text-xs font-bold text-gray-700 dark:text-gray-300 mb-1.5">
                  Valor ISS (R$)
                </label>
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  disabled={simulated}
                  value={form.vl_iss ?? ""}
                  onChange={(e) => setField("vl_iss", e.target.value)}
                  className={inputClass("vl_iss")}
                />
                {fieldErrors.vl_iss && (
                  <p className="text-xs text-red-600 dark:text-red-400 mt-1 font-semibold">{fieldErrors.vl_iss}</p>
                )}
              </div>

              <div>
                <label className="block text-xs font-bold text-gray-700 dark:text-gray-300 mb-1.5">
                  Natureza da Receita (nat_rec — 3 dígitos, obrigatório p/ CST 04/06/07/08/09)
                </label>
                <input
                  type="text"
                  maxLength={3}
                  disabled={simulated}
                  placeholder="Ex.: 999"
                  value={form.nat_rec ?? ""}
                  onChange={(e) => setField("nat_rec", e.target.value)}
                  className={inputClass("nat_rec")}
                />
                {fieldErrors.nat_rec && (
                  <p className="text-xs text-red-600 dark:text-red-400 mt-1 font-semibold">{fieldErrors.nat_rec}</p>
                )}
              </div>

              <div>
                <label className="block text-xs font-bold text-gray-700 dark:text-gray-300 mb-1.5">
                  Código do Item (cod_item, máx. 60 chars)
                </label>
                <input
                  type="text"
                  maxLength={60}
                  disabled={simulated}
                  value={form.cod_item ?? ""}
                  onChange={(e) => setField("cod_item", e.target.value)}
                  className={inputClass("cod_item")}
                />
                {fieldErrors.cod_item && (
                  <p className="text-xs text-red-600 dark:text-red-400 mt-1 font-semibold">{fieldErrors.cod_item}</p>
                )}
              </div>

              <div>
                <label className="block text-xs font-bold text-gray-700 dark:text-gray-300 mb-1.5">
                  Código Lista de Serviços (cod_lst, máx. 5 chars)
                </label>
                <input
                  type="text"
                  maxLength={5}
                  disabled={simulated}
                  placeholder="Ex.: 01.07"
                  value={form.cod_lst ?? ""}
                  onChange={(e) => setField("cod_lst", e.target.value)}
                  className={inputClass("cod_lst")}
                />
                {fieldErrors.cod_lst && (
                  <p className="text-xs text-red-600 dark:text-red-400 mt-1 font-semibold">{fieldErrors.cod_lst}</p>
                )}
              </div>
            </div>
          </section>

          {/* Participante B2B (0150) */}
          <section className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h4 className="text-xs font-bold uppercase tracking-widest text-gray-500 dark:text-gray-400">
                3. Participante B2B — Registro 0150 (Tudo ou Nada)
              </h4>
              {!simulated && (
                <button
                  type="button"
                  onClick={handleClearB2b}
                  className="px-3 py-1.5 rounded-full text-xs font-bold bg-gray-100 hover:bg-gray-200 dark:bg-[#25262b] dark:hover:bg-white/10 text-gray-700 dark:text-gray-300 transition-colors"
                >
                  Limpar Tomador B2B
                </button>
              )}
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label className="block text-xs font-bold text-gray-700 dark:text-gray-300 mb-1.5">
                  CNPJ do Tomador (14 dígitos)
                </label>
                <input
                  type="text"
                  disabled={simulated}
                  placeholder="00.000.000/0001-00"
                  value={form.recipient_cnpj ?? ""}
                  onChange={(e) => setField("recipient_cnpj", e.target.value)}
                  className={inputClass("recipient_cnpj")}
                />
                {fieldErrors.recipient_cnpj && (
                  <p className="text-xs text-red-600 dark:text-red-400 mt-1 font-semibold">{fieldErrors.recipient_cnpj}</p>
                )}
              </div>

              <div>
                <label className="block text-xs font-bold text-gray-700 dark:text-gray-300 mb-1.5">
                  Razão Social / Nome (máx. 100 chars)
                </label>
                <input
                  type="text"
                  maxLength={100}
                  disabled={simulated}
                  value={form.recipient_name ?? ""}
                  onChange={(e) => setField("recipient_name", e.target.value)}
                  className={inputClass("recipient_name")}
                />
                {fieldErrors.recipient_name && (
                  <p className="text-xs text-red-600 dark:text-red-400 mt-1 font-semibold">{fieldErrors.recipient_name}</p>
                )}
              </div>

              <div>
                <label className="block text-xs font-bold text-gray-700 dark:text-gray-300 mb-1.5">
                  Código País BACEN (obrigatório {BRAZIL_BACEN_COD_PAIS} p/ CNPJ)
                </label>
                <input
                  type="text"
                  maxLength={5}
                  disabled={simulated}
                  placeholder={BRAZIL_BACEN_COD_PAIS}
                  value={form.recipient_cod_pais ?? ""}
                  onChange={(e) => setField("recipient_cod_pais", e.target.value)}
                  className={inputClass("recipient_cod_pais")}
                />
                {fieldErrors.recipient_cod_pais && (
                  <p className="text-xs text-red-600 dark:text-red-400 mt-1 font-semibold">{fieldErrors.recipient_cod_pais}</p>
                )}
              </div>

              <div>
                <label className="block text-xs font-bold text-gray-700 dark:text-gray-300 mb-1.5">
                  Código Município IBGE (7 dígitos)
                </label>
                <input
                  type="text"
                  maxLength={7}
                  disabled={simulated}
                  placeholder="Ex.: 3550308"
                  value={form.recipient_cod_mun ?? ""}
                  onChange={(e) => setField("recipient_cod_mun", e.target.value)}
                  className={inputClass("recipient_cod_mun")}
                />
                {fieldErrors.recipient_cod_mun && (
                  <p className="text-xs text-red-600 dark:text-red-400 mt-1 font-semibold">{fieldErrors.recipient_cod_mun}</p>
                )}
              </div>

              <div className="sm:col-span-2">
                <label className="block text-xs font-bold text-gray-700 dark:text-gray-300 mb-1.5">
                  Endereço do Tomador (máx. 60 chars)
                </label>
                <input
                  type="text"
                  maxLength={60}
                  disabled={simulated}
                  value={form.recipient_address ?? ""}
                  onChange={(e) => setField("recipient_address", e.target.value)}
                  className={inputClass("recipient_address")}
                />
                {fieldErrors.recipient_address && (
                  <p className="text-xs text-red-600 dark:text-red-400 mt-1 font-semibold">{fieldErrors.recipient_address}</p>
                )}
              </div>
            </div>
          </section>

          <div className="flex justify-end gap-3 pt-4 border-t border-gray-100 dark:border-gray-800">
            <button
              type="button"
              onClick={onClose}
              className="px-6 py-2.5 rounded-full text-gray-600 hover:bg-gray-100 dark:text-gray-300 dark:hover:bg-[#25262b] font-bold transition-colors text-sm"
            >
              Cancelar
            </button>
            <button
              type="submit"
              disabled={saving || simulated}
              className="px-6 py-2.5 rounded-full bg-blue-600 text-white font-bold hover:bg-blue-700 disabled:opacity-50 shadow-md transition-all text-sm"
            >
              {saving ? "Salvando..." : "Salvar Dados Fiscais"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
