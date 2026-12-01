import { Link } from "react-router-dom";

/**
 * Placeholder for the authentication pages.
 * The real Login / Sign Up pages live on the `integrate-auth-ui` branch and
 * will be merged in later. This keeps the /login and /signup routes resolvable
 * (e.g. the Log out button) without duplicating that work here.
 */
export default function AuthPlaceholder({ kind = "login" }) {
  const isLogin = kind === "login";
  return (
    <div className="flex min-h-screen w-full items-center justify-center bg-white px-6 text-center">
      <div className="max-w-sm">
        <h1 className="text-2xl font-semibold text-gray-900">
          {isLogin ? "Login" : "Sign Up"} — coming from the auth branch
        </h1>
        <p className="mt-3 text-sm text-gray-600">
          The real {isLogin ? "login" : "sign up"} page lives on the auth branch and will be merged in.
          This placeholder keeps the route working in the meantime.
        </p>
        <div className="mt-5 flex items-center justify-center gap-3 text-sm">
          <Link to="/documents" className="font-semibold text-blue-700 hover:underline">
            Go to dashboard
          </Link>
          <span className="text-gray-300">·</span>
          <Link to={isLogin ? "/signup" : "/login"} className="font-semibold text-blue-700 hover:underline">
            {isLogin ? "Sign up" : "Log in"}
          </Link>
        </div>
      </div>
    </div>
  );
}
