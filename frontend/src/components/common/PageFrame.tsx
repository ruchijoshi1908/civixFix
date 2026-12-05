import { useEffect, useState, type ReactNode } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../../auth";
import { LanguageSelect, useLanguage } from "../../i18n";
import { api } from "../../api";
import type { Notification } from "../../types";

function Icon({
  name,
}: {
  name: "report" | "list" | "home" | "user" | "logout";
}) {
  const paths = {
    report: (
      <>
        <path d="M12 5v14M5 12h14" />
        <rect x="4" y="4" width="16" height="16" rx="4" />
      </>
    ),
    list: (
      <>
        <path d="M6 7h12M6 12h12M6 17h8" />
      </>
    ),
    home: (
      <>
        <path d="m4 11 8-7 8 7" />
        <path d="M6 10v9h12v-9" />
        <path d="M10 19v-5h4v5" />
      </>
    ),
    user: (
      <>
        <circle cx="12" cy="8" r="3" />
        <path d="M5 20c.8-3.2 3.1-5 7-5s6.2 1.8 7 5" />
      </>
    ),
    logout: (
      <>
        <path d="M10 6H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h4" />
        <path d="M13 8l4 4-4 4M17 12H8" />
      </>
    ),
  };

  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      className="w-4 h-4"
      aria-hidden="true"
    >
      {paths[name]}
    </svg>
  );
}

