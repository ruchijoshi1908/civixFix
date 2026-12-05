import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import PageFrame from "../components/common/PageFrame";
import { useAuth } from "../auth";
import { api } from "../api";
import type { CivicIssueSummary, Complaint } from "../types";

export default function DemoHome() {
  const { user, loading, demo, startDemo } = useAuth();
  const navigate = useNavigate();
  const [error, setError] = useState("");
  const [busyRole, setBusyRole] = useState<"" | "citizen" | "admin">("");
  const [complaints, setComplaints] = useState<Complaint[]>([]);
  const [adminIssues, setAdminIssues] = useState<CivicIssueSummary[]>([]);
  const [loadingList, setLoadingList] = useState(false);

  useEffect(() => {
    if (loading || demo) return;
    setError("");
    void startDemo("citizen").catch((reason) => {
      setError(reason instanceof Error ? reason.message : "The guest demo could not be started.");
    });
  }, [loading, demo, startDemo]);

  useEffect(() => {
    if (!demo || !user) return;
    let active = true;
    setLoadingList(true);
    if (user.role === "citizen") {
      api.getMyComplaints()
        .then((items) => {
          if (active) {
            setComplaints(items);
            setAdminIssues([]);
          }
        })
        .catch((reason) => active && setError(reason instanceof Error ? reason.message : "Could not load demo complaints."))
        .finally(() => active && setLoadingList(false));
    } else if (user.role === "admin") {
      api.listCivicIssues()
        .then((items) => {
          if (active) {
            setAdminIssues(items);
            setComplaints([]);
          }
        })
        .catch((reason) => active && setError(reason instanceof Error ? reason.message : "Could not load demo issues."))
        .finally(() => active && setLoadingList(false));
    } else {
      setLoadingList(false);
    }
    return () => { active = false; };
  }, [demo, user?.id, user?.role]);

  const openDashboard = async (role: "citizen" | "admin", targetPath: string) => {
    setBusyRole(role);
    setError("");
    try {
      if (user?.role !== role || !demo) {
        await startDemo(role);
      }
      navigate(targetPath);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to switch demo dashboard.");
    } finally {
      setBusyRole("");
    }
  };

  const retry = () => {
    setError("");
    void startDemo("citizen").catch((reason) => {
      setError(reason instanceof Error ? reason.message : "The guest demo could not be started.");
    });
  };

  return (
    <PageFrame>
      <section className="citizen-shell citizen-page-section demo-home">
        <div className="demo-home-heading">
          <div className="section-kicker">CivicFix · Bengaluru Two-Dashboard Sandbox</div>
          <h1>Interactive Bengaluru Demo</h1>
          <p>
            CivicFix has strictly two user-facing dashboards: Citizen Dashboard and Government / Admin Dashboard.
            Both share the same simulated Bengaluru complaint dataset, isolated from live records.
          </p>
        </div>

        {error && (
          <div className="citizen-alert mb-5" role="alert">
            {error}{" "}
            <button type="button" className="font-bold underline" onClick={retry}>Try again</button>
          </div>
        )}

        {!demo && (loading || !error) && <div className="card-soft p-5" role="status">Preparing the isolated Bengaluru demo…</div>}

        {demo && (
          <>
            <section className="demo-guided-steps" aria-label="Citizen dashboard workflow">
              <h2>1. Citizen Dashboard</h2>
              <ol>
                <li><span>1</span><strong>Report an issue</strong><small>Submit title, description, category (with AI suggestion/correction), Bengaluru location, and photo.</small></li>
                <li><span>2</span><strong>View your dashboard</strong><small>See your reported complaints, current status, responsible authority, and latest update.</small></li>
                <li><span>3</span><strong>Track & verify</strong><small>Follow the full status timeline, view Admin resolution report & evidence, and confirm or dispute resolution.</small></li>
              </ol>
              <div className="flex flex-wrap gap-3 mt-4">
                <button
                  type="button"
                  className="btn-primary"
                  disabled={busyRole !== ""}
                  onClick={() => void openDashboard("citizen", "/complaints")}
                >
                  {busyRole === "citizen" ? "Opening…" : "Open Citizen Dashboard"}
                </button>
                <button
                  type="button"
                  className="citizen-outline-btn"
                  disabled={busyRole !== ""}
                  onClick={() => void openDashboard("citizen", "/report")}
                >
                  Report a simulated Bengaluru issue
                </button>
              </div>
            </section>

            <section className="demo-guided-steps" aria-label="Government and admin dashboard workflow">
              <h2>2. Government / Admin Dashboard</h2>
              <ol>
                <li><span>1</span><strong>Review all complaints</strong><small>Filter Bengaluru complaints by category, location, status, priority, and responsible authority.</small></li>
                <li><span>2</span><strong>AI Responsibility Intelligence</strong><small>Inspect BBMP, BWSSB, BESCOM, NHAI, BMRCL, and other authority matches with sources, then confirm or override.</small></li>
                <li><span>3</span><strong>Manage full resolution</strong><small>Assign internal staff or contractors, update status, upload completion evidence, and send a resolution report to the citizen.</small></li>
              </ol>
              <button
                type="button"
                className="btn-primary inline-flex mt-4"
                disabled={busyRole !== ""}
                onClick={() => void openDashboard("admin", "/admin")}
              >
                {busyRole === "admin" ? "Opening…" : "Open Government / Admin Dashboard"}
              </button>
            </section>

            <section className="demo-sample-list">
              <div className="flex flex-wrap items-end justify-between gap-3">
                <div>
                  <div className="section-kicker">Shared simulated Bengaluru dataset</div>
                  <h2>{user?.role === "admin" ? "Incoming simulated Bengaluru cases" : "Your simulated Bengaluru complaints"}</h2>
                </div>
                <button
                  type="button"
                  className="btn-primary"
                  disabled={busyRole !== ""}
                  onClick={() => void openDashboard("citizen", "/report")}
                >
                  Create a simulated complaint
                </button>
              </div>
              {loadingList ? (
                <p className="mt-4 text-sm text-slate-500">Loading simulated Bengaluru complaints…</p>
              ) : user?.role === "admin" ? (
                adminIssues.length ? (
                  <div className="mt-4 divide-y divide-slate-200">
                    {adminIssues.slice(0, 6).map((issue) => (
                      <button
                        type="button"
                        className="demo-complaint-row w-full text-left"
                        key={issue.id}
                        onClick={() => void openDashboard("admin", "/admin")}
                      >
                        <span>
                          <strong>{issue.issue_code} · SIMULATED</strong>
                          <small>{issue.representative_text} ({issue.location_text_raw ?? "Bengaluru"})</small>
                        </span>
                        <span className="demo-complaint-status">{issue.status.replaceAll("_", " ")}</span>
                      </button>
                    ))}
                  </div>
                ) : (
                  <p className="mt-4 text-sm text-slate-500">No simulated complaints yet.</p>
                )
              ) : complaints.length ? (
                <div className="mt-4 divide-y divide-slate-200">
                  {complaints.slice(0, 6).map((complaint) => (
                    <button
                      type="button"
                      className="demo-complaint-row w-full text-left"
                      key={complaint.id}
                      onClick={() => void openDashboard("citizen", `/track/${complaint.complaint_code}`)}
                    >
                      <span>
                        <strong>{complaint.complaint_code} · SIMULATED</strong>
                        <small>{complaint.title || complaint.raw_text}</small>
                      </span>
                      <span className="demo-complaint-status">{complaint.status.replaceAll("_", " ")}</span>
                    </button>
                  ))}
                </div>
              ) : (
                <p className="mt-4 text-sm text-slate-500">No demo complaints yet. Create one to begin the shared workflow.</p>
              )}
            </section>
          </>
        )}
      </section>
    </PageFrame>
  );
}
