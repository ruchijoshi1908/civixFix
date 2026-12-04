import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import PageFrame from "../components/common/PageFrame";
import { api } from "../api";
import { useAuth } from "../auth";
import { useLanguage } from "../i18n";
import type { Complaint } from "../types";

export default function Home() {
  const { user, demo } = useAuth();
  const { t, categoryLabel, statusLabel } = useLanguage();
  const citizen = user?.role === "citizen";
  const admin = user?.role === "admin";
  const officer = user?.role === "field_officer";
  const [recent, setRecent] = useState<Complaint[]>([]);
  const [recentLoading, setRecentLoading] = useState(false);
  const [recentError, setRecentError] = useState("");

  useEffect(() => {
    if (!citizen) {
      setRecent([]);
      setRecentLoading(false);
      return;
    }
    let active = true;
    setRecent([]);
    setRecentLoading(true);
    setRecentError("");
    api.getMyComplaints()
      .then((items) => {
        if (active) {
          setRecent(items
            .slice()
            .sort((a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime())
            .slice(0, 3));
          setRecentError("");
        }
      })
      .catch((reason) => {
        if (active) setRecentError(reason instanceof Error ? reason.message : "Unable to load recent reports.");
      })
      .finally(() => active && setRecentLoading(false));
    return () => { active = false; };
  }, [citizen, user?.id]);

  const primaryPath = admin ? "/admin" : officer ? "/field-officer" : citizen ? "/report" : "/login";
  const primaryLabel = admin ? "Open authority dashboard" : officer ? "View assigned tasks" : t("home.report");
  const trackingPath = citizen ? "/track" : "/login";

  return (
    <PageFrame>
      <section className="public-simple-hero">
        <div className="citizen-shell public-simple-home">
          <div className="section-kicker">{t("home.kicker")}</div>
          <h1>{t("home.title")}</h1>
          <p>{t("home.copy")}</p>
          <div className="public-actions">
            <Link to={primaryPath} className="public-button public-button-primary">
              {primaryLabel}
            </Link>
            {citizen && (
              <Link to="/complaints" className="public-button public-button-secondary">
                My reports
              </Link>
            )}
            {citizen && (
              <Link to={trackingPath} className="public-button public-button-secondary">
                Track a complaint
              </Link>
            )}
            <Link to={demo ? (citizen ? "/demo" : primaryPath) : "/demo"} className="public-button public-button-demo">
              {demo ? "Continue demo" : "Explore demo"}
            </Link>
          </div>
          <p className="public-simple-note">
            Tell us what happened and where. A photo is helpful, but optional.
          </p>
        </div>
      </section>

      {citizen && (
        <section className="citizen-shell recent-reports-section" aria-labelledby="recent-reports-heading">
          <div className="recent-reports-heading">
            <div>
              <div className="section-kicker">Your reports</div>
              <h2 id="recent-reports-heading">Recent complaints</h2>
            </div>
            <Link to="/complaints" className="text-link">View all reports →</Link>
          </div>
          {recentError && <p className="citizen-alert" role="alert">{recentError}</p>}
          {recentLoading ? (
            <p className="citizen-loading" role="status">Loading your recent reports…</p>
          ) : recent.length ? (
            <div className="recent-reports-list">
              {recent.map((complaint) => (
                <Link to={`/track/${complaint.complaint_code}`} className="recent-report-row" key={complaint.id}>
                  <span className="recent-report-main">
                    <strong>{complaint.raw_text}</strong>
                    <small>
                      {categoryLabel(complaint.category) || "Civic issue"}
                      {complaint.location_text_raw ? ` · ${complaint.location_text_raw}` : ""}
                    </small>
                  </span>
                  <span className={`status-pill status-${complaint.status}`}>
                    {statusLabel(complaint.status)}
                  </span>
                </Link>
              ))}
            </div>
          ) : (
            <div className="recent-reports-empty">
              <p>You have not reported a problem yet.</p>
              <Link to="/report" className="text-link">Report an issue →</Link>
            </div>
          )}
        </section>
      )}

      <section id="how-it-works" className="citizen-shell simple-report-guide">
        <div>
          <div className="section-kicker">{t("home.how")}</div>
          <h2>Four simple steps</h2>
        </div>
        <ol>
          <li><span>1</span><strong>Describe the issue</strong><small>Use your own words. No technical terms needed.</small></li>
          <li><span>2</span><strong>Add a photo</strong><small>Optional, but it can help the team understand the problem.</small></li>
          <li><span>3</span><strong>Choose the location</strong><small>Share your current location or enter a place name.</small></li>
          <li><span>4</span><strong>Review and submit</strong><small>Check your report, then follow its progress.</small></li>
        </ol>
      </section>
    </PageFrame>
  );
}
