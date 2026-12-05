import {
  FormEvent,
  useEffect,
  useRef,
  useState,
} from "react";
import { useNavigate } from "react-router-dom";

import PageFrame from "../components/common/PageFrame";
import LocationPicker from "../components/map/LocationPicker";
import { useAuth } from "../auth";
import { useLanguage, SPEECH_LOCALES } from "../i18n";
import { api } from "../api";
import { CATEGORY_LABELS, type IssueCategory } from "../types";
import type {
  ComplaintClassification,
  ComplaintSubmitResponse,
  ResponsibilityResult,
} from "../types";

const MAX_IMAGE_SIZE = 8 * 1024 * 1024;
const ALLOWED_IMAGE_TYPES = [
  "image/jpeg",
  "image/png",
  "image/webp",
];

type SpeechRecognitionLike = {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onstart: (() => void) | null;
  onend: (() => void) | null;
  onerror: ((event: any) => void) | null;
  onresult: ((event: any) => void) | null;
  start: () => void;
  stop: () => void;
};

type SpeechRecognitionConstructor = new () => SpeechRecognitionLike;

function speechConstructor(): SpeechRecognitionConstructor | null {
  const browserWindow = window as unknown as {
    SpeechRecognition?: SpeechRecognitionConstructor;
    webkitSpeechRecognition?: SpeechRecognitionConstructor;
  };

  return (
    browserWindow.SpeechRecognition ??
    browserWindow.webkitSpeechRecognition ??
    null
  );
}

function factorLabel(
  key: string,
  fallback: string,
  t: (key: string) => string,
) {
  const labels: Record<string, string> = {
    severity: "priority.severity",
    recurrence: "priority.recurrence",
    location_importance:
      "priority.location",
    age: "priority.age",
    public_impact:
      "priority.publicImpact",
    image_evidence:
      "priority.imageEvidence",
  };

  return labels[key]
    ? t(labels[key])
    : fallback;
}

function Step({
  number,
  title,
  active,
  targetId,
}: {
  number: string;
  title: string;
  active: boolean;
  targetId: string;
}) {
  return (
    <button
      type="button"
      className={`report-step ${
        active ? "active" : ""
      }`}
      onClick={() => document.getElementById(targetId)?.scrollIntoView({ behavior: "smooth", block: "start" })}
    >
      <span>{number}</span>
      <strong>{title}</strong>
    </button>
  );
}

