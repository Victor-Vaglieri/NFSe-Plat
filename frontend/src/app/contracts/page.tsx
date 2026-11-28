"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { AppSidebar } from "../../components/AppSidebar.tsx";
import { ApiError, createContract, listContracts, updateContractStatus } from "../../lib/api.ts";
import { ensureSession, isTenantAdminHint, logout } from "../../lib/auth.ts";
import { getAuthMode, getCapabilities } from "../../lib/config.ts";
import type { ContractItem } from "../../lib/types.ts";

function getTodayDateString(): string {
  const now = new Date();
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

export default function ContractsPage() {
  const router = useRouter();
  const authMode = getAuthMode();
  const { canToggleContractStatus } = getCapabilities(authMode);

  const [sessionReady, setSessionReady] = useState(false);
  const [showFiscalSettings, setShowFiscalSettings] = useState(false);
  const [contracts, setContracts] = useState<ContractItem[]>([]);
  const [error, setError] = useState("");

  const [showModal, setShowModal] = useState(false);
  const [clientName, setClientName] = useState("");
  const [clientCnpj, setClientCnpj] = useState("");
  const [totalValue, setTotalValue] = useState("");
  const [startDate, setStartDate] = useState(getTodayDateString);
  const [loading, setLoading] = useState(false);

  const [darkMode, setDarkMode] = useState(false);
  const [hideSensitive, setHideSensitive] = useState(false);

  const handleLogout = useCallback(async () => {
    await logout();
    router.push("/login");
  }, [router]);

  const loadContracts = useCallback(async () => {
    try {
      const data = await listContracts();
      setContracts(data);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        await handleLogout();
        return;
      }
      setError(err instanceof Error ? err.message : "Erro ao carregar contratos.");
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
      await loadContracts();
    };
    void bootstrap();
    return () => {
      active = false;
    };
  }, [loadContracts, router]);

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

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      await createContract({
        client_name: clientName,
        client_cnpj: clientCnpj,
        total_value: totalValue ? Number.parseFloat(totalValue) : null,
        start_date: startDate,
      });
      setShowModal(false);
      setClientName("");
      setClientCnpj("");
      setTotalValue("");
      setStartDate(getTodayDateString());
      await loadContracts();
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        await handleLogout();
        return;
      }
      setError(err instanceof Error ? err.message : "Erro ao salvar contrato.");
    } finally {
      setLoading(false);
    }
  };

  const handleToggleStatus = async (id: number, currentStatus: string) => {
    if (!canToggleContractStatus) return;
    setError("");
    const newStatus = currentStatus === "ACTIVE" ? "INACTIVE" : "ACTIVE";
    try {
      await updateContractStatus(id, newStatus);
      await loadContracts();
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        await handleLogout();
        return;
      }
      setError(err instanceof Error ? err.message : "Erro ao atualizar status do contrato.");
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
        activePath="/contracts"
        showFiscalSettings={showFiscalSettings}
        authMode={authMode}
      />

      <div className="flex-1 flex flex-col min-h-screen overflow-hidden relative">
        <header className="flex justify-between items-center px-6 md:px-8 py-6 sticky top-0 z-10">
          <h2 className="text-2xl font-black text-gray-900 dark:text-white tracking-tight">Gestão de Contratos</h2>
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
              Novo Contrato
            </button>
          </div>

          <div className="bg-white dark:bg-[#1a1b1e] rounded-[2.5rem] shadow-[0_8px_30px_rgb(0,0,0,0.04)] dark:shadow-none border border-gray-100 dark:border-white/5 flex-1 overflow-hidden flex flex-col p-6 md:p-8">
            <div className="overflow-x-auto flex-1 border border-gray-100 dark:border-gray-800 rounded-3xl">
              <table className="w-full text-left min-w-[780px]">
                <thead className="bg-gray-50 dark:bg-[#25262b]">
                  <tr>
                    <th className="p-4 text-xs font-bold text-gray-500 dark:text-gray-400 uppercase tracking-widest">ID</th>
                    <th className="p-4 text-xs font-bold text-gray-500 dark:text-gray-400 uppercase tracking-widest">Cliente</th>
                    <th className="p-4 text-xs font-bold text-gray-500 dark:text-gray-400 uppercase tracking-widest">CNPJ</th>
                    <th className="p-4 text-xs font-bold text-gray-500 dark:text-gray-400 uppercase tracking-widest">Data Início</th>
                    <th className="p-4 text-xs font-bold text-gray-500 dark:text-gray-400 uppercase tracking-widest text-right">Valor Total</th>
                    <th className="p-4 text-xs font-bold text-gray-500 dark:text-gray-400 uppercase tracking-widest text-center">Status</th>
                    {canToggleContractStatus && (
                      <th className="p-4 text-xs font-bold text-gray-500 dark:text-gray-400 uppercase tracking-widest text-center">Ações</th>
                    )}
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-100 dark:divide-gray-800">
                  {contracts.length === 0 ? (
                    <tr>
                      <td colSpan={canToggleContractStatus ? 7 : 6} className="p-8 text-center text-gray-500 font-medium">
                        Nenhum contrato cadastrado.
                      </td>
                    </tr>
                  ) : (
                    contracts.map((c) => (
                      <tr key={c.id} className="hover:bg-gray-50/50 dark:hover:bg-white/[0.02] transition-colors">
                        <td className="p-4 text-sm font-bold text-gray-900 dark:text-white">{c.id}</td>
                        <td className="p-4 text-sm font-bold text-gray-900 dark:text-white">{c.client_name}</td>
                        <td className="p-4 text-sm font-mono text-gray-600 dark:text-gray-300">
                          {hideSensitive ? "***.***/****-**" : c.client_cnpj}
                        </td>
                        <td className="p-4 text-sm text-gray-600 dark:text-gray-300">
                          {c.start_date
                            ? `${c.start_date.substring(8, 10)}/${c.start_date.substring(5, 7)}/${c.start_date.substring(0, 4)}`
                            : "-"}
                        </td>
                        <td className="p-4 text-right font-bold text-gray-900 dark:text-white">
                          {hideSensitive
                            ? "R$ ****,**"
                            : c.total_value !== null && c.total_value !== undefined
                              ? `R$ ${c.total_value.toLocaleString("pt-BR", { minimumFractionDigits: 2 })}`
                              : "-"}
                        </td>
                        <td className="p-4 text-center">
                          <span
                            className={`inline-flex px-3 py-1 rounded-full text-xs font-bold ${
                              c.status === "ACTIVE"
                                ? "bg-green-100 text-green-700 dark:bg-green-900/30 dark:text-green-400"
                                : "bg-gray-100 text-gray-700 dark:bg-[#25262b] dark:text-gray-400"
                            }`}
                          >
                            {c.status === "ACTIVE" ? "ATIVO" : c.status === "INACTIVE" ? "INATIVO" : c.status}
                          </span>
                        </td>
                        {canToggleContractStatus && (
                          <td className="p-4 text-center">
                            <button
                              type="button"
                              onClick={() => void handleToggleStatus(c.id, c.status)}
                              className="inline-flex items-center text-xs font-bold bg-gray-100 hover:bg-gray-200 dark:bg-[#25262b] dark:hover:bg-white/10 text-gray-800 dark:text-gray-200 px-4 py-2 rounded-full transition-colors"
                            >
                              {c.status === "ACTIVE" ? "Desativar" : "Ativar"}
                            </button>
                          </td>
                        )}
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </main>

        {showModal && (
          <div className="fixed inset-0 bg-black/40 dark:bg-black/60 backdrop-blur-sm flex items-center justify-center z-50 p-4">
            <div className="bg-white dark:bg-[#1a1b1e] rounded-[2.5rem] w-full max-w-md p-8 shadow-2xl border border-gray-100 dark:border-white/10">
              <h3 className="text-xl font-black mb-6 text-gray-900 dark:text-white">Novo Contrato</h3>
              <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4">
                <div>
                  <label className="block text-sm font-bold mb-1.5 ml-2 text-gray-700 dark:text-gray-300">
                    Nome do Cliente
                  </label>
                  <input
                    type="text"
                    required
                    value={clientName}
                    onChange={(e) => setClientName(e.target.value)}
                    className="w-full px-5 py-3 rounded-full border border-gray-200 dark:border-gray-800 text-gray-900 bg-gray-50 dark:bg-[#25262b] dark:text-white outline-none font-medium text-sm"
                  />
                </div>
                <div>
                  <label className="block text-sm font-bold mb-1.5 ml-2 text-gray-700 dark:text-gray-300">CNPJ</label>
                  <input
                    type="text"
                    required
                    value={clientCnpj}
                    onChange={(e) => setClientCnpj(e.target.value)}
                    className="w-full px-5 py-3 rounded-full border border-gray-200 dark:border-gray-800 text-gray-900 bg-gray-50 dark:bg-[#25262b] dark:text-white outline-none font-medium text-sm"
                  />
                </div>
                <div>
                  <label className="block text-sm font-bold mb-1.5 ml-2 text-gray-700 dark:text-gray-300">
                    Data de Início
                  </label>
                  <input
                    type="date"
                    required
                    value={startDate}
                    onChange={(e) => setStartDate(e.target.value)}
                    className="w-full px-5 py-3 rounded-full border border-gray-200 dark:border-gray-800 text-gray-900 bg-gray-50 dark:bg-[#25262b] dark:text-white outline-none font-medium text-sm"
                  />
                </div>
                <div>
                  <label className="block text-sm font-bold mb-1.5 ml-2 text-gray-700 dark:text-gray-300">
                    Valor Total (Opcional)
                  </label>
                  <input
                    type="number"
                    step="0.01"
                    min="0"
                    value={totalValue}
                    onChange={(e) => setTotalValue(e.target.value)}
                    className="w-full px-5 py-3 rounded-full border border-gray-200 dark:border-gray-800 text-gray-900 bg-gray-50 dark:bg-[#25262b] dark:text-white outline-none font-medium text-sm"
                  />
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
                    {loading ? "Salvando..." : "Salvar Contrato"}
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
