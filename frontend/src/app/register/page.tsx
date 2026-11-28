"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { ApiError, registerAccount } from "../../lib/api.ts";
import { getAuthMode, getCapabilities } from "../../lib/config.ts";
import { validateCnpj } from "../../lib/validators.ts";

export default function RegisterPage() {
  const router = useRouter();
  const authMode = getAuthMode();
  const { canRegister } = getCapabilities(authMode);

  const [enrollmentMode, setEnrollmentMode] = useState<"org" | "invite">("org");
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [tenantName, setTenantName] = useState("");
  const [tenantCnpj, setTenantCnpj] = useState("");
  const [inviteToken, setInviteToken] = useState("");
  const [error, setError] = useState("");
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [submitting, setSubmitting] = useState(false);
  const [showPassword, setShowPassword] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setFieldErrors({});

    const nextFieldErrors: Record<string, string> = {};
    if (!fullName.trim()) {
      nextFieldErrors.full_name = "Nome completo é obrigatório.";
    }
    if (password.length < 8) {
      nextFieldErrors.password = "A senha deve conter pelo menos 8 caracteres.";
    }

    if (enrollmentMode === "org") {
      if (!tenantName.trim()) {
        nextFieldErrors.tenant_name = "Nome da organização é obrigatório.";
      }
      if (!validateCnpj(tenantCnpj)) {
        nextFieldErrors.tenant_cnpj = "Informe um CNPJ válido com 14 dígitos.";
      }
    } else if (!inviteToken.trim()) {
      nextFieldErrors.invite_token = "Informe o token de convite emitido pelo administrador.";
    }

    if (Object.keys(nextFieldErrors).length > 0) {
      setFieldErrors(nextFieldErrors);
      setError("Corrija os campos destacados para concluir o cadastro.");
      return;
    }

    setSubmitting(true);
    try {
      await registerAccount(
        enrollmentMode === "org"
          ? {
              full_name: fullName.trim(),
              email: email.trim(),
              password,
              tenant_name: tenantName.trim(),
              tenant_cnpj: validateCnpj(tenantCnpj) || tenantCnpj.trim(),
            }
          : {
              full_name: fullName.trim(),
              email: email.trim(),
              password,
              invite_token: inviteToken.trim(),
            },
      );
      router.push("/login");
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message);
        if (Object.keys(err.fieldErrors).length > 0) {
          setFieldErrors(err.fieldErrors);
        }
      } else {
        setError("Erro na conexão com o servidor.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#f4f7fb] dark:bg-[#1a1b1e] flex items-center justify-center transition-colors duration-300 relative overflow-hidden px-4 py-8 font-sans">
      <div className="absolute top-[-15%] right-[-10%] w-[50%] h-[50%] rounded-full bg-blue-400/20 dark:bg-blue-500/10 blur-[100px] pointer-events-none" />
      <div className="absolute bottom-[-15%] left-[-10%] w-[40%] h-[40%] rounded-full bg-indigo-400/20 dark:bg-indigo-500/10 blur-[100px] pointer-events-none" />

      <div className="bg-white dark:bg-[#25262b] p-8 md:p-10 rounded-[2.5rem] shadow-[0_8px_30px_rgb(0,0,0,0.04)] dark:shadow-none w-full max-w-md relative z-10 border border-gray-100 dark:border-white/5">
        <div className="text-center mb-6 flex flex-col items-center">
          <div className="w-14 h-14 bg-blue-600 rounded-3xl flex items-center justify-center shadow-lg shadow-blue-500/30 mb-4">
            <svg className="w-8 h-8 text-white" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2.5} d="M18 9v3m0 0v3m0-3h3m-3 0h-3m-2-5a4 4 0 11-8 0 4 4 0 018 0zM3 20a6 6 0 0112 0v1H3v-1z" />
            </svg>
          </div>
          <h1 className="text-2xl font-black tracking-tight text-gray-900 dark:text-white">
            Criar <span className="text-blue-600 dark:text-blue-400 font-medium">Conta</span>
          </h1>
          <p className="text-gray-500 dark:text-gray-400 mt-1 text-sm font-semibold">
            Onboarding multi-tenant seguro
          </p>
        </div>

        {!canRegister ? (
          <div className="space-y-5 text-center">
            <div className="bg-amber-50 dark:bg-amber-900/20 text-amber-800 dark:text-amber-200 p-5 rounded-2xl text-sm font-semibold border border-amber-200 dark:border-amber-700/40">
              Cadastro self-service indisponível no backend Java (modo Bearer). Solicite criação de usuário ao administrador ou utilize o backend Python (modo Cookie).
            </div>
            <button
              type="button"
              onClick={() => router.push("/login")}
              className="w-full py-3.5 bg-gray-900 dark:bg-white text-white dark:text-gray-900 rounded-full font-bold text-sm hover:scale-[1.02] transition-transform shadow-md"
            >
              Voltar para Login
            </button>
          </div>
        ) : (
          <>
            <div className="grid grid-cols-2 gap-2 p-1 rounded-full bg-gray-100 dark:bg-[#1a1b1e] mb-6">
              <button
                type="button"
                onClick={() => {
                  setEnrollmentMode("org");
                  setError("");
                  setFieldErrors({});
                }}
                className={`py-2 rounded-full text-xs font-bold transition-all ${
                  enrollmentMode === "org"
                    ? "bg-white dark:bg-[#25262b] text-blue-600 dark:text-blue-400 shadow-sm"
                    : "text-gray-500 dark:text-gray-400"
                }`}
              >
                Nova Organização
              </button>
              <button
                type="button"
                onClick={() => {
                  setEnrollmentMode("invite");
                  setError("");
                  setFieldErrors({});
                }}
                className={`py-2 rounded-full text-xs font-bold transition-all ${
                  enrollmentMode === "invite"
                    ? "bg-white dark:bg-[#25262b] text-blue-600 dark:text-blue-400 shadow-sm"
                    : "text-gray-500 dark:text-gray-400"
                }`}
              >
                Tenho Convite
              </button>
            </div>

            {error && (
              <div className="bg-red-50 dark:bg-red-500/10 text-red-600 dark:text-red-400 p-4 rounded-2xl mb-5 text-sm font-bold text-center border border-red-100 dark:border-red-500/20">
                {error}
              </div>
            )}

            <form onSubmit={handleSubmit} className="space-y-4">
              <div>
                <label className="block text-sm font-bold text-gray-700 dark:text-gray-300 mb-1.5 ml-2">
                  Nome Completo
                </label>
                <input
                  type="text"
                  required
                  className="w-full px-5 py-3 bg-gray-50 dark:bg-[#1a1b1e] border border-gray-200 dark:border-gray-800 rounded-full focus:outline-none focus:ring-4 focus:ring-blue-500/20 focus:border-blue-500 text-gray-900 dark:text-white font-medium text-sm"
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="Maria Silva"
                />
                {fieldErrors.full_name && (
                  <p className="text-xs text-red-600 dark:text-red-400 mt-1 ml-2 font-semibold">{fieldErrors.full_name}</p>
                )}
              </div>

              <div>
                <label className="block text-sm font-bold text-gray-700 dark:text-gray-300 mb-1.5 ml-2">
                  E-mail
                </label>
                <input
                  type="email"
                  required
                  className="w-full px-5 py-3 bg-gray-50 dark:bg-[#1a1b1e] border border-gray-200 dark:border-gray-800 rounded-full focus:outline-none focus:ring-4 focus:ring-blue-500/20 focus:border-blue-500 text-gray-900 dark:text-white font-medium text-sm"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="seu@email.com"
                />
                {fieldErrors.email && (
                  <p className="text-xs text-red-600 dark:text-red-400 mt-1 ml-2 font-semibold">{fieldErrors.email}</p>
                )}
              </div>

              <div>
                <label className="block text-sm font-bold text-gray-700 dark:text-gray-300 mb-1.5 ml-2">
                  Senha (mín. 8 caracteres)
                </label>
                <div className="relative">
                  <input
                    type={showPassword ? "text" : "password"}
                    required
                    minLength={8}
                    className="w-full px-5 py-3 bg-gray-50 dark:bg-[#1a1b1e] border border-gray-200 dark:border-gray-800 rounded-full focus:outline-none focus:ring-4 focus:ring-blue-500/20 focus:border-blue-500 text-gray-900 dark:text-white font-medium pr-14 text-sm"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="********"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword(!showPassword)}
                    className="absolute right-4 top-1/2 -translate-y-1/2 text-gray-400 hover:text-gray-600 dark:hover:text-gray-200 p-2 rounded-full"
                    tabIndex={-1}
                  >
                    {showPassword ? "Ocultar" : "Ver"}
                  </button>
                </div>
                {fieldErrors.password && (
                  <p className="text-xs text-red-600 dark:text-red-400 mt-1 ml-2 font-semibold">{fieldErrors.password}</p>
                )}
              </div>

              {enrollmentMode === "org" ? (
                <>
                  <div>
                    <label className="block text-sm font-bold text-gray-700 dark:text-gray-300 mb-1.5 ml-2">
                      Razão Social / Nome da Organização
                    </label>
                    <input
                      type="text"
                      required
                      className="w-full px-5 py-3 bg-gray-50 dark:bg-[#1a1b1e] border border-gray-200 dark:border-gray-800 rounded-full focus:outline-none focus:ring-4 focus:ring-blue-500/20 focus:border-blue-500 text-gray-900 dark:text-white font-medium text-sm"
                      value={tenantName}
                      onChange={(e) => setTenantName(e.target.value)}
                      placeholder="Empresa Exemplo Ltda"
                    />
                    {fieldErrors.tenant_name && (
                      <p className="text-xs text-red-600 dark:text-red-400 mt-1 ml-2 font-semibold">{fieldErrors.tenant_name}</p>
                    )}
                  </div>
                  <div>
                    <label className="block text-sm font-bold text-gray-700 dark:text-gray-300 mb-1.5 ml-2">
                      CNPJ da Organização
                    </label>
                    <input
                      type="text"
                      required
                      className="w-full px-5 py-3 bg-gray-50 dark:bg-[#1a1b1e] border border-gray-200 dark:border-gray-800 rounded-full focus:outline-none focus:ring-4 focus:ring-blue-500/20 focus:border-blue-500 text-gray-900 dark:text-white font-medium text-sm"
                      value={tenantCnpj}
                      onChange={(e) => setTenantCnpj(e.target.value)}
                      placeholder="00.000.000/0001-00"
                    />
                    {fieldErrors.tenant_cnpj && (
                      <p className="text-xs text-red-600 dark:text-red-400 mt-1 ml-2 font-semibold">{fieldErrors.tenant_cnpj}</p>
                    )}
                  </div>
                </>
              ) : (
                <div>
                  <label className="block text-sm font-bold text-gray-700 dark:text-gray-300 mb-1.5 ml-2">
                    Token de Convite
                  </label>
                  <input
                    type="text"
                    required
                    className="w-full px-5 py-3 bg-gray-50 dark:bg-[#1a1b1e] border border-gray-200 dark:border-gray-800 rounded-full focus:outline-none focus:ring-4 focus:ring-blue-500/20 focus:border-blue-500 text-gray-900 dark:text-white font-medium text-sm"
                    value={inviteToken}
                    onChange={(e) => setInviteToken(e.target.value)}
                    placeholder="Cole o token recebido do TENANT_ADMIN"
                  />
                  {fieldErrors.invite_token && (
                    <p className="text-xs text-red-600 dark:text-red-400 mt-1 ml-2 font-semibold">{fieldErrors.invite_token}</p>
                  )}
                </div>
              )}

              <button
                type="submit"
                disabled={submitting}
                className="w-full py-3.5 mt-4 bg-gray-900 dark:bg-white text-white dark:text-gray-900 rounded-full font-bold text-sm hover:scale-[1.02] disabled:opacity-50 transition-transform shadow-md"
              >
                {submitting ? "Cadastrando..." : "Finalizar Cadastro"}
              </button>
            </form>

            <p className="text-center mt-6 text-sm font-semibold text-gray-500 dark:text-gray-400">
              Já tem uma conta?{" "}
              <button onClick={() => router.push("/login")} className="text-blue-600 dark:text-blue-400 hover:underline">
                Faça login
              </button>
            </p>
          </>
        )}
      </div>
    </div>
  );
}
