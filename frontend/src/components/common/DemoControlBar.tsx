import { useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../../auth";
import { api } from "../../api";

export default function DemoControlBar() {
  const { demo, user, startDemo } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  if (!demo) return null;

  const openCitizenDashboard = async () => {
    setBusy(true);
    setError("");
    try {
      if (user?.role !== "citizen") {
        await startDemo("citizen");
      }
      if (!["/complaints", "/report", "/track", "/demo"].some((p) => location.pathname.startsWith(p))) {
        navigate("/complaints");
      } else if (location.pathname.startsWith("/admin")) {
        navigate("/complaints");
      }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to switch to Citizen Dashboard.");
    } finally {
      setBusy(false);
    }
  };

  const openAdminDashboard = async () => {
    setBusy(true);
    setError("");
    try {
      if (user?.role !== "admin") {
        await startDemo("admin");
      }
      navigate("/admin");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to switch to Government / Admin Dashboard.");
    } finally {
      setBusy(false);
    }
  };

  const reset = async () => {
    if (!window.confirm("Reset the simulated Bengaluru guest demo data? Live CivicFix data is not affected.")) return;
    setBusy(true);
    setError("");
    try {
      await api.resetDemo();
      await startDemo("citizen");
      navigate("/demo", { replace: true });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to reset the demo.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <aside className="demo-control-bar" aria-label="Guest demo controls">
      <div className="demo-control-copy">
        <strong>Simulated Bengaluru Demo</strong>
        <span>Fictional complaints · shared across two dashboards · isolated from live data</span>
      </div>
      <div className="demo-control-actions" role="group" aria-label="Two-dashboard demo switcher">
        <span className="demo-current-role">
          Active: {user?.role === "admin" ? "Government / Admin Dashboard" : "Citizen Dashboard"}
        </span>
        <button
          type="button"
          className="demo-role-button"
          disabled={busy}
          onClick={() => void openCitizenDashboard()}
        >
          Citizen Dashboard
        </button>
        <button
          type="button"
          className="demo-role-button"
          disabled={busy}
          onClick={() => void openAdminDashboard()}
        >
          Government / Admin Dashboard
        </button>
        <button type="button" className="demo-reset-button" disabled={busy} onClick={() => void reset()}>
          {busy ? "Working…" : "Reset demo"}
        </button>
      </div>
      {error && <p className="demo-control-error" role="alert">{error}</p>}
    </aside>
  );
}
