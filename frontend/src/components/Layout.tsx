import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { useAuth } from "../auth";

export default function Layout() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  return (
    <div className="flex min-h-full flex-col">
      <header className="sticky top-0 z-20 border-b border-white/10 bg-ink-950/85 backdrop-blur">
        <div className="mx-auto flex max-w-[1400px] items-center justify-between gap-4 px-5 py-3">
          <div className="flex items-center gap-6">
            <NavLink to="/cases" className="flex items-center gap-2.5">
              <span className="grid h-8 w-8 place-items-center rounded-md border border-accent/40 bg-accent/10 text-accent-soft">
                ◈
              </span>
              <span>
                <span className="block text-[13.5px] font-semibold leading-tight text-slate-100">
                  Crime Vision AI
                </span>
                <span className="block text-[10.5px] leading-tight text-slate-500">
                  Investigative decision support
                </span>
              </span>
            </NavLink>

            <nav className="hidden items-center gap-1 sm:flex">
              <NavLink
                to="/cases"
                className={({ isActive }) =>
                  `rounded-md px-2.5 py-1.5 text-[12.5px] ${
                    isActive ? "bg-white/10 text-slate-100" : "text-slate-400 hover:text-slate-200"
                  }`
                }
              >
                Cases
              </NavLink>
            </nav>
          </div>

          <div className="flex items-center gap-3">
            <div className="hidden text-right sm:block">
              <p className="text-[12.5px] leading-tight text-slate-200">{user?.name}</p>
              <p className="text-[10.5px] uppercase tracking-wider text-slate-500">
                {user?.role}
              </p>
            </div>
            <button
              className="btn-ghost !px-2.5 !py-1 !text-[12px]"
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

      <main className="mx-auto w-full max-w-[1400px] flex-1 px-5 py-5">
        <Outlet />
      </main>

      <footer className="border-t border-white/5 px-5 py-3 text-center text-[10.5px] text-slate-600">
        CPU-only inference · offline at runtime · every output requires examiner review
      </footer>
    </div>
  );
}
