import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../../auth";
import { api } from "../../api";
import type { DemoRole } from "../../types";

const ROLE_DESTINATION: Record<DemoRole, string> = {
  citizen: "/demo",
  admin: "/admin",
  field_officer: "/field-officer",
};

const ROLE_LABEL: Record<DemoRole, string> = {
  citizen: "Citizen demo",
  admin: "Authority demo",
  field_officer: "Field officer demo",
};

export default function DemoControlBar() {
  const { demo, user, switchDemoRole, startDemo } = useAuth();
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  if (!demo) return null;

  const changeRole = async (role: DemoRole) => {
    setBusy(true);
    setError("");
    try {
      await switchDemoRole(role);
      navigate(ROLE_DESTINATION[role]);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to switch demo role.");
    } finally {
      setBusy(false);
    }
  };

  const reset = async () => {
    if (!window.confirm("Reset the fictional guest demo data? Live CivicFix data is not affected.")) return;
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
        <strong>Guest demo</strong>
        <span>Fictional data · shared across roles · no live records</span>
      </div>
      <div className="demo-control-actions" role="group" aria-label="Switch demo role">
        <span className="demo-current-role">{ROLE_LABEL[user?.role as DemoRole] ?? "Demo"}</span>
        {(["citizen", "admin", "field_officer"] as DemoRole[]).map((role) => (
          <button
            type="button"
            className="demo-role-button"
            key={role}
            disabled={busy || user?.role === role}
            onClick={() => void changeRole(role)}
          >
            {ROLE_LABEL[role]}
          </button>
        ))}
        <button type="button" className="demo-reset-button" disabled={busy} onClick={() => void reset()}>
          {busy ? "Working…" : "Reset demo"}
        </button>
      </div>
      {error && <p className="demo-control-error" role="alert">{error}</p>}
    </aside>
  );
}
