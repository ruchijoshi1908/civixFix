import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import OperationsMap from "../components/map/OperationsMap";
import LivePhotoCapture from "../components/common/LivePhotoCapture";
import type { AuthorityKnowledgeRecord, CivicIssueDetail, CivicIssueSummary, CompletionEvidence, DashboardMetrics, MapPoint, WorkerRoster, IssueCategory } from "../types";
import { CATEGORY_LABELS, DEPARTMENT_NAMES, SERVICE_CATEGORY_ORDER, STATUS_LABELS } from "../types";

function priorityClass(priority: string) {
  if (priority === "CRITICAL") return "bg-red-50 text-red-700 border-red-100";
  if (priority === "HIGH") return "bg-orange-50 text-orange-700 border-orange-100";
  if (priority === "MEDIUM") return "bg-amber-50 text-amber-700 border-amber-100";
  return "bg-emerald-50 text-emerald-700 border-emerald-100";
}

function availabilityClass(status: string) {
  if (status === "available") return "bg-emerald-50 text-emerald-700 border-emerald-100";
  if (status === "busy") return "bg-amber-50 text-amber-700 border-amber-100";
  if (status === "at_capacity") return "bg-red-50 text-red-700 border-red-100";
  return "bg-slate-100 text-slate-500 border-slate-200";
}

function statusClass(status: string) {
  if (status === "resolved") return "bg-emerald-50 text-emerald-700 border-emerald-100";
  if (status === "in_progress") return "bg-emerald-50 text-emerald-800 border-emerald-200";
  if (status === "assigned") return "bg-teal-50 text-teal-800 border-teal-200";
  if (status === "rejected") return "bg-red-50 text-red-700 border-red-100";
  return "bg-amber-50 text-amber-700 border-amber-100";
}

const ADMIN_TRANSITIONS: Record<string, string[]> = {
  open: ["assigned", "rejected"],
  assigned: ["in_progress", "open"],
  in_progress: ["awaiting_verification", "resolved", "assigned"],
  awaiting_verification: ["resolved", "disputed"],
  disputed: ["reopened", "assigned"],
  reopened: ["assigned", "in_progress"],
};

function attachmentUrl(path: string) {
  const name = path.split(/[/\\]/).pop();
  const base = (import.meta.env.VITE_API_URL || "").replace(/\/$/, "");
  return name ? `${base}/uploads/${encodeURIComponent(name)}` : "";
}

function ageLabel(iso: string) {
  const hours = Math.max(0, (Date.now() - new Date(iso).getTime()) / 3600000);
  if (hours < 1) return `${Math.round(hours * 60)}m`;
  if (hours < 24) return `${Math.round(hours)}h`;
  return `${Math.floor(hours / 24)}d`;
}

function attentionScore(issue: CivicIssueSummary) {
  const sla = issue.sla_record?.state;
  return issue.priority_score + (sla === "breached" ? 35 : sla === "at_risk" ? 20 : 0) + (issue.complaint_count > 1 ? Math.min(20, issue.complaint_count * 3) : 0) + (issue.status === "open" ? 6 : 0);
}

function EvidenceCard({ evidence, worker }: { evidence: CompletionEvidence; worker?: { name: string } }) {
  return (
    <div className="rounded-2xl border border-slate-200 overflow-hidden bg-white">
      <div className="grid md:grid-cols-2">
        <div className="p-3 border-b md:border-b-0 md:border-r border-slate-200">
          <div className="text-[10px] uppercase tracking-widest text-slate-400">Citizen live evidence</div>
          <img src={attachmentUrl(evidence.file_path)} alt="Citizen live after-work evidence" className="mt-2 w-full h-52 object-cover rounded-xl" />
          <div className="font-mono text-xs text-slate-400 mt-2">{evidence.latitude.toFixed(6)}, {evidence.longitude.toFixed(6)}</div>
        </div>
        <div className="p-3">
          <div className="text-[10px] uppercase tracking-widest text-slate-400">Matched Government/Admin work evidence</div>
          {worker ? <div className="font-semibold text-slate-800 mt-2">{worker.name}</div> : <div className="text-sm text-slate-400 mt-2">Not matched yet</div>}
          <div className="grid grid-cols-3 gap-2 mt-3 text-center text-xs">
            <div className="rounded-xl bg-slate-50 p-2"><div className="text-slate-400">Visual</div><div className="font-mono font-bold mt-1">{evidence.visual_similarity == null ? "—" : `${Math.round(evidence.visual_similarity * 100)}%`}</div></div>
            <div className="rounded-xl bg-slate-50 p-2"><div className="text-slate-400">Distance</div><div className="font-mono font-bold mt-1">{evidence.location_distance_meters == null ? "—" : `${Math.round(evidence.location_distance_meters)}m`}</div></div>
            <div className="rounded-xl bg-slate-50 p-2"><div className="text-slate-400">Score</div><div className="font-mono font-bold mt-1">{evidence.verification_score == null ? "—" : `${Math.round(evidence.verification_score * 100)}%`}</div></div>
          </div>
          <div className="mt-3 text-xs text-slate-500">Status: <strong>{evidence.verification_status.replaceAll("_", " ")}</strong></div>
          {evidence.verification_note && <p className="text-xs text-slate-500 mt-2">{evidence.verification_note}</p>}
        </div>
      </div>
    </div>
  );
}

