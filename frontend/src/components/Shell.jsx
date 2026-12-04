import { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { displayName, useSession } from "../lib/session.jsx";

// ── icons (inline SVG kept small) ──────────────────────────────────────────
function UploadIcon() {
  return (
    <svg width="16" height="16" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
      <path strokeLinecap="round" strokeLinejoin="round" d="M4 16v2a2 2 0 002 2h12a2 2 0 002-2v-2M12 4v12M8 8l4-4 4 4" />
    </svg>
  );
}
function DocsIcon() {
  return (
    <svg width="16" height="16" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
      <path strokeLinecap="round" strokeLinejoin="round" d="M3 7h18M3 12h18M3 17h12" />
    </svg>
  );
}
function QueueIcon() {
  return (
    <svg width="16" height="16" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
      <path strokeLinecap="round" strokeLinejoin="round" d="M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2M9 5a2 2 0 002 2h2a2 2 0 002-2M9 5a2 2 0 012-2h2a2 2 0 012 2" />
    </svg>
  );
}
function ChevronDown() {
  return (
    <svg width="14" height="14" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
      <path strokeLinecap="round" strokeLinejoin="round" d="M19 9l-7 7-7-7" />
    </svg>
  );
}
function UserIcon() {
  return (
    <svg width="18" height="18" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
      <path strokeLinecap="round" strokeLinejoin="round" d="M16 7a4 4 0 11-8 0 4 4 0 018 0zM12 14a7 7 0 00-7 7h14a7 7 0 00-7-7z" />
    </svg>
  );
}
function ProfileIcon() {
  return (
    <svg width="16" height="16" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
      <path strokeLinecap="round" strokeLinejoin="round" d="M16 7a4 4 0 11-8 0 4 4 0 018 0zM12 14a7 7 0 00-7 7h14a7 7 0 00-7-7z" />
    </svg>
  );
}
function LogoutIcon() {
  return (
    <svg width="16" height="16" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
      <path strokeLinecap="round" strokeLinejoin="round" d="M17 16l4-4m0 0l-4-4m4 4H7m6 4v1a3 3 0 01-3 3H6a3 3 0 01-3-3V7a3 3 0 013-3h4a3 3 0 013 3v1" />
    </svg>
  );
}
function SearchIcon() {
  return (
    <svg width="16" height="16" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
      <path strokeLinecap="round" strokeLinejoin="round" d="M21 21l-4.35-4.35M17 11A6 6 0 115 11a6 6 0 0112 0z" />
    </svg>
  );
}

function PinIcon({ filled }) {
  return (
    <svg width="14" height="14" fill={filled ? "currentColor" : "none"} viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
      <path strokeLinecap="round" strokeLinejoin="round" d="M16 4l4 4-6 1-4 6-1-3-3-1 6-4 4-3zM9 15l-5 5" />
    </svg>
  );
}

// AccessPath logo mark
function LogoMark() {
  return (
    <img src="/logo.png" alt="AccessPath logo" className="h-9 w-9 flex-shrink-0" />
  );
}

export default function Shell({ children }) {
  const location = useLocation();
  const navigate = useNavigate();
  const { user, classes, logout } = useSession();
  const activeCourse = new URLSearchParams(location.search).get("course");

  // Resizable sidebar (fix #2), persisted so it survives reloads.
  const [sidebarWidth, setSidebarWidth] = useState(() => {
    const saved = Number(localStorage.getItem("ap:sidebar-width"));
    return saved >= 180 && saved <= 480 ? saved : 208; // 208 = w-52 default
  });

  // Pinned courses (fix #3), persisted by course id.
  const [pinnedIds, setPinnedIds] = useState(() => {
    try { return JSON.parse(localStorage.getItem("ap:pinned-courses")) || []; }
    catch { return []; }
  });

  // Collapsible "All courses" (fix #4).
  const [allCollapsed, setAllCollapsed] = useState(false);

  const pinned = classes.filter((c) => pinnedIds.includes(c.id));
  const firstCourseId = (pinned[0] || classes[0] || {}).id;

  const togglePin = (id) => {
    setPinnedIds((current) => {
      const next = current.includes(id) ? current.filter((x) => x !== id) : [...current, id];
      localStorage.setItem("ap:pinned-courses", JSON.stringify(next));
      return next;
    });
  };

  const handleLogout = async () => {
    await logout();
    navigate("/login", { replace: true });
  };

  const isActive = (path) => location.pathname === path || location.pathname.startsWith(path + "/");

  const navItem = (to, icon, label) => (
    <Link
      to={to}
      className={`flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium whitespace-nowrap transition-colors ${
        isActive(to)
          ? "bg-blue-50 text-blue-800"
          : "text-gray-700 hover:bg-gray-100"
      }`}
    >
      <span className={isActive(to) ? "text-blue-700" : "text-gray-500"}>{icon}</span>
      {label}
    </Link>
  );

  // One course row: link + pin/unpin button. Name wraps on long strings (fix #1).
  const courseItem = (c, isPinned) => {
    const active = location.pathname === "/documents" && (activeCourse ? activeCourse === c.id : c.id === firstCourseId);
    return (
      <div
        key={c.id}
        className={`group flex items-start gap-1 rounded-lg px-2 py-2 transition-colors ${
          active ? "bg-blue-50 border border-blue-200" : "hover:bg-gray-50"
        }`}
      >
        <Link to={`/documents?course=${c.id}`} aria-current={active ? "page" : undefined} className="min-w-0 flex-1">
          <div className="text-sm font-semibold text-gray-900 leading-tight break-all">{c.name}</div>
          <div className="text-xs text-gray-500">
            {[c.course_code, c.my_role === "ta" ? "TA" : "Professor"].filter(Boolean).join(" · ")}
          </div>
        </Link>
        <button
          type="button"
          onClick={() => togglePin(c.id)}
          aria-label={isPinned ? `Unpin ${c.name}` : `Pin ${c.name}`}
          title={isPinned ? "Unpin course" : "Pin course"}
          className={`mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded text-gray-400 hover:text-blue-700 ${
            isPinned ? "opacity-100 text-blue-700" : "opacity-0 group-hover:opacity-100 focus:opacity-100"
          }`}
        >
          <PinIcon filled={isPinned} />
        </button>
      </div>
    );
  };

  return (
    <div className="flex h-full flex-col bg-white">
      {/* Top nav */}
      <header className="flex h-14 items-center gap-4 border-b border-gray-200 px-6 flex-shrink-0">
        <Link to="/" className="flex items-center gap-2 mr-4">
          <LogoMark />
          <span className="text-xl font-bold text-blue-900 tracking-tight">AccessPath</span>
        </Link>

        {/* Search */}
        <div className="flex-1 max-w-md">
          <div className="flex items-center gap-2 rounded-full border border-gray-300 bg-gray-50 px-4 py-1.5 text-sm text-gray-500">
            <SearchIcon />
            Search documents
          </div>
        </div>

        <div className="ml-auto flex items-center gap-3">
          <button
            onClick={handleLogout}
            className="flex items-center gap-1.5 rounded-lg border border-gray-300 px-3 py-1.5 text-sm font-medium text-gray-700 hover:bg-gray-50 transition-colors"
          >
            <LogoutIcon /> Log out
          </button>
          <Link to="/profile" className="flex items-center gap-3 rounded-lg px-1 py-1 hover:bg-gray-50 transition-colors" aria-label="Open profile and courses">
            <div className="text-right">
              <div className="text-sm font-semibold text-gray-900 leading-tight">{displayName(user)}</div>
              <div className="text-xs text-gray-500">{user?.name ? user.email : "Purdue University"}</div>
            </div>
            <div className="flex h-9 w-9 items-center justify-center rounded-full border-2 border-gray-300 bg-gray-100 text-gray-600">
              <UserIcon />
            </div>
          </Link>
        </div>
      </header>

      <div className="flex flex-1 min-h-0">
        {/* Sidebar (resize handle on its right edge, fix #2) */}
        <aside
          className="flex-shrink-0 border-r border-gray-200 flex flex-col py-4 px-3 gap-1 overflow-y-auto"
          style={{ width: sidebarWidth }}
        >
          {navItem("/upload", <UploadIcon />, "Upload new")}
          {navItem("/documents", <DocsIcon />, "All documents")}
          {navItem("/review-queue", <QueueIcon />, "Human review queue")}
          {navItem("/profile", <ProfileIcon />, "Profile & courses")}

          {/* Pinned courses (fix #3) */}
          <div className="mt-4 px-3 pt-3 border-t border-gray-100">
            <div className="text-xs font-semibold text-gray-500 uppercase tracking-wide mb-2">Pinned</div>
            <div className="flex flex-col gap-1">
              {pinned.length === 0 ? (
                <p className="px-2 text-xs text-gray-400">Pin your most-used courses to keep them at the top.</p>
              ) : (
                pinned.map((c) => courseItem(c, true))
              )}
            </div>
          </div>

          {/* All courses, collapsible (fix #4) */}
          <div className="mt-4 px-3 pt-3 border-t border-gray-100">
            <button
              type="button"
              onClick={() => setAllCollapsed((v) => !v)}
              aria-expanded={!allCollapsed}
              className="flex items-center justify-between w-full text-xs font-semibold text-gray-500 uppercase tracking-wide mb-2 hover:text-gray-700"
            >
              All courses
              <span className={`transition-transform ${allCollapsed ? "-rotate-90" : ""}`}><ChevronDown /></span>
            </button>
            <div className="flex flex-col gap-1">
              {classes.length === 0 ? (
                <p className="px-2 text-xs text-gray-400">No courses yet. Create one in Profile &amp; courses.</p>
              ) : !allCollapsed && (
                <>
                  {classes.map((c) => courseItem(c, pinnedIds.includes(c.id)))}
                </>
              )}
            </div>
          </div>

          <div className="mt-auto px-3 pt-3 text-xs text-gray-400">{classes[0]?.term || ""}</div>
        </aside>

        {/* Drag handle to resize the sidebar */}
        <div
          role="separator"
          aria-orientation="vertical"
          aria-label="Resize sidebar"
          title="Drag to resize"
          className="w-1 cursor-col-resize flex-shrink-0 bg-transparent hover:bg-blue-300 active:bg-blue-400 transition-colors"
          onPointerDown={(e) => { e.currentTarget.setPointerCapture(e.pointerId); }}
          onPointerMove={(e) => {
            if (!e.currentTarget.hasPointerCapture(e.pointerId)) return;
            const next = Math.min(480, Math.max(180, Math.round(e.clientX)));
            setSidebarWidth(next);
          }}
          onPointerUp={(e) => {
            e.currentTarget.releasePointerCapture(e.pointerId);
            localStorage.setItem("ap:sidebar-width", String(sidebarWidth));
          }}
        />

        {/* Main content */}
        <main className="flex-1 overflow-y-auto min-w-0">
          {children}
        </main>
      </div>
    </div>
  );
}
