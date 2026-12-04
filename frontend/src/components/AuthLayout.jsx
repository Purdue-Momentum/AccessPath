/**
 * AuthLayout
 * Split-screen shell used by the Login and Sign Up pages.
 * Left: solid blue panel. Right: white panel that holds the form.
 */
export default function AuthLayout({ children }) {
  return (
    <div className="flex h-full min-h-screen w-full">
      {/* Left blue panel with centered AccessPath logo.
          Background matches the logo's blue so its outer ring blends in. */}
      <div
        className="hidden w-1/2 items-center justify-center md:flex"
        style={{ backgroundColor: "#1a3fb8" }}
      >
        <img
          src="/logo.png"
          alt="AccessPath"
          className="w-3/5 max-w-md"
        />
      </div>

      {/* Right white panel with the form */}
      <div className="flex w-full items-center justify-center bg-white px-6 py-12 md:w-1/2">
        <div className="w-full max-w-sm">{children}</div>
      </div>
    </div>
  );
}
