import { Link, Navigate, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../../auth";

export default function ProtectedRoute({ role }: { role?: string }) {
  const { user, loading, logout } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();

  if (loading) {
    return <div className="min-h-screen civic-app grid place-items-center text-sm font-semibold text-slate-500">AUTHENTICATING…</div>;
  }

  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  if (role && user.role !== role) {
    return (
      <main className="min-h-screen civic-app grid place-items-center p-6">
        <section className="citizen-paper-card max-w-lg text-center" role="alert">
          <div className="section-kicker">Account access</div>
          <h1 className="mt-2 text-2xl font-bold">This page requires a {role.replaceAll("_", " ")} account.</h1>
          <p className="mt-3 text-sm text-slate-600">Your current session cannot open this page. Sign in with an account that has the required access.</p>
          <div className="mt-5 flex flex-wrap justify-center gap-3">
            <button
              type="button"
              className="citizen-primary-btn"
              onClick={() => {
                logout();
                navigate("/login", { replace: true, state: { from: location.pathname } });
              }}
            >
              Sign in with another account
            </button>
            <Link to="/" className="citizen-outline-btn">Home</Link>
          </div>
        </section>
      </main>
    );
  }

  return <Outlet />;
}
