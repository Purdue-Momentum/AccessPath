import { useState } from "react";
import { useParams, useNavigate } from "react-router-dom";
import Modal from "../components/Modal.jsx";

function CheckIcon() {
  return (
    <svg width="14" height="14" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2.5}>
      <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
    </svg>
  );
}
function RefreshIcon() {
  return (
    <svg width="14" height="14" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
      <path strokeLinecap="round" strokeLinejoin="round" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" />
    </svg>
  );
}
function ChevronLeft() {
  return (
    <svg width="14" height="14" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
      <path strokeLinecap="round" strokeLinejoin="round" d="M15 19l-7-7 7-7" />
    </svg>
  );
}
function ChevronRight() {
  return (
    <svg width="14" height="14" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
      <path strokeLinecap="round" strokeLinejoin="round" d="M9 5l7 7-7 7" />
    </svg>
  );
}

const selectedPassage =
  "Six molecules of carbon dioxide and six molecules of water, with light energy, produce one molecule of glucose and six molecules of oxygen.";

export default function ReviewEditor() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [approvalNote, setApprovalNote] = useState("");
  const [flagComment, setFlagComment] = useState("");
  const [approved, setApproved] = useState(false);
  const [flagModalOpen, setFlagModalOpen] = useState(false);
  const [newFlagComment, setNewFlagComment] = useState("");
  const [activityOpen, setActivityOpen] = useState(false);
  const [activityTab, setActivityTab] = useState("audit");
  const [regenComment, setRegenComment] = useState("");

  const docId = id || "week4-photosynthesis";

  const handleApprove = () => {
    setApproved(true);
    setTimeout(() => navigate(`/approved/${docId}`), 700);
  };

  return (
    <div className="flex-1 overflow-y-auto bg-gray-50">
      <div className="mx-auto max-w-6xl px-6 py-6">
        {/* Header */}
        <div className="text-xs text-blue-700 font-medium mb-1">BIOL 11000 · Fundamentals of Biology</div>
        <div className="flex items-start justify-between">
          <div>
            <h1 className="text-3xl font-bold text-gray-900">Review before publish</h1>
            <p className="text-xs text-gray-500 mt-1">
              Week 4 — Photosynthesis · BIOL 11000 · Draft v2 · Oct 17, 2026, 09:42 EDT
            </p>
            <p className="text-xs text-gray-500">Professor / instructor access only · Edited by TA Name</p>
          </div>
          <div className="flex flex-col items-end gap-1">
            <span className="rounded-full bg-blue-100 px-3 py-1 text-xs font-semibold text-blue-800">
              Awaiting final approval
            </span>
            <span className="text-xs text-gray-400">All changes saved · 09:38 EDT</span>
            <button
              onClick={() => setActivityOpen((v) => !v)}
              className="mt-1 text-xs font-medium text-blue-700 hover:underline"
            >
              {activityOpen ? "Hide activity" : "View activity"}
            </button>
          </div>
        </div>

        {/* Instructor approval bar */}
        <div className="mt-5 rounded-xl border border-gray-200 bg-white p-5">
          <div className="flex items-start justify-between gap-4">
            <div>
              <h2 className="text-sm font-semibold text-gray-900">Instructor approval</h2>
              <p className="text-xs text-gray-500 mt-0.5">
                Only professors and instructors can approve and publish. Review the complete draft and resolve any flags first.
              </p>
            </div>
            <button
              onClick={handleApprove}
              className={`flex items-center gap-1.5 rounded-lg px-4 py-2.5 text-sm font-semibold text-white transition-colors whitespace-nowrap ${
                approved ? "bg-green-600" : "bg-blue-900 hover:bg-blue-800"
              }`}
            >
              <CheckIcon /> {approved ? "Published!" : "Approve & Publish"}
            </button>
          </div>
          <div className="flex items-center gap-3 mt-4">
            <label className="text-xs font-medium text-gray-700 whitespace-nowrap">Approval note</label>
            <input
              value={approvalNote}
              onChange={(e) => setApprovalNote(e.target.value)}
              placeholder="Add an optional approval note..."
              className="flex-1 rounded-lg border border-gray-300 px-3 py-2 text-sm text-gray-800 focus:border-blue-400 focus:outline-none"
            />
          </div>
        </div>

        {/* Two panes: original vs accessible draft */}
        <div className="mt-5 grid grid-cols-2 gap-5">
          {/* Original file */}
          <div className="rounded-xl border border-gray-200 bg-white p-5">
            <h2 className="text-sm font-semibold text-gray-900">Original file</h2>
            <p className="text-xs text-gray-500 mt-0.5 mb-4">Week_04_Photosynthesis.pdf · Pages 5–6 of 12</p>

            <h3 className="font-bold text-gray-900 mb-2">Photosynthesis: converting light to energy</h3>
            <p className="text-sm text-gray-700 mb-4">
              Light energy drives the conversion of carbon dioxide and water into glucose and oxygen.
            </p>

            <div className="rounded-lg border border-gray-200 bg-gray-50 p-4 mb-2">
              <div className="text-xs text-blue-700 font-medium mb-2">Equation 1 · Page 5</div>
              <div className="text-base font-mono font-semibold leading-relaxed text-gray-900">
                6CO₂ + 6H₂O + light →<br />C₆H₁₂O₆ + 6O₂
              </div>
            </div>
            <p className="text-xs text-gray-500 mb-4">Equation 1. Overall reaction of photosynthesis.</p>

            <div className="text-xs text-blue-700 font-medium mb-1">Figure 2 · Page 6</div>
            <div className="rounded-lg border border-gray-200 bg-gray-50 p-4 mb-2">
              <svg width="100%" height="120" viewBox="0 0 220 120">
                <text x="6" y="55" fontSize="8" fill="#6b7280" transform="rotate(-90, 12, 60)">Rate of photosynthesis</text>
                <line x1="30" y1="100" x2="30" y2="10" stroke="#9ca3af" strokeWidth="1" />
                <line x1="30" y1="100" x2="210" y2="100" stroke="#9ca3af" strokeWidth="1" />
                <path d="M 30 95 Q 100 20 150 18 L 205 18" fill="none" stroke="#1d4ed8" strokeWidth="2" />
                <text x="120" y="115" fontSize="8" fill="#6b7280" textAnchor="middle">Light intensity →</text>
              </svg>
            </div>
            <p className="text-xs text-gray-500 mb-4">Figure 2. Rate of photosynthesis at increasing light intensity.</p>

            <div className="flex items-center justify-between text-xs text-blue-700 border-t border-gray-100 pt-3">
              <button className="flex items-center gap-1 hover:underline"><ChevronLeft /> Previous page</button>
              <span className="text-gray-500">Page 5–6</span>
              <button className="flex items-center gap-1 hover:underline">Next <ChevronRight /></button>
            </div>
          </div>

          {/* Accessible draft */}
          <div className="rounded-xl border border-gray-200 bg-white p-5">
            <div className="flex items-start justify-between">
              <h2 className="text-sm font-semibold text-gray-900">Accessible draft · v2</h2>
              <span className="text-xs text-gray-400">Select text to report an error</span>
            </div>
            <p className="text-xs text-gray-500 mt-0.5 mb-4">ACCESSIBLE-Week_04_Photosynthesis.html</p>

            <h3 className="font-bold text-gray-900 mb-3">Photosynthesis: converting light to energy</h3>

            <div className="text-xs text-blue-700 font-medium mb-1">Equation 1 · Spoken description</div>
            <p className="rounded-lg border border-blue-300 bg-blue-50 px-3 py-2 text-sm text-blue-900 mb-4">
              {selectedPassage}
            </p>

            <div className="text-xs text-blue-700 font-medium mb-1">Figure 2 · Alternative text</div>
            <p className="text-sm text-gray-700">
              Line graph of photosynthesis rate against light intensity. The rate increases as light
              intensity rises, then levels off at high intensity as another factor becomes limiting.
            </p>
            <p className="text-xs text-gray-400 mt-3 mb-4">Edited by TA Name · 09:38 EDT</p>

            <p className="text-xs text-gray-500 border-t border-gray-100 pt-3 mb-3">
              Compare with the original. Select text, then add a flag and comment below.
            </p>
            <button className="rounded-lg border border-gray-300 px-4 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 transition-colors">
              Edit mode
            </button>
          </div>
        </div>

        {/* Flag errors */}
        <div className="mt-5 rounded-xl border border-gray-200 bg-white p-5">
          <div className="flex items-start justify-between">
            <h2 className="text-sm font-semibold text-gray-900">Flag errors</h2>
            <div className="flex items-center gap-4 text-xs text-gray-500">
              <span><span className="font-semibold text-gray-700">1</span> Highlight text</span>
              <span><span className="font-semibold text-gray-700">2</span> Add a comment</span>
              <span><span className="font-semibold text-gray-700">3</span> Flag error</span>
            </div>
          </div>

          <div className="text-xs text-blue-700 font-medium mt-3 mb-1">Selected text · Equation 1 · Page 5</div>
          <div className="grid grid-cols-2 gap-4 items-start">
            <p className="text-sm text-gray-600 italic">“{selectedPassage}”</p>
            <div>
              <input
                value={flagComment}
                onChange={(e) => setFlagComment(e.target.value)}
                placeholder="Describe the error and expected correction..."
                className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm text-gray-800 focus:border-blue-400 focus:outline-none"
              />
              <div className="flex items-center justify-between mt-2">
                <span className="text-xs text-gray-400">A comment is required to submit a flag.</span>
                <button
                  onClick={() => setFlagModalOpen(true)}
                  disabled={!flagComment.trim()}
                  className="rounded-lg bg-blue-900 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800 transition-colors disabled:cursor-not-allowed disabled:opacity-50"
                >
                  Flag error &amp; add comment
                </button>
              </div>
            </div>
          </div>
          <p className="text-xs text-gray-400 mt-3">
            Flags stay attached to the selected passage so the editor can find and resolve them before publication.
          </p>
        </div>

        {/* Regenerate */}
        <div className="mt-5 mb-8 rounded-xl border border-gray-200 bg-white p-5 flex items-center justify-between gap-4">
          <div>
            <h2 className="text-sm font-semibold text-gray-900">Need a fresh draft?</h2>
            <p className="text-xs text-gray-500 mt-0.5">
              Regenerate the entire document and restart review. This replaces the draft and clears edits, flags, comments, and approval. The original file is kept.
            </p>
          </div>
          <button className="flex items-center gap-1.5 rounded-lg border border-gray-300 px-4 py-2.5 text-sm font-medium text-gray-700 hover:bg-gray-50 transition-colors whitespace-nowrap">
            <RefreshIcon /> Regenerate &amp; restart draft
          </button>
        </div>
      </div>

      {/* Flag errors dialog */}
      <Modal open={flagModalOpen} onClose={() => setFlagModalOpen(false)} maxWidth="max-w-md">
        <h2 className="text-lg font-semibold text-gray-900 mb-4">Flag errors</h2>

        <div className="rounded-xl bg-gray-50 p-4 mb-4">
          <div className="text-sm font-semibold text-gray-900 mb-2">Flagged</div>
          <div className="flex flex-col gap-2">
            {["Equation 1", "Figure 1"].map((item) => (
              <div key={item} className="flex items-center justify-between rounded-lg border border-gray-200 bg-white px-3 py-2">
                <span className="text-sm font-medium text-blue-700">{item}</span>
                <button className="text-xs font-medium text-blue-700 hover:underline">Open comment →</button>
              </div>
            ))}
          </div>
        </div>

        <div className="rounded-xl bg-gray-50 p-4 mb-5">
          <div className="text-sm font-semibold text-gray-900 mb-2">New flag</div>
          <div className="flex items-center gap-2 mb-2">
            <select className="flex-1 appearance-none rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm font-medium text-blue-700 focus:border-blue-400 focus:outline-none">
              <option>Select item to flag</option>
              <option>Equation 1</option>
              <option>Figure 2</option>
            </select>
            <button className="rounded-lg bg-blue-900 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800 transition-colors">
              Save flag
            </button>
          </div>
          <textarea
            value={newFlagComment}
            onChange={(e) => setNewFlagComment(e.target.value)}
            rows={3}
            placeholder="This equation is wrong for this reason"
            className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm text-gray-700 focus:border-blue-400 focus:outline-none resize-none"
          />
        </div>

        <div className="flex gap-3">
          <button
            onClick={() => setFlagModalOpen(false)}
            className="rounded-lg bg-blue-900 px-5 py-2.5 text-sm font-semibold text-white hover:bg-blue-800 transition-colors"
          >
            Send flagged errors
          </button>
          <button
            onClick={() => setFlagModalOpen(false)}
            className="rounded-lg border border-gray-300 px-5 py-2.5 text-sm font-medium text-gray-700 hover:bg-gray-50 transition-colors"
          >
            Go back to review
          </button>
        </div>
      </Modal>

      {/* Activity side panel: Audit Log / Changes tabs */}
      {activityOpen && (
        <div className="fixed inset-0 z-40 flex justify-end" role="presentation" onClick={() => setActivityOpen(false)}>
          <div className="absolute inset-0 bg-black/20" />
          <aside
            className="relative h-full w-80 overflow-y-auto border-l border-gray-200 bg-white p-6 shadow-xl"
            onClick={(e) => e.stopPropagation()}
          >
            {/* Tabs */}
            <div className="flex items-center gap-6 border-b border-gray-200 pb-2 mb-4">
              <button
                onClick={() => setActivityTab("audit")}
                className={`text-sm font-semibold pb-1 ${activityTab === "audit" ? "text-gray-900 border-b-2 border-gray-900" : "text-gray-400"}`}
              >
                Audit Log
              </button>
              <button
                onClick={() => setActivityTab("changes")}
                className={`text-sm font-semibold pb-1 ${activityTab === "changes" ? "text-gray-900 border-b-2 border-gray-900" : "text-gray-400"}`}
              >
                Changes
              </button>
            </div>

            {activityTab === "audit" ? (
              <div>
                <h3 className="text-base font-bold text-gray-900 mb-1">Audit log</h3>
                <p className="text-xs text-gray-500 mb-4">Recent generation, edits, and saves for this document.</p>
                <ol className="relative border-l border-gray-200 ml-1.5 flex flex-col gap-5">
                  {[
                    { title: "Flagged for Errors", body: "Instructor disapproved document review, and flagged questions for error.", time: "1:20 AM", link: "read comments" },
                    { title: "Generated draft v2", body: "AccessPath generated this version from the original PDF and applied readability improvements.", time: "10:42 AM" },
                    { title: "Instructor edited", body: "Instructor Name clarified the overview and reviewed the generated headings.", time: "10:48 AM" },
                    { title: "Accessibility scan", body: "Automated checks identified 3 potential issues for human review.", time: "10:50 AM" },
                    { title: "Auto-saved", body: "Current edits were saved to the Generated draft v2 version.", time: "10:52 AM" },
                  ].map((e) => (
                    <li key={e.title} className="ml-4">
                      <span className="absolute -left-1.5 h-3 w-3 rounded-full bg-blue-500 border-2 border-white" />
                      <div className="text-sm font-semibold text-gray-900">{e.title}</div>
                      <p className="text-xs text-gray-500 mt-0.5">{e.body}</p>
                      <div className="flex items-center justify-between mt-1">
                        <span className="text-xs text-gray-400">{e.time}</span>
                        {e.link && <span className="text-xs text-gray-400">{e.link}</span>}
                      </div>
                    </li>
                  ))}
                </ol>
              </div>
            ) : (
              <div>
                <h3 className="text-base font-bold text-gray-900 mb-1">Changes</h3>
                <p className="text-xs text-gray-500 mb-4">Pick what to regenerate, add a comment, try again.</p>
                <div className="text-sm font-semibold text-gray-900 mb-1">Questions Selected</div>
                <p className="text-center text-sm text-gray-600 mb-4">1, 2, 3, 4, 5, ….</p>
                <div className="text-sm font-semibold text-gray-900 mb-1">Comments:</div>
                <textarea
                  value={regenComment}
                  onChange={(e) => setRegenComment(e.target.value)}
                  rows={4}
                  placeholder="All changes are bad, redo."
                  className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm text-gray-700 mb-4 focus:border-blue-400 focus:outline-none resize-none"
                />
                <button className="rounded-lg bg-blue-600 px-5 py-2.5 text-sm font-semibold text-white hover:bg-blue-700 transition-colors">
                  Regenerate
                </button>
              </div>
            )}
          </aside>
        </div>
      )}
    </div>
  );
}
