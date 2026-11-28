"use client";

import Link from "next/link";
import type { AuthMode } from "../lib/types.ts";

interface AppSidebarProps {
  activePath: "/dashboard" | "/contracts" | "/service-orders" | "/fiscal-settings";
  showFiscalSettings: boolean;
  authMode: AuthMode;
}

const BASE_ITEMS = [
  { href: "/dashboard" as const, label: "Dashboard" },
  { href: "/contracts" as const, label: "Contratos" },
  { href: "/service-orders" as const, label: "Faturamento (OS)" },
];

export function AppSidebar({ activePath, showFiscalSettings, authMode }: AppSidebarProps) {
  const navItems = showFiscalSettings
    ? [...BASE_ITEMS, { href: "/fiscal-settings" as const, label: "Configurações Fiscais" }]
    : BASE_ITEMS;

  return (
    <>
      <aside className="w-72 bg-white dark:bg-[#1a1b1e] m-4 rounded-[2rem] hidden lg:flex flex-col shadow-[0_8px_30px_rgb(0,0,0,0.04)] dark:shadow-none border border-gray-100 dark:border-white/5 relative z-20">
        <div className="p-8 pb-4">
          <div className="flex items-center gap-3 mb-4">
            <div className="w-10 h-10 bg-blue-600 rounded-2xl flex items-center justify-center shadow-lg shadow-blue-500/30">
              <svg className="w-5 h-5 text-white" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2.5} d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
              </svg>
            </div>
            <h1 className="text-xl font-black tracking-tight text-gray-900 dark:text-white">
              VeVOn<span className="text-blue-600 dark:text-blue-400 font-medium"> NFSe</span>
            </h1>
          </div>
          <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-[11px] font-bold bg-gray-100 dark:bg-[#25262b] text-gray-600 dark:text-gray-300">
            {authMode === "cookie" ? "Modo Cookie + CSRF (Python)" : "Modo Bearer em Memória (Java)"}
          </span>
        </div>

        <nav className="flex-1 px-4 space-y-2 mt-2">
          {navItems.map((item) => {
            const isActive = activePath === item.href;
            return (
              <Link
                key={item.href}
                href={item.href}
                className={`flex items-center gap-3 px-5 py-3.5 rounded-full font-bold transition-all text-sm ${
                  isActive
                    ? "bg-blue-50 dark:bg-blue-500/10 text-blue-700 dark:text-blue-300"
                    : "text-gray-600 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-[#25262b] hover:text-gray-900 dark:hover:text-white"
                }`}
              >
                {item.label}
              </Link>
            );
          })}
        </nav>
      </aside>

      {/* Mobile horizontal nav bar */}
      <nav className="lg:hidden fixed bottom-3 left-3 right-3 z-30 bg-white/95 dark:bg-[#1a1b1e]/95 backdrop-blur-md border border-gray-200 dark:border-white/10 rounded-full px-3 py-2 flex items-center justify-around shadow-lg">
        {navItems.map((item) => {
          const isActive = activePath === item.href;
          return (
            <Link
              key={item.href}
              href={item.href}
              className={`px-3 py-1.5 rounded-full text-xs font-bold transition-colors ${
                isActive
                  ? "bg-blue-600 text-white"
                  : "text-gray-600 dark:text-gray-300 hover:bg-gray-100 dark:hover:bg-[#25262b]"
              }`}
            >
              {item.label}
            </Link>
          );
        })}
      </nav>
    </>
  );
}
