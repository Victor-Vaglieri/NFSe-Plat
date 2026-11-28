"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { AppSidebar } from "../../components/AppSidebar.tsx";
import { ApiError, getTenantFiscalSettings, putTenantFiscalSettings } from "../../lib/api.ts";
import { ensureSession, isTenantAdminHint, logout } from "../../lib/auth.ts";
import { getAuthMode } from "../../lib/config.ts";
import type { TenantFiscalSettingsFormInput } from "../../lib/types.ts";
import {
  SUPPORTED_IND_ATIV,
  SUPPORTED_TAX_REGIME,
  VALID_BRAZILIAN_UFS,
  buildFiscalSettingsFormState,
  getIndAtivSelectOptions,
  getTaxRegimeSelectOptions,
  validateAndNormalizeTenantFiscalSettings,
} from "../../lib/validators.ts";

export default function FiscalSettingsPage() {
  const router = useRouter();
  const authMode = getAuthMode();

  const [sessionReady, setSessionReady] = useState(false);
  const [showFiscalSettingsLink, setShowFiscalSettingsLink] = useState(false);
  const [loading, setLoading] = useState(true);
  const [accessDenied, setAccessDenied] = useState(false);
  const [notFoundError, setNotFoundError] = useState("");
  const [loadError, setLoadError] = useState("");

  const [tenantIdentity, setTenantIdentity] = useState<{ id: number; name: string; cnpj: string } | null>(null);
  const [form, setForm] = useState<TenantFiscalSettingsFormInput>({
    uf: "",
    cod_mun: "",
    inscricao_municipal: "",
    inscricao_estadual: "",
    suframa: "",
    tax_regime: SUPPORTED_TAX_REGIME,
    ind_ativ: SUPPORTED_IND_ATIV,
    cprb_enabled: false,
    is_financial_institution: false,
    accountant_name: "",
    accountant_cpf: "",
    accountant_crc: "",
    accountant_cnpj: "",
    accountant_phone: "",
    accountant_email: "",
    accountant_cod_mun: "",
    pis_darf_cod_rec: "",
    cofins_darf_cod_rec: "",
  });

  const [saving, setSaving] = useState(false);
  const [saveSuccess, setSaveSuccess] = useState("");
  const [summaryError, setSummaryError] = useState("");
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [darkMode, setDarkMode] = useState(false);

  const handleLogout = useCallback(async () => {
    await logout();
    router.push("/login");
  }, [router]);

  useEffect(() => {
    let active = true;

    const bootstrap = async () => {
      const session = await ensureSession();
      if (!active) return;
      if (!session) {
        router.push("/login");
        return;
      }

      if (
        localStorage.getItem("theme") === "dark" ||
        (!("theme" in localStorage) && window.matchMedia("(prefers-color-scheme: dark)").matches)
      ) {
        setDarkMode(true);
        document.documentElement.classList.add("dark");
      }

      setShowFiscalSettingsLink(isTenantAdminHint(session.user));
      setSessionReady(true);

      // Authoritative backend RBAC verification (handles Java superusers without JWT is_superuser claim & rejects MEMBER with 403)
      try {
        const settings = await getTenantFiscalSettings();
        if (!active) return;
        setShowFiscalSettingsLink(true);
        setTenantIdentity({
          id: settings.id,
          name: settings.name || "Organização",
          cnpj: settings.cnpj || "-",
        });
        setForm(buildFiscalSettingsFormState(settings));
      } catch (err) {
        if (!active) return;
        if (err instanceof ApiError) {
          if (err.status === 401) {
            await handleLogout();
            return;
          }
          if (err.status === 403) {
            setAccessDenied(true);
          } else if (err.status === 404) {
            setNotFoundError("Organização não encontrada.");
          } else {
            setLoadError(err.message);
          }
        } else {
          setLoadError("Erro ao carregar configurações fiscais.");
        }
      } finally {
        if (active) setLoading(false);
      }
    };

    void bootstrap();
    return () => {
      active = false;
    };
  }, [handleLogout, router]);

  const toggleDarkMode = () => {
    const next = !darkMode;
    setDarkMode(next);
    localStorage.setItem("theme", next ? "dark" : "light");
    if (next) document.documentElement.classList.add("dark");
    else document.documentElement.classList.remove("dark");
  };

  const setTextField = (key: keyof TenantFiscalSettingsFormInput, value: string) => {
    setForm((prev) => ({ ...prev, [key]: value }));
    setFieldErrors((prev) => {
      if (!prev[key]) return prev;
      const next = { ...prev };
      delete next[key];
      return next;
    });
    setSummaryError("");
    setSaveSuccess("");
  };

  const setBoolField = (key: "cprb_enabled" | "is_financial_institution", value: boolean) => {
    setForm((prev) => ({ ...prev, [key]: value }));
    setFieldErrors((prev) => {
      if (!prev[key]) return prev;
      const next = { ...prev };
      delete next[key];
      return next;
    });
    setSummaryError("");
    setSaveSuccess("");
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSummaryError("");
    setSaveSuccess("");

    const { payload, errors } = validateAndNormalizeTenantFiscalSettings(form);
    if (Object.keys(errors).length > 0) {
      setFieldErrors(errors);
      setSummaryError("Revise os campos destacados antes de salvar.");
      return;
    }

    setSaving(true);
    try {
      const updated = await putTenantFiscalSettings(payload);
      setTenantIdentity({
        id: updated.id,
        name: updated.name || "Organização",
        cnpj: updated.cnpj || "-",
      });
      setForm(buildFiscalSettingsFormState(updated));
      setFieldErrors({});
      setSaveSuccess("Configurações fiscais da organização atualizadas com sucesso.");
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 401) {
          await handleLogout();
          return;
        }
        if (err.status === 403) {
          setAccessDenied(true);
          return;
        }
        setSummaryError(err.message);
        if (Object.keys(err.fieldErrors).length > 0) {
          setFieldErrors(err.fieldErrors);
        }
      } else {
        setSummaryError("Erro inesperado ao salvar configurações fiscais.");
      }
    } finally {
      setSaving(false);
    }
  };

  const inputClass = (field: string) =>
    `w-full px-4 py-3 rounded-2xl border bg-gray-50 dark:bg-[#25262b] text-gray-900 dark:text-white text-sm font-medium outline-none transition-all ${
      fieldErrors[field]
        ? "border-red-400 focus:ring-2 focus:ring-red-500/20"
        : "border-gray-200 dark:border-gray-700 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20"
    }`;

  if (!sessionReady || loading) {
    return (
      <div className="min-h-screen bg-[#f4f7fb] dark:bg-[#121316] flex items-center justify-center text-sm font-bold text-gray-500">
        Carregando configurações fiscais...
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-[#f4f7fb] dark:bg-[#121316] transition-colors duration-300 flex font-sans pb-16 lg:pb-0">
      <AppSidebar
        activePath="/fiscal-settings"
        showFiscalSettings={showFiscalSettingsLink}
        authMode={authMode}
      />

      <div className="flex-1 flex flex-col min-h-screen overflow-hidden relative">
        <header className="flex justify-between items-center px-6 md:px-8 py-6 sticky top-0 z-10">
          <h2 className="text-2xl font-black text-gray-900 dark:text-white tracking-tight">
            Configurações Fiscais (EFD-Contribuições)
          </h2>
          <div className="flex items-center gap-3">
            <button
              onClick={toggleDarkMode}
              className="w-11 h-11 flex items-center justify-center rounded-full bg-white dark:bg-[#1a1b1e] text-gray-600 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-[#25262b] shadow-sm transition-all border border-gray-100 dark:border-white/5"
              title="Alternar Tema"
            >
              {darkMode ? "☀️" : "🌙"}
            </button>
            <button
              onClick={() => void handleLogout()}
              className="px-5 py-2.5 rounded-full bg-white dark:bg-[#1a1b1e] text-red-500 hover:bg-red-50 dark:hover:bg-red-500/10 shadow-sm transition-all font-bold border border-gray-100 dark:border-white/5 text-sm"
            >
              Sair
            </button>
          </div>
        </header>

        <main className="flex-1 px-6 md:px-8 pb-8 max-w-5xl w-full flex flex-col gap-6 overflow-y-auto">
          {accessDenied ? (
            <div className="bg-white dark:bg-[#1a1b1e] p-8 rounded-[2rem] border border-red-200 dark:border-red-500/20 shadow-sm space-y-3">
              <h3 className="text-lg font-black text-red-600 dark:text-red-400">Acesso Negado (403)</h3>
              <p className="text-sm font-semibold text-gray-700 dark:text-gray-300">
                Acesso restrito a administradores da organização (TENANT_ADMIN).
              </p>
            </div>
          ) : notFoundError ? (
            <div className="bg-white dark:bg-[#1a1b1e] p-8 rounded-[2rem] border border-amber-200 dark:border-amber-700/40 shadow-sm">
              <p className="text-sm font-bold text-amber-800 dark:text-amber-300">{notFoundError}</p>
            </div>
          ) : loadError ? (
            <div className="bg-white dark:bg-[#1a1b1e] p-8 rounded-[2rem] border border-red-200 dark:border-red-500/20 shadow-sm">
              <p className="text-sm font-bold text-red-700 dark:text-red-300">{loadError}</p>
            </div>
          ) : (
            <>
              {/* Read-only Tenant Identity & H2 Scope Banner */}
              <div className="bg-white dark:bg-[#1a1b1e] p-6 md:p-8 rounded-[2rem] border border-gray-100 dark:border-white/5 shadow-sm flex flex-col md:flex-row justify-between gap-4">
                <div>
                  <p className="text-xs font-bold uppercase tracking-widest text-gray-500 dark:text-gray-400">
                    Organização Autenticada (Somente Leitura)
                  </p>
                  <h3 className="text-xl font-black text-gray-900 dark:text-white mt-1">
                    {tenantIdentity?.name}
                  </h3>
                  <p className="text-sm font-mono text-gray-600 dark:text-gray-300 mt-1">
                    CNPJ: {tenantIdentity?.cnpj}
                  </p>
                </div>
                <div className="bg-blue-50 dark:bg-blue-900/20 border border-blue-100 dark:border-blue-500/20 rounded-2xl p-4 text-xs text-blue-800 dark:text-blue-200 max-w-md space-y-1">
                  <p className="font-black uppercase tracking-wider">Escopo H2 — EFD-Contribuições</p>
                  <p className="font-medium">
                    Lucro Presumido (COD_INC_TRIB=2, IND_REG_CUM=9), Prestador de Serviços (IND_ATIV=1),
                    competências até <strong>2026-12</strong>. Sem CPRB (Bloco P) e sem Instituição Financeira (Bloco I).
                  </p>
                </div>
              </div>

              {saveSuccess && (
                <div className="p-4 rounded-2xl bg-green-50 dark:bg-green-900/20 border border-green-200 dark:border-green-700/40 text-green-700 dark:text-green-300 text-sm font-bold">
                  {saveSuccess}
                </div>
              )}

              {summaryError && (
                <div className="p-4 rounded-2xl bg-red-50 dark:bg-red-500/10 border border-red-200 dark:border-red-500/20 text-red-700 dark:text-red-300 text-sm font-bold">
                  {summaryError}
                </div>
              )}

              <form
                onSubmit={(e) => void handleSubmit(e)}
                className="bg-white dark:bg-[#1a1b1e] p-6 md:p-8 rounded-[2rem] border border-gray-100 dark:border-white/5 shadow-sm space-y-8"
              >
                {/* 1. Localização e Inscrições */}
                <section className="space-y-4">
                  <h4 className="text-xs font-bold uppercase tracking-widest text-gray-500 dark:text-gray-400">
                    1. Localização &amp; Inscrições (Registro 0000)
                  </h4>
                  <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-4">
                    <div>
                      <label className="block text-xs font-bold text-gray-700 dark:text-gray-300 mb-1.5">
                        UF *
                      </label>
                      <select
                        required
                        value={form.uf}
                        onChange={(e) => setTextField("uf", e.target.value)}
                        className={inputClass("uf")}
                      >
                        <option value="">Selecione a UF</option>
                        {VALID_BRAZILIAN_UFS.map((uf) => (
                          <option key={uf} value={uf}>
                            {uf}
                          </option>
                        ))}
                      </select>
                      {fieldErrors.uf && (
                        <p className="text-xs text-red-600 dark:text-red-400 mt-1 font-semibold">{fieldErrors.uf}</p>
                      )}
                    </div>

                    <div>
                      <label className="block text-xs font-bold text-gray-700 dark:text-gray-300 mb-1.5">
                        Código Município IBGE (7 dígitos) *
                      </label>
                      <input
                        type="text"
                        required
                        maxLength={9}
                        placeholder="Ex.: 3550308"
                        value={form.cod_mun}
                        onChange={(e) => setTextField("cod_mun", e.target.value)}
                        className={inputClass("cod_mun")}
                      />
                      {fieldErrors.cod_mun && (
                        <p className="text-xs text-red-600 dark:text-red-400 mt-1 font-semibold">{fieldErrors.cod_mun}</p>
                      )}
                    </div>

                    <div>
                      <label className="block text-xs font-bold text-gray-700 dark:text-gray-300 mb-1.5">
                        Inscrição Municipal (máx. 20)
                      </label>
                      <input
                        type="text"
                        maxLength={20}
                        value={form.inscricao_municipal}
                        onChange={(e) => setTextField("inscricao_municipal", e.target.value)}
                        className={inputClass("inscricao_municipal")}
                      />
                      {fieldErrors.inscricao_municipal && (
                        <p className="text-xs text-red-600 dark:text-red-400 mt-1 font-semibold">{fieldErrors.inscricao_municipal}</p>
                      )}
                    </div>

                    <div>
                      <label className="block text-xs font-bold text-gray-700 dark:text-gray-300 mb-1.5">
                        Inscrição Estadual (máx. 20)
                      </label>
                      <input
                        type="text"
                        maxLength={20}
                        value={form.inscricao_estadual}
                        onChange={(e) => setTextField("inscricao_estadual", e.target.value)}
                        className={inputClass("inscricao_estadual")}
                      />
                      {fieldErrors.inscricao_estadual && (
                        <p className="text-xs text-red-600 dark:text-red-400 mt-1 font-semibold">{fieldErrors.inscricao_estadual}</p>
                      )}
                    </div>

                    <div>
                      <label className="block text-xs font-bold text-gray-700 dark:text-gray-300 mb-1.5">
                        SUFRAMA (máx. 9)
                      </label>
                      <input
                        type="text"
                        maxLength={9}
                        value={form.suframa}
                        onChange={(e) => setTextField("suframa", e.target.value)}
                        className={inputClass("suframa")}
                      />
                      {fieldErrors.suframa && (
                        <p className="text-xs text-red-600 dark:text-red-400 mt-1 font-semibold">{fieldErrors.suframa}</p>
                      )}
                    </div>
                  </div>
                </section>

                {/* 2. Escopo H2 */}
                <section className="space-y-4">
                  <h4 className="text-xs font-bold uppercase tracking-widest text-gray-500 dark:text-gray-400">
                    2. Enquadramento Tributário (Escopo H2)
                  </h4>
                  {((form.tax_regime && form.tax_regime.toUpperCase() !== SUPPORTED_TAX_REGIME) ||
                    (form.ind_ativ && form.ind_ativ !== SUPPORTED_IND_ATIV)) && (
                    <div className="p-4 rounded-2xl bg-amber-50 dark:bg-amber-900/20 border border-amber-200 dark:border-amber-700/40 text-amber-800 dark:text-amber-200 text-xs font-semibold">
                      A organização possui valores legados fora do escopo H2 (regime atual:{" "}
                      <strong>{form.tax_regime || "não informado"}</strong>; indicador de atividade atual:{" "}
                      <strong>{form.ind_ativ || "não informado"}</strong>). Selecione os valores suportados (
                      <strong>{SUPPORTED_TAX_REGIME}</strong> e <strong>{SUPPORTED_IND_ATIV}</strong>) antes de salvar.
                    </div>
                  )}
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                    <div>
                      <label className="block text-xs font-bold text-gray-700 dark:text-gray-300 mb-1.5">
                        Regime Tributário *
                      </label>
                      <select
                        required
                        value={form.tax_regime}
                        onChange={(e) => setTextField("tax_regime", e.target.value)}
                        className={inputClass("tax_regime")}
                      >
                        {getTaxRegimeSelectOptions(form.tax_regime).map((opt) => (
                          <option key={opt.value || "__empty"} value={opt.value}>
                            {opt.label}
                          </option>
                        ))}
                      </select>
                      {fieldErrors.tax_regime && (
                        <p className="text-xs text-red-600 dark:text-red-400 mt-1 font-semibold">{fieldErrors.tax_regime}</p>
                      )}
                    </div>

                    <div>
                      <label className="block text-xs font-bold text-gray-700 dark:text-gray-300 mb-1.5">
                        Indicador de Atividade (ind_ativ) *
                      </label>
                      <select
                        required
                        value={form.ind_ativ}
                        onChange={(e) => setTextField("ind_ativ", e.target.value)}
                        className={inputClass("ind_ativ")}
                      >
                        {getIndAtivSelectOptions(form.ind_ativ).map((opt) => (
                          <option key={opt.value || "__empty"} value={opt.value}>
                            {opt.label}
                          </option>
                        ))}
                      </select>
                      {fieldErrors.ind_ativ && (
                        <p className="text-xs text-red-600 dark:text-red-400 mt-1 font-semibold">{fieldErrors.ind_ativ}</p>
                      )}
                    </div>

                    <label className="flex items-start gap-3 p-3.5 rounded-2xl bg-gray-50 dark:bg-[#25262b] border border-gray-200 dark:border-gray-700 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={form.cprb_enabled}
                        onChange={(e) => setBoolField("cprb_enabled", e.target.checked)}
                        className="mt-1"
                      />
                      <span className="text-xs font-semibold text-gray-700 dark:text-gray-300">
                        Possui apuração CPRB (Bloco P / 0145) — <em>deve permanecer desmarcado no escopo H2</em>
                        {fieldErrors.cprb_enabled && (
                          <span className="block text-red-600 dark:text-red-400 mt-1">{fieldErrors.cprb_enabled}</span>
                        )}
                      </span>
                    </label>

                    <label className="flex items-start gap-3 p-3.5 rounded-2xl bg-gray-50 dark:bg-[#25262b] border border-gray-200 dark:border-gray-700 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={form.is_financial_institution}
                        onChange={(e) => setBoolField("is_financial_institution", e.target.checked)}
                        className="mt-1"
                      />
                      <span className="text-xs font-semibold text-gray-700 dark:text-gray-300">
                        Instituição financeira ou equiparada (Bloco I) — <em>deve permanecer desmarcado no escopo H2</em>
                        {fieldErrors.is_financial_institution && (
                          <span className="block text-red-600 dark:text-red-400 mt-1">
                            {fieldErrors.is_financial_institution}
                          </span>
                        )}
                      </span>
                    </label>
                  </div>
                </section>

                {/* 3. Contabilista (0100) */}
                <section className="space-y-4">
                  <h4 className="text-xs font-bold uppercase tracking-widest text-gray-500 dark:text-gray-400">
                    3. Contabilista Responsável (Registro 0100)
                  </h4>
                  <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-4">
                    <div className="sm:col-span-2">
                      <label className="block text-xs font-bold text-gray-700 dark:text-gray-300 mb-1.5">
                        Nome do Contabilista *
                      </label>
                      <input
                        type="text"
                        required
                        maxLength={100}
                        value={form.accountant_name}
                        onChange={(e) => setTextField("accountant_name", e.target.value)}
                        className={inputClass("accountant_name")}
                      />
                      {fieldErrors.accountant_name && (
                        <p className="text-xs text-red-600 dark:text-red-400 mt-1 font-semibold">{fieldErrors.accountant_name}</p>
                      )}
                    </div>

                    <div>
                      <label className="block text-xs font-bold text-gray-700 dark:text-gray-300 mb-1.5">
                        CPF do Contabilista *
                      </label>
                      <input
                        type="text"
                        required
                        placeholder="000.000.000-00"
                        value={form.accountant_cpf}
                        onChange={(e) => setTextField("accountant_cpf", e.target.value)}
                        className={inputClass("accountant_cpf")}
                      />
                      {fieldErrors.accountant_cpf && (
                        <p className="text-xs text-red-600 dark:text-red-400 mt-1 font-semibold">{fieldErrors.accountant_cpf}</p>
                      )}
                    </div>

                    <div>
                      <label className="block text-xs font-bold text-gray-700 dark:text-gray-300 mb-1.5">
                        CRC *
                      </label>
                      <input
                        type="text"
                        required
                        maxLength={15}
                        placeholder="Ex.: 1SP123456/O-1"
                        value={form.accountant_crc}
                        onChange={(e) => setTextField("accountant_crc", e.target.value)}
                        className={inputClass("accountant_crc")}
                      />
                      {fieldErrors.accountant_crc && (
                        <p className="text-xs text-red-600 dark:text-red-400 mt-1 font-semibold">{fieldErrors.accountant_crc}</p>
                      )}
                    </div>

                    <div>
                      <label className="block text-xs font-bold text-gray-700 dark:text-gray-300 mb-1.5">
                        CNPJ do Escritório Contábil (Opcional)
                      </label>
                      <input
                        type="text"
                        placeholder="00.000.000/0001-00"
                        value={form.accountant_cnpj}
                        onChange={(e) => setTextField("accountant_cnpj", e.target.value)}
                        className={inputClass("accountant_cnpj")}
                      />
                      {fieldErrors.accountant_cnpj && (
                        <p className="text-xs text-red-600 dark:text-red-400 mt-1 font-semibold">{fieldErrors.accountant_cnpj}</p>
                      )}
                    </div>

                    <div>
                      <label className="block text-xs font-bold text-gray-700 dark:text-gray-300 mb-1.5">
                        Telefone (até 11 dígitos)
                      </label>
                      <input
                        type="text"
                        placeholder="(11) 99999-0000"
                        value={form.accountant_phone}
                        onChange={(e) => setTextField("accountant_phone", e.target.value)}
                        className={inputClass("accountant_phone")}
                      />
                      {fieldErrors.accountant_phone && (
                        <p className="text-xs text-red-600 dark:text-red-400 mt-1 font-semibold">{fieldErrors.accountant_phone}</p>
                      )}
                    </div>

                    <div className="sm:col-span-2">
                      <label className="block text-xs font-bold text-gray-700 dark:text-gray-300 mb-1.5">
                        E-mail do Contabilista (máx. 50 chars)
                      </label>
                      <input
                        type="email"
                        maxLength={50}
                        value={form.accountant_email}
                        onChange={(e) => setTextField("accountant_email", e.target.value)}
                        className={inputClass("accountant_email")}
                      />
                      {fieldErrors.accountant_email && (
                        <p className="text-xs text-red-600 dark:text-red-400 mt-1 font-semibold">{fieldErrors.accountant_email}</p>
                      )}
                    </div>

                    <div>
                      <label className="block text-xs font-bold text-gray-700 dark:text-gray-300 mb-1.5">
                        IBGE do Contabilista (7 dígitos)
                      </label>
                      <input
                        type="text"
                        maxLength={9}
                        placeholder="Ex.: 3550308"
                        value={form.accountant_cod_mun}
                        onChange={(e) => setTextField("accountant_cod_mun", e.target.value)}
                        className={inputClass("accountant_cod_mun")}
                      />
                      {fieldErrors.accountant_cod_mun && (
                        <p className="text-xs text-red-600 dark:text-red-400 mt-1 font-semibold">{fieldErrors.accountant_cod_mun}</p>
                      )}
                    </div>
                  </div>
                </section>

                {/* 4. DARF / DCTF (M205 / M605) */}
                <section className="space-y-4">
                  <h4 className="text-xs font-bold uppercase tracking-widest text-gray-500 dark:text-gray-400">
                    4. Códigos de Receita DARF / DCTF (M205 / M605)
                  </h4>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                    <div>
                      <label className="block text-xs font-bold text-gray-700 dark:text-gray-300 mb-1.5">
                        Código Receita PIS (6 dígitos, ex.: 810902)
                      </label>
                      <input
                        type="text"
                        maxLength={8}
                        placeholder="810902"
                        value={form.pis_darf_cod_rec}
                        onChange={(e) => setTextField("pis_darf_cod_rec", e.target.value)}
                        className={inputClass("pis_darf_cod_rec")}
                      />
                      {fieldErrors.pis_darf_cod_rec && (
                        <p className="text-xs text-red-600 dark:text-red-400 mt-1 font-semibold">{fieldErrors.pis_darf_cod_rec}</p>
                      )}
                    </div>

                    <div>
                      <label className="block text-xs font-bold text-gray-700 dark:text-gray-300 mb-1.5">
                        Código Receita COFINS (6 dígitos, ex.: 217201)
                      </label>
                      <input
                        type="text"
                        maxLength={8}
                        placeholder="217201"
                        value={form.cofins_darf_cod_rec}
                        onChange={(e) => setTextField("cofins_darf_cod_rec", e.target.value)}
                        className={inputClass("cofins_darf_cod_rec")}
                      />
                      {fieldErrors.cofins_darf_cod_rec && (
                        <p className="text-xs text-red-600 dark:text-red-400 mt-1 font-semibold">{fieldErrors.cofins_darf_cod_rec}</p>
                      )}
                    </div>
                  </div>
                </section>

                <div className="flex justify-end pt-4 border-t border-gray-100 dark:border-gray-800">
                  <button
                    type="submit"
                    disabled={saving}
                    className="px-8 py-3.5 rounded-full bg-blue-600 hover:bg-blue-700 text-white font-bold text-sm shadow-md disabled:opacity-50 transition-all"
                  >
                    {saving ? "Salvando..." : "Salvar Configurações Fiscais"}
                  </button>
                </div>
              </form>
            </>
          )}
        </main>
      </div>
    </div>
  );
}