export default function PageFrame({
  children,
  navItems,
}: {
  children: ReactNode;
  navItems?: Array<{label:string; active?:boolean; onClick:()=>void}>;
}) {
  const { user, logout } = useAuth();
  const { t } = useLanguage();
  const navigate = useNavigate();
  const location = useLocation();
  const [notifications, setNotifications] = useState<Notification[]>([]);
  const [notificationOpen, setNotificationOpen] = useState(false);
  const [notificationError, setNotificationError] = useState("");
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  useEffect(() => {
    if (!user) return;
    let active = true;
    const load = () => {
      api.getNotifications()
        .then((items) => {
          if (!active) return;
          setNotifications(items);
          setNotificationError("");
        })
        .catch((reason) => {
          if (active) {
            setNotificationError(reason instanceof Error ? reason.message : "Unable to load notifications.");
          }
        });
    };
    load();
    const timer = window.setInterval(load, 30000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [user]);

  const citizen = user?.role === "citizen";
  const admin = user?.role === "admin";
  const is = (path: string) =>
    location.pathname === path ||
    (path !== "/" && location.pathname.startsWith(`${path}/`));

  const citizenPath = citizen ? "/report" : "/login";
  const complaintsPath = citizen ? "/complaints" : "/login";
  const trackPath = citizen ? "/track" : "/login";

  return (
    <div className="citizen-app min-h-screen">
      <div className="citizen-utility">
        <div className="citizen-shell utility-inner">
          <div className="utility-message">
            {t("utility.message")}
          </div>

          <div className="utility-links">
            <Link to="/">{t("nav.home")}</Link>
            <span aria-hidden="true">|</span>
            <a href="/#how-it-works" onClick={(event) => {
              if (location.pathname === "/") return;
              event.preventDefault();
              navigate("/#how-it-works");
            }}>{t("nav.help")}</a>
          </div>
        </div>
      </div>

      <header className="citizen-header">
        <div className="citizen-shell citizen-header-inner">
          <Link
            to="/"
            className="citizen-brand"
          >
            <div className="citizen-brand-mark">CF</div>
            <div>
              <div className="citizen-brand-name">
                CivicFix
              </div>
              <div className="citizen-brand-sub">
                {t("utility.message")}
              </div>
            </div>
          </Link>

          <button
            type="button"
            className="mobile-menu-toggle"
            aria-expanded={mobileMenuOpen}
            aria-controls="primary-navigation"
            onClick={() => setMobileMenuOpen((open) => !open)}
          >
            {mobileMenuOpen ? "Close" : "Menu"}
          </button>

          <nav
            id="primary-navigation"
            className={`citizen-nav ${mobileMenuOpen ? "mobile-open" : ""}`}
          >
            {navItems ? (
              <>
                {navItems.map((item) => (
                  <button
                    key={item.label}
                    type="button"
                    className={item.active ? "active" : ""}
                    onClick={() => {
                      item.onClick();
                      setMobileMenuOpen(false);
                    }}
                  >
                    {item.label}
                  </button>
                ))}
                <a href="/#how-it-works" onClick={(event) => {
                  event.preventDefault();
                  navigate("/#how-it-works");
                  setMobileMenuOpen(false);
                }}>{t("nav.help")}</a>
              </>
            ) : (
              <>
                <Link
                  className={is("/") ? "active" : ""}
                  to="/"
                  onClick={() => setMobileMenuOpen(false)}
                >
                  <Icon name="home" />
                  {t("nav.home")}
                </Link>

                {admin ? (
                  <Link
                    className={is("/admin") ? "active" : ""}
                    to="/admin"
                    onClick={() => setMobileMenuOpen(false)}
                  >
                    <Icon name="list" />
                    Government / Admin Dashboard
                  </Link>
                ) : (
                  <>
                    <Link
                      className={is("/report") ? "active" : ""}
                      to={citizenPath}
                      onClick={() => setMobileMenuOpen(false)}
                    >
                      <Icon name="report" />
                      {t("nav.report")}
                    </Link>

                    <Link
                      className={is("/complaints") ? "active" : ""}
                      to={complaintsPath}
                      onClick={() => setMobileMenuOpen(false)}
                    >
                      <Icon name="list" />
                      {t("nav.complaints")}
                    </Link>

                    <Link
                      className={is("/track") ? "active" : ""}
                      to={citizen ? "/track" : "/login"}
                      onClick={() => setMobileMenuOpen(false)}
                    >
                      <Icon name="list" />
                      {t("nav.track")}
                    </Link>
                  </>
                )}
                <a href="/#how-it-works" onClick={(event) => {
                  if (location.pathname === "/") {
                    setMobileMenuOpen(false);
                    return;
                  }
                  event.preventDefault();
                  navigate("/#how-it-works");
                  setMobileMenuOpen(false);
                }}>{t("nav.help")}</a>
              </>
            )}
          </nav>

          <div className="citizen-actions">
            <LanguageSelect />

            {user ? (
              <>
                <div className="relative">
                  <button
                    type="button"
                    className="citizen-outline-btn compact"
                    aria-label="Notifications"
                    aria-expanded={notificationOpen}
                    onClick={() => setNotificationOpen((open) => !open)}
                  >
                    Bell
                    {notifications.some((item) => !item.is_read) && (
                      <span className="ml-1 rounded-full bg-red-500 px-1.5 text-[10px] text-white">
                        {notifications.filter((item) => !item.is_read).length}
                      </span>
                    )}
                  </button>
                  {notificationOpen && (
                    <div className="absolute right-0 top-12 z-[6000] w-[min(360px,calc(100vw-2rem))] rounded-2xl border border-slate-200 bg-white p-3 shadow-xl">
                      <div className="flex items-center justify-between gap-3">
                        <strong className="text-sm">Notifications</strong>
                        {notifications.some((item) => !item.is_read) && (
                          <button
                            type="button"
                            className="text-xs font-semibold text-indigo-600"
                            onClick={async () => {
                              setNotificationError("");
                              try {
                                await api.markAllNotificationsRead();
                                setNotifications((items) => items.map((item) => ({ ...item, is_read: true })));
                              } catch (reason) {
                                setNotificationError(reason instanceof Error ? reason.message : "Unable to update notifications.");
                              }
                            }}
                          >
                            Mark all read
                          </button>
                        )}
                      </div>
                      {notificationError && <p className="mt-2 text-xs font-medium text-red-700" role="alert">{notificationError}</p>}
                      <div className="mt-2 max-h-72 space-y-2 overflow-y-auto">
                        {notifications.length ? notifications.map((item) => (
                          <button
                            key={item.id}
                            type="button"
                            className={`w-full rounded-xl border p-3 text-left ${item.is_read ? "border-slate-100 bg-white" : "border-indigo-100 bg-indigo-50/50"}`}
                            onClick={async () => {
                              setNotificationError("");
                              try {
                                const updated = await api.markNotificationRead(item.id);
                                setNotifications((items) => items.map((entry) => entry.id === updated.id ? updated : entry));
                              } catch (reason) {
                                setNotificationError(reason instanceof Error ? reason.message : "Unable to update notification.");
                              }
                            }}
                          >
                            <div className="text-xs font-bold text-slate-700">{item.title}</div>
                            <div className="mt-1 text-xs text-slate-500">{item.message}</div>
                            <time className="mt-2 block text-[10px] text-slate-400">{new Date(item.created_at).toLocaleString()}</time>
                          </button>
                        )) : <div className="p-4 text-xs text-slate-400">No notifications yet.</div>}
                      </div>
                    </div>
                  )}
                </div>
                <div className="citizen-user-pill hidden sm:flex">
                  <span className="citizen-user-avatar">
                    {user.name
                      .slice(0, 1)
                      .toUpperCase()}
                  </span>
                  <span className="max-w-[130px] truncate">
                    {user.name}
                  </span>
                </div>

                <button
                  type="button"
                  className="citizen-outline-btn compact"
                  onClick={() => {
                    logout();
                    navigate("/", {
                      replace: true,
                    });
                  }}
                >
                  <Icon name="logout" />
                  <span className="hidden sm:inline">
                    {t("nav.logout")}
                  </span>
                </button>
              </>
            ) : (
              <Link
                to="/login"
                className="citizen-login-btn"
              >
                <Icon name="user" />
                {t("nav.login")}
              </Link>
            )}
          </div>
        </div>
      </header>

      <main>{children}</main>

      <footer
        className="citizen-footer"
        id="help"
      >
        <div className="citizen-shell footer-grid">
          <div>
            <div className="citizen-brand footer-brand">
              <div className="citizen-brand-mark">CF</div>
              <div>
                <div className="citizen-brand-name">
                  CivicFix
                </div>
                <div className="citizen-brand-sub">
                  {t("utility.message")}
                </div>
              </div>
            </div>

            <p className="footer-copy">
              {t("footer.disclaimer")}
            </p>
          </div>

          <div>
            <div className="footer-heading">
              {t("footer.services")}
            </div>
            <Link to={citizenPath}>
              {t("nav.report")}
            </Link>
            <Link to={complaintsPath}>
              {t("nav.complaints")}
            </Link>
            <Link to={trackPath}>
              {t("nav.track")}
            </Link>
          </div>

          <div>
            <div className="footer-heading">
              {t("nav.language")}
            </div>
            <LanguageSelect />
          </div>
        </div>
      </footer>
    </div>
  );
}
