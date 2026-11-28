"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { AppSidebar } from "../../components/AppSidebar.tsx";
import { InvoiceFiscalDataModal } from "../../components/InvoiceFiscalDataModal.tsx";
import {
  ApiError,
  downloadInvoicePdf,
  downloadInvoiceXml,
  downloadReportPdf,
  downloadSped,
  listInvoices,
  listReports,
  listServiceOrders,
  requestReport,
  triggerBlobDownload,
  uploadInvoicePdf,
} from "../../lib/api.ts";
import { ensureSession, isTenantAdminHint, logout } from "../../lib/auth.ts";
import { getAuthMode } from "../../lib/config.ts";
import type {
  FieldErrorItem,
  InvoiceFiscalDataResponse,
  InvoiceItem,
  ReportItem,
  ServiceOrderItem,
} from "../../lib/types.ts";
import { isSimulatedInvoice, validateInvoiceUploadFile } from "../../lib/validators.ts";

const PAGE_LIMIT = 50;

function getCurrentYearMonth(): string {
  const now = new Date();
  const m = String(now.getMonth() + 1).padStart(2, "0");
  return `${now.getFullYear()}-${m}`;
}

export default function DashboardPage() {
  const router = useRouter();
  const authMode = getAuthMode();

  const [sessionReady, setSessionReady] = useState(false);
  const [showFiscalSettings, setShowFiscalSettings] = useState(false);

  const [invoices, setInvoices] = useState<InvoiceItem[]>([]);
  const [totalCount, setTotalCount] = useState(0);
  const [offset, setOffset] = useState(0);
  const [osList, setOsList] = useState<ServiceOrderItem[]>([]);
  const [selectedOsId, setSelectedOsId] = useState("");

  const [files, setFiles] = useState<File[]>([]);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadSuccessMsg, setUploadSuccessMsg] = useState("");
  const [uploadErrors, setUploadErrors] = useState<string[]>([]);

  const [reportMonth, setReportMonth] = useState(getCurrentYearMonth);
  const [reportStatus, setReportStatus] = useState<"IDLE" | "LOADING" | "PENDING" | "COMPLETED" | "ERROR">("IDLE");
  const [activeReport, setActiveReport] = useState<ReportItem | null>(null);
  const [reportError, setReportError] = useState("");
  const pollTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const [spedLoading, setSpedLoading] = useState(false);
  const [spedError, setSpedError] = useState<{ message: string; errors: FieldErrorItem[] } | null>(null);
  const [actionError, setActionError] = useState("");

  const [editingInvoice, setEditingInvoice] = useState<InvoiceItem | null>(null);
  const [darkMode, setDarkMode] = useState(false);
  const [hideSensitive, setHideSensitive] = useState(false);

  const stopPolling = useCallback(() => {
    if (pollTimerRef.current) {
      clearTimeout(pollTimerRef.current);
      pollTimerRef.current = null;
    }
  }, []);

  const handleLogout = useCallback(async () => {
    stopPolling();
    await logout();
    router.push("/login");
  }, [router, stopPolling]);

  const loadInvoices = useCallback(
    async (pageOffset: number) => {
      try {
        const res = await listInvoices(PAGE_LIMIT, pageOffset);
        setInvoices(res.items);
        setTotalCount(res.totalCount);
        setOffset(pageOffset);
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) {
          await handleLogout();
          return;
        }
        setActionError(err instanceof Error ? err.message : "Erro ao carregar notas fiscais.");
      }
    },
    [handleLogout],
  );

  const loadServiceOrders = useCallback(async () => {
    try {
      const data = await listServiceOrders();
      setOsList(data.filter((os) => (os.status || "").toUpperCase() !== "BILLED"));
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        await handleLogout();
      }
    }
  }, [handleLogout]);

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
      if (localStorage.getItem("hideSensitive") === "true") {
        setHideSensitive(true);
      }

      setShowFiscalSettings(isTenantAdminHint(session.user));
      setSessionReady(true);
      await Promise.all([loadInvoices(0), loadServiceOrders()]);
    };

    void bootstrap();
    return () => {
      active = false;
      stopPolling();
    };
  }, [loadInvoices, loadServiceOrders, router, stopPolling]);

  const toggleSensitive = () => {
    const next = !hideSensitive;
    setHideSensitive(next);
    localStorage.setItem("hideSensitive", String(next));
  };

  const toggleDarkMode = () => {
    const next = !darkMode;
    setDarkMode(next);
    localStorage.setItem("theme", next ? "dark" : "light");
    if (next) document.documentElement.classList.add("dark");
    else document.documentElement.classList.remove("dark");
  };

  const pollReportUntilReady = useCallback(
    (reportId: number, month: string) => {
      const scheduleAttempt = (attempt: number) => {
        stopPolling();
        if (attempt >= 20) {
          setReportStatus("ERROR");
          setReportError("O relatório ainda está em processamento. Tente consultar novamente em instantes.");
          return;
        }

        pollTimerRef.current = setTimeout(async () => {
          try {
            const reports = await listReports();
            const match = reports.find((r) => r.id === reportId || r.reference_month === month);
            if (match) {
              const st = (match.status || "").toUpperCase();
              if (st === "COMPLETED" && match.file_path) {
                setActiveReport(match);
                setReportStatus("COMPLETED");
                setReportError("");
                return;
              }
              if (st === "FAILED" || st === "ERROR") {
                setReportStatus("ERROR");
                setReportError("Falha ao gerar o relatório mensal no servidor.");
                return;
              }
            }
            scheduleAttempt(attempt + 1);
          } catch (err) {
            if (err instanceof ApiError && err.status === 401) {
              await handleLogout();
              return;
            }
            setReportStatus("ERROR");
            setReportError(err instanceof Error ? err.message : "Erro ao consultar status do relatório.");
          }
        }, 2500);
      };

      scheduleAttempt(0);
    },
    [handleLogout, stopPolling],
  );

  const handleGenerateReport = async () => {
    setReportError("");
    setReportStatus("LOADING");
    stopPolling();
    try {
      const report = await requestReport(reportMonth);
      setActiveReport(report);
      const st = (report.status || "").toUpperCase();
      if (st === "COMPLETED" && report.file_path) {
        setReportStatus("COMPLETED");
      } else {
        setReportStatus("PENDING");
        pollReportUntilReady(report.id, reportMonth);
      }
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        await handleLogout();
        return;
      }
      setReportStatus("ERROR");
      setReportError(err instanceof Error ? err.message : "Erro ao solicitar relatório gerencial.");
    }
  };

  const handleDownloadReport = async () => {
    if (!activeReport) return;
    setActionError("");
    try {
      const file = await downloadReportPdf(activeReport.id);
      triggerBlobDownload(file.blob, file.filename, false);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        await handleLogout();
        return;
      }
      setActionError(err instanceof Error ? err.message : "Erro ao baixar relatório PDF.");
    }
  };

  const handleExportSped = async () => {
    setSpedError(null);
    setActionError("");
    setSpedLoading(true);
    try {
      const file = await downloadSped(reportMonth);
      triggerBlobDownload(file.blob, file.filename, false);
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 401) {
          await handleLogout();
          return;
        }
        setSpedError({
          message: err.message,
          errors: err.errors,
        });
      } else {
        setSpedError({ message: "Erro inesperado ao exportar SPED.", errors: [] });
      }
    } finally {
      setSpedLoading(false);
    }
  };

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const selected = Array.from(e.target.files || []);
    setUploadSuccessMsg("");
    const validFiles: File[] = [];
    const errors: string[] = [];
    for (const file of selected) {
      const check = validateInvoiceUploadFile(file);
      if (check.ok) {
        validFiles.push(file);
      } else if (check.error) {
        errors.push(check.error);
      }
    }
    setFiles(validFiles);
    setUploadErrors(errors);
  };

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    setUploadSuccessMsg("");
    setUploadErrors([]);

    if (files.length === 0) {
      setUploadErrors(["Selecione pelo menos um arquivo PDF válido (máx. 10 MiB / 20 páginas)."]);
      return;
    }

    setUploading(true);
    let successCount = 0;
    const errors: string[] = [];

    for (const file of files) {
      try {
        await uploadInvoicePdf(file, selectedOsId || null);
        successCount += 1;
      } catch (err) {
        if (err instanceof ApiError) {
          if (err.status === 401) {
            await handleLogout();
            return;
          }
          errors.push(`${file.name} (HTTP ${err.status}): ${err.message}`);
        } else {
          errors.push(`${file.name}: Erro ao enviar arquivo.`);
        }
      }
    }

    if (successCount > 0) {
      setUploadSuccessMsg(`${successCount} nota(s) fiscal(is) em PDF processada(s) com sucesso.`);
      await Promise.all([loadInvoices(0), loadServiceOrders()]);
    }
    setUploadErrors(errors);
    setFiles([]);
    if (fileInputRef.current) {
      fileInputRef.current.value = "";
    }
    setUploading(false);
  };

  const handleDownloadInvoicePdf = async (invoiceId: number) => {
    setActionError("");
    try {
      const file = await downloadInvoicePdf(invoiceId);
      triggerBlobDownload(file.blob, file.filename, true);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        await handleLogout();
        return;
      }
      setActionError(err instanceof Error ? err.message : "Erro ao abrir PDF da nota.");
    }
  };

  const handleDownloadInvoiceXml = async (invoiceId: number) => {
    setActionError("");
    try {
      const file = await downloadInvoiceXml(invoiceId);
      triggerBlobDownload(file.blob, file.filename, false);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        await handleLogout();
        return;
      }
      setActionError(err instanceof Error ? err.message : "Erro ao baixar XML da nota.");
    }
  };

  const handleFiscalDataSaved = (updated: InvoiceFiscalDataResponse) => {
    setInvoices((prev) =>
      prev.map((inv) => (inv.id === updated.id ? { ...inv, ...updated } : inv)),
    );
    setEditingInvoice(null);
  };

  const simulatedOnPage = invoices.filter((inv) => isSimulatedInvoice(inv)).length;
  const confirmedFiscalValue = invoices
    .filter((inv) => !isSimulatedInvoice(inv))
    .reduce((acc, curr) => acc + (curr.total_value || 0), 0);

  if (!sessionReady) {
    return (
      <div className="min-h-screen bg-[#f4f7fb] dark:bg-[#121316] flex items-center justify-center text-sm font-bold text-gray-500">
        Verificando sessão...
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-[#f4f7fb] dark:bg-[#121316] transition-colors duration-300 flex font-sans pb-16 lg:pb-0">
      <AppSidebar
        activePath="/dashboard"
        showFiscalSettings={showFiscalSettings}
        authMode={authMode}
      />

      <div className="flex-1 flex flex-col min-h-screen overflow-hidden relative">
        <header className="flex justify-between items-center px-6 md:px-8 py-6 sticky top-0 z-10">
          <h2 className="text-2xl font-black text-gray-900 dark:text-white tracking-tight">Visão Geral</h2>
          <div className="flex items-center gap-3">
            <button
              onClick={toggleSensitive}
              className="w-11 h-11 flex items-center justify-center rounded-full bg-white dark:bg-[#1a1b1e] text-gray-600 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-[#25262b] shadow-sm transition-all border border-gray-100 dark:border-white/5"
              title={hideSensitive ? "Mostrar Valores" : "Ocultar Valores"}
            >
              {hideSensitive ? "🙈" : "👁️"}
            </button>
            <button
              onClick={toggleDarkMode}
              className="w-11 h-11 flex items-center justify-center rounded-full bg-white dark:bg-[#1a1b1e] text-gray-600 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-[#25262b] shadow-sm transition-all border border-gray-100 dark:border-white/5"
              title="Alternar Tema"
            >
              {darkMode ? "☀️" : "🌙"}
            </button>
            <button
              onClick={() => void handleLogout()}
              className="flex items-center gap-2 px-5 py-2.5 rounded-full bg-white dark:bg-[#1a1b1e] text-red-500 hover:bg-red-50 dark:hover:bg-red-500/10 shadow-sm transition-all font-bold border border-gray-100 dark:border-white/5 text-sm"
            >
              Sair
            </button>
          </div>
        </header>

        <main className="flex-1 px-6 md:px-8 pb-8 max-w-[1920px] mx-auto w-full flex flex-col gap-6 text-gray-800 dark:text-gray-100 overflow-y-auto">
          {actionError && (
            <div className="p-4 rounded-2xl bg-red-50 dark:bg-red-500/10 border border-red-200 dark:border-red-500/20 text-red-700 dark:text-red-300 text-sm font-bold flex justify-between items-center">
              <span>{actionError}</span>
              <button onClick={() => setActionError("")} className="text-xs underline ml-4">
                Fechar
              </button>
            </div>
          )}

          {/* KPIs */}
          <div className="grid grid-cols-1 xl:grid-cols-4 gap-6">
            <div className="xl:col-span-2 bg-white dark:bg-[#1a1b1e] p-8 rounded-[2rem] shadow-[0_8px_30px_rgb(0,0,0,0.04)] dark:shadow-none border border-gray-100 dark:border-white/5 flex flex-col justify-center min-h-[150px]">
              <p className="text-xs font-bold text-gray-500 dark:text-gray-400 uppercase tracking-widest mb-3">
                Total de Notas (Organização)
              </p>
              <h3 className="text-4xl md:text-5xl font-black text-gray-900 dark:text-white tracking-tight">
                {totalCount}
              </h3>
              <p className="text-xs font-semibold text-gray-500 dark:text-gray-400 mt-2">
                Exibindo {invoices.length} nesta página
                {simulatedOnPage > 0 ? ` (${simulatedOnPage} simulada(s) excluída(s) do valor fiscal)` : ""}
              </p>
            </div>

            <div className="xl:col-span-2 bg-white dark:bg-[#1a1b1e] p-8 rounded-[2rem] shadow-[0_8px_30px_rgb(0,0,0,0.04)] dark:shadow-none border border-gray-100 dark:border-white/5 flex flex-col justify-center min-h-[150px]">
              <p className="text-xs font-bold text-gray-500 dark:text-gray-400 uppercase tracking-widest mb-3">
                Valor Fiscal Confirmado (Página)
              </p>
              <h3 className="text-4xl md:text-5xl font-black text-green-600 dark:text-green-400 tracking-tight">
                {hideSensitive
                  ? "R$ ****,**"
                  : `R$ ${confirmedFiscalValue.toLocaleString("pt-BR", { minimumFractionDigits: 2 })}`}
              </h3>
              <p className="text-xs font-semibold text-gray-500 dark:text-gray-400 mt-2">
                Notas com status SIMULADA não entram neste total nem no SPED.
              </p>
            </div>

            {/* Monthly Closing & SPED */}
            <div className="xl:col-span-4 bg-white dark:bg-[#1a1b1e] p-6 md:p-8 rounded-[2rem] shadow-[0_8px_30px_rgb(0,0,0,0.04)] dark:shadow-none border border-gray-100 dark:border-white/5 flex flex-col gap-4">
              <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4">
                <div>
                  <p className="text-xs font-bold text-gray-500 dark:text-gray-400 uppercase tracking-widest mb-2">
                    Fechamento Mensal &amp; EFD-Contribuições (Lucro Presumido até 2026-12)
                  </p>
                  <input
                    type="month"
                    value={reportMonth}
                    onChange={(e) => {
                      stopPolling();
                      setReportMonth(e.target.value);
                      setReportStatus("IDLE");
                      setActiveReport(null);
                      setReportError("");
                      setSpedError(null);
                    }}
                    className="px-4 py-2 rounded-full bg-gray-50 dark:bg-[#25262b] border border-gray-200 dark:border-gray-800 text-sm font-bold outline-none text-gray-900 dark:text-white"
                  />
                </div>
                <div className="flex flex-wrap gap-3 w-full sm:w-auto">
                  {reportStatus === "COMPLETED" && activeReport ? (
                    <button
                      type="button"
                      onClick={() => void handleDownloadReport()}
                      className="flex-1 sm:flex-none px-6 py-2.5 bg-indigo-600 hover:bg-indigo-700 text-white rounded-full font-bold shadow-md transition-all text-sm"
                    >
                      Baixar Relatório (PDF)
                    </button>
                  ) : (
                    <button
                      type="button"
                      onClick={() => void handleGenerateReport()}
                      disabled={reportStatus === "LOADING" || reportStatus === "PENDING"}
                      className="flex-1 sm:flex-none px-6 py-2.5 bg-blue-100 text-blue-700 dark:bg-blue-900/40 dark:text-blue-300 hover:bg-blue-200 dark:hover:bg-blue-900/60 rounded-full font-bold transition-all disabled:opacity-50 text-sm"
                    >
                      {reportStatus === "LOADING"
                        ? "Solicitando..."
                        : reportStatus === "PENDING"
                          ? "Processando na fila..."
                          : "Gerar Relatório"}
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => void handleExportSped()}
                    disabled={spedLoading}
                    className="flex-1 sm:flex-none px-6 py-2.5 bg-gray-900 dark:bg-white text-white dark:text-gray-900 hover:scale-[1.02] disabled:opacity-50 rounded-full font-bold shadow-md transition-all text-sm"
                  >
                    {spedLoading ? "Exportando SPED..." : "Exportar SPED"}
                  </button>
                </div>
              </div>

              {reportError && (
                <div className="p-3.5 rounded-2xl bg-red-50 dark:bg-red-500/10 border border-red-200 dark:border-red-500/20 text-red-700 dark:text-red-300 text-xs font-bold">
                  {reportError}
                </div>
              )}

              {spedError && (
                <div className="p-4 rounded-2xl bg-red-50 dark:bg-red-500/10 border border-red-200 dark:border-red-500/20 text-red-700 dark:text-red-300 text-sm space-y-2">
                  <div className="flex justify-between items-start gap-2">
                    <p className="font-bold">Falha na validação EFD-Contribuições (SPED): {spedError.message}</p>
                    <button
                      type="button"
                      onClick={() => setSpedError(null)}
                      className="text-xs underline shrink-0"
                    >
                      Fechar
                    </button>
                  </div>
                  {spedError.errors.length > 0 && (
                    <ul className="list-disc pl-5 space-y-1 text-xs font-medium">
                      {spedError.errors.map((err, idx) => (
                        <li key={`${err.field}-${idx}`}>
                          <span className="font-bold">{err.field}:</span> {err.reason}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              )}
            </div>
          </div>

          {/* Upload & Table */}
          <div className="grid grid-cols-1 xl:grid-cols-4 gap-6 flex-1 min-h-[500px]">
            <div className="xl:col-span-1 flex flex-col">
              <div className="bg-white dark:bg-[#1a1b1e] p-6 md:p-8 rounded-[2rem] shadow-[0_8px_30px_rgb(0,0,0,0.04)] dark:shadow-none border border-gray-100 dark:border-white/5 flex-1 flex flex-col">
                <h3 className="text-xl font-bold text-gray-900 dark:text-white mb-2">Nova Nota (PDF)</h3>
                <p className="text-xs font-medium text-gray-500 dark:text-gray-400 mb-6">
                  Envie somente arquivos PDF (.pdf, até 10 MiB e 20 páginas).
                </p>

                {uploadSuccessMsg && (
                  <div className="mb-4 p-3.5 rounded-2xl bg-green-50 dark:bg-green-900/20 border border-green-200 dark:border-green-700/40 text-green-700 dark:text-green-300 text-xs font-bold">
                    {uploadSuccessMsg}
                  </div>
                )}

                {uploadErrors.length > 0 && (
                  <div className="mb-4 p-3.5 rounded-2xl bg-red-50 dark:bg-red-500/10 border border-red-200 dark:border-red-500/20 text-red-700 dark:text-red-300 text-xs space-y-1">
                    {uploadErrors.map((msg, i) => (
                      <p key={i} className="font-semibold">
                        {msg}
                      </p>
                    ))}
                  </div>
                )}

                <form onSubmit={(e) => void handleUpload(e)} className="flex flex-col gap-5 flex-1">
                  <div>
                    <label className="block text-sm font-bold text-gray-700 dark:text-gray-300 mb-2 ml-2">
                      Vincular OS (Pendentes)
                    </label>
                    <select
                      value={selectedOsId}
                      onChange={(e) => setSelectedOsId(e.target.value)}
                      className="w-full px-4 py-3 rounded-full border border-gray-200 dark:border-gray-800 bg-gray-50 dark:bg-[#25262b] text-gray-900 dark:text-white font-medium outline-none text-sm"
                    >
                      <option value="">Sem vínculo (Avulso)</option>
                      {osList.map((os) => (
                        <option key={os.id} value={os.id}>
                          OS #{os.id} - {os.description}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div
                    className={`flex-1 border-2 border-dashed rounded-[2rem] p-6 text-center transition-all cursor-pointer relative group flex flex-col justify-center min-h-[180px] ${
                      files.length > 0
                        ? "border-blue-400 bg-blue-50/50 dark:bg-blue-900/10"
                        : "border-gray-300 dark:border-gray-700 hover:border-blue-400 hover:bg-gray-50 dark:hover:bg-[#25262b]"
                    }`}
                  >
                    <input
                      ref={fileInputRef}
                      type="file"
                      accept=".pdf,application/pdf"
                      multiple
                      onChange={handleFileChange}
                      className="absolute inset-0 w-full h-full opacity-0 cursor-pointer z-10"
                    />
                    <span
                      className={`text-sm font-bold px-3 ${
                        files.length > 0 ? "text-blue-700 dark:text-blue-300" : "text-gray-500 dark:text-gray-400"
                      }`}
                    >
                      {files.length > 0
                        ? `${files.length} PDF(s) pronto(s): ${files.map((f) => f.name).join(", ")}`
                        : "Clique ou arraste os PDFs de NFS-e aqui"}
                    </span>
                  </div>

                  <button
                    type="submit"
                    disabled={files.length === 0 || uploading}
                    className={`w-full py-3.5 rounded-full font-bold text-sm transition-all ${
                      files.length === 0 || uploading
                        ? "bg-gray-200 dark:bg-gray-800 text-gray-400 dark:text-gray-600 cursor-not-allowed"
                        : "bg-blue-600 text-white hover:bg-blue-700 hover:scale-[1.02] shadow-md"
                    }`}
                  >
                    {uploading ? "Processando PDFs..." : "Enviar PDFs"}
                  </button>
                </form>
              </div>
            </div>

            <div className="xl:col-span-3">
              <div className="bg-white dark:bg-[#1a1b1e] p-6 md:p-8 rounded-[2rem] shadow-[0_8px_30px_rgb(0,0,0,0.04)] dark:shadow-none border border-gray-100 dark:border-white/5 h-full flex flex-col">
                <div className="flex flex-wrap items-center justify-between gap-3 mb-6">
                  <h2 className="text-xl font-bold text-gray-900 dark:text-white">Histórico de Notas</h2>
                  <div className="flex items-center gap-2 text-xs font-bold">
                    <button
                      type="button"
                      disabled={offset === 0}
                      onClick={() => void loadInvoices(Math.max(0, offset - PAGE_LIMIT))}
                      className="px-4 py-2 rounded-full bg-gray-100 dark:bg-[#25262b] disabled:opacity-40"
                    >
                      Anterior
                    </button>
                    <span className="text-gray-500 dark:text-gray-400 px-2">
                      {totalCount === 0
                        ? "0 de 0"
                        : `${offset + 1}–${Math.min(offset + invoices.length, totalCount)} de ${totalCount}`}
                    </span>
                    <button
                      type="button"
                      disabled={offset + PAGE_LIMIT >= totalCount}
                      onClick={() => void loadInvoices(offset + PAGE_LIMIT)}
                      className="px-4 py-2 rounded-full bg-gray-100 dark:bg-[#25262b] disabled:opacity-40"
                    >
                      Próxima
                    </button>
                  </div>
                </div>

                <div className="flex-1 overflow-x-auto border border-gray-100 dark:border-gray-800 rounded-3xl">
                  <table className="w-full text-left min-w-[880px]">
                    <thead className="bg-gray-50 dark:bg-[#25262b]">
                      <tr>
                        <th className="p-4 text-xs font-bold text-gray-500 dark:text-gray-400 uppercase tracking-widest">Número</th>
                        <th className="p-4 text-xs font-bold text-gray-500 dark:text-gray-400 uppercase tracking-widest">Datas</th>
                        <th className="p-4 text-xs font-bold text-gray-500 dark:text-gray-400 uppercase tracking-widest">CNPJ</th>
                        <th className="p-4 text-xs font-bold text-gray-500 dark:text-gray-400 uppercase tracking-widest">Descrição</th>
                        <th className="p-4 text-xs font-bold text-gray-500 dark:text-gray-400 uppercase tracking-widest text-right">Valor</th>
                        <th className="p-4 text-xs font-bold text-gray-500 dark:text-gray-400 uppercase tracking-widest text-center">Status</th>
                        <th className="p-4 text-xs font-bold text-gray-500 dark:text-gray-400 uppercase tracking-widest text-center">Ações</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-gray-100 dark:divide-gray-800">
                      {invoices.length === 0 ? (
                        <tr>
                          <td colSpan={7} className="p-8 text-center text-gray-500 font-medium">
                            Nenhuma nota processada.
                          </td>
                        </tr>
                      ) : (
                        invoices.map((inv) => {
                          const simulated = isSimulatedInvoice(inv);
                          const statusUpper = (inv.status || "").toUpperCase();
                          const badgeClass = simulated
                            ? "bg-amber-100 text-amber-800 dark:bg-amber-900/30 dark:text-amber-300"
                            : ["PROCESSADO", "PROCESSED", "EMITIDA", "BILLED"].includes(statusUpper)
                              ? "bg-green-100 text-green-700 dark:bg-green-900/30 dark:text-green-400"
                              : "bg-red-100 text-red-700 dark:bg-red-900/30 dark:text-red-400";

                          return (
                            <tr key={inv.id} className="hover:bg-gray-50/50 dark:hover:bg-white/[0.02] transition-colors">
                              <td className="p-4 text-sm font-bold text-gray-900 dark:text-white">
                                {inv.invoice_number || `#${inv.id}`}
                              </td>
                              <td className="p-4 text-sm text-gray-500 dark:text-gray-400">
                                <div className="flex flex-col gap-0.5">
                                  <span className="font-bold text-gray-700 dark:text-gray-300">
                                    Lançamento:{" "}
                                    {inv.created_at
                                      ? `${inv.created_at.substring(8, 10)}/${inv.created_at.substring(5, 7)}/${inv.created_at.substring(0, 4)}`
                                      : "-"}
                                  </span>
                                  <span className="text-xs">
                                    Emissão:{" "}
                                    {inv.issue_date
                                      ? `${inv.issue_date.substring(8, 10)}/${inv.issue_date.substring(5, 7)}/${inv.issue_date.substring(0, 4)}`
                                      : "-"}
                                  </span>
                                </div>
                              </td>
                              <td className="p-4 text-sm font-mono text-gray-600 dark:text-gray-300">
                                {hideSensitive ? "***.***/****-**" : inv.issuer_cnpj || "-"}
                              </td>
                              <td className="p-4 text-sm text-gray-600 dark:text-gray-300 max-w-[220px] truncate">
                                {inv.description || "-"}
                              </td>
                              <td className="p-4 text-sm font-bold text-right text-gray-900 dark:text-white">
                                {hideSensitive
                                  ? "R$ ****,**"
                                  : inv.total_value !== null && inv.total_value !== undefined
                                    ? `R$ ${inv.total_value.toLocaleString("pt-BR", { minimumFractionDigits: 2 })}`
                                    : "-"}
                              </td>
                              <td className="p-4 text-center">
                                <span className={`inline-flex px-3 py-1 rounded-full text-xs font-bold ${badgeClass}`}>
                                  {simulated
                                    ? "SIMULADA"
                                    : statusUpper === "PROCESSED"
                                      ? "PROCESSADO"
                                      : statusUpper === "ERROR"
                                        ? "ERRO"
                                        : inv.status || "-"}
                                </span>
                              </td>
                              <td className="p-4 text-center">
                                <div className="flex items-center justify-center gap-1.5 flex-wrap">
                                  {inv.file_path && (
                                    <button
                                      type="button"
                                      onClick={() => void handleDownloadInvoicePdf(inv.id)}
                                      className="text-xs font-bold text-blue-600 dark:text-blue-400 hover:bg-blue-50 dark:hover:bg-blue-900/20 px-3 py-1.5 rounded-full transition-colors"
                                    >
                                      PDF
                                    </button>
                                  )}
                                  {inv.xml_file_path && (
                                    <button
                                      type="button"
                                      onClick={() => void handleDownloadInvoiceXml(inv.id)}
                                      className="text-xs font-bold text-indigo-600 dark:text-indigo-400 hover:bg-indigo-50 dark:hover:bg-indigo-900/20 px-3 py-1.5 rounded-full transition-colors"
                                    >
                                      XML
                                    </button>
                                  )}
                                  <button
                                    type="button"
                                    disabled={simulated}
                                    title={
                                      simulated
                                        ? "Notas simuladas não entram na EFD-Contribuições"
                                        : "Editar dados fiscais (EFD-Contribuições)"
                                    }
                                    onClick={() => setEditingInvoice(inv)}
                                    className={`text-xs font-bold px-3 py-1.5 rounded-full transition-colors ${
                                      simulated
                                        ? "bg-gray-100 dark:bg-[#25262b] text-gray-400 dark:text-gray-600 cursor-not-allowed"
                                        : "bg-gray-100 hover:bg-gray-200 dark:bg-[#25262b] dark:hover:bg-white/10 text-gray-800 dark:text-gray-200"
                                    }`}
                                  >
                                    Dados Fiscais
                                  </button>
                                </div>
                              </td>
                            </tr>
                          );
                        })
                      )}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          </div>
        </main>
      </div>

      {editingInvoice && (
        <InvoiceFiscalDataModal
          invoice={editingInvoice}
          onClose={() => setEditingInvoice(null)}
          onSaved={handleFiscalDataSaved}
          onUnauthorized={() => void handleLogout()}
        />
      )}
    </div>
  );
}
