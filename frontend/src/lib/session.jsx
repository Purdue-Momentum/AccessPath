/**
 * Who is logged in, and which courses they belong to.
 *
 * Loaded once by <SessionProvider> and shared with every page through
 * useSession(). <RequireLogin> sends logged-out visitors to /login and brings
 * them back to the page they asked for afterwards.
 */
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { apiGet, apiPost } from "./api.js";

const SessionContext = createContext(null);

export function SessionProvider({ children }) {
  const [user, setUser] = useState(null);
  const [classes, setClasses] = useState([]);
  const [status, setStatus] = useState("loading"); // loading | in | out | error
  const [error, setError] = useState(null);

  const refresh = useCallback(async () => {
    try {
      const me = await apiGet("/auth/me");
      const mine = await apiGet("/classes");
      setUser(me);
      setClasses(mine);
      setStatus("in");
      setError(null);
    } catch (err) {
      if (err.status === 401 || err.status === 403) {
        setUser(null);
        setClasses([]);
        setStatus("out");
      } else {
        setError(err.message);
        setStatus("error");
      }
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const logout = useCallback(async () => {
    try {
      await apiPost("/auth/logout");
    } finally {
      setUser(null);
      setClasses([]);
      setStatus("out");
    }
  }, []);

  const value = useMemo(() => {
    const roleIn = (classId) => classes.find((c) => c.id === classId)?.my_role ?? null;
    return { user, classes, status, error, refresh, logout, roleIn };
  }, [user, classes, status, error, refresh, logout]);

  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession() {
  const ctx = useContext(SessionContext);
  if (!ctx) throw new Error("useSession must be used inside <SessionProvider>");
  return ctx;
}

/** Display name for a user object from the API. */
export function displayName(user) {
  return user?.name?.trim() || user?.email || "";
}

/** Renders children only when logged in; otherwise redirects to /login?next=... */
export function RequireLogin({ children }) {
  const { status, error, refresh } = useSession();
  const location = useLocation();

  if (status === "loading") {
    return <div className="p-8 text-sm text-gray-500" role="status">Loading…</div>;
  }
  if (status === "out") {
    const next = encodeURIComponent(location.pathname + location.search);
    return <Navigate to={`/login?next=${next}`} replace />;
  }
  if (status === "error") {
    return (
      <div className="p-8" role="alert">
        <p className="text-sm text-red-700">{error}</p>
        <button onClick={refresh} className="mt-3 rounded-lg border border-gray-300 px-4 py-2 text-sm">
          Try again
        </button>
      </div>
    );
  }
  return children;
}
