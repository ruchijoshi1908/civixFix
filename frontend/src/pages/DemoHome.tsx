import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import PageFrame from "../components/common/PageFrame";
import { useAuth } from "../auth";
import { api } from "../api";
import type { Complaint } from "../types";

const ROLE_PATHS = [
  { role: "Citizen demo", path: "/report", copy: "Create a fictional report and follow its status." },
  { role: "Authority demo", path: "/admin", copy: "Review reports, assign work, and inspect live demo metrics." },
  { role: "Field officer demo", path: "/field-officer", copy: "Accept assigned work, add notes and evidence, then submit it for review." },
];

export default function DemoHome() {
  const { user, loading, demo, startDemo } = useAuth();
  const [error, setError] = useState("");
  const [complaints, setComplaints] = useState<Complaint[]>([]);
  const [loadingComplaints, setLoadingComplaints] = useState(false);

  useEffect(() => {
    if (loading || demo) return;
    setError("");
    void startDemo("citizen").catch((reason) => {
      setError(reason instanceof Error ? reason.message : "The guest demo could not be started.");
    });
  }, [loading, demo, startDemo]);

  useEffect(() => {
    if (!demo || user?.role !== "citizen") return;
    let active = true;
    setLoadingComplaints(true);
    api.getMyComplaints()
      .then((items) => active && setComplaints(items))
      .catch((reason) => active && setError(reason instanceof Error ? reason.message : "Could not load demo complaints."))
      .finally(() => active && setLoadingComplaints(false));
    return () => { active = false; };
  }, [demo, user?.id, user?.role]);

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
          <div className="section-kicker">CivicFix · interactive sandbox</div>
          <h1>Explore the full service journey</h1>
          <p>Try the complete service journey with fictional data. Changes are shared across roles and isolated from live CivicFix records.</p>
        </div>

        {error && (
          <div className="citizen-alert mb-5" role="alert">
            {error}{" "}
            <button type="button" className="font-bold underline" onClick={retry}>Try again</button>
          </div>
        )}

        {!demo && (loading || !error) && <div className="card-soft p-5" role="status">Preparing the isolated demo…</div>}

        {demo && (
          <>
            <section className="demo-guided-steps" aria-label="Guided demo workflow">
              <h2>Try the shared workflow</h2>
              <ol>
                <li><span>1</span><strong>Create a report</strong><small>Use the Citizen demo to describe a problem and choose a location.</small></li>
                <li><span>2</span><strong>Assign the work</strong><small>Switch to Authority demo and assign the new report to an officer.</small></li>
                <li><span>3</span><strong>Complete the task</strong><small>In Field officer demo, update the status and submit evidence.</small></li>
                <li><span>4</span><strong>Verify the result</strong><small>Return to Citizen demo to review and confirm the resolution.</small></li>
              </ol>
              <Link to="/report" className="btn-primary inline-flex mt-4">Start with a report</Link>
            </section>
            <div className="demo-role-grid">
              {ROLE_PATHS.map((item) => (
                <article className="demo-role-card" key={item.role}>
                  <span>{item.role}</span>
                  <p>{item.copy}</p>
                  <Link className="btn-primary inline-flex mt-3" to={item.path}>Open experience</Link>
                </article>
              ))}
            </div>
            <section className="demo-sample-list">
              <div className="flex flex-wrap items-end justify-between gap-3">
                <div>
                  <div className="section-kicker">Shared sample data</div>
                  <h2>Your demo complaints</h2>
                </div>
                <Link to="/report" className="btn-primary">Create a demo complaint</Link>
              </div>
              {loadingComplaints ? (
                <p className="mt-4 text-sm text-slate-500">Loading demo complaints…</p>
              ) : complaints.length ? (
                <div className="mt-4 divide-y divide-slate-200">
                  {complaints.slice(0, 5).map((complaint) => (
                    <Link className="demo-complaint-row" key={complaint.id} to={`/track/${complaint.complaint_code}`}>
                      <span>
                        <strong>{complaint.complaint_code}</strong>
                        <small>{complaint.raw_text}</small>
                      </span>
                      <span className="demo-complaint-status">{complaint.status.replaceAll("_", " ")}</span>
                    </Link>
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
