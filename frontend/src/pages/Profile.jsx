import { useState } from "react";
import { courses as demoCourses } from "../data/demo.js";
import Modal from "../components/Modal.jsx";
import { getTheme, setTheme } from "../lib/theme.js";

export default function Profile() {
  // Profile information
  const [fullName, setFullName] = useState("");
  const [university, setUniversity] = useState("");
  const [role, setRole] = useState("professor"); // "professor" | "ta"
  const [savedFlash, setSavedFlash] = useState(false);
  const [dark, setDark] = useState(getTheme() === "dark");

  // Courses (local, demo-only)
  const [courses, setCourses] = useState(demoCourses);
  const [newName, setNewName] = useState("");
  const [newCode, setNewCode] = useState("");
  const [newTerm, setNewTerm] = useState("");

  // Manage (edit) dialog
  const [editing, setEditing] = useState(null); // course object or null
  const [editName, setEditName] = useState("");
  const [editCode, setEditCode] = useState("");
  const [editTerm, setEditTerm] = useState("");

  const handleSaveProfile = () => {
    setSavedFlash(true);
    setTimeout(() => setSavedFlash(false), 1800);
  };

  const toggleDark = () => {
    const next = dark ? "light" : "dark";
    setDark(!dark);
    setTheme(next);
  };

  const handleCreate = () => {
    if (!newName.trim() || !newCode.trim()) return;
    const id = newCode.toLowerCase().replace(/\s+/g, "");
    setCourses((cs) => [
      ...cs,
      { id, name: newName.trim(), code: newCode.trim(), documentCount: 0, term: newTerm.trim() || "Fall 2026",
        stats: { total: 0, awaitingReview: 0, published: 0 } },
    ]);
    setNewName("");
    setNewCode("");
    setNewTerm("");
  };

  const openManage = (course) => {
    setEditing(course);
    setEditName(course.name);
    setEditCode(course.code);
    setEditTerm(course.term || "Fall 2026");
  };

  const saveManage = () => {
    setCourses((cs) =>
      cs.map((c) => (c.id === editing.id ? { ...c, name: editName, code: editCode, term: editTerm } : c))
    );
    setEditing(null);
  };

  const inputCls =
    "w-full rounded-lg border border-gray-300 px-3 py-2.5 text-sm text-gray-900 placeholder-gray-400 focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500";

  return (
    <div className="p-8">
      <div className="text-sm text-blue-700 font-medium mb-2">Account settings</div>
      <h1 className="text-3xl font-bold text-gray-900">Profile &amp; courses</h1>
      <p className="text-sm text-gray-500 mt-1 mb-6">
        Manage your academic profile and the courses in your workspace.
      </p>

      {/* Profile information */}
      <div className="rounded-xl border border-gray-200 bg-white p-6 mb-5">
        <h2 className="text-lg font-semibold text-gray-900">Profile information</h2>
        <p className="text-xs text-gray-500 mt-0.5 mb-5">Keep your name, university, and teaching role up to date.</p>

        <div className="grid grid-cols-2 gap-5 mb-5">
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1.5">Full name</label>
            <input value={fullName} onChange={(e) => setFullName(e.target.value)} placeholder="Enter your full name" className={inputCls} />
          </div>
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1.5">University</label>
            <input value={university} onChange={(e) => setUniversity(e.target.value)} placeholder="Enter your university" className={inputCls} />
          </div>
        </div>

        <label className="block text-sm font-medium text-gray-700 mb-1.5">Your role</label>
        <div className="flex items-center justify-between">
          <div>
            <div className="flex gap-2">
              <button
                onClick={() => setRole("professor")}
                className={`rounded-lg border px-4 py-2 text-sm font-medium transition-colors ${
                  role === "professor" ? "border-blue-500 bg-blue-50 text-blue-700" : "border-gray-300 text-gray-700 hover:bg-gray-50"
                }`}
              >
                Professor / Instructor
              </button>
              <button
                onClick={() => setRole("ta")}
                className={`rounded-lg border px-4 py-2 text-sm font-medium transition-colors ${
                  role === "ta" ? "border-blue-500 bg-blue-50 text-blue-700" : "border-gray-300 text-gray-700 hover:bg-gray-50"
                }`}
              >
                Teaching assistant (TA)
              </button>
            </div>
            <p className="text-xs text-gray-400 mt-2">Select the role you use in this workspace.</p>
          </div>
          <button
            onClick={handleSaveProfile}
            className="rounded-lg bg-blue-900 px-5 py-2.5 text-sm font-semibold text-white hover:bg-blue-800 transition-colors"
          >
            {savedFlash ? "Saved ✓" : "Save profile"}
          </button>
        </div>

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
        {/* My courses */}
        <div className="col-span-3 rounded-xl border border-gray-200 bg-white p-6">
          <h2 className="text-lg font-semibold text-gray-900">My courses</h2>
          <p className="text-xs text-gray-500 mt-0.5 mb-4">{courses.length} courses · Fall 2026</p>

          <div className="divide-y divide-gray-100">
            {courses.map((c) => (
              <div key={c.id} className="flex items-center justify-between py-3">
                <div>
                  <div className="text-sm font-semibold text-gray-900">{c.name}</div>
                  <div className="text-xs text-gray-500">
                    {c.code} · {c.term || "Fall 2026"} · {c.documentCount} documents
                  </div>
                </div>
                <button
                  onClick={() => openManage(c)}
                  className="rounded-lg border border-gray-300 px-4 py-1.5 text-sm font-medium text-gray-700 hover:bg-gray-50 transition-colors"
                >
                  Manage
                </button>
              </div>
            ))}
          </div>
          <p className="text-xs text-gray-400 mt-4">Use Manage to edit course details or archive a course.</p>
        </div>

        {/* Create a course */}
        <div className="col-span-2 rounded-xl border border-gray-200 bg-white p-6">
          <h2 className="text-lg font-semibold text-gray-900">Create a course</h2>
          <p className="text-xs text-gray-500 mt-0.5 mb-4">Organize documents in a new course.</p>

          <label className="block text-sm font-medium text-gray-700 mb-1.5">Course name</label>
          <input value={newName} onChange={(e) => setNewName(e.target.value)} placeholder="e.g. Cell Biology" className={`${inputCls} mb-4`} />

          <label className="block text-sm font-medium text-gray-700 mb-1.5">Course code</label>
          <input value={newCode} onChange={(e) => setNewCode(e.target.value)} placeholder="e.g. BIOL 21000" className={`${inputCls} mb-4`} />

          <label className="block text-sm font-medium text-gray-700 mb-1.5">Term</label>
          <input value={newTerm} onChange={(e) => setNewTerm(e.target.value)} placeholder="e.g. Spring 2027" className={`${inputCls} mb-4`} />

          <button
            onClick={handleCreate}
            disabled={!newName.trim() || !newCode.trim()}
            className="w-full rounded-lg bg-blue-900 px-4 py-2.5 text-sm font-semibold text-white hover:bg-blue-800 transition-colors disabled:cursor-not-allowed disabled:opacity-50"
          >
            Create course
          </button>
          <p className="text-xs text-gray-400 mt-2 text-center">You can update course details at any time.</p>
        </div>
      </div>

      {/* Manage (edit) dialog */}
      <Modal open={!!editing} onClose={() => setEditing(null)} maxWidth="max-w-md">
        <h2 className="text-lg font-semibold text-gray-900 mb-4">Edit course</h2>
        <label className="block text-sm font-medium text-gray-700 mb-1.5">Course name</label>
        <input value={editName} onChange={(e) => setEditName(e.target.value)} className={`${inputCls} mb-4`} />
        <label className="block text-sm font-medium text-gray-700 mb-1.5">Course code</label>
        <input value={editCode} onChange={(e) => setEditCode(e.target.value)} className={`${inputCls} mb-4`} />
        <label className="block text-sm font-medium text-gray-700 mb-1.5">Term</label>
        <input value={editTerm} onChange={(e) => setEditTerm(e.target.value)} className={`${inputCls} mb-5`} />
        <div className="flex gap-3">
          <button onClick={saveManage} className="rounded-lg bg-blue-900 px-5 py-2.5 text-sm font-semibold text-white hover:bg-blue-800 transition-colors">
            Save changes
          </button>
          <button onClick={() => setEditing(null)} className="rounded-lg border border-gray-300 px-5 py-2.5 text-sm font-medium text-gray-700 hover:bg-gray-50 transition-colors">
            Cancel
          </button>
        </div>
      </Modal>
    </div>
  );
}
