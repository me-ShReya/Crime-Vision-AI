import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../auth";
import DisclaimerBanner from "../components/DisclaimerBanner";

export default function Login() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState("examiner@crimevision.local");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(email.trim(), password);
      navigate("/cases", { replace: true });
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Login failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex min-h-full items-center justify-center px-4 py-12">
      <div className="w-full max-w-md space-y-5">
        <div className="text-center">
          <div className="mx-auto mb-4 grid h-12 w-12 place-items-center rounded-xl border border-accent/40 bg-accent/10 text-xl text-accent-soft">
            ◈
          </div>
          <h1 className="text-xl font-semibold text-slate-100">Crime Vision AI</h1>
          <p className="mt-1 text-[12.5px] text-slate-500">
            Multimodal forensic screening for investigative review
          </p>
        </div>

        <form onSubmit={submit} className="panel space-y-4 p-5">
          <div>
            <label className="label mb-1 block" htmlFor="email">
              Email
            </label>
            <input
              id="email"
              className="input"
              type="email"
              autoComplete="username"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              required
            />
          </div>

          <div>
            <label className="label mb-1 block" htmlFor="password">
              Password
            </label>
            <input
              id="password"
              className="input"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              required
            />
          </div>

          {error && (
            <p className="rounded-md border border-danger/40 bg-danger/10 px-3 py-2 text-[12px] text-red-300">
              {error}
            </p>
          )}

          <button className="btn-primary w-full" disabled={busy}>
            {busy ? "Signing in…" : "Sign in"}
          </button>

          <p className="text-center text-[11px] text-slate-600">
            Demo accounts: examiner@crimevision.local · admin@crimevision.local
            <br />
            password <span className="font-mono text-slate-500">Demo#2026</span>
          </p>
        </form>

        <DisclaimerBanner compact />
      </div>
    </div>
  );
}
