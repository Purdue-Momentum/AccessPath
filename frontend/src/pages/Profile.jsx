import { useEffect, useState } from "react";
import Modal from "../components/Modal.jsx";
import { apiGet, apiPost } from "../lib/api.js";
import { useSession } from "../lib/session.jsx";

const ROLE_LABEL = { professor: "Professor", ta: "TA" };

/** Members, lectures and invites for one course (the "Manage" dialog). */
function ManageCourse({ course, onClose }) {
  const isProf = course.my_role === "professor";
  const [members, setMembers] = useState([]);
  const [lectures, setLectures] = useState([]);
  const [error, setError] = useState(null);
  const [lectureTitle, setLectureTitle] = useState("");
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState("ta");
  const [inviteLink, setInviteLink] = useState(null);
  const [busy, setBusy] = useState(false);

  const load = () =>
    Promise.all([apiGet(`/classes/${course.id}/members`), apiGet(`/classes/${course.id}/lectures`)])
      .then(([m, l]) => { setMembers(m); setLectures(l); })
      .catch((err) => setError(err.message));

  useEffect(() => { load(); }, [course.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const addLecture = async (e) => {
    e.preventDefault();
    if (!lectureTitle.trim()) return;
    setBusy(true);
    setError(null);
    try {
      await apiPost(`/classes/${course.id}/lectures`, { title: lectureTitle.trim(), order: lectures.length + 1 });
      setLectureTitle("");
      await load();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const invite = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setInviteLink(null);
    try {
      const res = await apiPost(`/classes/${course.id}/invites`, { email: inviteEmail.trim(), role: inviteRole });
      setInviteLink(`${window.location.origin}/invite/${res.token}`);
      setInviteEmail("");
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const inputCls = "w-full rounded-lg border border-gray-300 px-3 py-2 text-sm text-gray-900 focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500";

  return (
    <Modal open onClose={onClose} maxWidth="max-w-lg">
      <h2 className="text-lg font-semibold text-gray-900">{course.name}</h2>
      <p className="text-xs text-gray-500 mb-4">{[course.course_code, course.term].filter(Boolean).join(" · ")}</p>
      {error && <p role="alert" className="mb-3 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}

      <h3 className="text-sm font-semibold text-gray-900 mb-2">Lectures</h3>
      {lectures.length === 0 && <p className="text-xs text-gray-500 mb-2">No lectures yet. Add one so files can be uploaded to it.</p>}
      <ul className="mb-3 flex flex-col gap-1">
        {lectures.map((l) => <li key={l.id} className="rounded-lg border border-gray-200 px-3 py-1.5 text-sm text-gray-800">{l.title}</li>)}
      </ul>
      {isProf && (
        <form onSubmit={addLecture} className="flex gap-2 mb-5">
          <label htmlFor="new-lecture" className="sr-only">New lecture title</label>
          <input id="new-lecture" value={lectureTitle} onChange={(e) => setLectureTitle(e.target.value)} placeholder="e.g. Lecture 5. Momentum" className={inputCls} />
          <button disabled={busy || !lectureTitle.trim()} className="rounded-lg bg-blue-900 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">Add</button>
        </form>
      )}

      <h3 className="text-sm font-semibold text-gray-900 mb-2">People</h3>
      <ul className="mb-3 flex flex-col gap-1">
        {members.map((m) => (
          <li key={m.id} className="flex items-center justify-between rounded-lg border border-gray-200 px-3 py-1.5 text-sm">
            <span className="text-gray-800">{m.name || m.email}{m.name ? <span className="text-gray-500"> · {m.email}</span> : null}</span>
            <span className="text-xs text-gray-500">{ROLE_LABEL[m.role] || m.role}</span>
          </li>
        ))}
      </ul>
      {isProf && (
        <form onSubmit={invite} className="flex flex-col gap-2">
          <div className="flex gap-2">
            <label htmlFor="invite-email" className="sr-only">Email to invite</label>
            <input id="invite-email" type="email" value={inviteEmail} onChange={(e) => setInviteEmail(e.target.value)} placeholder="ta@purdue.edu" className={inputCls} />
            <label htmlFor="invite-role" className="sr-only">Role</label>
            <select id="invite-role" value={inviteRole} onChange={(e) => setInviteRole(e.target.value)} className="rounded-lg border border-gray-300 px-2 py-2 text-sm">
              <option value="ta">TA</option>
              <option value="professor">Professor</option>
            </select>
            <button disabled={busy || !inviteEmail.trim()} className="rounded-lg bg-blue-900 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">Invite</button>
          </div>
          {inviteLink && (
            <div className="rounded-lg border border-green-200 bg-green-50 p-3 text-xs text-green-800" role="status">
              Send this link to them. It works once, for that email address only, and expires in a few days:
              <input readOnly value={inviteLink} onFocus={(e) => e.target.select()} aria-label="Invite link" className="mt-1 w-full rounded border border-green-300 bg-white px-2 py-1 font-mono text-xs text-gray-800" />
            </div>
          )}
        </form>
      )}

      <div className="mt-5 flex justify-end">
        <button onClick={onClose} className="rounded-lg border border-gray-300 px-5 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50">Done</button>
      </div>
    </Modal>
  );
}
import { getTheme, setTheme } from "../lib/theme.js";

export default function Profile() {
  const { user, classes, refresh } = useSession();
  const [fullName, setFullName] = useState(user?.name || "");
  const [subject, setSubject] = useState(user?.onboarding_subject || "");
  const [savedFlash, setSavedFlash] = useState(false);
  const [profileError, setProfileError] = useState(null);
  const [dark, setDark] = useState(getTheme() === "dark");

  const [newName, setNewName] = useState("");
  const [newCode, setNewCode] = useState("");
  const [termSeason, setTermSeason] = useState("Spring");
  const currentYear = new Date().getFullYear();
  const termYears = Array.from({ length: 5 }, (_, i) => currentYear + i);
  const [termYear, setTermYear] = useState(String(currentYear));
  const [createError, setCreateError] = useState(null);
  const [creating, setCreating] = useState(false);
  const [managing, setManaging] = useState(null);

  const handleSaveProfile = async () => {
    setProfileError(null);
    try {
      await apiPost("/onboarding", { name: fullName.trim(), onboarding_subject: subject.trim(), onboarding_role: user?.onboarding_role || "teach" });
      await refresh();
      setSavedFlash(true);
      setTimeout(() => setSavedFlash(false), 1800);
    } catch (err) {
      setProfileError(err.message);
    }
  };

  const toggleDark = () => {
    const next = dark ? "light" : "dark";
    setDark(!dark);
    setTheme(next);
  };

    const handleCreate = async () => {
    if (!newName.trim()) return;
    setCreating(true);
    setCreateError(null);
    try {
      await apiPost("/classes", { name: newName.trim(), course_code: newCode.trim(), term: `${termSeason} ${termYear}` });
      setNewName("");
      setNewCode("");
      setTermSeason("Spring");
      setTermYear(String(currentYear));
      await refresh();
    } catch (err) {
      setCreateError(err.message);
    } finally {
      setCreating(false);
    }
  };

  const inputCls =
    "w-full rounded-lg border border-gray-300 px-3 py-2.5 text-sm text-gray-900 placeholder-gray-400 focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500";

  return (
    <div className="p-8">
      <div className="text-sm text-blue-700 font-medium mb-2">Account settings</div>
      <h1 className="text-3xl font-bold text-gray-900">Profile &amp; courses</h1>
      <p className="text-sm text-gray-500 mt-1 mb-6">
        Manage your profile and the courses in your workspace.
      </p>

      {/* Profile information */}
      <div className="rounded-xl border border-gray-200 bg-white p-6 mb-5">
        <h2 className="text-lg font-semibold text-gray-900">Profile information</h2>
        <p className="text-xs text-gray-500 mt-0.5 mb-5">
          Signed in as {user?.email}{user?.purdue_verified ? " · Purdue verified" : ""}
        </p>

        <div className="grid grid-cols-2 gap-5 mb-5">
          <div>
            <label htmlFor="profile-name" className="block text-sm font-medium text-gray-700 mb-1.5">Full name</label>
            <input id="profile-name" value={fullName} onChange={(e) => setFullName(e.target.value)} placeholder="Enter your full name" className={inputCls} />
          </div>
          <div>
            <label htmlFor="profile-subject" className="block text-sm font-medium text-gray-700 mb-1.5">Subject you teach or assist</label>
            <input id="profile-subject" value={subject} onChange={(e) => setSubject(e.target.value)} placeholder="e.g. Mechanical engineering" className={inputCls} />
          </div>
        </div>

        <div className="flex items-center justify-between">
          <p className="text-xs text-gray-400">Your permissions in each course are set by that course's professor.</p>
          <button
            onClick={handleSaveProfile}
            className="rounded-lg bg-blue-900 px-5 py-2.5 text-sm font-semibold text-white hover:bg-blue-800 transition-colors"
          >
            {savedFlash ? "Saved ✓" : "Save profile"}
          </button>
        </div>
        {profileError && <p role="alert" className="mt-3 text-sm text-red-600">{profileError}</p>}

        {/* Dark mode toggle */}
        <div className="mt-5 flex items-center justify-between border-t border-gray-100 pt-4">
          <div>
            <div className="text-sm font-medium text-gray-700">Dark mode</div>
            <p className="text-xs text-gray-400">Switch between light and dark appearance.</p>
          </div>
          <button
            onClick={toggleDark}
            role="switch"
            aria-checked={dark}
            aria-label="Toggle dark mode"
            className={`relative inline-flex h-6 w-11 items-center rounded-full transition-colors ${
              dark ? "bg-blue-600" : "bg-gray-300"
            }`}
          >
            <span
              className={`inline-block h-5 w-5 transform rounded-full bg-white transition-transform ${
                dark ? "translate-x-5" : "translate-x-0.5"
              }`}
            />
          </button>
        </div>
      </div>

      {/* My courses + Create a course */}
      <div className="grid grid-cols-5 gap-5">
        <div className="col-span-3 rounded-xl border border-gray-200 bg-white p-6">
          <h2 className="text-lg font-semibold text-gray-900">My courses</h2>
          <p className="text-xs text-gray-500 mt-0.5 mb-4">{classes.length} course{classes.length === 1 ? "" : "s"}</p>

          <div className="divide-y divide-gray-100">
            {classes.length === 0 && <p className="py-3 text-sm text-gray-500">No courses yet. Create one, or ask a professor for an invite link.</p>}
            {classes.map((c) => (
              <div key={c.id} className="flex items-center justify-between py-3">
                <div>
                  <div className="text-sm font-semibold text-gray-900">{c.name}</div>
                  <div className="text-xs text-gray-500">
                    {[c.course_code, c.term, ROLE_LABEL[c.my_role]].filter(Boolean).join(" · ")}
                  </div>
                </div>
                <button
                  onClick={() => setManaging(c)}
                  className="rounded-lg border border-gray-300 px-4 py-1.5 text-sm font-medium text-gray-700 hover:bg-gray-50 transition-colors"
                >
                  Manage
                </button>
              </div>
            ))}
          </div>
          <p className="text-xs text-gray-400 mt-4">Use Manage to add lectures and invite TAs.</p>
        </div>

        <div className="col-span-2 rounded-xl border border-gray-200 bg-white p-6">
          <h2 className="text-lg font-semibold text-gray-900">Create a course</h2>
          <p className="text-xs text-gray-500 mt-0.5 mb-4">You'll be its professor.</p>

          <label htmlFor="new-course-name" className="block text-sm font-medium text-gray-700 mb-1.5">Course name</label>
          <input id="new-course-name" value={newName} onChange={(e) => setNewName(e.target.value)} placeholder="e.g. Cell Biology" className={`${inputCls} mb-4`} />

          <label htmlFor="new-course-code" className="block text-sm font-medium text-gray-700 mb-1.5">Course code</label>
          <input id="new-course-code" value={newCode} onChange={(e) => setNewCode(e.target.value)} placeholder="e.g. BIOL 21000" className={`${inputCls} mb-4`} />

          <label htmlFor="new-course-term-season" className="block text-sm font-medium text-gray-700 mb-1.5">Term</label>
          <div className="flex gap-3 mb-4">
            <div className="relative w-1/2">
              <label htmlFor="new-course-term-season" className="sr-only">Season</label>
              <select
                id="new-course-term-season"
                value={termSeason}
                onChange={(e) => setTermSeason(e.target.value)}
                className="w-full appearance-none rounded-lg border border-gray-300 px-3 py-2.5 text-sm text-gray-900 bg-white pr-8 focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
              >
                {["Spring", "Summer", "Fall", "Winter"].map((s) => <option key={s} value={s}>{s}</option>)}
              </select>
              <svg className="pointer-events-none absolute right-3 top-3.5 text-gray-400" width="14" height="14" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M19 9l-7 7-7-7" /></svg>
            </div>
            <div className="relative w-1/2">
              <label htmlFor="new-course-term-year" className="sr-only">Year</label>
              <select
                id="new-course-term-year"
                value={termYear}
                onChange={(e) => setTermYear(e.target.value)}
                className="w-full appearance-none rounded-lg border border-gray-300 px-3 py-2.5 text-sm text-gray-900 bg-white pr-8 focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
              >
                {termYears.map((y) => <option key={y} value={y}>{y}</option>)}
              </select>
              <svg className="pointer-events-none absolute right-3 top-3.5 text-gray-400" width="14" height="14" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M19 9l-7 7-7-7" /></svg>
            </div>
          </div>

          {createError && <p role="alert" className="mb-2 text-sm text-red-600">{createError}</p>}
          <button
            onClick={handleCreate}
            disabled={!newName.trim() || creating}
            className="w-full rounded-lg bg-blue-900 px-4 py-2.5 text-sm font-semibold text-white hover:bg-blue-800 transition-colors disabled:cursor-not-allowed disabled:opacity-50"
          >
            {creating ? "Creating…" : "Create course"}
          </button>
        </div>
      </div>

      {managing && <ManageCourse course={managing} onClose={() => setManaging(null)} />}
    </div>
  );
}