export default function AdminConsole() {
  const { user } = useAuth();
  const [metrics, setMetrics] = useState<DashboardMetrics | null>(null);
  const [points, setPoints] = useState<MapPoint[]>([]);
  const [issues, setIssues] = useState<CivicIssueSummary[]>([]);
  const [workers, setWorkers] = useState<WorkerRoster[]>([]);
  const [detail, setDetail] = useState<CivicIssueDetail | null>(null);
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("all");
  const [priority, setPriority] = useState("all");
  const [category, setCategory] = useState("all");
  const [department, setDepartment] = useState("all");
  const [authorityFilter, setAuthorityFilter] = useState("all");
  const [sort, setSort] = useState<"attention" | "priority" | "newest">("attention");
  const [view, setView] = useState<"overview" | "cases" | "workers" | "authorities">("overview");
  const [authoritiesKb, setAuthoritiesKb] = useState<AuthorityKnowledgeRecord[]>([]);
  const [researchBusy, setResearchBusy] = useState(false);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [mapExpanded, setMapExpanded] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const [officialResponse, setOfficialResponse] = useState("");
  const [evidenceNote, setEvidenceNote] = useState("");
  const [officer, setOfficer] = useState("");
  const [evidenceDecisionBusy, setEvidenceDecisionBusy] = useState<number | null>(null);
  const [aiReviewCategory, setAiReviewCategory] = useState<IssueCategory>("pothole");
  const [aiReviewNote, setAiReviewNote] = useState("");
  const [deadlineValue, setDeadlineValue] = useState("");
  const [deadlineReason, setDeadlineReason] = useState("");
  const [reopenReason, setReopenReason] = useState("");
  const [responsibilityAuthority, setResponsibilityAuthority] = useState("");
  const [responsibilityDepartment, setResponsibilityDepartment] = useState("");
  const [responsibilityJurisdiction, setResponsibilityJurisdiction] = useState("");
  const [responsibilityServiceArea, setResponsibilityServiceArea] = useState("");
  const [responsibilityOffice, setResponsibilityOffice] = useState("");
  const [responsibilitySupervisor, setResponsibilitySupervisor] = useState("");
  const [responsibilityContact, setResponsibilityContact] = useState("");
  const [responsibilityCoordStatus, setResponsibilityCoordStatus] = useState<"not_contacted" | "contacted" | "notified" | "assigned">("not_contacted");
  const [responsibilityCoordNote, setResponsibilityCoordNote] = useState("");
  const [responsibilitySource, setResponsibilitySource] = useState("");
  const [responsibilitySourceUrl, setResponsibilitySourceUrl] = useState("");
  const [responsibilityVerifiedDate, setResponsibilityVerifiedDate] = useState("");
  const [responsibilityReason, setResponsibilityReason] = useState("");
  const [responsibilityDecision, setResponsibilityDecision] = useState<"confirm" | "override">("confirm");
  const [hotspots, setHotspots] = useState<Array<{
    latitude: number;
    longitude: number;
    issue_count: number;
    complaint_count: number;
    categories: string[];
  }>>([]);

  const load = async () => {
    setLoading(true);
    setError("");
    try {
      const [m, p, i, w, h, kb] = await Promise.all([
        api.getMetrics(),
        api.getMapPoints(),
        api.listCivicIssues({
          q: query || undefined,
          status: status !== "all" && status !== "pending" ? status : undefined,
          priority_band: priority !== "all" ? priority : undefined,
          category: category !== "all" ? category : undefined,
          department: department !== "all" ? department : undefined,
        }),
        api.getWorkerRoster(),
        api.getHotspots(),
        api.getAuthorityKnowledgeBase(),
      ]);
      setMetrics(m);
      setPoints(p);
      setIssues(status === "pending"
        ? i.filter((issue) => !["resolved", "rejected", "merged"].includes(issue.status))
        : i);
      setWorkers(w);
      setHotspots(h.hotspots);
      setAuthoritiesKb(kb.authorities);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load admin command center");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 180);
    return () => window.clearTimeout(timer);
  }, [query, status, priority, category, department]);

  const ordered = useMemo(() => {
    const result = issues.filter((issue) =>
      authorityFilter === "all" ||
      issue.responsibility_result?.authority === authorityFilter ||
      issue.responsibility_result?.suggested_authority === authorityFilter,
    );
    if (sort === "attention") result.sort((a, b) => attentionScore(b) - attentionScore(a));
    else if (sort === "priority") result.sort((a, b) => b.priority_score - a.priority_score);
    else result.sort((a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime());
    return result;
  }, [issues, sort, authorityFilter]);

  const authorities = useMemo(() => [...new Set(issues.flatMap((issue) => [
    issue.responsibility_result?.authority,
    issue.responsibility_result?.suggested_authority,
  ]).filter((value): value is string => Boolean(value)))].sort(), [issues]);

  const workerSummary = useMemo(() => {
    return SERVICE_CATEGORY_ORDER.map((categoryKey) => {
      const members = workers.filter((worker) => worker.service_category === categoryKey);
      return {
        category: categoryKey,
        label: CATEGORY_LABELS[categoryKey],
        department: members[0]?.department ?? DEPARTMENT_NAMES[SERVICE_CATEGORY_ORDER.indexOf(categoryKey)],
        members,
        available: members.filter((worker) => worker.availability_status === "available").length,
        busy: members.filter((worker) => worker.availability_status === "busy").length,
        atCapacity: members.filter((worker) => worker.availability_status === "at_capacity").length,
        active: members.reduce((sum, worker) => sum + worker.active_cases, 0),
        queue: members.length ? Math.max(...members.map((worker) => worker.queued_cases)) : 0,
      };
    });
  }, [workers]);

  const selectedPoint = detail ? points.find((point) => point.id === detail.id) : null;
  const nearbyCount = useMemo(() => {
    if (!detail?.latitude || !detail.longitude) return 0;
    const toRad = (value: number) => (value * Math.PI) / 180;
    const lat1 = toRad(detail.latitude);
    let count = 0;
    for (const point of points) {
      const dLat = toRad(point.latitude - detail.latitude);
      const dLon = toRad(point.longitude - detail.longitude);
      const a = Math.sin(dLat / 2) ** 2 + Math.cos(lat1) * Math.cos(toRad(point.latitude)) * Math.sin(dLon / 2) ** 2;
      const distance = 6371000 * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
      if (distance <= 250) count += 1;
    }
    return count;
  }, [detail, points]);

  const matchingWorkers = useMemo(
    () => detail ? workers.filter((worker) => worker.service_category === detail.category) : [],
    [detail, workers],
  );

  useEffect(() => {
    if (!detail) {
      setOfficer("");
      return;
    }
    const current = matchingWorkers.find((worker) => worker.name === detail.assigned_to || worker.email === detail.assigned_to);
    setOfficer(current?.name ?? matchingWorkers[0]?.name ?? "");
  }, [detail, matchingWorkers]);

  useEffect(() => {
    if (detail) {
      setAiReviewCategory(detail.category);
      setAiReviewNote("");
      setDeadlineValue(detail.sla_record?.due_at ? new Date(detail.sla_record.due_at).toISOString().slice(0, 16) : "");
      setDeadlineReason("");
      setReopenReason("");
      setResponsibilityAuthority(
        detail.responsibility_result?.authority ??
        detail.responsibility_result?.suggested_authority ??
        "",
      );
      setResponsibilityDepartment(
        detail.responsibility_result?.department ??
        detail.responsibility_result?.suggested_department ??
        "",
      );
      setResponsibilityJurisdiction(detail.responsibility_result?.geographic_jurisdiction ?? "");
      setResponsibilityServiceArea(
        detail.responsibility_result?.service_area ??
        detail.responsibility_result?.ward ??
        "",
      );
      setResponsibilityOffice(detail.responsibility_result?.local_office ?? "");
      setResponsibilitySupervisor(detail.responsibility_result?.supervising_authority ?? "");
      setResponsibilityContact(detail.responsibility_result?.official_contact ?? "");
      setResponsibilityCoordStatus(
        (detail.responsibility_result?.authority_coordination?.status as "not_contacted" | "contacted" | "notified" | "assigned") || "not_contacted",
      );
      setResponsibilityCoordNote(detail.responsibility_result?.authority_coordination?.note ?? "");
      setResponsibilitySource(detail.responsibility_result?.data_source ?? "");
      setResponsibilitySourceUrl(
        detail.responsibility_result?.source_reference?.find((source) => source.used_for_match)?.url ?? "",
      );
      setResponsibilityVerifiedDate(detail.responsibility_result?.last_verified_date ?? "");
      setResponsibilityReason("");
      setResponsibilityDecision("confirm");
    }
  }, [detail]);

  const escalation = ordered.filter((issue) => issue.priority_band === "CRITICAL" || issue.sla_record?.state === "breached" || issue.sla_record?.state === "at_risk").slice(0, 6);
  const pendingIssueCount = metrics
    ? Object.entries(metrics.by_status)
      .filter(([issueStatus]) => !["resolved", "rejected", "merged"].includes(issueStatus))
      .reduce((sum, [, count]) => sum + count, 0)
    : null;

  const showMetricFilter = (nextStatus: string, nextPriority = "all") => {
    setView("cases");
    setQuery("");
    setStatus(nextStatus);
    setPriority(nextPriority);
    setCategory("all");
    setDepartment("all");
  };

  const exportCsv = () => {
    const header = ["Issue ID", "Category", "Department", "Assigned worker", "Priority", "Score", "Status", "Reports", "SLA", "Created"];
    const rows = ordered.map((issue) => [issue.issue_code, CATEGORY_LABELS[issue.category], issue.department ?? "", issue.assigned_to ?? "", issue.priority_band, issue.priority_score, issue.status, issue.complaint_count, issue.sla_record?.state ?? "", new Date(issue.created_at).toISOString()]);
    const csv = [header, ...rows].map((row) => row.map((value) => `"${String(value).replaceAll('"', '""')}"`).join(",")).join("\n");
    const url = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = "civicfix-cases.csv";
    anchor.click();
    URL.revokeObjectURL(url);
  };

  const openCase = async (id: number) => {
    setError("");
    try {
      setDetail(await api.getCivicIssue(id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to open the case");
    }
  };

  const reviewComplaintCategory = async (complaintCode: string) => {
    setBusy(true);
    setError("");
    try {
      await api.reviewAiCategory(complaintCode, aiReviewCategory, aiReviewNote);
      if (detail) await openCase(detail.id);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to review AI category");
    } finally {
      setBusy(false);
    }
  };

  const updateDeadline = async () => {
    if (!detail || !deadlineValue || deadlineReason.trim().length < 5) {
      setError("Choose a deadline and provide an update reason.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      await api.updateDeadline(detail.id, new Date(deadlineValue).toISOString(), deadlineReason);
      await openCase(detail.id);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to update deadline");
    } finally {
      setBusy(false);
    }
  };

  const reopenCase = async () => {
    if (!detail || reopenReason.trim().length < 5) {
      setError("Provide a reopening reason.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      await api.reopenIssue(detail.id, reopenReason, officer || undefined);
      await openCase(detail.id);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to reopen the complaint");
    } finally {
      setBusy(false);
    }
  };

  const runEscalations = async () => {
    setBusy(true);
    setError("");
    try {
      const result = await api.escalateOverdue();
      await load();
      setError(result.escalated_or_updated > 0
        ? `${result.escalated_or_updated} overdue case(s) escalated.`
        : "No new overdue escalations.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to run escalations");
    } finally {
      setBusy(false);
    }
  };

  const saveAssignment = async () => {
    if (!detail || !officer) return;
    setBusy(true);
    setError("");
    try {
      await api.assignIssue(detail.id, officer, detail.department ?? "");
      await Promise.all([load(), openCase(detail.id)]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to assign worker");
    } finally {
      setBusy(false);
    }
  };

  const saveResponsibility = async () => {
    if (!detail || !responsibilityAuthority.trim() || !responsibilityDepartment.trim() || !responsibilityReason.trim() || !responsibilitySource.trim()) {
      setError("Authority, department, evidence source, and reason are required to record a responsibility decision.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      await api.decideResponsibility(
        detail.id,
        responsibilityDecision,
        {
          authority: responsibilityAuthority,
          department: responsibilityDepartment,
          reason: responsibilityReason,
          source: responsibilitySource,
          jurisdiction: responsibilityJurisdiction || undefined,
          service_area: responsibilityServiceArea || undefined,
          local_office: responsibilityOffice || undefined,
          supervising_authority: responsibilitySupervisor || undefined,
          official_contact: responsibilityContact || undefined,
          source_url: responsibilitySourceUrl || undefined,
          last_verified_date: responsibilityVerifiedDate || undefined,
          coordination_status: responsibilityCoordStatus,
          coordination_note: responsibilityCoordNote || undefined,
        },
      );
      setResponsibilityReason("");
      await Promise.all([load(), openCase(detail.id)]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to save responsibility decision");
    } finally {
      setBusy(false);
    }
  };

  const researchIssueResponsibility = async () => {
    if (!detail) return;
    setResearchBusy(true);
    setError("");
    try {
      const updated = await api.researchIssueResponsibility(detail.id, true);
      setDetail(updated);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to re-analyze responsibility");
    } finally {
      setResearchBusy(false);
    }
  };

  const refreshAuthorityKb = async () => {
    setResearchBusy(true);
    setError("");
    try {
      const result = await api.refreshAuthorityKnowledgeBase(true);
      setAuthoritiesKb(result.authorities);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to refresh Bengaluru authority sources");
    } finally {
      setResearchBusy(false);
    }
  };

  const updateStatus = async (nextStatus: string) => {
    if (!detail) return;
    if ((nextStatus === "resolved" || nextStatus === "awaiting_verification") && !officialResponse.trim()) {
      setError("Add a citizen-facing resolution report / explanation before sending for confirmation or marking resolved.");
      return;
    }
    if (nextStatus === "resolved" && detail.field_work_evidence.length === 0 && detail.completion_evidence.length === 0) {
      setError("Upload or capture completion evidence before marking this issue resolved.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      await api.updateStatus(detail.id, nextStatus, user?.name ?? "Admin Console", note || undefined, officialResponse || undefined);
      setNote("");
      setOfficialResponse("");
      await Promise.all([load(), openCase(detail.id)]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to update case status");
    } finally {
      setBusy(false);
    }
  };

  const sendOfficialResponse = async () => {
    if (!detail || !officialResponse.trim()) return;
    setBusy(true);
    setError("");
    try {
      await api.addOfficialResponse(detail.id, officialResponse);
      setOfficialResponse("");
      await openCase(detail.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to send official response");
    } finally {
      setBusy(false);
    }
  };

  const captureWorkEvidence = async (capture: { file: File; latitude: number; longitude: number }) => {
    if (!detail) return;
    setBusy(true);
    setError("");
    try {
      await api.uploadAdminWorkEvidence(detail.id, capture.file, capture.latitude, capture.longitude, evidenceNote || undefined, "after", "live_camera");
      setEvidenceNote("");
      await Promise.all([load(), openCase(detail.id)]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to attach work evidence");
    } finally {
      setBusy(false);
    }
  };

  const uploadWorkEvidenceFile = async (file?: File) => {
    if (!detail || !file) return;
    setBusy(true);
    setError("");
    try {
      const lat = detail.latitude ?? 12.9716;
      const lon = detail.longitude ?? 77.5946;
      await api.uploadAdminWorkEvidence(detail.id, file, lat, lon, evidenceNote || "Uploaded by Government/Admin", "after", "admin_upload");
      setEvidenceNote("");
      await Promise.all([load(), openCase(detail.id)]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to upload completion evidence");
    } finally {
      setBusy(false);
    }
  };

  const decideEvidence = async (evidenceId: number, approved: boolean) => {
    if (!detail) return;
    if (!officialResponse.trim()) {
      setError("Add a citizen-facing explanation before deciding completion evidence.");
      return;
    }
    setEvidenceDecisionBusy(evidenceId);
    setError("");
    try {
      await api.decideCompletionEvidence(detail.id, evidenceId, approved, note || undefined, officialResponse);
      setNote("");
      setOfficialResponse("");
      await Promise.all([load(), openCase(detail.id)]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to process evidence decision");
    } finally {
      setEvidenceDecisionBusy(null);
    }
  };

  const issueWorkerById = useMemo(() => {
    const map = new Map<number, WorkerRoster>();
    for (const worker of workers) map.set(worker.id, worker);
    return map;
  }, [workers]);

  return (
    <div className="admin-layout flex min-h-screen">
      <aside className="admin-sidebar hidden md:flex md:w-[245px] shrink-0 flex-col p-4 sticky top-0 h-screen">
        <Link to="/" className="flex items-center gap-3 px-2 py-3"><div className="brand-mark !shadow-none">CF</div><div><div className="font-display font-extrabold text-white">CivicFix</div><div className="text-[10px] text-slate-400">Municipal command center</div></div></Link>
        <div className="text-[10px] uppercase tracking-[.16em] text-slate-500 px-3 mt-7 mb-2">Workspace</div>
        <nav className="space-y-1">
          {([["overview", "Operations overview"], ["cases", "All complaints"], ["workers", "Internal staff"], ["authorities", "Authority KB (Bengaluru)"]] as const).map(([value, label]) => <button key={value} onClick={() => setView(value)} className={`admin-nav w-full text-left px-3 py-2.5 text-sm ${view === value ? "active" : ""}`}>{label}</button>)}
        </nav>
        <div className="mt-auto rounded-2xl bg-white/5 border border-white/10 p-4"><div className="text-[10px] uppercase tracking-widest text-slate-500">Signed in</div><div className="mt-2 text-sm font-semibold text-white truncate">{user?.name}</div><div className="text-xs text-slate-400 mt-1 truncate">{user?.email}</div></div>
      </aside>

      <main className="flex-1 min-w-0">
        <div className="sticky top-0 z-30 bg-white/95 backdrop-blur border-b border-slate-200">
          <div className="max-w-[1550px] mx-auto px-5 md:px-8 py-4">
            <div className="flex flex-wrap gap-3 items-center"><div className="md:hidden font-display font-extrabold text-lg">CivicFix</div><div className="relative flex-1 min-w-[250px]"><input className="input-ui !rounded-xl" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search issue ID, complaint, citizen, phone or location…" /></div><button onClick={() => void runEscalations()} disabled={busy} className="btn-secondary !py-2.5">Run escalations</button><button onClick={exportCsv} className="btn-secondary !py-2.5">Export CSV</button><Link to="/" className="text-sm font-semibold text-slate-500 hover:text-slate-800">Exit</Link></div>
            <nav className="admin-mobile-nav md:hidden" aria-label="Government/Admin dashboard">
              {([["overview", "Overview"], ["cases", "Complaints"], ["workers", "Internal staff"], ["authorities", "Authority KB"]] as const).map(([value, label]) => (
                <button key={value} type="button" className={view === value ? "active" : ""} onClick={() => setView(value)}>{label}</button>
              ))}
            </nav>
            <div className={`admin-filter-bar ${filtersOpen ? "open" : ""}`}>
              <button type="button" className="admin-filter-toggle md:hidden" aria-expanded={filtersOpen} onClick={() => setFiltersOpen((open) => !open)}>
                {filtersOpen ? "Hide filters" : "Filters"}
              </button>
              <div className="admin-filter-controls">
                <select value={status} onChange={(event) => setStatus(event.target.value)} className="input-ui !w-auto !py-2 text-sm">
                  <option value="all">All statuses</option><option value="pending">Pending reports</option><option value="open">New</option><option value="assigned">Assigned</option><option value="in_progress">Work in progress</option><option value="awaiting_verification">Awaiting verification</option><option value="disputed">Under review</option><option value="reopened">Reopened</option><option value="resolved">Resolved</option><option value="rejected">Closed</option>
                </select>
                <select value={priority} onChange={(event) => setPriority(event.target.value)} className="input-ui !w-auto !py-2 text-sm">
                  <option value="all">All priority</option><option value="CRITICAL">Urgent</option><option value="HIGH">High</option><option value="MEDIUM">Medium</option><option value="LOW">Low</option>
                </select>
                <select value={category} onChange={(event) => setCategory(event.target.value)} className="input-ui !w-auto !py-2 text-sm">
                  <option value="all">All categories</option>{Object.entries(CATEGORY_LABELS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
                </select>
                <select value={department} onChange={(event) => setDepartment(event.target.value)} className="input-ui !w-auto !py-2 text-sm">
                  <option value="all">All service units</option>{DEPARTMENT_NAMES.map((name) => <option key={name} value={name}>{name}</option>)}
                </select>
                <select value={authorityFilter} onChange={(event) => setAuthorityFilter(event.target.value)} className="input-ui !w-auto !py-2 text-sm">
                  <option value="all">All responsible authorities</option>{authorities.map((authority) => <option key={authority} value={authority}>{authority}</option>)}
                </select>
                <select value={sort} onChange={(event) => setSort(event.target.value as typeof sort)} className="input-ui !w-auto !py-2 text-sm">
                  <option value="attention">Attention first</option><option value="priority">Priority first</option><option value="newest">Newest first</option>
                </select>
              </div>
            </div>
          </div>
        </div>

        <div className="max-w-[1550px] mx-auto px-5 md:px-8 py-7">
          {error && <div className="citizen-alert mb-5">{error}</div>}

          {view === "overview" && <>
            <section className="grid sm:grid-cols-2 xl:grid-cols-4 gap-3">
              <button type="button" className="admin-metric-card" onClick={() => showMetricFilter("all")}>
                <span>Total reports</span><strong>{metrics?.total_complaints ?? "—"}</strong><small>Open all reported issues</small>
              </button>
              <button type="button" className="admin-metric-card" onClick={() => showMetricFilter("pending")}>
                <span>Pending reports</span><strong>{pendingIssueCount ?? "—"}</strong><small>Not yet resolved or closed</small>
              </button>
              <button type="button" className="admin-metric-card urgent" onClick={() => showMetricFilter("all", "CRITICAL")}>
                <span>Urgent reports</span><strong>{metrics?.critical_issues ?? "—"}</strong><small>Critical priority issues</small>
              </button>
              <button type="button" className="admin-metric-card resolved" onClick={() => showMetricFilter("resolved")}>
                <span>Resolved reports</span><strong>{metrics?.resolved_issues ?? "—"}</strong><small>View completed work</small>
              </button>
            </section>

            <section className="mt-6 grid lg:grid-cols-[1.1fr_.9fr] gap-5">
              <div className="card p-5">
                <div className="text-[11px] uppercase tracking-widest text-slate-400">Recurring intelligence</div>
                <h2 className="font-display text-2xl font-bold mt-1">Civic hotspots</h2>
                <p className="text-sm text-slate-500 mt-2">Clusters combine mapped records within 250 metres and are calculated from current database records.</p>
                {hotspots.length ? (
                  <div className="mt-4 grid sm:grid-cols-2 gap-3">
                    {hotspots.slice(0, 6).map((hotspot, index) => (
                      <div key={`${hotspot.latitude}-${hotspot.longitude}`} className="rounded-2xl border border-slate-200 p-4">
                        <div className="flex items-center justify-between gap-3"><strong>Hotspot {index + 1}</strong><span className="tag bg-red-50 text-red-700">{hotspot.complaint_count} reports</span></div>
                        <div className="mt-2 font-mono text-xs text-slate-500">{hotspot.latitude.toFixed(4)}, {hotspot.longitude.toFixed(4)}</div>
                        <div className="mt-3 text-xs text-slate-500">{hotspot.categories.map((categoryKey) => CATEGORY_LABELS[categoryKey] ?? categoryKey).join(", ")}</div>
                      </div>
                    ))}
                  </div>
                ) : <div className="mt-4 rounded-xl border border-dashed border-slate-200 p-5 text-sm text-slate-400">No geographic hotspots with at least two mapped cases.</div>}
              </div>
              <div className="card p-5">
                <div className="text-[11px] uppercase tracking-widest text-slate-400">Department performance</div>
                <h2 className="font-display text-2xl font-bold mt-1">Issue distribution</h2>
                <div className="mt-4 space-y-3">
                  {Object.entries(metrics?.by_department ?? {}).sort((a, b) => b[1] - a[1]).map(([department, count]) => (
                    <div key={department}>
                      <div className="flex items-center justify-between gap-3 text-sm"><span className="text-slate-600">{department}</span><strong>{count}</strong></div>
                      <div className="mt-1 h-2 rounded-full bg-slate-100"><div className="h-2 rounded-full bg-emerald-600" style={{ width: `${metrics?.total_civic_issues ? Math.max(4, (count / metrics.total_civic_issues) * 100) : 0}%` }} /></div>
                    </div>
                  ))}
                  {!Object.keys(metrics?.by_department ?? {}).length && <div className="text-sm text-slate-400">No department distribution available.</div>}
                </div>
                <p className="mt-5 border-t border-slate-100 pt-4 text-sm text-slate-600">
                  On-time resolution: <strong>{metrics ? `${metrics.sla_compliance_pct}%` : "—"}</strong>
                </p>
              </div>
            </section>

            <section className="grid xl:grid-cols-[1.1fr_.9fr] gap-5 mt-6">
              <div className="card overflow-hidden">
                <div className="p-5 border-b border-slate-200">
                  <div className="text-[11px] uppercase tracking-widest text-slate-400">Attention queue</div>
                  <div className="font-display text-2xl font-bold mt-1">Cases needing municipal attention</div>
                </div>
                <div className="divide-y divide-slate-100">
                  {escalation.length ? escalation.map((issue) => (
                    <button key={issue.id} type="button" onClick={() => void openCase(issue.id)} className="w-full text-left p-4 hover:bg-slate-50">
                      <div className="flex items-start justify-between gap-3">
                        <div>
                          <div className="font-mono text-xs text-slate-500">{issue.issue_code}</div>
                          <div className="font-semibold mt-1">{issue.representative_text}</div>
                          <div className="text-xs text-slate-500 mt-2">{CATEGORY_LABELS[issue.category]} · {issue.assigned_to ?? "Awaiting internal assignment"}</div>
                        </div>
                        <span className={`tag border ${priorityClass(issue.priority_band)}`}>{issue.priority_band} · {issue.priority_score}</span>
                      </div>
                      <div className="flex items-center justify-between mt-3 text-xs">
                        <span className="text-slate-400">{ageLabel(issue.created_at)} old · {issue.complaint_count} report{issue.complaint_count === 1 ? "" : "s"}</span>
                        <span className={`tag border ${statusClass(issue.status)}`}>{STATUS_LABELS[issue.status]}</span>
                      </div>
                    </button>
                  )) : <div className="p-6 text-sm text-slate-400">No critical or at-risk cases in the current filter.</div>}
                </div>
              </div>
              <div className="card overflow-hidden">
                <div className="p-5 border-b border-slate-200 flex items-center justify-between gap-3">
                  <div>
                    <div className="text-[11px] uppercase tracking-widest text-slate-400">Operations map</div>
                    <div className="font-display text-2xl font-bold mt-1">Where reports are happening</div>
                  </div>
                  <button type="button" className="btn-secondary !py-2" onClick={() => setMapExpanded((expanded) => !expanded)}>
                    {mapExpanded ? "Collapse map" : "Expand map"}
                  </button>
                </div>
                <div className={`admin-map ${mapExpanded ? "expanded" : ""}`}>
                  <OperationsMap points={points} selectedId={detail?.id ?? null} onSelect={(id) => void openCase(id)} />
                </div>
              </div>
            </section>
          </>}

          {view === "cases" && <section className="card overflow-hidden"><div className="p-5 border-b border-slate-200 flex flex-wrap items-end justify-between gap-3"><div><div className="text-[11px] uppercase tracking-widest text-slate-400">All complaints</div><h1 className="font-display text-3xl font-extrabold mt-1">Reported issues</h1><p className="text-sm text-slate-500 mt-2">Open an issue for AI classification, Bengaluru authority intelligence, internal staff assignment, evidence, deadlines, and resolution reporting.</p></div><div className="text-sm text-slate-400">{ordered.length} issues</div></div>{loading ? <div className="p-8 text-sm text-slate-400">Loading reported issues…</div> : ordered.length ? <div className="divide-y divide-slate-100">{ordered.map((issue) => <button key={issue.id} type="button" onClick={() => void openCase(issue.id)} className="w-full text-left p-4 hover:bg-slate-50"><div className="flex flex-wrap items-start justify-between gap-3"><div className="min-w-0"><div className="flex flex-wrap items-center gap-2"><span className="font-mono text-xs font-bold text-slate-500">{issue.issue_code}</span>{issue.is_simulated && <span className="tag bg-amber-50 text-amber-800 border border-amber-200 text-[10px]">SIMULATED</span>}</div><div className="font-semibold text-slate-800 mt-1">{issue.representative_text}</div><div className="text-xs text-slate-500 mt-2">{CATEGORY_LABELS[issue.category]} · {issue.location_text_raw ?? "Mapped location"} · {issue.responsibility_result?.responsible_organization ?? issue.responsibility_result?.suggested_authority ?? "Authority pending review"}</div></div><div className="flex items-center gap-2"><span className={`tag border ${priorityClass(issue.priority_band)}`}>{issue.priority_band} · {issue.priority_score}</span><span className={`tag border ${statusClass(issue.status)}`}>{STATUS_LABELS[issue.status]}</span></div></div><div className="flex flex-wrap gap-4 text-xs text-slate-400 mt-3"><span>{issue.complaint_count} citizen report{issue.complaint_count === 1 ? "" : "s"}</span><span>{issue.assigned_to ? `Assigned staff: ${issue.assigned_to}` : "Assigned staff: category queue"}</span><span>{issue.department ?? "No service unit"}</span><span>On-time resolution: {issue.sla_record?.state ?? "—"}</span><span>{ageLabel(issue.created_at)} old</span></div></button>)}</div> : <div className="p-8 text-sm text-slate-400">No issues match the current filters.</div>}</section>}

          {view === "workers" && <section><div className="flex flex-wrap items-end justify-between gap-3"><div><div className="text-[11px] uppercase tracking-[.2em] text-emerald-700 font-bold">Internal staff roster</div><h1 className="font-display text-3xl md:text-4xl font-extrabold mt-1">Staff assignments and capacity</h1><p className="text-sm text-slate-500 mt-2">Government/Admin manages these internal staff records and assigns them to complaints. Staff records do not have a separate sign-in or dashboard.</p></div></div><div className="grid md:grid-cols-2 gap-4 mt-5">{workerSummary.map((summary) => <div key={summary.category} className={`card p-5 ${category === summary.category ? "border-emerald-300 ring-2 ring-emerald-50" : ""}`}><div className="flex items-start justify-between gap-3"><div><div className="text-[10px] uppercase tracking-widest text-slate-400">{summary.department}</div><h2 className="font-display text-2xl font-bold mt-1">{summary.label}</h2></div><span className="tag bg-slate-100 text-slate-600">{summary.queue} queued</span></div><div className="space-y-3 mt-5">{summary.members.map((worker) => <div key={worker.id} className="rounded-2xl border border-slate-200 bg-slate-50/70 p-4"><div className="flex items-start justify-between gap-3"><div><div className="font-semibold text-slate-800">{worker.name}</div><div className="text-xs text-slate-500 mt-1">{worker.email}</div></div><span className={`rounded-full border px-2.5 py-1 text-[11px] font-semibold ${availabilityClass(worker.availability_status)}`}>{worker.availability_status.replaceAll("_", " ")}</span></div><div className="grid grid-cols-3 gap-2 mt-3 text-center text-xs"><div className="rounded-xl bg-white border border-slate-200 p-2"><div className="text-slate-400">Active</div><div className="font-mono font-bold mt-1">{worker.active_cases}</div></div><div className="rounded-xl bg-white border border-slate-200 p-2"><div className="text-slate-400">Queue</div><div className="font-mono font-bold mt-1">{worker.queued_cases}</div></div><div className="rounded-xl bg-white border border-slate-200 p-2"><div className="text-slate-400">Capacity</div><div className="font-mono font-bold mt-1">3</div></div></div>{worker.current_issue_codes.length > 0 && <div className="flex flex-wrap gap-1.5 mt-3">{worker.current_issue_codes.map((code) => <span key={code} className="tag bg-white text-slate-600 border border-slate-200">{code}</span>)}</div>}</div>)}</div></div>)}</div></section>}

          {view === "authorities" && (
            <section>
              <div className="flex flex-wrap items-end justify-between gap-3">
                <div>
                  <div className="text-[11px] uppercase tracking-[.2em] text-emerald-700 font-bold">Bengaluru-first civic intelligence</div>
                  <h1 className="font-display text-3xl md:text-4xl font-extrabold mt-1">Bengaluru Authority Knowledge Base</h1>
                  <p className="text-sm text-slate-500 mt-2">
                    Source-backed public, utility, highway, transit, and concessionaire records used for responsibility matching. Complaint-specific ward/subdivision boundaries remain unverified unless operator GeoJSON data is supplied.
                  </p>
                </div>
                <button type="button" className="btn-primary" disabled={researchBusy} onClick={() => void refreshAuthorityKb()}>
                  {researchBusy ? "Checking official portals…" : "Research & verify official sources"}
                </button>
              </div>
              <div className="grid md:grid-cols-2 gap-4 mt-5">
                {authoritiesKb.map((auth) => (
                  <article key={auth.id} className="card p-5">
                    <div className="flex items-start justify-between gap-3">
                      <div>
                        <div className="text-[10px] uppercase tracking-widest text-slate-400">{auth.organization_type.replaceAll("_", " ")}</div>
                        <h2 className="font-display text-xl font-bold mt-1">{auth.organization_name}</h2>
                        <div className="text-xs font-medium text-slate-600 mt-1">{auth.department}</div>
                      </div>
                      <span className="tag bg-emerald-50 text-emerald-700 border border-emerald-200">{auth.verification_status.replaceAll("_", " ")}</span>
                    </div>
                    <div className="mt-3 text-xs text-slate-600 space-y-1.5">
                      <div><strong>Categories:</strong> {auth.responsibility_categories.map((c) => CATEGORY_LABELS[c] ?? c).join(", ")}</div>
                      <div><strong>Jurisdiction:</strong> {auth.geographic_jurisdiction}</div>
                      <div><strong>Office / subdivision:</strong> {auth.office_or_subdivision ?? "Not verified at complaint-ward level"}</div>
                      <div><strong>Verified grievance channel:</strong> {auth.official_contact ?? "Unverified — manual check required"}</div>
                      <div>
                        <strong>Source:</strong>{" "}
                        <a href={auth.source_url} target="_blank" rel="noreferrer" className="underline text-indigo-700">
                          {auth.source_title}
                        </a>{" "}
                        · Checked {auth.last_checked_date}
                      </div>
                      {auth.live_retrieval && (
                        <div className="rounded-lg bg-slate-50 border border-slate-200 p-2 mt-2">
                          <strong>Live retrieval:</strong> {auth.live_retrieval.retrieval_mode.replaceAll("_", " ")}
                          {auth.live_retrieval.http_status ? ` (HTTP ${auth.live_retrieval.http_status})` : ""}
                          {auth.live_retrieval.retrieved_title ? ` — ${auth.live_retrieval.retrieved_title}` : ""}
                          {auth.live_retrieval.error ? ` (${auth.live_retrieval.error})` : ""}
                        </div>
                      )}
                    </div>
                  </article>
                ))}
              </div>
            </section>
          )}
        </div>

        {detail && <div className="fixed inset-0 z-[5000] bg-slate-950/30 backdrop-blur-[1px] p-3 md:p-6 overflow-y-auto" onClick={() => setDetail(null)}><div className="max-w-[1150px] mx-auto bg-white rounded-[28px] shadow-2xl border border-slate-200 overflow-hidden" onClick={(event) => event.stopPropagation()}><div className="p-5 md:p-7 border-b border-slate-200"><div className="flex flex-wrap items-start justify-between gap-4"><div><div className="flex flex-wrap items-center gap-2"><span className="font-mono text-sm font-bold text-slate-500">{detail.issue_code}</span><span className={`tag border ${priorityClass(detail.priority_band)}`}>{detail.priority_band} · {detail.priority_score}</span><span className={`tag border ${statusClass(detail.status)}`}>{STATUS_LABELS[detail.status]}</span>{detail.assignment_source && <span className="tag bg-indigo-50 text-indigo-700 border border-indigo-100">{detail.assignment_source}</span>}</div><h2 className="font-display text-3xl font-extrabold mt-3">{detail.representative_text}</h2><p className="text-sm text-slate-500 mt-2">{CATEGORY_LABELS[detail.category]} · {detail.department ?? "No department"} · {detail.complaint_count} citizen report{detail.complaint_count === 1 ? "" : "s"}</p></div><button className="btn-secondary" onClick={() => setDetail(null)}>Close</button></div></div>

          <div className="p-5 md:p-7 space-y-5">
            <div className="grid md:grid-cols-4 gap-3"><div className="card-soft p-4"><div className="text-[10px] uppercase tracking-widest text-slate-400">Assigned worker</div><div className="font-semibold mt-1">{detail.assigned_to ?? "Category queue"}</div><div className="text-xs text-slate-500 mt-1">{detail.assignment_note ?? "AI router decides from live capacity."}</div></div><div className="card-soft p-4"><div className="text-[10px] uppercase tracking-widest text-slate-400">SLA</div><div className="font-semibold mt-1">{detail.sla_record?.state ?? "—"}</div><div className="text-xs text-slate-500 mt-1">Due {detail.sla_record?.due_at ? new Date(detail.sla_record.due_at).toLocaleString() : "—"}</div></div><div className="card-soft p-4"><div className="text-[10px] uppercase tracking-widest text-slate-400">250 m zone</div><div className="font-semibold mt-1">{nearbyCount} mapped cases</div><div className="text-xs text-slate-500 mt-1">Geographic context only</div></div><div className="card-soft p-4"><div className="text-[10px] uppercase tracking-widest text-slate-400">Created</div><div className="font-semibold mt-1">{new Date(detail.created_at).toLocaleString()}</div><div className="text-xs text-slate-500 mt-1">{ageLabel(detail.created_at)} old</div></div></div>

            <section className="card p-5">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="text-[11px] uppercase tracking-widest text-slate-400">Civic Responsibility Intelligence</div>
                  <h3 className="font-display text-2xl font-bold mt-1">Jurisdiction and ownership review</h3>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  {(detail.is_simulated || detail.responsibility_result?.simulated) && <span className="tag bg-amber-50 text-amber-800 border border-amber-200">SIMULATED DEMO DATA</span>}
                  <button type="button" className="btn-secondary !py-1.5 text-xs" disabled={researchBusy} onClick={() => void researchIssueResponsibility()}>
                    {researchBusy ? "Researching…" : "Re-analyze & check sources"}
                  </button>
                </div>
              </div>
              {detail.responsibility_result ? (
                <>
                  <div className="grid md:grid-cols-3 gap-3 mt-4 text-sm">
                    <div className="card-soft p-3"><span className="block text-xs text-slate-400">Responsible organization</span><strong>{detail.responsibility_result.responsible_organization ?? detail.responsibility_result.authority ?? detail.responsibility_result.suggested_authority ?? "Not identified"}</strong></div>
                    <div className="card-soft p-3"><span className="block text-xs text-slate-400">Department</span><strong>{detail.responsibility_result.department ?? detail.responsibility_result.suggested_department ?? "Not identified"}</strong></div>
                    <div className="card-soft p-3"><span className="block text-xs text-slate-400">Verification</span><strong>{detail.responsibility_result.verification_status}</strong></div>
                    <div className="card-soft p-3"><span className="block text-xs text-slate-400">Geographic jurisdiction</span><strong>{detail.responsibility_result.geographic_jurisdiction ?? "Not verified"}</strong></div>
                    <div className="card-soft p-3"><span className="block text-xs text-slate-400">Ward / zone</span><strong>{detail.responsibility_result.ward ?? "Unknown"} / {detail.responsibility_result.zone ?? "Unknown"}</strong></div>
                    <div className="card-soft p-3"><span className="block text-xs text-slate-400">Service area / subdivision</span><strong>{detail.responsibility_result.service_area ?? "Unknown"}</strong></div>
                    <div className="card-soft p-3"><span className="block text-xs text-slate-400">Responsible local office</span><strong>{detail.responsibility_result.local_office ?? "Not verified"}</strong></div>
                    <div className="card-soft p-3"><span className="block text-xs text-slate-400">Supervising authority</span><strong>{detail.responsibility_result.supervising_authority ?? "Not verified"}</strong></div>
                    <div className="card-soft p-3"><span className="block text-xs text-slate-400">Confidence</span><strong>{detail.responsibility_result.confidence == null ? "Not scored" : `${Math.round(detail.responsibility_result.confidence * 100)}%`}</strong></div>
                    <div className="card-soft p-3"><span className="block text-xs text-slate-400">Detected / reported location</span><strong>{detail.responsibility_result.detected_location?.label ?? (detail.responsibility_result.detected_location?.latitude != null && detail.responsibility_result.detected_location?.longitude != null ? `${detail.responsibility_result.detected_location.latitude}, ${detail.responsibility_result.detected_location.longitude}` : "Not supplied")}</strong></div>
                    <div className="card-soft p-3"><span className="block text-xs text-slate-400">Official channel (if verified)</span><strong>{detail.responsibility_result.official_contact ?? "Not verified"}</strong></div>
                    <div className="card-soft p-3"><span className="block text-xs text-slate-400">Authority coordination</span><strong>{detail.responsibility_result.authority_coordination?.status?.replaceAll("_", " ") ?? "not contacted"}</strong>{detail.responsibility_result.authority_coordination?.simulated && <span className="block text-[10px] text-amber-800">Simulated only</span>}</div>
                  </div>
                  <p className="text-sm text-slate-600 mt-3">{detail.responsibility_result.reason}</p>
                  <p className="text-xs text-slate-500 mt-1">Last verified: {detail.responsibility_result.last_verified_date ?? "Not recorded"} · Data source: {detail.responsibility_result.data_source ?? "No verified data configured"}</p>
                  {(detail.responsibility_result.alternative_authorities ?? []).length > 0 && (
                    <div className="mt-3 rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs text-slate-700">
                      <strong className="block mb-1">Alternative possible authorities</strong>
                      <ul className="list-disc list-inside space-y-1">
                        {detail.responsibility_result.alternative_authorities?.map((alt) => (
                          <li key={`${alt.organization}-${alt.department}`}>
                            <strong>{alt.short_name || alt.organization}</strong> ({alt.department}) · {Math.round(alt.confidence * 100)}% — {alt.reason}
                            {alt.official_contact ? ` · Channel: ${alt.official_contact}` : ""}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                  {detail.responsibility_result.official && (
                    <p className="text-xs text-slate-600 mt-2">
                      Publicly sourced official: {detail.responsibility_result.official.name ?? "Name unavailable"}
                      {detail.responsibility_result.official.designation ? ` · ${detail.responsibility_result.official.designation}` : ""}
                      {" · "}{detail.responsibility_result.official.source}
                    </p>
                  )}
                  {(detail.responsibility_result.source_reference ?? []).length > 0 && (
                    <div className="mt-3 space-y-1">
                      <div className="text-xs font-semibold text-slate-500">Evidence and source references</div>
                      {(detail.responsibility_result.source_reference ?? []).map((source, index) => (
                        <div key={`${source.title ?? source.organization}-${index}`} className="text-xs text-slate-600">
                          {source.used_for_match ? "Used for match: " : "Consulted, not match evidence: "}
                          {source.url?.startsWith("https://") ? <a className="underline" href={source.url} target="_blank" rel="noreferrer">{source.title ?? source.organization}</a> : source.title ?? source.organization}
                          {source.last_verified_date ? ` · verified ${source.last_verified_date}` : ""}
                        </div>
                      ))}
                    </div>
                  )}
                  {detail.responsibility_result.manual_review_required && <p className="mt-3 rounded-xl border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">Manual review required. This recommendation must not be presented as confirmed responsibility.</p>}
                  {detail.responsibility_result.suggested_department && detail.department && detail.responsibility_result.suggested_department.toLowerCase() !== detail.department.toLowerCase() && (
                    <p className="mt-3 rounded-xl border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">
                      Possible misrouting: current service team is “{detail.department}”; the responsibility mapping suggests “{detail.responsibility_result.suggested_department}”. Review before routing; this does not reject the complaint.
                    </p>
                  )}
                  <div className="grid md:grid-cols-2 gap-3 mt-4">
                    <input className="input-ui" value={responsibilityAuthority} onChange={(event) => setResponsibilityAuthority(event.target.value)} placeholder="Responsible authority" />
                    <input className="input-ui" value={responsibilityDepartment} onChange={(event) => setResponsibilityDepartment(event.target.value)} placeholder="Responsible department" />
                    <input className="input-ui" value={responsibilityJurisdiction} onChange={(event) => setResponsibilityJurisdiction(event.target.value)} placeholder="Geographic jurisdiction" />
                    <input className="input-ui" value={responsibilityServiceArea} onChange={(event) => setResponsibilityServiceArea(event.target.value)} placeholder="Ward, service area or subdivision" />
                    <input className="input-ui" value={responsibilityOffice} onChange={(event) => setResponsibilityOffice(event.target.value)} placeholder="Responsible local office (if verified)" />
                    <input className="input-ui" value={responsibilitySupervisor} onChange={(event) => setResponsibilitySupervisor(event.target.value)} placeholder="Supervising authority (if verified)" />
                    <input className="input-ui" value={responsibilityContact} onChange={(event) => setResponsibilityContact(event.target.value)} placeholder="Verified official contact / grievance channel" />
                    <select className="input-ui" value={responsibilityCoordStatus} onChange={(event) => setResponsibilityCoordStatus(event.target.value as typeof responsibilityCoordStatus)}>
                      <option value="not_contacted">Coordination: Not contacted yet</option>
                      <option value="contacted">Coordination: Authority contacted</option>
                      <option value="notified">Coordination: Authority notified</option>
                      <option value="assigned">Coordination: Assigned to authority</option>
                    </select>
                    <input className="input-ui" value={responsibilityCoordNote} onChange={(event) => setResponsibilityCoordNote(event.target.value)} placeholder="Coordination note (optional)" />
                    <input className="input-ui" value={responsibilitySource} onChange={(event) => setResponsibilitySource(event.target.value)} placeholder="Evidence source (required)" />
                    <input className="input-ui" value={responsibilitySourceUrl} onChange={(event) => setResponsibilitySourceUrl(event.target.value)} placeholder="Evidence URL (optional)" />
                    <label className="text-xs text-slate-500">Source last verified
                      <input className="input-ui mt-1" type="date" value={responsibilityVerifiedDate} onChange={(event) => setResponsibilityVerifiedDate(event.target.value)} />
                    </label>
                  </div>
                  <select className="input-ui mt-3" value={responsibilityDecision} onChange={(event) => setResponsibilityDecision(event.target.value as "confirm" | "override")}>
                    <option value="confirm">Confirm suggested responsibility</option>
                    <option value="override">Override recommendation</option>
                  </select>
                  <textarea className="input-ui mt-3 min-h-20" value={responsibilityReason} onChange={(event) => setResponsibilityReason(event.target.value)} placeholder="Evidence or reason for confirmation / override" />
                  <button type="button" className="btn-secondary mt-3" disabled={busy} onClick={() => void saveResponsibility()}>
                    {responsibilityDecision === "override" ? "Record responsibility override" : "Confirm responsibility"}
                  </button>
                </>
              ) : (
                <>
                  <p className="text-sm text-slate-500 mt-3">No responsibility result is available for this case. Review location and ownership data manually before routing.</p>
                  <div className="grid md:grid-cols-2 gap-3 mt-4">
                    <input className="input-ui" value={responsibilityAuthority} onChange={(event) => setResponsibilityAuthority(event.target.value)} placeholder="Responsible authority" />
                    <input className="input-ui" value={responsibilityDepartment} onChange={(event) => setResponsibilityDepartment(event.target.value)} placeholder="Responsible department" />
                    <input className="input-ui" value={responsibilityJurisdiction} onChange={(event) => setResponsibilityJurisdiction(event.target.value)} placeholder="Geographic jurisdiction" />
                    <input className="input-ui" value={responsibilityServiceArea} onChange={(event) => setResponsibilityServiceArea(event.target.value)} placeholder="Ward, service area or subdivision" />
                    <input className="input-ui" value={responsibilityOffice} onChange={(event) => setResponsibilityOffice(event.target.value)} placeholder="Responsible local office (if verified)" />
                    <input className="input-ui" value={responsibilitySource} onChange={(event) => setResponsibilitySource(event.target.value)} placeholder="Evidence source (required)" />
                  </div>
                  <select className="input-ui mt-3" value={responsibilityDecision} onChange={(event) => setResponsibilityDecision(event.target.value as "confirm" | "override")}>
                    <option value="confirm">Confirm reviewed responsibility</option>
                    <option value="override">Record responsibility override</option>
                  </select>
                  <textarea className="input-ui mt-3 min-h-20" value={responsibilityReason} onChange={(event) => setResponsibilityReason(event.target.value)} placeholder="Evidence or reason for confirmation / override" />
                  <button type="button" className="btn-secondary mt-3" disabled={busy} onClick={() => void saveResponsibility()}>
                    {responsibilityDecision === "override" ? "Record responsibility override" : "Confirm responsibility"}
                  </button>
                </>
              )}
              {detail.responsibility_audit?.length > 0 && (
                <div className="mt-5 border-t border-slate-200 pt-4">
                  <div className="text-xs uppercase tracking-widest text-slate-400">Responsibility decision audit</div>
                  <div className="mt-3 space-y-2">
                    {[...detail.responsibility_audit].reverse().map((entry) => (
                      <div key={entry.id} className="rounded-xl border border-slate-200 p-3 text-sm">
                        <div className="flex flex-wrap justify-between gap-2"><strong>{entry.decision} · {entry.authority} / {entry.department}</strong><time className="text-xs text-slate-400">{new Date(entry.created_at).toLocaleString()}</time></div>
                        <p className="mt-1 text-slate-600">{entry.actor}: {entry.reason}</p>
                        {entry.previous_result && (
                          <p className="mt-1 text-xs text-slate-500">
                            Before: {entry.previous_result.responsible_organization ?? entry.previous_result.authority ?? entry.previous_authority ?? "Unassigned"} / {entry.previous_result.department ?? entry.previous_department ?? "Unassigned"}
                            {entry.previous_result.local_office ? ` · ${entry.previous_result.local_office}` : ""}
                            {entry.previous_result.data_source ? ` · ${entry.previous_result.data_source}` : ""}
                          </p>
                        )}
                        {entry.new_result && (
                          <p className="mt-1 text-xs text-slate-500">
                            After: {entry.new_result.responsible_organization ?? entry.authority} / {entry.new_result.department ?? entry.department}
                            {entry.new_result.local_office ? ` · ${entry.new_result.local_office}` : ""}
                            {entry.new_result.data_source ? ` · ${entry.new_result.data_source}` : ""}
                          </p>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </section>

            <div className="grid md:grid-cols-2 gap-4">
              <div className="card p-5">
                <div className="text-[11px] uppercase tracking-widest text-slate-400">Deadline administration</div>
                <div className="mt-3 text-sm text-slate-600">
                  {detail.sla_record?.state === "breached"
                    ? "Overdue"
                    : detail.sla_record?.state === "at_risk"
                      ? "Deadline at risk"
                      : "Deadline active"}
                  {detail.sla_record?.escalation_level
                    ? ` · Escalation level ${detail.sla_record.escalation_level}`
                    : ""}
                </div>
                <input
                  type="datetime-local"
                  className="input-ui mt-3"
                  value={deadlineValue}
                  onChange={(event) => setDeadlineValue(event.target.value)}
                />
                <input
                  className="input-ui mt-2"
                  value={deadlineReason}
                  onChange={(event) => setDeadlineReason(event.target.value)}
                  placeholder="Reason for deadline change"
                />
                <button type="button" className="btn-secondary mt-3 w-full" disabled={busy} onClick={() => void updateDeadline()}>
                  Update deadline
                </button>
              </div>
              <div className="card p-5">
                <div className="text-[11px] uppercase tracking-widest text-slate-400">Reopen / reassign</div>
                <textarea
                  className="input-ui mt-3 min-h-20"
                  value={reopenReason}
                  onChange={(event) => setReopenReason(event.target.value)}
                  placeholder="Reason for reopening"
                />
                <select className="input-ui mt-2" value={officer} onChange={(event) => setOfficer(event.target.value)}>
                  <option value="">Keep current assignment</option>
                  {matchingWorkers.map((worker) => <option key={worker.id} value={worker.name}>{worker.name}</option>)}
                </select>
                <button type="button" className="btn-secondary mt-3 w-full" disabled={busy} onClick={() => void reopenCase()}>
                  Reopen complaint
                </button>
              </div>
            </div>

            <div className="card p-5">
              <div className="text-[11px] uppercase tracking-widest text-slate-400">Activity audit trail</div>
              {detail.activity_records?.length ? (
                <div className="mt-4 space-y-3">
                  {[...detail.activity_records].sort((a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime()).map((record) => (
                    <div key={record.id} className="rounded-xl border border-slate-200 p-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <strong className="text-sm">{record.action}</strong>
                        <time className="text-xs text-slate-400">{new Date(record.created_at).toLocaleString()}</time>
                      </div>
                      <div className="text-xs text-slate-500 mt-1">{record.actor}{record.previous_value ? ` · ${record.previous_value} → ${record.new_value ?? "—"}` : record.new_value ? ` · ${record.new_value}` : ""}</div>
                      {record.reason && <p className="text-sm text-slate-600 mt-2">{record.reason}</p>}
                    </div>
                  ))}
                </div>
              ) : (
                <div className="mt-3 text-sm text-slate-400">No activity records yet.</div>
              )}
            </div>

            <div className="grid lg:grid-cols-[1.05fr_.95fr] gap-5"><div className="card p-5"><div className="text-[11px] uppercase tracking-widest text-slate-400">Citizen reports</div><div className="space-y-3 mt-4">{detail.complaints.map((complaint) => <div key={complaint.id} className="rounded-2xl bg-slate-50 p-4"><div className="flex flex-wrap items-center justify-between gap-2"><span className="font-mono text-xs font-bold">{complaint.complaint_code}</span><span className="text-xs text-slate-400">{new Date(complaint.created_at).toLocaleString()}</span></div>{complaint.title && <div className="font-semibold text-slate-900 mt-2">{complaint.title}</div>}<p className="text-sm text-slate-700 mt-1">{complaint.raw_text}</p>            <div className="text-xs text-slate-500 mt-2">Citizen: {complaint.citizen_name ?? "Unknown"}</div>
            <div className="mt-3 rounded-xl border border-indigo-100 bg-indigo-50/60 p-3"><div className="text-xs font-semibold text-indigo-800">Category: {CATEGORY_LABELS[complaint.category ?? "other"]}{complaint.ai_predicted_category ? ` · AI suggested: ${CATEGORY_LABELS[complaint.ai_predicted_category]} (${complaint.ai_category_confidence == null ? "—" : `${Math.round(complaint.ai_category_confidence * 100)}%`})` : ""}</div>{complaint.category_correction && <div className="text-xs text-slate-600 mt-1">Citizen correction: {CATEGORY_LABELS[complaint.category_correction]}</div>}<div className="text-xs text-slate-500 mt-1">Review status: {complaint.ai_review_status ?? "not reviewed"}</div><div className="mt-3 flex flex-wrap gap-2"><select value={aiReviewCategory} onChange={(event) => setAiReviewCategory(event.target.value as IssueCategory)} className="input-ui !w-auto !py-2 text-sm">{Object.entries(CATEGORY_LABELS).map(([key,label]) => <option key={key} value={key}>{label}</option>)}</select><input value={aiReviewNote} onChange={(event) => setAiReviewNote(event.target.value)} className="input-ui !w-auto !py-2 text-sm" placeholder="Review / correction note" /><button type="button" className="btn-secondary" disabled={busy} onClick={() => void reviewComplaintCategory(complaint.complaint_code)}>Confirm / update category</button></div></div>{complaint.attachments.map((attachment) => <img key={attachment.id} src={attachmentUrl(attachment.file_path)} alt="Citizen live complaint evidence" className="mt-3 w-full max-h-72 object-cover rounded-xl" />)}</div>)}</div></div><div className="card p-5"><div className="text-[11px] uppercase tracking-widest text-slate-400">Location</div><div className="font-semibold mt-2">{detail.location_text_raw ?? "Mapped coordinates"}</div>{detail.latitude != null && detail.longitude != null && <><div className="font-mono text-xs text-slate-500 mt-2">{detail.latitude.toFixed(6)}, {detail.longitude.toFixed(6)}</div><a className="btn-secondary inline-flex mt-4" target="_blank" rel="noreferrer" href={`https://www.google.com/maps?q=${detail.latitude},${detail.longitude}`}>Open map</a></>}<div className="mt-5 h-72 rounded-2xl overflow-hidden border border-slate-200"><OperationsMap points={points.filter((point) => point.category === detail.category)} selectedId={detail.id} onSelect={(id) => void openCase(id)} /></div><div className="mt-3 text-xs text-slate-400">250 m impact zone is shown on the operations map when the case has coordinates.</div></div></div>

            <div className="card p-5">
              <div className="flex flex-wrap items-end justify-between gap-3">
                <div>
                  <div className="text-[11px] uppercase tracking-widest text-slate-400">Internal assignment</div>
                  <h3 className="font-display text-2xl font-bold mt-1">Internal staff & contractor pool</h3>
                  <p className="text-sm text-slate-500 mt-1">Only the internal staff provisioned for {CATEGORY_LABELS[detail.category]} can receive this case. Staff do not have a separate dashboard.</p>
                </div>
                {matchingWorkers.length === 0 && <span className="tag bg-red-50 text-red-700">No worker provisioned</span>}
              </div>
              <div className="grid md:grid-cols-2 gap-3 mt-4">
                {matchingWorkers.map((worker) => (
                  <label
                    key={worker.id}
                    className={`rounded-2xl border p-4 cursor-pointer ${officer === worker.name ? "border-indigo-300 bg-indigo-50/50" : "border-slate-200 bg-white"}`}
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div>
                        <input
                          type="radio"
                          name="worker"
                          value={worker.name}
                          checked={officer === worker.name}
                          onChange={() => setOfficer(worker.name)}
                          className="mr-2"
                        />
                        {worker.name}
                      </div>
                      <span className={`tag border ${availabilityClass(worker.availability_status)}`}>
                        {worker.availability_status.replaceAll("_", " ")}
                      </span>
                    </div>
                    <div className="text-xs text-slate-500 mt-2">{worker.active_cases} active · {worker.queued_cases} queued · capacity 3</div>
                    {worker.current_issue_codes.length > 0 && (
                      <div className="flex flex-wrap gap-1 mt-2">
                        {worker.current_issue_codes.map((code) => (
                          <span key={code} className="tag bg-slate-50 text-slate-500 border border-slate-200">{code}</span>
                        ))}
                      </div>
                    )}
                  </label>
                ))}
              </div>
              {detail.assigned_to ? (
                <div className="text-xs text-slate-400 mt-3">
                  Current assignment: <strong>{detail.assigned_to}</strong>
                </div>
              ) : (
                <div className="text-xs text-slate-400 mt-3">
                  No internal staff member is currently assigned. The issue stays queued when all matching personnel are at capacity.
                </div>
              )}
              <button type="button" disabled={!officer || busy} onClick={() => void saveAssignment()} className="btn-primary mt-4">
                {busy ? "Saving…" : "Assign selected staff member"}
              </button>
            </div>

            <div className="card p-5">
              <div className="text-[11px] uppercase tracking-widest text-slate-400">Resolution evidence</div>
              <h3 className="font-display text-2xl font-bold mt-1">Government/Admin work and citizen verification</h3>
              <p className="text-sm text-slate-500 mt-2">Capture geotagged work evidence with the live camera. Citizens can add a second photo so CivicFix can compare the images and locations.</p>
              <p className="text-sm text-amber-800 mt-2">A citizen-facing explanation is required before confirming or rejecting evidence; enter it in Official responses below.</p>
              {["assigned", "in_progress", "reopened"].includes(detail.status) && (
                <div className="mt-4 space-y-3">
                  <textarea className="input-ui min-h-20" value={evidenceNote} onChange={(event) => setEvidenceNote(event.target.value)} placeholder="Optional work completion evidence note" />
                  <LivePhotoCapture label="Attach live camera completion evidence" disabled={busy} onCapture={captureWorkEvidence} />
                  <label className="block rounded-xl border border-dashed border-slate-300 bg-slate-50 p-3 text-xs text-slate-600 cursor-pointer">
                    <strong className="block text-slate-800">Or upload completion evidence photo (Admin desktop)</strong>
                    <input
                      type="file"
                      accept="image/jpeg,image/png,image/webp"
                      className="mt-2 block text-xs"
                      disabled={busy}
                      onChange={(event) => {
                        void uploadWorkEvidenceFile(event.target.files?.[0]);
                        event.currentTarget.value = "";
                      }}
                    />
                  </label>
                </div>
              )}
              <div className="space-y-4 mt-4">
                {detail.completion_evidence.length ? detail.completion_evidence.map((evidence) => (
                  <div key={evidence.id}>
                    <EvidenceCard evidence={evidence} worker={evidence.matched_field_evidence_id ? issueWorkerById.get(evidence.matched_field_evidence_id) : undefined} />
                    <div className="flex flex-wrap gap-2 mt-3">
                      {(evidence.verification_status === "verified" || evidence.verification_status === "needs_review") && <>
                        <button type="button" className="btn-primary" disabled={evidenceDecisionBusy === evidence.id} onClick={() => void decideEvidence(evidence.id, true)}>{evidenceDecisionBusy === evidence.id ? "Saving…" : "Confirm completion"}</button>
                        <button type="button" className="btn-secondary !border-red-200 !text-red-700 !bg-red-50" disabled={evidenceDecisionBusy === evidence.id} onClick={() => void decideEvidence(evidence.id, false)}>Reject evidence</button>
                      </>}
                    </div>
                  </div>
                )) : <div className="rounded-2xl border border-dashed border-slate-300 p-5 text-sm text-slate-400">No citizen after-work evidence yet. Government/Admin work evidence is {detail.field_work_evidence.length ? "available below." : "not submitted yet."}</div>}
              </div>
            </div>

            {detail.field_work_evidence.length > 0 && <div className="card-soft p-5"><div className="text-[11px] uppercase tracking-widest text-slate-400">Government/Admin work evidence</div><div className="grid md:grid-cols-2 gap-4 mt-4">{detail.field_work_evidence.map((evidence) => <div key={evidence.id} className="rounded-2xl bg-white border border-slate-200 p-3"><img src={attachmentUrl(evidence.file_path)} alt="Government/Admin live work evidence" className="w-full h-56 object-cover rounded-xl" /><div className="font-mono text-xs text-slate-500 mt-2">{evidence.latitude.toFixed(6)}, {evidence.longitude.toFixed(6)}</div><div className="text-xs text-slate-400 mt-1">{new Date(evidence.uploaded_at).toLocaleString()}</div></div>)}</div></div>}

            <div className="card p-5">
              <div className="text-[11px] uppercase tracking-widest text-slate-400">Official responses to citizen</div>
              <div className="space-y-3 mt-4">{detail.official_responses.map((response) => <div key={response.id} className="rounded-xl border border-emerald-100 bg-emerald-50/50 p-3"><div className="text-xs text-slate-500">{response.author} · {new Date(response.created_at).toLocaleString()}</div><p className="text-sm text-slate-700 mt-2">{response.message}</p></div>)}</div>
              <textarea className="input-ui mt-4 min-h-24" value={officialResponse} onChange={(event) => setOfficialResponse(event.target.value)} placeholder={detail.status === "in_progress" ? "Citizen-facing update or required resolution explanation" : "Citizen-facing official response"} />
              <button type="button" className="btn-primary mt-3" disabled={busy || !officialResponse.trim()} onClick={() => void sendOfficialResponse()}>Send official response</button>
            </div>

            <div className="grid lg:grid-cols-2 gap-5">
              <div className="card p-5">
                <div className="text-[11px] uppercase tracking-widest text-slate-400">Status controls</div>
                <div className="grid sm:grid-cols-2 gap-2 mt-4">{(ADMIN_TRANSITIONS[detail.status] ?? []).map((next) => <button key={next} type="button" disabled={busy} onClick={() => void updateStatus(next)} className={`btn-secondary ${next === "resolved" ? "!bg-emerald-50 !border-emerald-200 !text-emerald-700" : ""}`}>{next.replaceAll("_", " ")}</button>)}</div>
                <textarea className="input-ui mt-4 min-h-24" value={note} onChange={(event) => setNote(event.target.value)} placeholder="Private Admin note for the audit timeline" />
              </div>
              <div className="card p-5"><div className="text-[11px] uppercase tracking-widest text-slate-400">Duplicate cluster</div><div className="font-display text-2xl font-bold mt-1">{detail.complaint_count} report{detail.complaint_count === 1 ? "" : "s"} consolidated</div><div className="space-y-2 mt-4">{detail.complaints.map((complaint) => <div key={complaint.id} className="rounded-xl bg-slate-50 p-3"><div className="flex justify-between text-xs"><span className="font-mono font-bold">{complaint.complaint_code}</span><span className="text-slate-400">{new Date(complaint.created_at).toLocaleDateString()}</span></div><div className="text-sm text-slate-600 mt-2">{complaint.raw_text}</div></div>)}</div></div>
            </div>

            <div className="card p-5"><div className="text-[11px] uppercase tracking-widest text-slate-400">Accountability timeline</div><div className="space-y-4 mt-5">{detail.status_history.map((history, index) => <div key={`${history.changed_at}-${index}`} className="flex gap-3"><div className="w-2 h-2 rounded-full bg-indigo-500 mt-2 shrink-0" /><div><div className="flex flex-wrap gap-2 items-center"><span className="font-semibold">{STATUS_LABELS[history.to_status] ?? history.to_status}</span><span className="text-xs text-slate-400">{new Date(history.changed_at).toLocaleString()}</span></div><div className="text-sm text-slate-500 mt-1">{history.note ?? "Status changed"} · {history.changed_by ?? "System"}</div></div></div>)}</div></div>
          </div>
        </div></div>}
      </main>
    </div>
  );
}
