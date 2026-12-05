import {
  FormEvent,
  useEffect,
  useState,
} from "react";
import {
  Link,
  useNavigate,
  useParams,
} from "react-router-dom";

import PageFrame from "../components/common/PageFrame";
import { api } from "../api";
import { useLanguage } from "../i18n";
import type {
  Complaint,
  CivicIssueDetail,
} from "../types";

function imageUrl(path: string) {
  const name = path
    .split(/[/\\]/)
    .pop();

  const base = (
    import.meta.env.VITE_API_URL || ""
  ).replace(/\/$/, "");

  return name
    ? `${base}/uploads/${encodeURIComponent(name)}`
    : "";
}

function statusStyle(status: string) {
  if (status === "resolved") return "status-green";
  if (status === "rejected") return "status-red";
  return status === "in_progress"
    ? "status-blue"
    : "status-amber";
}

export default function TrackComplaint() {
  const { code } = useParams();
  const navigate = useNavigate();
  const {
    t,
    categoryLabel,
    statusLabel,
  } = useLanguage();

  const [input, setInput] =
    useState(code ?? "");

  const [complaint, setComplaint] =
    useState<Complaint | null>(null);

  const [issue, setIssue] =
    useState<CivicIssueDetail | null>(null);

  const [loading, setLoading] =
    useState(false);

  const [error, setError] =
    useState("");
  const [supportBusy, setSupportBusy] = useState(false);
  const [supportCount, setSupportCount] = useState(0);
  const [supported, setSupported] = useState(false);
  const [disputeReason, setDisputeReason] = useState("");
  const [resolutionBusy, setResolutionBusy] = useState(false);

  const load = async (
    value: string,
  ) => {
    const normalized = value
      .trim()
      .toUpperCase();

    if (!normalized) return;

    setLoading(true);
    setError("");

    try {
      const result =
        await api.getComplaint(
          normalized,
        );

      setComplaint(result);

      const linkedIssue = result.civic_issue_id
        ? await api.getCivicIssue(result.civic_issue_id)
        : null;
      setIssue(linkedIssue);
      setSupportCount(linkedIssue?.community_support_count ?? 0);

      navigate(
        `/track/${normalized}`,
        { replace: true },
      );
    } catch (err) {
      setComplaint(null);
      setIssue(null);
      setError(
        err instanceof Error
          ? err.message
          : t("track.notFound"),
      );
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (code) {
      setInput(code);
      void load(code);
    }
  }, [code]);

  const verifyResolution = async () => {
    if (!complaint) return;
    setResolutionBusy(true);
    setError("");
    try {
      const updated = await api.verifyResolution(complaint.complaint_code);
      setComplaint(updated);
      if (issue) {
        setIssue(await api.getCivicIssue(issue.id));
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to verify the resolution");
    } finally {
      setResolutionBusy(false);
    }
  };

  const disputeResolution = async () => {
    if (!complaint) return;
    setResolutionBusy(true);
    setError("");
    try {
      const updated = await api.disputeResolution(
        complaint.complaint_code,
        disputeReason,
      );
      setComplaint(updated);
      if (issue) {
        setIssue(await api.getCivicIssue(issue.id));
      }
      setDisputeReason("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to dispute the resolution");
    } finally {
      setResolutionBusy(false);
    }
  };

  const support = async () => {
    if (!complaint || supportBusy) return;
    setSupportBusy(true);
    setError("");
    try {
      const result = await api.supportComplaint(complaint.complaint_code);
      setSupportCount(result.support_count);
      setSupported(true);
      if (issue) {
        setIssue({
          ...issue,
          community_support_count: result.support_count,
        });
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to add community support");
    } finally {
      setSupportBusy(false);
    }
  };

  const submit = (
    event: FormEvent,
  ) => {
    event.preventDefault();
    void load(input);
  };

  return (
    <PageFrame>
      <section className="citizen-shell citizen-page-section">
        <div className="page-heading-row">
          <div>
            <div className="section-kicker">
              {t("track.kicker")}
            </div>

            <h1>
              {t("track.title")}
            </h1>

            <p>
              {t("track.subtitle")}
            </p>
          </div>

          <Link
            to="/complaints"
            className="citizen-outline-btn"
          >
            {t("track.my")}
          </Link>
        </div>

        <form
          onSubmit={submit}
          className="track-search"
        >
          <input
            className="input-ui"
            value={input}
            onChange={(event) =>
              setInput(event.target.value)
            }
            placeholder={t(
              "track.search",
            )}
          />

          <button
            className="citizen-primary-btn"
            type="submit"
            disabled={loading}
          >
            {loading
              ? t("track.opening")
              : t("track.open")}
          </button>
        </form>

        {error && (
          <div className="citizen-alert">
            {error}
          </div>
        )}

        {complaint && (
          <div className="track-grid">
            <div className="citizen-paper-card">
              <div className="track-header">
                <div>
                  <div className="field-caption">
                    {t("track.caseId")}
                  </div>
                  <div className="result-id">
                    {complaint.complaint_code}
                  </div>
                </div>

                <span
                  className={`status-pill ${statusStyle(
                    complaint.status,
                  )}`}
                >
                  {statusLabel(
                    complaint.status,
                  )}
                </span>
              </div>

              <h2 className="track-problem">
                {complaint.raw_text}
              </h2>

              <div className="result-facts">
                <div>
                  <span>
                    {t("track.issueType")}
                  </span>
                  <strong>
                    {categoryLabel(
                      complaint.category,
                    ) || "—"}
                  </strong>
                </div>

                <div>
                  <span>
                    {t("track.location")}
                  </span>
                  <strong>
                    {complaint.location_text_raw ??
                      t(
                        "track.coordinates",
                      )}
                  </strong>
                </div>

                <div>
                  <span>
                    {t("track.submitted")}
                  </span>
                  <strong>
                    {new Date(
                      complaint.created_at,
                    ).toLocaleString()}
                  </strong>
                </div>

                <div>
                  <span>
                    {t("track.civicCase")}
                  </span>
                  <strong>
                    {complaint.civic_issue_id
                      ? `CI-${String(
                          complaint.civic_issue_id,
                        ).padStart(7, "0")}`
                      : "—"}
                  </strong>
                </div>
              </div>

              {complaint.attachments?.length > 0 && (
                <div className="evidence-strip">
                  <div className="section-kicker">
                    {t("track.evidence")}
                  </div>

                  <div className="evidence-grid">
                    {complaint.attachments.map(
                      (attachment) => (
                        <div
                          key={attachment.id}
                          className="evidence-item"
                        >
                          <img
                            src={imageUrl(
                              attachment.file_path,
                            )}
                            alt={t(
                              "track.photoAlt",
                            )}
                          />

                          <div>
                            {attachment.is_verified
                              ? t(
                                  "track.verified",
                                )
                              : t(
                                  "track.submittedEvidence",
                                )}
                          </div>
                        </div>
                      ),
                    )}
                  </div>
                </div>
              )}

              {issue && (
                <div className="citizen-paper-card mt-5 border-slate-200">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <div className="section-kicker">Resolution evidence</div>
                      <h3 className="text-xl font-bold mt-1">Government/Admin resolution evidence & verification</h3>
                      <p className="text-sm text-slate-500 mt-2">Government/Admin uploads completion photos and a resolution report here. You can optionally capture a fresh after-work photo from the same place so CivicFix can compare the two.</p>
                    </div>
                    <span className="tag bg-slate-100 text-slate-600">Photo + GPS</span>
                  </div>

                  {issue.field_work_evidence.length > 0 && (
                    <div className="mt-4">
                      <div className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-2">
                        Government/Admin completion evidence ({issue.field_work_evidence.length})
                      </div>
                      <div className="grid sm:grid-cols-2 gap-3">
                        {issue.field_work_evidence.map((workPhoto) => (
                          <div key={workPhoto.id} className="rounded-xl border border-slate-200 overflow-hidden bg-slate-50 p-2">
                            <img src={imageUrl(workPhoto.file_path)} alt="Government/Admin completion evidence" className="w-full h-48 object-cover rounded-lg" />
                            <div className="mt-2 flex items-center justify-between text-xs text-slate-500 px-1">
                              <span>{workPhoto.evidence_phase === "before" ? "Before work" : "After completion"}</span>
                              <time>{new Date(workPhoto.uploaded_at).toLocaleString()}</time>
                            </div>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {issue.completion_evidence.length > 0 ? (
                    <div className="space-y-4 mt-5">
                      {issue.completion_evidence.map((evidence) => {
                        const worker = evidence.matched_field_evidence_id
                          ? issue.field_work_evidence.find((item) => item.id === evidence.matched_field_evidence_id)
                          : undefined;
                        const statusText = evidence.verification_status === "verified"
                          ? "AI matched — resolution verified"
                          : evidence.verification_status === "admin_confirmed"
                          ? "Admin confirmed — evidence accepted"
                          : evidence.verification_status === "needs_review"
                          ? "Needs admin review"
                          : evidence.verification_status === "pending_worker_evidence"
                          ? "Waiting for Government/Admin work photo"
                          : "Evidence rejected";
                        return (
                          <div key={evidence.id} className="rounded-2xl border border-slate-200 overflow-hidden">
                            <div className="px-4 py-3 bg-slate-50 border-b border-slate-200 flex flex-wrap items-center justify-between gap-2">
                              <strong>{statusText}</strong>
                              {evidence.verification_score != null && <span className="font-mono text-sm font-bold">{Math.round(evidence.verification_score * 100)}% match</span>}
                            </div>
                            <div className="grid sm:grid-cols-2 gap-3 p-3">
                              <div>
                                <div className="text-xs font-bold text-slate-600 mb-2">Government/Admin work photo</div>
                                {worker ? <img src={imageUrl(worker.file_path)} alt="Government/Admin completion evidence" className="w-full h-48 object-cover rounded-xl" /> : <div className="h-48 rounded-xl bg-slate-50 grid place-items-center text-sm text-slate-400">Waiting for Government/Admin evidence</div>}
                              </div>
                              <div>
                                <div className="text-xs font-bold text-slate-600 mb-2">Your after-work photo</div>
                                <img src={imageUrl(evidence.file_path)} alt="Citizen after-work" className="w-full h-48 object-cover rounded-xl" />
                              </div>
                            </div>
                            <div className="grid sm:grid-cols-3 gap-3 px-3 pb-3 text-xs text-slate-500">
                              <div><span className="block text-slate-400">Visual similarity</span><strong>{evidence.visual_similarity == null ? "—" : `${Math.round(evidence.visual_similarity * 100)}%`}</strong></div>
                              <div><span className="block text-slate-400">Capture distance</span><strong>{evidence.location_distance_meters == null ? "—" : `${Math.round(evidence.location_distance_meters)} m`}</strong></div>
                              <div><span className="block text-slate-400">Status</span><strong>{evidence.verification_status.replaceAll("_", " ")}</strong></div>
                            </div>
                            {evidence.verification_note && <p className="px-3 pb-4 text-xs text-slate-500">{evidence.verification_note}</p>}
                          </div>
                        );
                      })}
                    </div>
                  ) : issue.field_work_evidence.length === 0 ? (
                    <div className="mt-4 rounded-xl border border-dashed border-slate-300 p-4 text-sm text-slate-400">No completion evidence has been submitted for this complaint yet.</div>
                  ) : null}
                </div>
              )}

              {issue && (
                <div className="citizen-paper-card mt-5">
                  <div className="section-kicker">Which office is responsible for fixing this?</div>
                  <div className="grid sm:grid-cols-2 gap-4 mt-3">
                    <div>
                      <span className="text-xs text-slate-400 block">Assigned department</span>
                      <strong>{issue.department ?? "Not assigned"}</strong>
                    </div>
                    <div>
                      <span className="text-xs text-slate-400 block">Responsible local office / organization</span>
                      <strong>
                        {issue.responsibility_result?.local_office ??
                          issue.responsibility_result?.responsible_organization ??
                          issue.responsibility_result?.authority ??
                          issue.responsibility_result?.suggested_authority ??
                          "Not verified"}
                      </strong>
                    </div>
                  </div>
                  {issue.responsibility_result && (
                    <>
                      <p className="text-xs text-slate-500 mt-2">
                        Department: {issue.responsibility_result.department ?? issue.responsibility_result.suggested_department ?? "Not verified"} · {issue.responsibility_result.verification_status}
                      </p>
                      <p className="text-xs text-slate-500 mt-1">
                        {[issue.responsibility_result.geographic_jurisdiction, issue.responsibility_result.ward, issue.responsibility_result.zone, issue.responsibility_result.service_area]
                          .filter(Boolean)
                          .join(" · ") || "Geographic jurisdiction not verified"}
                      </p>
                      <p className="text-xs text-slate-500 mt-1">
                        Reported location: {issue.responsibility_result.detected_location?.label ??
                          (issue.responsibility_result.detected_location?.latitude != null && issue.responsibility_result.detected_location?.longitude != null
                            ? `${issue.responsibility_result.detected_location.latitude}, ${issue.responsibility_result.detected_location.longitude}`
                            : "Not supplied")}
                      </p>
                      {issue.responsibility_result.local_office && <p className="text-xs text-slate-500 mt-1">Office / subdivision: {issue.responsibility_result.local_office}</p>}
                      {issue.responsibility_result.official_contact && <p className="text-xs text-slate-600 mt-1"><strong>Verified official channel:</strong> {issue.responsibility_result.official_contact}</p>}
                      {issue.responsibility_result.authority_coordination && (
                        <p className="text-xs text-slate-600 mt-1">
                          <strong>Authority coordination:</strong> {issue.responsibility_result.authority_coordination.status.replaceAll("_", " ")}
                          {issue.responsibility_result.authority_coordination.simulated ? " (simulated — no external agency contacted)" : ""}
                        </p>
                      )}
                      {issue.responsibility_result.supervising_authority && <p className="text-xs text-slate-500 mt-1">Supervising authority: {issue.responsibility_result.supervising_authority}</p>}
                      {issue.responsibility_result.official && <p className="text-xs text-slate-500 mt-1">Publicly sourced official: {issue.responsibility_result.official.name ?? "Name unavailable"}{issue.responsibility_result.official.designation ? ` · ${issue.responsibility_result.official.designation}` : ""} · {issue.responsibility_result.official.source}</p>}
                      <p className="text-xs text-slate-500 mt-1">{issue.responsibility_result.reason}</p>
                      {issue.responsibility_result.data_source && <p className="text-xs text-slate-500 mt-1">Source: {issue.responsibility_result.data_source}{issue.responsibility_result.last_verified_date ? ` · last checked ${issue.responsibility_result.last_verified_date}` : ""}</p>}
                      {issue.responsibility_result.source_reference?.map((source, index) => (
                        <p key={`${source.title ?? source.organization}-${index}`} className="text-xs text-slate-500 mt-1">
                          {source.used_for_match ? "Evidence: " : "Source consulted (not match evidence): "}
                          {source.url?.startsWith("https://") ? <a href={source.url} target="_blank" rel="noreferrer" className="underline">{source.title ?? source.organization}</a> : source.title ?? source.organization}
                        </p>
                      ))}
                      {(issue.responsibility_result.alternative_authorities ?? []).length > 0 && (
                        <div className="mt-2 pt-2 border-t border-slate-100 text-xs text-slate-600">
                          <strong>Alternative possible authorities:</strong>
                          <ul className="mt-1 list-disc list-inside space-y-0.5">
                            {issue.responsibility_result.alternative_authorities?.map((alt) => (
                              <li key={`${alt.organization}-${alt.department}`}>
                                {alt.short_name || alt.organization} ({alt.department}) — {alt.reason}
                              </li>
                            ))}
                          </ul>
                        </div>
                      )}
                    </>
                  )}
                  {issue.responsibility_result?.simulated && <p className="mt-2 text-xs font-bold text-amber-800">SIMULATED GUEST DEMO RESULT — not an official authority determination.</p>}
                  {issue.status_history.length > 0 && (
                    <div className="mt-4 rounded-xl bg-slate-50 p-3">
                      <span className="text-xs text-slate-400 block">Latest update</span>
                      <strong>{statusLabel(issue.status_history[issue.status_history.length - 1].to_status)}</strong>
                      <p className="text-sm text-slate-600 mt-1">{issue.status_history[issue.status_history.length - 1].note ?? t("track.statusChanged")}</p>
                      <time className="text-xs text-slate-400">{new Date(issue.status_history[issue.status_history.length - 1].changed_at).toLocaleString()}</time>
                    </div>
                  )}
                </div>
              )}

              {issue && (
                <div className="timeline-card">
                  <div className="section-kicker">
                    {t("track.timeline")}
                  </div>

                  <div className="timeline">
                    {issue.status_history.map(
                      (history, index) => (
                        <div
                          key={`${history.changed_at}-${index}`}
                          className="timeline-item"
                        >
                          <span />

                          <div>
                            <strong>
                              {statusLabel(
                                history.to_status,
                              )}
                            </strong>

                            <time>
                              {new Date(
                                history.changed_at,
                              ).toLocaleString()}
                            </time>

                            <p>
                              {history.note ??
                                t(
                                  "track.statusChanged",
                                )}
                            </p>
                          </div>
                        </div>
                      ),
                    )}
                  </div>
                </div>
              )}

              {issue?.official_responses?.length ? (
                <div className="timeline-card">
                  <div className="section-kicker">Official response from Government/Admin</div>
                  <div className="space-y-3 mt-4">
                    {issue.official_responses.map((response) => (
                      <article key={response.id} className="rounded-xl border border-emerald-100 bg-emerald-50/60 p-4">
                        <time className="text-xs text-slate-500">{new Date(response.created_at).toLocaleString()}</time>
                        <p className="text-sm text-slate-700 mt-2">{response.message}</p>
                      </article>
                    ))}
                  </div>
                </div>
              ) : null}
            </div>

            <aside className="track-side">
              {issue?.sla_record && (
                <div className={`citizen-paper-card ${issue.sla_record.state === "breached" ? "border-red-200" : ""}`}>
                  <div className="section-kicker">Resolution deadline</div>
                  <div className="font-bold mt-2">
                    {new Date(issue.sla_record.due_at).toLocaleString()}
                  </div>
                  <p className={`text-sm mt-2 ${issue.sla_record.state === "breached" ? "text-red-700" : "text-slate-500"}`}>
                    {issue.sla_record.state === "breached"
                      ? `Overdue by ${Math.max(1, Math.ceil((Date.now() - new Date(issue.sla_record.due_at).getTime()) / 3600000))}h`
                      : `${issue.sla_record.state === "at_risk" ? "At risk · " : ""}${Math.max(0, Math.ceil((new Date(issue.sla_record.due_at).getTime() - Date.now()) / 3600000))}h remaining · Target ${issue.sla_record.target_hours} hours`}
                  </p>
                  {issue.escalation_level > 0 && (
                    <div className="mt-2 text-xs font-semibold text-red-700">
                      Escalation level {issue.escalation_level}
                    </div>
                  )}
                </div>
              )}
              {issue?.status === "awaiting_verification" && (
                <div className="citizen-paper-card border-amber-200">
                  <div className="section-kicker">Resolution submitted</div>
                  <h3 className="font-bold mt-2">Verify the completed work</h3>
                  <p className="text-sm text-slate-500 mt-2">
                    Review Government/Admin evidence and the official response before confirming resolution.
                  </p>
                  {!issue.official_responses?.length && <p className="mt-3 text-sm text-amber-800">Waiting for a citizen-facing explanation from Government/Admin.</p>}
                  <button
                    type="button"
                    className="citizen-primary-btn mt-4 w-full"
                    disabled={resolutionBusy || !issue.official_responses?.length}
                    onClick={() => void verifyResolution()}
                  >
                    {resolutionBusy ? "Processing..." : "Verify resolution"}
                  </button>
                  <textarea
                    className="input-ui mt-3 min-h-20"
                    value={disputeReason}
                    onChange={(event) => setDisputeReason(event.target.value)}
                    placeholder="Reason for dispute"
                  />
                  <button
                    type="button"
                    className="citizen-outline-btn mt-2 w-full"
                    disabled={resolutionBusy}
                    onClick={() => void disputeResolution()}
                  >
                    Dispute resolution
                  </button>
                </div>
              )}
              {issue && (
                <div className="citizen-paper-card">
                  <div className="section-kicker">Community support</div>
                  <div className="mt-2 text-2xl font-bold">{supportCount}</div>
                  <p className="text-sm text-slate-500 mt-1">
                    neighbors have supported this civic case
                  </p>
                  <button
                    type="button"
                    className="citizen-outline-btn mt-4 w-full"
                    onClick={() => void support()}
                    disabled={supportBusy || supported}
                  >
                    {supported ? "Supported" : supportBusy ? "Adding support..." : "Support this complaint"}
                  </button>
                </div>
              )}
              <div className="citizen-paper-card service-card">
                <div className="section-kicker">
                  {t("track.service")}
                </div>

                <div className="service-number">
                  {issue?.sla_record
                    ?.target_hours ??
                    "—"}
                  <span>h</span>
                </div>

                <div className="service-muted">
                  {t("track.target")}
                </div>

                <div className="service-due">
                  {issue?.sla_record
                    ? `${t("track.due")} ${new Date(
                        issue.sla_record.due_at,
                      ).toLocaleString()}`
                    : t("track.notAvailable")}
                </div>
              </div>

              <div className="citizen-paper-card">
                <div className="section-kicker">
                  {t("track.priority")}
                </div>

                <div className="priority-large">
                  {issue?.priority_score ??
                    "—"}
                  <span>/100</span>
                </div>

                <div className="factor-list">
                  {issue?.priority_breakdown.map(
                    (factor) => (
                      <div key={factor.key}>
                        <div>
                          <span>
                            {factor.label}
                          </span>
                          <strong>
                            {factor.points}/
                            {factor.max_points}
                          </strong>
                        </div>
                        <p>
                          {factor.explanation}
                        </p>
                      </div>
                    ),
                  )}
                </div>
              </div>

              <div className="citizen-paper-card">
                <div className="section-kicker">
                  {t("track.next")}
                </div>

                <p className="side-copy">
                  {t("track.nextCopy")}
                </p>

                <Link
                  to="/complaints"
                  className="citizen-outline-btn w-full"
                >
                  {t("track.back")}
                </Link>
              </div>
            </aside>
          </div>
        )}
      </section>
    </PageFrame>
  );
}
