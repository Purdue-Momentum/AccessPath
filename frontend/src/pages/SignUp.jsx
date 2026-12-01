import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import AuthLayout from "../components/AuthLayout.jsx";
import { apiPost } from "../lib/api.js";
import { useSession } from "../lib/session.jsx";

/**
 * Sign Up page. Creates the account (POST /api/v1/auth/signup), which also logs
 * the user in, then goes to the documents page.
 */
export default function SignUp() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = useState(false);
  const [rememberMe, setRememberMe] = useState(false);
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const [fieldErrors, setFieldErrors] = useState({});
  const [loading, setLoading] = useState(false);
  const navigate = useNavigate();
  const { refresh } = useSession();

  async function handleSubmit(event) {
    event.preventDefault();
    setError("");
    setFieldErrors({});
    if (password !== confirmPassword) {
      setFieldErrors({ confirmPassword: ["The passwords don't match."] });
      return;
    }
    setLoading(true);
    try {
      await apiPost("/auth/signup", { email, password, name });
      await refresh();
      navigate("/documents", { replace: true });
    } catch (err) {
      if (err.fields) setFieldErrors(err.fields);
      else setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  const fieldError = (key) =>
    fieldErrors[key] ? (
      <p id={`${key}-error`} className="text-sm text-red-600">{fieldErrors[key].join(" ")}</p>
    ) : null;

  return (
    <AuthLayout>
      <h1 className="text-3xl font-semibold text-gray-900">Sign Up</h1>

      <form className="mt-8 flex flex-col gap-5" onSubmit={handleSubmit} noValidate>
        {error && (
          <p role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>
        )}
        <div className="flex flex-col gap-1.5">
          <label htmlFor="name" className="text-sm text-gray-600">
            Name <span className="text-gray-400">· optional</span>
          </label>
          <input
            id="name"
            name="name"
            type="text"
            autoComplete="name"
            value={name}
            onChange={(e) => setName(e.target.value)}
            className="w-full rounded-lg border border-gray-300 px-3 py-2.5 text-gray-900 outline-none focus:border-blue-600 focus:ring-2 focus:ring-blue-200"
          />
        </div>

        <div className="flex flex-col gap-1.5">
          <label htmlFor="email" className="text-sm text-gray-600">
            Email
          </label>
          <input
            id="email"
            name="email"
            type="email"
            autoComplete="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            required
            aria-invalid={!!fieldErrors.email}
            aria-describedby={fieldErrors.email ? "email-error" : undefined}
            className="w-full rounded-lg border border-gray-300 px-3 py-2.5 text-gray-900 outline-none focus:border-blue-600 focus:ring-2 focus:ring-blue-200"
          />
          {fieldError("email")}
        </div>

        <div className="flex flex-col gap-1.5">
          <label htmlFor="password" className="text-sm text-gray-600">
            Password
          </label>
          <div className="relative">
            <input
              id="password"
              name="password"
              type={showPassword ? "text" : "password"}
              autoComplete="new-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              aria-invalid={!!fieldErrors.password}
              aria-describedby={fieldErrors.password ? "password-error" : undefined}
              className="w-full rounded-lg border border-gray-300 px-3 py-2.5 pr-16 text-gray-900 outline-none focus:border-blue-600 focus:ring-2 focus:ring-blue-200"
            />
            <button
              type="button"
              onClick={() => setShowPassword((v) => !v)}
              aria-label={showPassword ? "Hide password" : "Show password"}
              aria-pressed={showPassword}
              className="absolute inset-y-0 right-0 flex items-center px-3 text-xs font-semibold text-blue-700 hover:text-blue-800 focus:outline-none focus:ring-2 focus:ring-blue-200 rounded-r-lg"
            >
              {showPassword ? "Hide" : "Show"}
            </button>
          </div>
          {fieldError("password")}
        </div>

        <div className="flex flex-col gap-1.5">
          <label htmlFor="confirmPassword" className="text-sm text-gray-600">
            Confirm Password
          </label>
          <div className="relative">
            <input
              id="confirmPassword"
              name="confirmPassword"
              type={showConfirmPassword ? "text" : "password"}
              autoComplete="new-password"
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              required
              aria-invalid={!!fieldErrors.confirmPassword}
              aria-describedby={fieldErrors.confirmPassword ? "confirmPassword-error" : undefined}
              className="w-full rounded-lg border border-gray-300 px-3 py-2.5 pr-16 text-gray-900 outline-none focus:border-blue-600 focus:ring-2 focus:ring-blue-200"
            />
            <button
              type="button"
              onClick={() => setShowConfirmPassword((v) => !v)}
              aria-label={showConfirmPassword ? "Hide password" : "Show password"}
              aria-pressed={showConfirmPassword}
              className="absolute inset-y-0 right-0 flex items-center px-3 text-xs font-semibold text-blue-700 hover:text-blue-800 focus:outline-none focus:ring-2 focus:ring-blue-200 rounded-r-lg"
            >
              {showConfirmPassword ? "Hide" : "Show"}
            </button>
          </div>
          {fieldError("confirmPassword")}
        </div>

        <label className="flex items-center gap-2 text-sm text-gray-600">
          <input
            type="checkbox"
            checked={rememberMe}
            onChange={(e) => setRememberMe(e.target.checked)}
            className="h-4 w-4 rounded border-gray-300 text-blue-700 focus:ring-blue-200"
          />
          Remember Me
        </label>

        <button
          type="submit"
          disabled={loading}
          className="mt-1 flex w-full disabled:opacity-60 items-center justify-center gap-2 rounded-lg bg-blue-700 px-4 py-2.5 font-semibold text-white transition hover:bg-blue-800 focus:outline-none focus:ring-2 focus:ring-blue-300"
        >
          {loading ? "Creating account…" : <>Create Account <span aria-hidden="true">&rarr;</span></>}
        </button>
      </form>
      <p className="mt-6 text-center text-sm text-gray-600">
        Already have an account?{" "}
        <Link to="/login" className="font-semibold text-blue-700 hover:underline">Log in</Link>
      </p>
    </AuthLayout>
  );
}
