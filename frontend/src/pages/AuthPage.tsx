import { FormEvent, useEffect, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import PageFrame from "../components/common/PageFrame";
import { useAuth } from "../auth";
import { useLanguage } from "../i18n";

function normalizePhone(value: string) {
  return value.replace(/\D/g, "").slice(-10);
}

export default function AuthPage({
  mode,
}: {
  mode: "login" | "register";
}) {
  const {
    login,
    register,
    requestCitizenOtp,
    verifyCitizenOtp,
  } = useAuth();

  const { t, language } = useLanguage();

  const navigate = useNavigate();
  const location = useLocation();

  const [portal, setPortal] = useState<
    "citizen" | "admin" | "field_officer"
  >("citizen");

  const [citizenStep, setCitizenStep] =
    useState<"details" | "otp">(
      "details",
    );
  const [citizenAuthMode, setCitizenAuthMode] =
    useState<"otp" | "password" | "register">(
      mode === "register" ? "register" : "otp",
    );

  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [otp, setOtp] = useState("");
  const [citizenPassword, setCitizenPassword] = useState("");
  const [demoOtp, setDemoOtp] =
    useState("");
  const [deliveryMode, setDeliveryMode] =
    useState("demo");
  const [expiresIn, setExpiresIn] =
    useState(0);
  const [retryAfter, setRetryAfter] =
    useState(0);

  const [adminEmail, setAdminEmail] =
    useState("");
  const [adminPassword, setAdminPassword] =
    useState("");

  const [fieldOfficerEmail, setFieldOfficerEmail] =
    useState("");
  const [fieldOfficerPassword, setFieldOfficerPassword] =
    useState("");

  const [error, setError] =
    useState("");
  const [info, setInfo] =
    useState("");
  const [busy, setBusy] =
    useState(false);

  useEffect(() => {
    if (
      expiresIn <= 0 &&
      retryAfter <= 0
    ) {
      return;
    }

    const timer =
      window.setInterval(() => {
        setExpiresIn((value) =>
          Math.max(0, value - 1),
        );
        setRetryAfter((value) =>
          Math.max(0, value - 1),
        );
      }, 1000);

    return () =>
      window.clearInterval(timer);
  }, [
    expiresIn,
    retryAfter,
  ]);

  const destination = (role: "citizen" | "admin" | "field_officer") => {
    const from = (
      location.state as {
        from?: string;
      } | null
    )?.from;
    const defaultPath = role === "admin"
      ? "/admin"
      : role === "field_officer"
        ? "/field-officer"
        : "/report";
    const allowedPath = role === "admin"
      ? from?.startsWith("/admin")
      : role === "field_officer"
        ? from?.startsWith("/field-officer")
        : ["/report", "/complaints", "/track"].some((path) => from?.startsWith(path));

    if (from && allowedPath) {
      return from;
    }

    return defaultPath;
  };

  const requestOtp = async (
    event: FormEvent,
  ) => {
    event.preventDefault();
    setError("");
    setInfo("");

    const normalized =
      normalizePhone(phone);

    if (
      normalized.length !== 10 ||
      !/^[6789]/.test(normalized)
    ) {
      setError(
        t("auth.invalidPhone"),
      );
      return;
    }

    setBusy(true);

    try {
      const response =
        await requestCitizenOtp({
          phone: normalized,
          name:
            name.trim() ||
            undefined,
          email:
            email.trim() ||
            undefined,
          language,
        });

      setPhone(normalized);
      setDemoOtp(
        response.demo_otp ?? "",
      );
      setDeliveryMode(
        response.delivery_mode,
      );
      setInfo(
        response.message ||
          t("auth.codeSent"),
      );
      setExpiresIn(
        response.expires_in_seconds,
      );
      setRetryAfter(
        response.retry_after_seconds,
      );
      setCitizenStep("otp");
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : t("auth.sendError"),
      );
    } finally {
      setBusy(false);
    }
  };

  const verifyOtp = async (
    event: FormEvent,
  ) => {
    event.preventDefault();
    setError("");
    setInfo("");

    if (
      !/^\d{6}$/.test(
        otp.trim(),
      )
    ) {
      setError(
        t("auth.invalidOtp"),
      );
      return;
    }

    setBusy(true);

    try {
      const user = await verifyCitizenOtp(
        phone,
        otp.trim(),
      );
      if (user.role !== "citizen") throw new Error("This sign-in method is for citizen accounts.");
      navigate(destination("citizen"), { replace: true });
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : t("auth.verifyError"),
      );
    } finally {
      setBusy(false);
    }
  };

  const citizenPasswordSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setError("");
    setInfo("");
    setBusy(true);
    try {
      await login(email, citizenPassword, "citizen");
      navigate(destination("citizen"), { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to sign in");
    } finally {
      setBusy(false);
    }
  };

  const citizenRegisterSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setError("");
    setInfo("");
    const normalizedPhone = phone ? normalizePhone(phone) : "";
    if (phone && (normalizedPhone.length !== 10 || !/^[6789]/.test(normalizedPhone))) {
      setError(t("auth.invalidPhone"));
      return;
    }
    setBusy(true);
    try {
      await register({
        name: name.trim(),
        email: email.trim(),
        phone: normalizedPhone || undefined,
        password: citizenPassword,
      });
      navigate(destination("citizen"), { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to create your account");
    } finally {
      setBusy(false);
    }
  };

  const fieldOfficerSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setError("");
    setInfo("");
    setBusy(true);
    try {
      await login(fieldOfficerEmail, fieldOfficerPassword, "field_officer");
      navigate(destination("field_officer"), { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to sign in");
    } finally {
      setBusy(false);
    }
  };

  const adminSubmit = async (
    event: FormEvent,
  ) => {
    event.preventDefault();
    setError("");
    setInfo("");
    setBusy(true);

    try {
      await login(adminEmail, adminPassword, "admin");
      navigate(destination("admin"), { replace: true });
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : t("auth.verifyError"),
      );
    } finally {
      setBusy(false);
    }
  };

  return (
    <PageFrame>
      <section className="auth-shell citizen-shell">
        <div className="public-page-heading">
          <div className="section-kicker">
            {t("auth.citizen")}
          </div>
          <h1>{t("auth.pageTitle")}</h1>
          <p>{t("auth.pageCopy")}</p>
        </div>

        <div className="auth-layout">
          <div className="auth-intro">
            <div className="government-panel-title">
              {t("auth.simple")}
            </div>

            <h2>
              {t("auth.easyTitle")}
            </h2>

            <p>
              {t("auth.easyCopy")}
            </p>

            <div className="auth-points">
              <div>
                <span>01</span>
                <div>
                  <strong>
                    {t("auth.point1")}
                  </strong>
                  <p>
                    {t("auth.point1Copy")}
                  </p>
                </div>
              </div>

              <div>
                <span>02</span>
                <div>
                  <strong>
                    {t("auth.point2")}
                  </strong>
                  <p>
                    {t("auth.point2Copy")}
                  </p>
                </div>
              </div>

              <div>
                <span>03</span>
                <div>
                  <strong>
                    {t("auth.point3")}
                  </strong>
                  <p>
                    {t("auth.point3Copy")}
                  </p>
                </div>
              </div>
            </div>

            <div className="auth-language-note">
              {t("auth.languageNote")} · {language.toUpperCase()}
            </div>
          </div>

          <div className="auth-card">
            <div className="portal-tabs">
              <button
                type="button"
                className={
                  portal === "citizen"
                    ? "active"
                    : ""
                }
                onClick={() => {
                  setPortal("citizen");
                  setError("");
                  setInfo("");
                }}
              >
                {t("auth.citizen")}
              </button>

              <button
                type="button"
                className={
                  portal === "admin"
                    ? "active"
                    : ""
                }
                onClick={() => {
                  setPortal("admin");
                  setError("");
                  setInfo("");
                }}
              >
                {t("auth.admin")}
              </button>

              <button
                type="button"
                className={portal === "field_officer" ? "active" : ""}
                onClick={() => {
                  setPortal("field_officer");
                  setError("");
                  setInfo("");
                }}
              >
                Service Officer
              </button>
            </div>

            {portal === "citizen" ? (
              citizenAuthMode === "register" ? (
                <form onSubmit={citizenRegisterSubmit}>
                  <div className="auth-card-heading">
                    <div className="auth-number">01</div>
                    <div>
                      <div className="section-kicker">{t("auth.citizen")}</div>
                      <h2>Create a citizen account</h2>
                    </div>
                  </div>
                  <p className="auth-note">Use an email and password to sign in. Passwords are stored as salted hashes.</p>
                  <label className="field-label">Full name</label>
                  <input className="input-ui" value={name} onChange={(event) => setName(event.target.value)} minLength={2} required autoComplete="name" />
                  <label className="field-label mt-5">Email</label>
                  <input className="input-ui" type="email" value={email} onChange={(event) => setEmail(event.target.value)} required autoComplete="email" />
                  <label className="field-label mt-5">Mobile number <span>optional</span></label>
                  <div className="phone-input-row">
                    <span>+91</span>
                    <input className="input-ui" type="tel" value={phone} onChange={(event) => setPhone(normalizePhone(event.target.value))} inputMode="numeric" maxLength={10} autoComplete="tel-national" />
                  </div>
                  <label className="field-label mt-5">Password</label>
                  <input className="input-ui" type="password" value={citizenPassword} onChange={(event) => setCitizenPassword(event.target.value)} minLength={8} required autoComplete="new-password" />
                  {error && <div className="auth-error" role="alert">{error}</div>}
                  <button type="submit" disabled={busy} className="citizen-primary-btn w-full mt-6">
                    {busy ? "Creating account…" : "Create account"}
                  </button>
                  <div className="otp-footer-row">
                    <button type="button" className="text-link-button" onClick={() => setCitizenAuthMode("password")}>Already registered? Sign in</button>
                    <Link className="text-link-button" to="/login">Use mobile OTP</Link>
                  </div>
                </form>
              ) : citizenAuthMode === "password" ? (
                <form onSubmit={citizenPasswordSubmit}>
                  <div className="auth-card-heading">
                    <div className="auth-number">01</div>
                    <div>
                      <div className="section-kicker">{t("auth.citizen")}</div>
                      <h2>Sign in with email</h2>
                    </div>
                  </div>
                  <p className="auth-note">Enter the email and password you used when creating your citizen account.</p>
                  <label className="field-label">Email</label>
                  <input className="input-ui" type="email" value={email} onChange={(event) => setEmail(event.target.value)} required autoComplete="email" />
                  <label className="field-label mt-5">Password</label>
                  <input className="input-ui" type="password" value={citizenPassword} onChange={(event) => setCitizenPassword(event.target.value)} required autoComplete="current-password" />
                  {error && <div className="auth-error" role="alert">{error}</div>}
                  <button type="submit" disabled={busy} className="citizen-primary-btn w-full mt-6">
                    {busy ? "Signing in…" : "Citizen sign in"}
                  </button>
                  <div className="otp-footer-row">
                    <button type="button" className="text-link-button" onClick={() => setCitizenAuthMode("otp")}>Use mobile OTP</button>
                    <Link className="text-link-button" to="/register">Create account</Link>
                  </div>
                </form>
              ) : citizenStep === "details" ? (
                <form
                  onSubmit={requestOtp}
                >
                  <div className="auth-card-heading">
                    <div className="auth-number">
                      01
                    </div>
                    <div>
                      <div className="section-kicker">
                        {t("auth.citizen")}
                      </div>
                      <h2>
                        {t("auth.mobileTitle")}
                      </h2>
                    </div>
                  </div>

                  <p className="auth-note">
                    {t("auth.noPassword")}
                  </p>

                  <label className="field-label">
                    {t("auth.mobile")}
                  </label>

                  <div className="phone-input-row">
                    <span>+91</span>
                    <input
                      className="input-ui"
                      value={phone}
                      onChange={(event) =>
                        setPhone(
                          normalizePhone(
                            event.target.value,
                          ),
                        )
                      }
                      inputMode="numeric"
                      maxLength={10}
                      placeholder={t(
                        "auth.mobilePlaceholder",
                      )}
                      autoFocus
                    />
                  </div>

                  <label className="field-label mt-5">
                    {t("auth.name")} {" "}
                    <span>
                      {t("auth.firstTime")}
                    </span>
                  </label>

                  <input
                    className="input-ui"
                    value={name}
                    onChange={(event) =>
                      setName(
                        event.target.value,
                      )
                    }
                    placeholder={t(
                      "auth.namePlaceholder",
                    )}
                  />

                  <label className="field-label mt-5">
                    {t("auth.email")} {" "}
                    <span>
                      {t("auth.optional")}
                    </span>
                  </label>

                  <input
                    className="input-ui"
                    type="email"
                    value={email}
                    onChange={(event) =>
                      setEmail(
                        event.target.value,
                      )
                    }
                    placeholder={t(
                      "auth.emailPlaceholder",
                    )}
                  />

                  {error && (
                    <div className="auth-error">
                      {error}
                    </div>
                  )}

                  {info && (
                    <div className="auth-info">
                      {info}
                    </div>
                  )}

                  <button
                    type="submit"
                    disabled={busy}
                    className="citizen-primary-btn w-full mt-6"
                  >
                    {busy
                      ? t(
                          "auth.sending",
                        )
                      : t(
                          "auth.sendOtp",
                        )}
                  </button>

                  {deliveryMode === "demo" && demoOtp && (
                    <div className="demo-note">
                      {t(
                        "auth.demo",
                      )}
                    </div>
                  )}

                  <div className="otp-footer-row mt-4">
                    <button type="button" className="text-link-button" onClick={() => { setCitizenAuthMode("password"); setError(""); setInfo(""); }}>
                      Use email and password
                    </button>
                    <Link className="text-link-button" to="/register">Create account</Link>
                  </div>
                </form>
              ) : (
                <form
                  onSubmit={verifyOtp}
                >
                  <div className="auth-card-heading">
                    <div className="auth-number">
                      02
                    </div>
                    <div>
                      <div className="section-kicker">
                        {t("auth.citizen")}
                      </div>
                      <h2>
                        {t("auth.otpTitle")}
                      </h2>
                    </div>
                  </div>

                  <p className="auth-note">
                    +91 {phone} · {t("auth.otpExpires")} {" "}
                    {Math.max(
                      0,
                      Math.ceil(
                        expiresIn / 60,
                      ),
                    )} {" "}
                    {t("auth.minutes")}
                  </p>

                  {info && (
                    <div className="auth-info">
                      {info}
                    </div>
                  )}

                  {demoOtp && (
                    <div className="otp-demo-box">
                      <div>
                        <span>
                          {t("auth.demoCode")}
                        </span>
                        <strong>
                          {demoOtp}
                        </strong>
                      </div>

                      <button
                        type="button"
                        onClick={() =>
                          setOtp(
                            demoOtp,
                          )
                        }
                      >
                        {t("auth.useCode")}
                      </button>
                    </div>
                  )}

                  <label className="field-label">
                    {t("auth.otp")}
                  </label>

                  <input
                    className="input-ui otp-input"
                    value={otp}
                    onChange={(event) =>
                      setOtp(
                        event.target.value
                          .replace(
                            /\D/g,
                            "",
                          )
                          .slice(0, 6),
                      )
                    }
                    inputMode="numeric"
                    maxLength={6}
                    placeholder="000000"
                    autoFocus
                  />

                  {error && (
                    <div className="auth-error">
                      {error}
                    </div>
                  )}

                  <button
                    type="submit"
                    disabled={
                      busy ||
                      expiresIn <= 0
                    }
                    className="citizen-primary-btn w-full mt-5"
                  >
                    {busy
                      ? t(
                          "auth.verifying",
                        )
                      : t(
                          "auth.verify",
                        )}
                  </button>

                  <div className="otp-footer-row">
                    <button
                      type="button"
                      className="text-link-button"
                      onClick={() => {
                        setCitizenStep(
                          "details",
                        );
                        setDemoOtp("");
                        setOtp("");
                        setError("");
                        setInfo("");
                      }}
                    >
                      {t("auth.change")}
                    </button>

                    <button
                      type="button"
                      className="text-link-button"
                      disabled={
                        retryAfter > 0 ||
                        busy
                      }
                      onClick={requestOtp}
                    >
                      {retryAfter > 0
                        ? `${t("auth.resend")} ${retryAfter}s`
                        : t("auth.resend")}
                    </button>
                  </div>
                </form>
              )
            ) : portal === "admin" ? (
              <form
                onSubmit={adminSubmit}
              >
                <div className="auth-card-heading">
                  <div className="auth-number">
                    A
                  </div>
                  <div>
                    <div className="section-kicker">
                      {t("auth.admin")}
                    </div>
                    <h2>
                      {t(
                        "auth.adminTitle",
                      )}
                    </h2>
                  </div>
                </div>

                <p className="auth-note">
                  {t("auth.adminCopy")}
                </p>

                <label className="field-label">
                  {t("auth.adminEmail")}
                </label>

                <input
                  className="input-ui"
                  type="email"
                  value={adminEmail}
                  onChange={(event) =>
                    setAdminEmail(
                      event.target.value,
                    )
                  }
                  placeholder="admin@example.com"
                  autoFocus
                />

                <label className="field-label mt-5">
                  {t("auth.password")}
                </label>

                <input
                  className="input-ui"
                  type="password"
                  value={adminPassword}
                  onChange={(event) =>
                    setAdminPassword(
                      event.target.value,
                    )
                  }
                  placeholder={t(
                    "auth.passwordPlaceholder",
                  )}
                />

                {error && (
                  <div className="auth-error">
                    {error}
                  </div>
                )}

                <button
                  type="submit"
                  disabled={busy}
                  className="citizen-primary-btn w-full mt-6"
                >
                  {busy
                    ? t(
                        "auth.verifying",
                      )
                    : t(
                        "auth.adminButton",
                      )}
                </button>

                <div className="admin-demo-note">
                  {t("auth.adminNotice")}
                </div>
              </form>
            ) : (
              <form onSubmit={fieldOfficerSubmit}>
                <div className="auth-card-heading">
                  <div className="auth-number">S</div>
                  <div><div className="section-kicker">Service Officer</div><h2>Ground Work Login</h2></div>
                </div>
                <p className="auth-note">For service-level officers who perform field work on assigned civic complaints.</p>
                <label className="field-label">Officer email</label>
                <input className="input-ui" type="email" value={fieldOfficerEmail} onChange={e=>setFieldOfficerEmail(e.target.value)} placeholder="officer@civicfix.local" autoFocus />
                <label className="field-label mt-5">Password</label>
                <input className="input-ui" type="password" value={fieldOfficerPassword} onChange={e=>setFieldOfficerPassword(e.target.value)} placeholder="Enter officer password" />
                {error && <div className="auth-error">{error}</div>}
                <button type="submit" disabled={busy} className="citizen-primary-btn w-full mt-6">{busy ? "Signing in…" : "Service Officer Login"}</button>
                <div className="admin-demo-note">Demo field accounts are included for local testing.</div>
              </form>
            )}
          </div>
        </div>
      </section>
    </PageFrame>
  );
}
