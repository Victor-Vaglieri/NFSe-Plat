"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { AppSidebar } from "../../components/AppSidebar.tsx";
import {
  ApiError,
  createServiceOrder,
  downloadServiceOrderFile,
  listContracts,
  listServiceOrders,
  triggerBlobDownload,
} from "../../lib/api.ts";
import { ensureSession, isTenantAdminHint, logout } from "../../lib/auth.ts";
import { getAuthMode } from "../../lib/config.ts";
import type { ContractItem, ServiceOrderItem } from "../../lib/types.ts";
import { validateServiceOrderAttachmentFile } from "../../lib/validators.ts";

export default function ServiceOrdersPage() {
  const router = useRouter();
  const authMode = getAuthMode();

  const [sessionReady, setSessionReady] = useState(false);
  const [showFiscalSettings, setShowFiscalSettings] = useState(false);
  const [orders, setOrders] = useState<ServiceOrderItem[]>([]);
  const [contracts, setContracts] = useState<ContractItem[]>([]);
  const [error, setError] = useState("");

  const [showModal, setShowModal] = useState(false);
  const [contractId, setContractId] = useState("");
  const [description, setDescription] = useState("");
  const [value, setValue] = useState("");
  const [attachment, setAttachment] = useState<File | null>(null);
  const attachmentInputRef = useRef<HTMLInputElement | null>(null);
  const [attachmentError, setAttachmentError] = useState("");
  const [loading, setLoading] = useState(false);

  const [darkMode, setDarkMode] = useState(false);
  const [hideSensitive, setHideSensitive] = useState(false);

  const handleLogout = useCallback(async () => {
    await logout();
    router.push("/login");
  }, [router]);

  const loadData = useCallback(async () => {
    try {
      const [osData, contractData] = await Promise.all([listServiceOrders(), listContracts()]);
      setOrders(osData);
      setContracts(contractData);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        await handleLogout();
        return;
      }
      setError(err instanceof Error ? err.message : "Erro ao carregar Ordens de Serviço.");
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
      await loadData();
    };
    void bootstrap();
    return () => {
      active = false;
    };
  }, [loadData, router]);

  const contractsById = useMemo(() => {
    const map = new Map<number, ContractItem>();
    for (const c of contracts) {
      map.set(c.id, c);
    }
    return map;
  }, [contracts]);

  const activeContracts = useMemo(
    () => contracts.filter((c) => (c.status || "").toUpperCase() === "ACTIVE"),
    [contracts],
  );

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

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0] || null;
    setAttachmentError("");
    if (!file) {
      setAttachment(null);
      return;
    }
    const check = validateServiceOrderAttachmentFile(file);
    if (!check.ok) {
      setAttachment(null);
      setAttachmentError(check.error || "Arquivo inválido.");
      return;
    }
    setAttachment(file);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setAttachmentError("");

    const parsedContractId = Number.parseInt(contractId, 10);
    const parsedValue = Number.parseFloat(value);
    if (!Number.isFinite(parsedContractId)) {
      setError("Selecione um contrato ativo para vincular à OS.");
      return;
    }
    if (!Number.isFinite(parsedValue) || parsedValue < 0) {
      setError("Informe um valor válido (>= 0) para a OS.");
      return;
    }

    setLoading(true);
    try {
      await createServiceOrder({
        contract_id: parsedContractId,
        description,
        value: parsedValue,
        file: attachment,
      });
      setShowModal(false);
      setContractId("");
      setDescription("");
      setValue("");
      setAttachment(null);
      if (attachmentInputRef.current) {
        attachmentInputRef.current.value = "";
      }
      await loadData();
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        await handleLogout();
        return;
      }
      setError(err instanceof Error ? err.message : "Erro ao salvar Ordem de Serviço.");
    } finally {
      setLoading(false);
    }
  };

  const handleDownloadAttachment = async (orderId: number) => {
    setError("");
    try {
      const file = await downloadServiceOrderFile(orderId);
      triggerBlobDownload(file.blob, file.filename, false);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        await handleLogout();
        return;
      }
      setError(err instanceof Error ? err.message : "Erro ao baixar anexo da OS.");
    }
  };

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
        activePath="/service-orders"
        showFiscalSettings={showFiscalSettings}
        authMode={authMode}
      />

      <div className="flex-1 flex flex-col min-h-screen overflow-hidden relative">
        <header className="flex justify-between items-center px-6 md:px-8 py-6 sticky top-0 z-10">
          <h2 className="text-2xl font-black text-gray-900 dark:text-white tracking-tight">Faturamento (OS)</h2>
          <div className="flex items-center gap-3">
            <button
              onClick={toggleSensitive}
              className="w-11 h-11 flex items-center justify-center rounded-full bg-white dark:bg-[#1a1b1e] text-gray-600 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-[#25262b] shadow-sm transition-all border border-gray-100 dark:border-white/5"
            >
              {hideSensitive ? "🙈" : "👁️"}
            </button>
            <button
              onClick={toggleDarkMode}
              className="w-11 h-11 flex items-center justify-center rounded-full bg-white dark:bg-[#1a1b1e] text-gray-600 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-[#25262b] shadow-sm transition-all border border-gray-100 dark:border-white/5"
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

        <main className="flex-1 px-6 md:px-8 pb-8 max-w-[1920px] mx-auto w-full flex flex-col gap-6">
          {error && (
            <div className="p-4 rounded-2xl bg-red-50 dark:bg-red-500/10 border border-red-200 dark:border-red-500/20 text-red-700 dark:text-red-300 text-sm font-bold flex justify-between items-center">
              <span>{error}</span>
              <button onClick={() => setError("")} className="text-xs underline ml-4">
                Fechar
              </button>
            </div>
          )}

          <div className="flex justify-end">
            <button
              onClick={() => setShowModal(true)}
              className="px-6 py-3.5 bg-blue-600 hover:bg-blue-700 text-white rounded-full font-bold shadow-md transition-transform hover:scale-[1.02] flex items-center gap-2 text-sm"
            >
              Nova OS
            </button>
          </div>

          <div className="bg-white dark:bg-[#1a1b1e] rounded-[2.5rem] shadow-[0_8px_30px_rgb(0,0,0,0.04)] dark:shadow-none border border-gray-100 dark:border-white/5 flex-1 overflow-hidden flex flex-col p-6 md:p-8">
            <div className="overflow-x-auto flex-1 border border-gray-100 dark:border-gray-800 rounded-3xl">
              <table className="w-full text-left min-w-[820px]">
                <thead className="bg-gray-50 dark:bg-[#25262b]">
                  <tr>
                    <th className="p-4 text-xs font-bold text-gray-500 dark:text-gray-400 uppercase tracking-widest">ID</th>
                    <th className="p-4 text-xs font-bold text-gray-500 dark:text-gray-400 uppercase tracking-widest">Contrato</th>
                    <th className="p-4 text-xs font-bold text-gray-500 dark:text-gray-400 uppercase tracking-widest">Serviço</th>
                    <th className="p-4 text-xs font-bold text-gray-500 dark:text-gray-400 uppercase tracking-widest">Execução</th>
                    <th className="p-4 text-xs font-bold text-gray-500 dark:text-gray-400 uppercase tracking-widest text-right">Valor</th>
                    <th className="p-4 text-xs font-bold text-gray-500 dark:text-gray-400 uppercase tracking-widest text-center">Status</th>
                    <th className="p-4 text-xs font-bold text-gray-500 dark:text-gray-400 uppercase tracking-widest text-center">Anexo</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-100 dark:divide-gray-800">
                  {orders.length === 0 ? (
                    <tr>
                      <td colSpan={7} className="p-8 text-center text-gray-500 font-medium">
                        Nenhuma OS cadastrada.
                      </td>
                    </tr>
                  ) : (
                    orders.map((o) => {
                      const contract = contractsById.get(o.contract_id);
                      const statusUpper = (o.status || "").toUpperCase();
                      return (
                        <tr key={o.id} className="hover:bg-gray-50/50 dark:hover:bg-white/[0.02] transition-colors">
                          <td className="p-4 text-sm font-bold text-gray-900 dark:text-white">{o.id}</td>
                          <td className="p-4 text-sm font-bold text-gray-900 dark:text-white">
                            <div className="flex flex-col gap-0.5">
                              <span>{contract ? contract.client_name : `Contrato #${o.contract_id}`}</span>
                              {contract && (
                                <span className="font-mono text-xs text-gray-500 dark:text-gray-400 font-normal">
                                  {hideSensitive ? "***.***/****-**" : contract.client_cnpj}
                                </span>
                              )}
                            </div>
                          </td>
                          <td className="p-4 text-sm text-gray-600 dark:text-gray-300 max-w-[240px] truncate">
                            {o.description}
                          </td>
                          <td className="p-4 text-sm text-gray-600 dark:text-gray-300">
                            {o.execution_date
                              ? `${o.execution_date.substring(8, 10)}/${o.execution_date.substring(5, 7)}/${o.execution_date.substring(0, 4)}`
                              : "-"}
                          </td>
                          <td className="p-4 text-right font-bold text-gray-900 dark:text-white">
                            {hideSensitive
                              ? "R$ ****,**"
                              : `R$ ${(o.value ?? 0).toLocaleString("pt-BR", { minimumFractionDigits: 2 })}`}
                          </td>
                          <td className="p-4 text-center">
                            <span
                              className={`inline-flex px-3 py-1 rounded-full text-xs font-bold ${
                                statusUpper === "BILLED"
                                  ? "bg-green-100 text-green-700 dark:bg-green-900/30 dark:text-green-400"
                                  : "bg-yellow-100 text-yellow-700 dark:bg-yellow-900/30 dark:text-yellow-400"
                              }`}
                            >
                              {statusUpper === "BILLED" ? "FATURADA" : statusUpper === "PENDING" ? "PENDENTE" : o.status}
                            </span>
                          </td>
                          <td className="p-4 text-center">
                            {o.file_path ? (
                              <button
                                type="button"
                                onClick={() => void handleDownloadAttachment(o.id)}
                                className="inline-flex items-center text-xs font-bold text-blue-600 dark:text-blue-400 hover:bg-blue-50 dark:hover:bg-blue-900/20 px-3 py-1.5 rounded-full transition-colors"
                              >
                                Baixar Anexo
                              </button>
                            ) : (
                              <span className="text-xs text-gray-400">—</span>
                            )}
                          </td>
                        </tr>
                      );
                    })
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </main>

        {showModal && (
          <div className="fixed inset-0 bg-black/40 dark:bg-black/60 backdrop-blur-sm flex items-center justify-center z-50 p-4">
            <div className="bg-white dark:bg-[#1a1b1e] rounded-[2.5rem] w-full max-w-md p-8 shadow-2xl border border-gray-100 dark:border-white/10">
              <h3 className="text-xl font-black mb-6 text-gray-900 dark:text-white">Nova Ordem de Serviço</h3>
              <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4">
                <div>
                  <label className="block text-sm font-bold mb-1.5 ml-2 text-gray-700 dark:text-gray-300">
                    Contrato Vinculado *
                  </label>
                  <select
                    required
                    value={contractId}
                    onChange={(e) => setContractId(e.target.value)}
                    className="w-full px-5 py-3 rounded-full border border-gray-200 dark:border-gray-800 text-gray-900 bg-gray-50 dark:bg-[#25262b] dark:text-white outline-none font-medium text-sm"
                  >
                    <option value="">Selecione um contrato ativo</option>
                    {activeContracts.map((c) => (
                      <option key={c.id} value={c.id}>
                        #{c.id} — {c.client_name} ({c.client_cnpj})
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="block text-sm font-bold mb-1.5 ml-2 text-gray-700 dark:text-gray-300">
                    Descrição do Serviço *
                  </label>
                  <input
                    type="text"
                    required
                    value={description}
                    onChange={(e) => setDescription(e.target.value)}
                    className="w-full px-5 py-3 rounded-full border border-gray-200 dark:border-gray-800 text-gray-900 bg-gray-50 dark:bg-[#25262b] dark:text-white outline-none font-medium text-sm"
                  />
                </div>

                <div>
                  <label className="block text-sm font-bold mb-1.5 ml-2 text-gray-700 dark:text-gray-300">
                    Valor (R$) *
                  </label>
                  <input
                    type="number"
                    required
                    step="0.01"
                    min="0"
                    value={value}
                    onChange={(e) => setValue(e.target.value)}
                    className="w-full px-5 py-3 rounded-full border border-gray-200 dark:border-gray-800 text-gray-900 bg-gray-50 dark:bg-[#25262b] dark:text-white outline-none font-medium text-sm"
                  />
                </div>

                <div>
                  <label className="block text-sm font-bold mb-1.5 ml-2 text-gray-700 dark:text-gray-300">
                    Anexo (Opcional — PDF, PNG ou JPG até 10 MiB)
                  </label>
                  <input
                    ref={attachmentInputRef}
                    type="file"
                    accept=".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg"
                    onChange={handleFileChange}
                    className="w-full text-xs text-gray-600 dark:text-gray-300 file:mr-3 file:py-2 file:px-4 file:rounded-full file:border-0 file:text-xs file:font-bold file:bg-blue-50 file:text-blue-700 dark:file:bg-blue-900/30 dark:file:text-blue-300"
                  />
                  {attachmentError && (
                    <p className="text-xs text-red-600 dark:text-red-400 mt-1 font-semibold">{attachmentError}</p>
                  )}
                </div>

                <div className="flex justify-end gap-3 mt-6">
                  <button
                    type="button"
                    onClick={() => setShowModal(false)}
                    className="px-6 py-2.5 rounded-full text-gray-600 hover:bg-gray-100 dark:text-gray-300 dark:hover:bg-[#25262b] font-bold transition-colors text-sm"
                  >
                    Cancelar
                  </button>
                  <button
                    type="submit"
                    disabled={loading}
                    className="px-6 py-2.5 rounded-full bg-blue-600 text-white font-bold hover:bg-blue-700 disabled:opacity-50 shadow-md text-sm"
                  >
                    {loading ? "Salvando..." : "Salvar OS"}
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
