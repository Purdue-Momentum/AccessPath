import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import AuthLayout from "../components/AuthLayout.jsx";
import { apiPost } from "../lib/api.js";
import { useSession } from "../lib/session.jsx";

const PROBLEMS = {
  404: "This invite link isn't valid. Ask the professor for a new one.",
  410: "This invite has expired. Ask the professor for a new one.",
};

/** /invite/:token: join a course with a one-time invite link. */
export default function AcceptInvite() {
  const { token } = useParams();
  const navigate = useNavigate();
  const { user, refresh } = useSession();
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  const accept = async () => {
    setBusy(true);
    setError(null);
    try {
      await apiPost(`/invites/${encodeURIComponent(token)}/accept`);
      await refresh();
      navigate("/documents", { replace: true });
    } catch (err) {
      setError(PROBLEMS[err.status] || err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthLayout>
      <h1 className="text-3xl font-semibold text-gray-900">Join a course</h1>
      <p className="mt-3 text-sm text-gray-600">
        You were invited to a course on AccessPath. You're signed in as <strong>{user?.email}</strong>; the
        invite only works for the email address it was sent to.
      </p>
      {error && <p role="alert" className="mt-4 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}
      <button
        onClick={accept}
        disabled={busy}
        className="mt-6 w-full rounded-lg bg-blue-700 px-4 py-2.5 font-semibold text-white hover:bg-blue-800 disabled:opacity-60"
      >
        {busy ? "Joining…" : "Accept invite"}
      </button>
      <p className="mt-4 text-center text-sm text-gray-600">
        Wrong account? <Link to="/login" className="font-semibold text-blue-700 hover:underline">Log in with another email</Link>
      </p>
    </AuthLayout>
  );
}