function Result({
  result,
  preview,
  onReset,
}: {
  result: ComplaintSubmitResponse;
  preview: string;
  onReset: () => void;
}) {
  const navigate = useNavigate();
  const {
    t,
    categoryLabel,
  } = useLanguage();

  const historical =
    result.historical_context;
  const responsibility = result.responsibility_result;

  const category = categoryLabel(
    result.complaint.category,
  ) || "—";

  return (
    <section className="citizen-shell citizen-page-section">
      <div className="result-banner">
        <div>
          <div className="section-kicker">
            {t("result.received")}
          </div>
          <h1>{t("result.title")}</h1>
          <p>{t("result.keep")}</p>
        </div>

        <span className="success-badge">
          {t(
            result.classification_method === "citizen-selected-fallback"
              ? "result.manualTriageComplete"
              : "result.complete",
          )}
        </span>
      </div>

      <div className="result-grid">
        <div className="citizen-paper-card result-main">
          <div className="result-id-row">
            <div>
              <div className="field-caption">
                {t("result.complaintId")}
              </div>
              <div className="result-id">
                {result.complaint.complaint_code}
              </div>
            </div>

            <div className="priority-pill">
              {result.priority_band} · {result.priority_score}/100
            </div>
          </div>

          <div className="result-quote">
            {result.complaint.title && <div className="font-bold text-slate-900 mb-1">{result.complaint.title}</div>}
            {result.complaint.raw_text}
          </div>

          {preview && (
            <img
              src={preview}
              alt={t("result.photoAlt")}
              className="result-photo"
            />
          )}

          <div className="result-facts">
            <div>
              <span>{t("result.issueType")}</span>
              <strong>{category}</strong>
              {result.predicted_category &&
              result.predicted_category !== result.complaint.category ? (
                <small>
                  {t("result.aiSuggestedCategory")}:{" "}
                  {categoryLabel(result.predicted_category)} ·{" "}
                  {Math.round((result.complaint.category_confidence ?? 0) * 100)}%{" "}
                  {t("result.confidence")}
                </small>
              ) : result.classification_method === "citizen-selected-fallback" ? (
                <small>{t("result.fallbackCategory")}</small>
              ) : (
                <small>
                  {Math.round(
                    (result.complaint.category_confidence ?? 0) * 100,
                  )}% {t("result.confidence")}
                </small>
              )}
            </div>

            {responsibility && (
              <div className="plain-card mt-4">
                <div className="section-kicker">Civic Responsibility Intelligence</div>
                <h3 className="font-semibold mt-2">Which office is responsible for fixing this?</h3>
                <div className="mt-2 text-sm font-semibold">
                  {responsibility.simulated ? "SIMULATED DEMO RESULT · " : ""}
                  {responsibility.verification_status}
                </div>
                <p className="mt-2 text-sm">
                  <strong>{responsibility.local_office ?? responsibility.responsible_organization ?? responsibility.authority ?? responsibility.suggested_authority ?? "Responsible office not verified"}</strong>
                  {responsibility.department ?? responsibility.suggested_department ? ` · ${responsibility.department ?? responsibility.suggested_department}` : ""}
                </p>
                <p className="mt-1 text-xs text-slate-500">
                  {[responsibility.geographic_jurisdiction, responsibility.ward, responsibility.zone, responsibility.service_area]
                    .filter(Boolean)
                    .join(" · ") || "Geographic jurisdiction not verified"}
                </p>
                {responsibility.official_contact && (
                  <p className="mt-1 text-xs text-slate-600">
                    <strong>Official grievance channel:</strong> {responsibility.official_contact}
                  </p>
                )}
                <p className="mt-1 text-xs text-slate-500">{responsibility.reason}</p>
                {responsibility.last_verified_date && <p className="mt-1 text-xs text-slate-500">Last checked: {responsibility.last_verified_date}</p>}
                {responsibility.official && (
                  <p className="mt-1 text-xs text-slate-500">
                    Publicly sourced official: {responsibility.official.name ?? "Name unavailable"}
                    {responsibility.official.designation ? ` · ${responsibility.official.designation}` : ""}
                    {" · "}{responsibility.official.source}
                  </p>
                )}
                {responsibility.source_reference?.map((source, index) => (
                  <p key={`${source.title ?? source.organization}-${index}`} className="mt-1 text-xs text-slate-500">
                    {source.used_for_match ? "Evidence: " : "Source consulted (not match evidence): "}
                    {source.url?.startsWith("https://") ? <a href={source.url} target="_blank" rel="noreferrer" className="underline">{source.title ?? source.organization}</a> : source.title ?? source.organization}
                  </p>
                ))}
                {(responsibility.alternative_authorities ?? []).length > 0 && (
                  <div className="mt-2 pt-2 border-t border-slate-200 text-xs text-slate-600">
                    <strong>Alternative possible authorities:</strong>
                    <ul className="mt-1 list-disc list-inside space-y-0.5">
                      {responsibility.alternative_authorities?.map((alt) => (
                        <li key={`${alt.organization}-${alt.department}`}>
                          {alt.short_name || alt.organization} ({alt.department}) — {alt.reason}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
                {responsibility.manual_review_required && (
                  <p className="mt-2 text-xs font-semibold text-amber-800">An administrator must review and confirm this recommendation.</p>
                )}
              </div>
            )}

            <div>
              <span>{t("result.case")}</span>
              <strong>{result.civic_issue_code}</strong>
              <small>
                {result.duplicate_info.is_duplicate
                  ? t("result.relatedCase")
                  : t("result.newCase")}
              </small>
            </div>

            <div>
              <span>{t("result.location")}</span>
              <strong>
                {result.complaint.location_text_raw ??
                  t("result.coordinates")}
              </strong>
              <small>
                {result.location_matched
                  ? t("result.mapped")
                  : t("result.recorded")}
              </small>
            </div>

            <div>
              <span>{t("result.inputLanguage")}</span>
              <strong>{result.input_language_name ?? "—"}</strong>
              <small>
                {result.language_confidence != null
                  ? `${Math.round(result.language_confidence * 100)}% ${t("result.confidence")}`
                  : t("result.detected")}
              </small>
            </div>

            <div>
              <span>{t("result.service")}</span>
              <strong>
                {result.sla_target_hours ?? "—"}h
              </strong>
              <small>
                {t("result.target")}
              </small>
            </div>
          </div>

          <div className="plain-card">
            <div className="section-kicker">
              {t("result.ai")}
            </div>
            <p>
              {result.ai_explanation ??
                t("result.defaultExplanation")}
            </p>
          </div>

          {result.input_language_name && (
            <div className="plain-card ai-language-card">
              <div className="section-kicker">
                {t("result.aiLanguage")}
              </div>
              <div className="ai-language-line">
                <strong>{result.input_language_name}</strong>
                <span>
                  {result.language_confidence != null
                    ? `${Math.round(result.language_confidence * 100)}% ${t("result.confidence")}`
                    : t("result.detected")}
                </span>
              </div>
              <p>{t("result.aiLanguageCopy")}</p>
            </div>
          )}
        </div>

        <aside className="result-side">
          <div className="citizen-paper-card service-card">
            <div className="section-kicker">
              {t("result.service")}
            </div>
            <div className="service-number">
              {result.sla_target_hours ?? "—"}
              <span>h</span>
            </div>
            <div className="service-muted">
              {t("result.target")}
            </div>
            <div className="service-due">
              {t("result.due")} {" "}
              {result.sla_due_at
                ? new Date(
                    result.sla_due_at,
                  ).toLocaleString()
                : "—"}
            </div>
          </div>

          <div className="citizen-paper-card">
            <div className="section-kicker">
              {t("result.priority")}
            </div>

            <div className="factor-list">
              {result.priority_breakdown.map(
                (factor) => (
                  <div key={factor.key}>
                    <div>
                      <span>
                        {factorLabel(
                          factor.key,
                          factor.label,
                          t,
                        )}
                      </span>
                      <strong>
                        {factor.points}/
                        {factor.max_points}
                      </strong>
                    </div>

                    <div className="factor-track">
                      <i
                        style={{
                          width: `${Math.min(
                            100,
                            (factor.points /
                              factor.max_points) *
                              100,
                          )}%`,
                        }}
                      />
                    </div>
                  </div>
                ),
              )}
            </div>
          </div>

          {historical && (
            <div className="citizen-paper-card">
              <div className="section-kicker">
                {t("result.history")}
              </div>

              <strong className="history-big">
                {historical.category_records.toLocaleString()}
              </strong>

              <div className="service-muted">
                {t("result.historyCopy")} {" "}
                {historical.source_period}.
              </div>

              <div className="history-share">
                {historical.category_share_pct}% · {historical.records.toLocaleString()} {t("result.referenceRecords")}
              </div>
            </div>
          )}

          <div className="citizen-paper-card next-card">
            <div className="section-kicker">
              {t("result.next")}
            </div>

            <ol>
              <li>{t("result.next1")}</li>
              <li>{t("result.next2")}</li>
              <li>{t("result.next3")}</li>
            </ol>

            <div className="result-actions">
              <button
                type="button"
                onClick={() => navigate("/complaints")}
                className="citizen-primary-btn"
              >
                {t("result.view")}
              </button>

              <button
                type="button"
                onClick={onReset}
                className="citizen-outline-btn"
              >
                {t("result.another")}
              </button>
            </div>
          </div>
        </aside>
      </div>
    </section>
  );
}

export default function ReportIssue() {
  const { user, demo } = useAuth();
  const {
    t,
    language,
    categoryLabel,
  } = useLanguage();

  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [image, setImage] =
    useState<File | null>(null);
  const [preview, setPreview] =
    useState("");
  const [latitude, setLatitude] =
    useState<number | undefined>();
  const [longitude, setLongitude] =
    useState<number | undefined>();
  const [manualLocation, setManualLocation] = useState("");
  const [locationAccuracy, setLocationAccuracy] =
    useState<number | null>(null);
  const [photoLatitude, setPhotoLatitude] =
    useState<number | undefined>();
  const [photoLongitude, setPhotoLongitude] =
    useState<number | undefined>();
  const [photoCaptureMode, setPhotoCaptureMode] = useState<"live_camera" | "demo_sample" | "upload" | "none">("none");
  const [photoLocationAccuracy, setPhotoLocationAccuracy] =
    useState<number | null>(null);

  const [listening, setListening] =
    useState(false);
  const [voiceError, setVoiceError] =
    useState("");

  const [error, setError] =
    useState("");
  const [busy, setBusy] =
    useState(false);

  const [result, setResult] =
    useState<ComplaintSubmitResponse | null>(
      null,
    );
  const [categorySuggestion, setCategorySuggestion] =
    useState<ComplaintClassification | null>(null);
  const [selectedCategory, setSelectedCategory] =
    useState<IssueCategory | "">("");
  const [classifying, setClassifying] = useState(false);
  const [classificationError, setClassificationError] = useState("");
  const [duplicateSuggestions, setDuplicateSuggestions] = useState<
    Array<{
      complaint_code: string;
      similarity: number;
      distance_meters: number | null;
      shared_terms: string[];
    }>
  >([]);
  const [probableDuplicate, setProbableDuplicate] = useState(false);
  const [responsibilityAssessment, setResponsibilityAssessment] = useState<ResponsibilityResult | null>(null);
  const [assessingResponsibility, setAssessingResponsibility] = useState(false);

  const categoryOptions: IssueCategory[] = [
    "pothole",
    "garbage",
    "streetlight",
    "drainage",
    "road_infrastructure",
    "water_supply",
    "other",
  ];

  const recognitionRef =
    useRef<SpeechRecognitionLike | null>(
      null,
    );
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const [cameraOpen, setCameraOpen] = useState(false);
  const [cameraStream, setCameraStream] =
    useState<MediaStream | null>(null);

  const locationCaptured =
    (latitude !== undefined && longitude !== undefined) ||
    manualLocation.trim().length >= 2;

  const suggestCategory = async () => {
    if (text.trim().length < 8) {
      setClassificationError(t("report.descriptionRequired"));
      return;
    }

    setClassifying(true);
    setClassificationError("");
    try {
      const suggestion = await api.classifyComplaint(text.trim(), language);
      setCategorySuggestion(suggestion);
      setSelectedCategory((current) => current || suggestion.category);
      if (locationCaptured) {
        const duplicates = await api.suggestDuplicates({
          raw_text: text.trim(),
          language,
          latitude,
          longitude,
          category: suggestion.category,
        });
        setDuplicateSuggestions(
          duplicates.suggestions.map((item) => ({
            complaint_code: item.complaint_code,
            similarity: item.similarity,
            distance_meters: item.distance_meters,
            shared_terms: item.shared_terms,
          })),
        );
        setProbableDuplicate(duplicates.probable_duplicate);
      }
    } catch (err) {
      setClassificationError(
        err instanceof Error ? err.message : t("report.aiUnavailable"),
      );
    } finally {
      setClassifying(false);
    }
  };

  useEffect(() => {
    return () => {
      recognitionRef.current?.stop();
      if (preview) {
        URL.revokeObjectURL(preview);
      }
    };
  }, [preview]);

  useEffect(() => {
    return () => {
      cameraStream?.getTracks().forEach((track) => track.stop());
    };
  }, [cameraStream]);

  const locate = () => {
    setError("");

    if (!navigator.geolocation) {
      setError(
        t("report.locationUnsupported"),
      );
      return;
    }

    navigator.geolocation.getCurrentPosition(
      (position) => {
        setLatitude(
          position.coords.latitude,
        );
        setLongitude(
          position.coords.longitude,
        );
        setManualLocation("");
        setResponsibilityAssessment(null);
        setLocationAccuracy(
          position.coords.accuracy,
        );
        setDuplicateSuggestions([]);
        setProbableDuplicate(false);
        setError("");
      },
      () => {
        setError(
          t("report.locationPermission"),
        );
      },
      {
        enableHighAccuracy: true,
        timeout: 10000,
        maximumAge: 0,
      },
    );
  };

  const selectMapLocation = (coordinates: { latitude: number; longitude: number }, label = "Selected map pin") => {
    setLatitude(coordinates.latitude);
    setLongitude(coordinates.longitude);
    setManualLocation(label);
    setLocationAccuracy(null);
    setResponsibilityAssessment(null);
    setDuplicateSuggestions([]);
    setProbableDuplicate(false);
    setError("");
  };

  const checkResponsibility = async () => {
    setAssessingResponsibility(true);
    setError("");
    try {
      let category = selectedCategory || categorySuggestion?.category;
      if (!category) {
        const classification = await api.classifyComplaint(text.trim(), language);
        setCategorySuggestion(classification);
        setSelectedCategory(classification.category);
        category = classification.category;
      }
      const result = await api.assessResponsibility({
        category,
        latitude,
        longitude,
        location: manualLocation.trim() || undefined,
        description: `${title.trim()} ${text.trim()}`.trim() || undefined,
      });
      setResponsibilityAssessment(result);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to assess civic responsibility.");
    } finally {
      setAssessingResponsibility(false);
    }
  };

  const toggleVoice = () => {
    setVoiceError("");

    if (listening) {
      recognitionRef.current?.stop();
      return;
    }

    const Constructor =
      speechConstructor();

    if (!Constructor) {
      setVoiceError(
        t("report.voiceUnsupported"),
      );
      return;
    }

    const recognition =
      new Constructor();

    recognition.lang =
      SPEECH_LOCALES[language];
    recognition.continuous = false;
    recognition.interimResults = false;

    recognition.onstart = () => {
      setListening(true);
      setVoiceError("");
    };

    recognition.onend = () => {
      setListening(false);
      recognitionRef.current = null;
    };

    recognition.onerror = (
      event,
    ) => {
      setListening(false);
      recognitionRef.current = null;

      if (
        event?.error !==
        "aborted"
      ) {
        setVoiceError(
          t("report.voiceFailed"),
        );
      }
    };

    recognition.onresult = (
      event,
    ) => {
      let transcript = "";

      for (
        let index =
          event.resultIndex;
        index <
        event.results.length;
        index += 1
      ) {
        if (
          event.results[index]
            .isFinal
        ) {
          transcript +=
            event.results[index][0]
              .transcript;
        }
      }

      const clean =
        transcript.trim();

      if (clean) {
        setCategorySuggestion(null);
        setSelectedCategory("");
        setClassificationError("");
        setText((previous) =>
          previous.trim()
            ? `${previous.trim()} ${clean}`
            : clean,
        );
      }
    };

    recognitionRef.current =
      recognition;
    recognition.start();
  };

  const handleLiveImage = (
    file: File | undefined,
    capturedLatitude?: number,
    capturedLongitude?: number,
    capturedAccuracy?: number,
  ) => {
    setError("");
    if (!file) return;

    // This handler is intentionally reachable only from the live-camera
    // This handler only accepts frames produced by the live camera.
    if (!ALLOWED_IMAGE_TYPES.includes(file.type)) {
      setImage(null);
      setPreview("");
      setError(t("report.invalidImageType"));
      return;
    }

    if (file.size > MAX_IMAGE_SIZE) {
      setImage(null);
      setPreview("");
      setError(t("report.invalidImageSize"));
      return;
    }

    if (
      capturedLatitude === undefined ||
      capturedLongitude === undefined
    ) {
      setImage(null);
      setPreview("");
      setPhotoLatitude(undefined);
      setPhotoLongitude(undefined);
      setPhotoLocationAccuracy(null);
      setError(
        "Live photo location could not be captured. Please allow location access and take the photo again.",
      );
      return;
    }

    if (preview) URL.revokeObjectURL(preview);

    setImage(file);
    setPreview(URL.createObjectURL(file));
    setPhotoCaptureMode("live_camera");
    setPhotoLatitude(capturedLatitude);
    setPhotoLongitude(capturedLongitude);
    setPhotoLocationAccuracy(capturedAccuracy ?? null);
  };

  const handleDemoImage = (file?: File) => {
    setError("");
    if (!file) return;
    if (!ALLOWED_IMAGE_TYPES.includes(file.type)) {
      setError(t("report.invalidImageType"));
      return;
    }
    if (file.size > MAX_IMAGE_SIZE) {
      setError(t("report.invalidImageSize"));
      return;
    }
    if (preview) URL.revokeObjectURL(preview);
    setImage(file);
    setPreview(URL.createObjectURL(file));
    setPhotoCaptureMode("demo_sample");
    setPhotoLatitude(undefined);
    setPhotoLongitude(undefined);
    setPhotoLocationAccuracy(null);
  };

  const handleGalleryImage = (file?: File) => {
    setError("");
    if (!file) return;
    if (!ALLOWED_IMAGE_TYPES.includes(file.type)) {
      setError(t("report.invalidImageType"));
      return;
    }
    if (file.size > MAX_IMAGE_SIZE) {
      setError(t("report.invalidImageSize"));
      return;
    }
    if (preview) URL.revokeObjectURL(preview);
    setImage(file);
    setPreview(URL.createObjectURL(file));
    setPhotoCaptureMode("upload");
    setPhotoLatitude(undefined);
    setPhotoLongitude(undefined);
    setPhotoLocationAccuracy(null);
  };

  const stopCamera = () => {
    cameraStream?.getTracks().forEach((track) => track.stop());
    setCameraStream(null);
    setCameraOpen(false);
  };

  const openLiveCamera = async () => {
    setError("");
    if (!navigator.mediaDevices?.getUserMedia) {
      setError("Live camera is not supported by this browser. Please use a modern browser with camera access.");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: "environment" }, width: { ideal: 1920 }, height: { ideal: 1080 } },
        audio: false,
      });
      setCameraStream(stream);
      setCameraOpen(true);
      requestAnimationFrame(() => {
        if (videoRef.current) {
          videoRef.current.srcObject = stream;
          videoRef.current.play().catch(() => {});
        }
      });
    } catch {
      setError("Camera access was denied or unavailable. Please allow camera permission and try again.");
    }
  };

  const captureLivePhoto = () => {
    const video = videoRef.current;
    if (!video || video.readyState < 2) {
      setError("Camera is not ready yet. Please wait a moment and try again.");
      return;
    }
    if (!navigator.geolocation) {
      setError("Location access is required for a live photo. Please enable location permission.");
      return;
    }
    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth || 1280;
    canvas.height = video.videoHeight || 720;
    const context = canvas.getContext("2d");
    if (!context) {
      setError("Could not capture the camera image. Please try again.");
      return;
    }
    context.drawImage(video, 0, 0, canvas.width, canvas.height);
    canvas.toBlob((blob) => {
      if (!blob) {
        setError("Could not create the photo. Please try again.");
        return;
      }
      const file = new File([blob], `civicfix-live-${Date.now()}.jpg`, { type: "image/jpeg" });
      navigator.geolocation.getCurrentPosition(
        (position) => {
          handleLiveImage(file, position.coords.latitude, position.coords.longitude, position.coords.accuracy);
          stopCamera();
        },
        () => setError("We could not capture the photo location. Please allow location access and try again."),
        { enableHighAccuracy: true, timeout: 10000, maximumAge: 0 },
      );
    }, "image/jpeg", 0.92);
  };

  const clearImage = () => {
    if (preview) URL.revokeObjectURL(preview);
    stopCamera();
    setPreview("");
    setImage(null);
    setPhotoCaptureMode("none");
    setPhotoLatitude(undefined);
    setPhotoLongitude(undefined);
    setPhotoLocationAccuracy(null);
  };

  const distanceBetweenMeters = (
    lat1: number, lon1: number, lat2: number, lon2: number,
  ) => {
    const earthRadius = 6371000;
    const toRadians = (value: number) => (value * Math.PI) / 180;
    const dLat = toRadians(lat2 - lat1);
    const dLon = toRadians(lon2 - lon1);
    const a = Math.sin(dLat / 2) ** 2 + Math.cos(toRadians(lat1)) * Math.cos(toRadians(lat2)) * Math.sin(dLon / 2) ** 2;
    return earthRadius * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
  };

  const submit = async (
    event: FormEvent,
  ) => {
    event.preventDefault();
    setError("");

    if (text.trim().length < 8) {
      setError(
        t("report.descriptionRequired"),
      );
      return;
    }

    if (image && photoCaptureMode === "live_camera" &&
        (photoLatitude === undefined || photoLongitude === undefined)) {
      setError(
        "Please capture a live photo with location before submitting your complaint.",
      );
      return;
    }
    if (image && photoCaptureMode === "demo_sample" && !demo) {
      setError("Sample image uploads are only available inside the isolated guest demo.");
      return;
    }

    if (!locationCaptured) {
      setError(
        t("report.locationRequired"),
      );
      return;
    }

    if (classificationError && !selectedCategory) {
      setError(t("report.selectCategoryForFallback"));
      return;
    }

    if (
      photoCaptureMode === "live_camera" &&
      photoLatitude !== undefined &&
      photoLongitude !== undefined &&
      latitude !== undefined &&
      longitude !== undefined
    ) {
      const photoDistance = distanceBetweenMeters(
        photoLatitude,
        photoLongitude,
        latitude as number,
        longitude as number,
      );
      if (photoDistance > 50) {
        setError(`Photo location is ${Math.round(photoDistance)} m away from the reported location. Please capture the civic evidence near the issue.`);
        return;
      }
    }

    setBusy(true);

    try {
      const response =
        await api.submitComplaint({
          title: title.trim() || undefined,
          raw_text: text.trim(),
          language,
          selected_category: selectedCategory || undefined,
          citizen_name:
            user?.name,
          citizen_phone:
            user?.phone ?? undefined,
          latitude,
          longitude,
          location_text: manualLocation.trim() || undefined,
          photo_latitude: photoLatitude,
          photo_longitude: photoLongitude,
          photo_capture_mode: image ? photoCaptureMode : "none",
          image,
        });

      setResult(response);
    } catch (err) {
      const message =
        err instanceof Error
          ? err.message
          : "";

      const looksLikeImageRejection = /image|photo|portrait|document|diagram|syllabus|screenshot|civic problem|visual evidence/i.test(
        message,
      );

      setError(
        looksLikeImageRejection
          ? t("report.invalidImage")
          : message || t("report.submitFailed"),
      );
    } finally {
      setBusy(false);
    }
  };

  const reset = () => {
    setResult(null);
    setTitle("");
    setText("");
    clearImage();
    setError("");
    setVoiceError("");
    setCategorySuggestion(null);
    setSelectedCategory("");
    setClassificationError("");
    setDuplicateSuggestions([]);
    setProbableDuplicate(false);
    setLatitude(undefined);
    setLongitude(undefined);
    setManualLocation("");
    setLocationAccuracy(null);
  };

  if (result) {
    return (
      <PageFrame>
        <Result
          result={result}
          preview={preview}
          onReset={reset}
        />
      </PageFrame>
    );
  }

  return (
    <PageFrame>
      <section className="report-page citizen-page-section">
        <div className="citizen-shell">
          <div className="report-header">
            <div>
              <div className="section-kicker">
                {t("report.kicker")}
              </div>

              <h1>
                {t("report.title")}
              </h1>

              <p>
                {t("report.subtitle")}
              </p>
            </div>

            <div className="report-steps">
              <Step
                number="1"
                title="Describe issue"
                active={text.length > 0}
                targetId="step-describe"
              />
              <Step
                number="2"
                title="Add photograph"
                active={Boolean(image)}
                targetId="step-photo"
              />
              <Step
                number="3"
                title="Choose location"
                active={locationCaptured}
                targetId="step-location"
              />
              <Step
                number="4"
                title="Review and submit"
                active={text.trim().length >= 8 && locationCaptured}
                targetId="step-review"
              />
            </div>
          </div>

          {error && (
            <div className="citizen-alert">
              {error}
            </div>
          )}

          <form
            onSubmit={submit}
            className="report-layout"
          >
            <div className="citizen-paper-card report-form-card">
              <div id="step-describe" className="report-stage-anchor">
              <div className="field-block">
                <label className="field-title" htmlFor="complaint-title">
                  Complaint title <span className="text-xs font-normal text-slate-400">short summary</span>
                </label>
                <input
                  id="complaint-title"
                  type="text"
                  maxLength={160}
                  value={title}
                  onChange={(event) => setTitle(event.target.value)}
                  className="input-ui mb-4"
                  placeholder="Example: Deep pothole near Indiranagar 100 Feet Road"
                />

                <label className="field-title">
                  {t("report.problem")}
                </label>

                <textarea
                  value={text}
                  onChange={(event) =>
                    {
                      setText(event.target.value);
                      setCategorySuggestion(null);
                      setSelectedCategory("");
                      setClassificationError("");
                      setDuplicateSuggestions([]);
                      setProbableDuplicate(false);
                    }
                  }
                  className="input-ui report-textarea"
                  placeholder={t(
                    "report.placeholder",
                  )}
                  minLength={8}
                />

                <div className="voice-row">
                  <button
                    type="button"
                    onClick={toggleVoice}
                    className={`voice-button ${
                      listening
                        ? "listening"
                        : ""
                    }`}
                  >
                    <span className="voice-icon">
                      {listening
                        ? "■"
                        : "●"}
                    </span>
                    {listening
                      ? t(
                          "report.stopVoice",
                        )
                      : t(
                          "report.voice",
                        )}
                  </button>

                  <span className="voice-help">
                    {t(
                      "report.voiceHelp",
                    )}
                  </span>
                </div>

                {voiceError && (
                  <div className="field-error">
                    {voiceError}
                  </div>
                )}
              </div>

              <div className="field-block">
                <label className="field-title" htmlFor="selected-category">
                  {t("report.issueType")}
                </label>
                <p className="field-help">{t("report.categoryPrompt")}</p>
                <div className="flex flex-wrap items-center gap-3">
                  <select
                    id="selected-category"
                    className="input-ui"
                    value={selectedCategory}
                    onChange={(event) => {
                      const value = event.target.value as IssueCategory | "";
                      setSelectedCategory(value);
                      if (value) setClassificationError("");
                    }}
                  >
                    <option value="">{t("report.categoryAutomatic")}</option>
                    {categoryOptions.map((category) => (
                      <option key={category} value={category}>
                        {categoryLabel(category) || CATEGORY_LABELS[category]}
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    className="text-link-button"
                    onClick={() => void suggestCategory()}
                    disabled={classifying || text.trim().length < 8}
                  >
                    {classifying
                      ? t("report.gettingAiCategory")
                      : t("report.getAiCategory")}
                  </button>
                </div>
                {categorySuggestion && (
                  <div className="mt-2 text-sm text-slate-600" aria-live="polite">
                    {t("report.aiSuggested")}:{" "}
                    <strong>
                      {categoryLabel(categorySuggestion.category) ||
                        CATEGORY_LABELS[categorySuggestion.category]}
                    </strong>{" "}
                    · {Math.round(categorySuggestion.confidence * 100)}%{" "}
                    {t("result.confidence")}
                  </div>
                )}
                {classificationError && (
                  <div className="field-error" role="status">
                    {classificationError}
                  </div>
                )}
                {duplicateSuggestions.length > 0 && (
                  <div className="mt-3 rounded-xl border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">
                    <strong>
                      {probableDuplicate
                        ? "Probable existing complaint found"
                        : "Possible related complaints"}
                    </strong>
                    <ul className="mt-2 space-y-1">
                      {duplicateSuggestions.slice(0, 3).map((match) => (
                        <li key={match.complaint_code}>
                          {match.complaint_code} · {Math.round(match.similarity * 100)}% similar
                          {match.distance_meters != null
                            ? ` · ${Math.round(match.distance_meters)} m away`
                            : ""}
                          {match.shared_terms.length
                            ? ` · ${match.shared_terms.slice(0, 3).join(", ")}`
                            : ""}
                        </li>
                      ))}
                    </ul>
                    <p className="mt-2 text-xs">
                      Review these cases before submitting. Supporting an existing complaint does not prevent a new report.
                    </p>
                  </div>
                )}
              </div>
              </div>

              <div className="form-divider" />

              <div id="step-photo" className="field-block report-stage-anchor">
                <div className="field-title">
                  {t("report.photo")}
                </div>

                <p className="field-help">
                  {t(
                    "report.photoHelp",
                  )}
                </p>

                <div className="photo-upload-row">
                  <button
                    type="button"
                    className="photo-button"
                    onClick={openLiveCamera}
                    disabled={cameraOpen}
                  >
                    {t("report.livePhoto")}
                  </button>
                  <input
                    id="issue-photo-upload"
                    className="visually-hidden-file-input"
                    type="file"
                    accept="image/jpeg,image/png,image/webp"
                    onChange={(event) => {
                      handleGalleryImage(event.target.files?.[0]);
                      event.currentTarget.value = "";
                    }}
                  />
                  <label className="photo-button gallery-photo-button" htmlFor="issue-photo-upload">
                    Choose photo
                  </label>

                  {image && (
                    <button
                      type="button"
                      onClick={clearImage}
                      className="text-link-button"
                    >
                      {t("report.clear")}
                    </button>
                  )}
                </div>

                <div className="mt-2 text-xs text-slate-500">
                  {demo
                    ? "Photos are optional. Live camera photos and gallery uploads are supported; demo sample images are fictional and are not represented as live evidence."
                    : "A photo is optional. You can take one now or choose an existing photo from your device."}
                </div>
                {demo && (
                  <label className="demo-sample-upload mt-3">
                    <span>Or choose a sample issue photograph (demo only)</span>
                    <input
                      type="file"
                      accept="image/jpeg,image/png,image/webp"
                      onChange={(event) => handleDemoImage(event.target.files?.[0])}
                    />
                    <small>Demo uploads are clearly marked and saved only in the guest demo data store.</small>
                  </label>
                )}

                {cameraOpen && (
                  <div className="mt-3 rounded-2xl border border-slate-200 bg-slate-950 p-2">
                    <video
                      ref={videoRef}
                      autoPlay
                      playsInline
                      muted
                      className="w-full max-h-[360px] rounded-xl object-cover"
                    />
                    <div className="flex flex-wrap gap-2 p-2">
                      <button type="button" onClick={captureLivePhoto} className="citizen-primary-btn">{t("report.capturePhoto")}</button>
                      <button type="button" onClick={stopCamera} className="citizen-outline-btn">{t("report.cancelCamera")}</button>
                    </div>
                  </div>
                )}

                {photoCaptureMode === "live_camera" && photoLatitude !== undefined && photoLongitude !== undefined && (
                  <div className="mt-3 text-xs text-slate-500">
                    {t("report.livePhotoLocation")}: {photoLatitude.toFixed(5)}, {photoLongitude.toFixed(5)}{photoLocationAccuracy !== null ? ` · ±${Math.round(photoLocationAccuracy)}m` : ""}
                  </div>
                )}

                {preview && (
                  <div className="upload-preview">
                    <img
                      src={preview}
                      alt={t(
                        "report.photoPreview",
                      )}
                    />
                    <div>
                      <strong>
                        {image?.name}
                      </strong>
                      <span>
                        {t(
                          "report.photoChecking",
                        )}
                      </span>
                    </div>
                  </div>
                )}
              </div>

              <div className="form-divider" />

              <div id="step-location" className="field-block report-stage-anchor">
                <div className="field-title">
                  {t("report.location")}
                </div>

                <p className="field-help">
                  Share GPS location, click the map to place a pin, or enter a nearby place name. If location permission is denied, use the map below.
                </p>

                <button
                  type="button"
                  onClick={locate}
                  className={`location-button ${
                    locationCaptured
                      ? "captured"
                      : ""
                  }`}
                >
                  <span>
                    {locationCaptured
                      ? "✓"
                      : "⌖"}
                  </span>
                  {locationCaptured
                    ? t(
                        "report.locationCaptured",
                      )
                    : t(
                        "report.useLocation",
                      )}
                </button>

                <label className="field-title manual-location-label" htmlFor="manual-location">
                  Or enter a place name
                </label>
                <input
                  id="manual-location"
                  className="input-ui"
                  type="text"
                  value={manualLocation}
                  maxLength={250}
                  onChange={(event) => {
                    setManualLocation(event.target.value);
                    setLatitude(undefined);
                    setLongitude(undefined);
                    setLocationAccuracy(null);
                    setResponsibilityAssessment(null);
                    setDuplicateSuggestions([]);
                    setProbableDuplicate(false);
                  }}
                  placeholder="Street, landmark, neighborhood, or nearby address"
                  autoComplete="street-address"
                />

                <LocationPicker
                  coordinates={latitude !== undefined && longitude !== undefined ? { latitude, longitude } : undefined}
                  onSelect={(coordinates) => selectMapLocation(coordinates)}
                />
                <div className="flex flex-wrap gap-2 mt-3">
                  {demo && (
                    <button
                      type="button"
                      className="citizen-outline-btn"
                      onClick={() => selectMapLocation(
                        { latitude: 12.9716, longitude: 77.5946 },
                        "Simulated Bengaluru sample location (demo only)",
                      )}
                    >
                      Use simulated Bengaluru demo location
                    </button>
                  )}
                  <button
                    type="button"
                    className="citizen-outline-btn"
                    onClick={() => void checkResponsibility()}
                    disabled={assessingResponsibility || text.trim().length < 8}
                  >
                    {assessingResponsibility ? "Checking…" : "Check likely responsible authority"}
                  </button>
                </div>
                {responsibilityAssessment && (
                  <div className={`mt-3 rounded-xl border p-3 text-sm ${responsibilityAssessment.misrouting_warning ? "border-amber-200 bg-amber-50 text-amber-950" : "border-emerald-100 bg-emerald-50 text-emerald-950"}`} role="status">
                    <span className="block font-semibold">Which office is responsible for fixing this?</span>
                    <strong>
                      {responsibilityAssessment.simulated ? "SIMULATED DEMO · " : ""}
                      {responsibilityAssessment.verification_status}
                    </strong>
                    <p className="mt-1">
                      <strong>{responsibilityAssessment.local_office ?? responsibilityAssessment.responsible_organization ?? responsibilityAssessment.suggested_authority ?? "Responsible office not verified"}</strong>
                      {responsibilityAssessment.department ?? responsibilityAssessment.suggested_department ? ` · ${responsibilityAssessment.department ?? responsibilityAssessment.suggested_department}` : ""}
                    </p>
                    <p className="mt-1 text-xs">
                      {[responsibilityAssessment.geographic_jurisdiction, responsibilityAssessment.ward, responsibilityAssessment.zone, responsibilityAssessment.service_area]
                        .filter(Boolean)
                        .join(" · ") || "Geographic jurisdiction not verified"}
                    </p>
                    {responsibilityAssessment.official_contact && (
                      <p className="mt-1 text-xs">
                        <strong>Official channel:</strong> {responsibilityAssessment.official_contact}
                      </p>
                    )}
                    <p className="mt-1 text-xs">{responsibilityAssessment.reason}</p>
                    {responsibilityAssessment.source_reference?.map((source, index) => (
                      <p key={`${source.title ?? source.organization}-${index}`} className="mt-1 text-xs">
                        {source.used_for_match ? "Evidence: " : "Source consulted (not match evidence): "}
                        {source.url?.startsWith("https://") ? <a href={source.url} target="_blank" rel="noreferrer" className="underline">{source.title ?? source.organization}</a> : source.title ?? source.organization}
                      </p>
                    ))}
                    {(responsibilityAssessment.alternative_authorities ?? []).length > 0 && (
                      <div className="mt-2 pt-2 border-t border-black/10 text-xs">
                        <strong>Alternative possible authorities:</strong>
                        <ul className="mt-1 list-disc list-inside space-y-0.5">
                          {responsibilityAssessment.alternative_authorities?.map((alt) => (
                            <li key={`${alt.organization}-${alt.department}`}>
                              {alt.short_name || alt.organization} ({alt.department})
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}
                    {responsibilityAssessment.manual_review_required && <p className="mt-2 text-xs font-semibold">This is not a confirmed responsibility; administrator review is required.</p>}
                    {responsibilityAssessment.misrouting_warning && <p className="mt-2 font-semibold">Possible department mismatch. The report can still be submitted for review.</p>}
                  </div>
                )}

                {locationCaptured && (
                  <div className="location-readout">
                    <strong>
                      {t(
                        "report.locationCaptured",
                      )}
                    </strong>
                    <span>
                      {latitude !== undefined && longitude !== undefined
                        ? `${latitude.toFixed(5)}, ${longitude.toFixed(5)}`
                        : manualLocation.trim()}
                    </span>
                    {locationAccuracy !== null && latitude !== undefined && (
                      <span>
                        ±{Math.round(locationAccuracy)}m
                      </span>
                    )}
                  </div>
                )}
              </div>

              <div className="form-divider" />

              <div id="step-review" className="submit-area report-stage-anchor">
                <div>
                  <strong>
                    {t("report.before")}
                  </strong>
                  <span>
                    {t("report.clear")}
                  </span>
                </div>

                <button
                  type="submit"
                  disabled={
                    busy ||
                    text.trim().length < 8 ||
                    !locationCaptured
                  }
                  className="citizen-primary-btn submit-button"
                >
                  {busy
                    ? t(
                        "report.checking",
                      )
                    : t(
                        "report.submit",
                      )}
                </button>
              </div>
            </div>

            <aside className="report-side">
              <div className="citizen-paper-card">
                <div className="section-kicker">
                  {t("report.checks")}
                </div>

                <div className="checks-list">
                  <div>
                    <strong>
                      {t("report.issueType")}
                    </strong>
                    <span>
                      {t(
                        "report.issueTypeCopy",
                      )}
                    </span>
                  </div>

                  <div>
                    <strong>
                      {t(
                        "report.locationEvidence",
                      )}
                    </strong>
                    <span>
                      {t(
                        "report.locationEvidenceCopy",
                      )}
                    </span>
                  </div>

                  <div>
                    <strong>
                      {t(
                        "report.related",
                      )}
                    </strong>
                    <span>
                      {t(
                        "report.relatedCopy",
                      )}
                    </span>
                  </div>

                  <div>
                    <strong>
                      {t(
                        "report.priority",
                      )}
                    </strong>
                    <span>
                      {t(
                        "report.priorityCopy",
                      )}
                    </span>
                  </div>
                </div>
              </div>

              <div className="citizen-paper-card report-note-card">
                <div className="section-kicker">
                  {t("report.photoRule")}
                </div>

                <p>
                  {t(
                    "report.photoRuleCopy",
                  )}
                </p>
              </div>
            </aside>
          </form>
        </div>
      </section>
    </PageFrame>
  );
}
