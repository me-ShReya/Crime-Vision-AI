import { useCallback, useEffect, useState } from "react";
import { NavLink, Outlet, useNavigate, useParams } from "react-router-dom";
import { PanelLeft, ShieldCheck } from "lucide-react";
import { api } from "../api/client";
import type { CaseSummary } from "../api/types";
import { roleLabel } from "../api/types";
import { useAuth } from "../auth";
import {
  hideCaseFromHistory,
  readHistoryMap,
  type CaseHistoryMeta,
} from "../utils/caseHistory";
import SidebarHistory from "./SidebarHistory";

export interface LayoutOutletContext {
  cases: CaseSummary[];
  historyMeta: Record<string, CaseHistoryMeta>;
  refreshCases: () => Promise<CaseSummary[]>;
  syncHistoryMeta: () => void;
}

export default function Layout() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const { caseId } = useParams();
  const activeCaseId = caseId ? Number(caseId) : null;

  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [cases, setCases] = useState<CaseSummary[]>([]);
  const [loadingCases, setLoadingCases] = useState(true);
  const [historyMeta, setHistoryMeta] = useState<
    Record<string, CaseHistoryMeta>
  >(() => readHistoryMap());

  const syncHistoryMeta = useCallback(() => {
    setHistoryMeta(readHistoryMap());
  }, []);

  const refreshCases = useCallback(async () => {
    try {
      const list = await api.listCases();
      setCases(list);
      return list;
    } finally {
      setLoadingCases(false);
    }
  }, []);

  useEffect(() => {
    void refreshCases();
  }, [refreshCases]);

  const handleNewCase = () => {
    navigate("/cases?new=1");
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  const handleSelectCase = (id: number) => {
    navigate(`/cases/${id}`);
  };

  const handleRenameCase = async (id: number, newTitle: string) => {
    const updated = await api.updateCase(id, { title: newTitle });
    setCases((prev) => prev.map((c) => (c.id === id ? updated : c)));
  };

  const handleDeleteCase = (id: number) => {
    const nextMap = hideCaseFromHistory(id);
    setHistoryMeta(nextMap);
    if (activeCaseId === id) {
      navigate("/cases");
    }
  };

  return (
    <div className="flex min-h-screen flex-col">
      <header className="sticky top-0 z-30 border-b border-slate-400/15 bg-[#090D16]/90 backdrop-blur-xl">
        <div className="flex items-center justify-between gap-4 px-4 py-2.5 sm:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setSidebarOpen((v) => !v)}
              title={sidebarOpen ? "Collapse Case History" : "Open Case History"}
              className="rounded-lg border border-slate-400/15 bg-slate-800/60 p-1.5 text-slate-300 transition hover:border-cyan-400/45 hover:text-cyan-300"
            >
              <PanelLeft className="h-4 w-4" />
            </button>

            <NavLink to="/cases" className="flex items-center gap-2.5">
              <span className="grid h-8 w-8 place-items-center rounded-lg border border-cyan-400/45 bg-cyan-500/15 text-cyan-300 shadow-[0_0_15px_rgba(6,182,212,0.2)]">
                ◈
              </span>
              <span>
                <span className="block text-[13.5px] font-bold tracking-tight text-slate-100">
                  Crime Vision AI
                </span>
                <span className="block font-mono text-[10px] uppercase tracking-wider text-cyan-400/80">
                  Forensic Command Center
                </span>
              </span>
            </NavLink>

            <nav className="ml-4 hidden items-center gap-1 sm:flex">
              <NavLink
                to="/cases"
                className={({ isActive }) =>
                  `rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                    isActive
                      ? "border border-cyan-400/30 bg-cyan-500/10 text-cyan-200"
                      : "text-slate-400 hover:text-slate-200"
                  }`
                }
              >
                Command Center
              </NavLink>
            </nav>
          </div>

          <div className="flex items-center gap-3">
            <span className="hidden items-center gap-1.5 rounded-full border border-emerald-400/30 bg-emerald-500/10 px-2.5 py-0.5 font-mono text-[10px] text-emerald-300 md:inline-flex">
              <ShieldCheck className="h-3 w-3" />
              OFFLINE VAULT
            </span>
            <div className="hidden text-right sm:block">
              <p className="text-xs font-medium leading-tight text-slate-200">
                {user?.name}
              </p>
              <p className="font-mono text-[10px] uppercase tracking-wider text-cyan-400/80">
                {user ? roleLabel(user.role) : ""}
              </p>
            </div>
            <button
              className="btn-ghost !px-3 !py-1.5 !text-xs"
              onClick={() => {
                logout();
                navigate("/login");
              }}
            >
              Sign out
            </button>
          </div>
        </div>
      </header>

      <div className="flex flex-1">
        <SidebarHistory
          cases={cases}
          historyMeta={historyMeta}
          activeCaseId={activeCaseId}
          open={sidebarOpen}
          loading={loadingCases}
          onToggle={() => setSidebarOpen((v) => !v)}
          onNewCase={handleNewCase}
          onSelectCase={handleSelectCase}
          onRenameCase={handleRenameCase}
          onDeleteCase={handleDeleteCase}
        />

        <main className="min-w-0 flex-1">
          <Outlet
            context={
              {
                cases,
                historyMeta,
                refreshCases,
                syncHistoryMeta,
              } satisfies LayoutOutletContext
            }
          />
        </main>
      </div>

      <footer className="border-t border-slate-400/10 bg-[#090D16] px-5 py-3 text-center font-mono text-[10.5px] text-slate-500">
        CPU-only offline inference · immutable SHA-256 chain of custody · all AI
        outputs require qualified examiner review
      </footer>
    </div>
  );
}
