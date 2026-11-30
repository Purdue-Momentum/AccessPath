import { useState, useEffect } from "react";
import { useNavigate } from "react-router-dom";
import Modal from "../components/Modal.jsx";

const accessibilityChecks = [
  "Headings are structured, but one heading is missing a descriptive label.",
  "Image alt text is present, but one figure caption is not marked as a paragraph.",
  "Color contrast is sufficient for body text, but one table header may need review.",
];

const auditEntries = [
  { title: "Flagged for Errors", body: "Instructor disapproved document review, and flagged questions for error.", time: "1:20 AM", link: "read comments" },
  { title: "Generated draft v2", body: "AccessPath generated this version from the original PDF and applied readability improvements.", time: "10:42 AM" },
  { title: "Instructor edited", body: "Instructor Name clarified the overview and reviewed the generated headings.", time: "10:48 AM" },
  { title: "Accessibility scan", body: "Automated checks identified 3 potential issues for human review.", time: "10:50 AM" },
  { title: "Auto-saved", body: "Current edits were saved to the Generated draft v2 version.", time: "10:52 AM" },
];

export default function EditDoc() {
  const navigate = useNavigate();
  const [view, setView] = useState("generated"); // "original" | "generated"
  const [tab, setTab] = useState("audit"); // "audit" | "changes"
  const [regenComment, setRegenComment] = useState("");
  const score = 69;

  // "Context needed" is driven by the backend. When the conversion pauses on an
  // ambiguous item, the backend reports it and the frontend surfaces this modal.
  // contextNeeded  = there is an unresolved context question for this document.
  // contextOpen    = the modal is currently visible (auto-opens, user can dismiss).
  const [contextNeeded, setContextNeeded] = useState(false);
  const [contextOpen, setContextOpen] = useState(false);
  const [contextAnswer, setContextAnswer] = useState("");

  // TODO(backend): replace this with the real signal, e.g.
  //   GET /api/v1/documents/:id  -> { context_needed: true, question: {...} }
  // Set contextNeeded from the response. For now it stays false until the
  // "Simulate context needed" button (below) flips it, so the UI is demoable.
  useEffect(() => {
    // Example wiring once the endpoint exists:
    // fetch(`/api/v1/documents/${id}`, { credentials: "include" })
    //   .then((r) => r.json())
    //   .then((d) => { if (d.context_needed) { setContextNeeded(true); setContextOpen(true); } });
  }, []);

  // Auto-open the modal whenever the backend flags that context is needed.
  useEffect(() => {
    if (contextNeeded) setContextOpen(true);
  }, [contextNeeded]);

  const resolveContext = () => {
    // TODO(backend): POST the answer, then clear the flag on success.
    setContextNeeded(false);
    setContextOpen(false);
  };

  return (
    <div className="flex flex-1 min-h-0 flex-col bg-white">
      {/* Document sub-header */}
      <div className="flex items-center justify-between border-b border-gray-200 px-6 py-3 flex-shrink-0">
        <div>
          <div className="font-semibold text-gray-900">Week 04 — Photosynthesis</div>
          <div className="text-xs text-gray-500">BIOL 11000</div>
        </div>

        {/* Original / Generated toggle */}
        <div className="flex items-center rounded-lg border border-gray-200 p-0.5">
          <button
            onClick={() => setView("original")}
            className={`rounded-md px-4 py-1.5 text-sm font-medium transition-colors ${
              view === "original" ? "bg-blue-600 text-white" : "text-gray-600 hover:bg-gray-50"
            }`}
          >
            Original
          </button>
          <button
            onClick={() => setView("generated")}
            className={`rounded-md px-4 py-1.5 text-sm font-medium transition-colors ${
              view === "generated" ? "bg-blue-600 text-white" : "text-gray-600 hover:bg-gray-50"
            }`}
          >
            Generated
          </button>
        </div>

        <div className="flex items-center gap-3">
          {/* Temporary demo trigger — remove once the backend drives contextNeeded. */}
          {!contextNeeded && (
            <button
              onClick={() => setContextNeeded(true)}
              className="text-xs font-medium text-gray-400 hover:text-gray-600"
            >
              Simulate context needed
            </button>
          )}
          <span className="rounded-full bg-blue-100 px-3 py-1 text-xs font-semibold text-blue-800">
            Awaiting Approval
          </span>
        </div>
      </div>

      {/* Context needed banner — shown when the backend flags it and the modal is dismissed. */}
      {contextNeeded && !contextOpen && (
        <div className="flex items-center justify-between border-b border-yellow-200 bg-yellow-50 px-6 py-2.5 flex-shrink-0">
          <span className="text-sm text-yellow-800">
            <span className="font-semibold">Context needed:</span> the conversion paused on Equation 1 (page 5).
          </span>
          <button
            onClick={() => setContextOpen(true)}
            className="rounded-lg bg-blue-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-800 transition-colors"
          >
            Open question
          </button>
        </div>
      )}

      {/* Three columns */}
      <div className="flex flex-1 min-h-0">
        {/* Left: ADA compliance */}
        <aside className="w-72 flex-shrink-0 border-r border-gray-200 overflow-y-auto p-5">
          <h2 className="text-sm font-bold text-gray-900 mb-1">ADA compliance</h2>
          <p className="text-xs text-gray-500 mb-4">
            Automated checks do not establish legal ADA compliance. Human review is required.
          </p>

          <div className="flex items-center justify-between mb-1">
            <span className="text-xs font-medium text-gray-700">Automated score</span>
            <span className="text-xs font-bold text-blue-700">{score}%</span>
          </div>
          <div className="h-1.5 bg-gray-200 rounded-full mb-5 overflow-hidden">
            <div className="h-full bg-blue-600 rounded-full" style={{ width: `${score}%` }} />
          </div>

          <h3 className="text-sm font-bold text-gray-900 mb-2">Accessibility checks</h3>
          <ul className="flex flex-col gap-3 mb-5">
            {accessibilityChecks.map((c, i) => (
              <li key={i} className="flex gap-2 text-xs text-gray-600">
                <span className="mt-1 h-1.5 w-1.5 rounded-full bg-blue-500 flex-shrink-0" />
                {c}
              </li>
            ))}
          </ul>

          <div className="rounded-lg border border-gray-200 bg-gray-50 p-3 mb-5">
            <div className="text-xs font-semibold text-gray-700 mb-1">Review note</div>
            <p className="text-xs text-gray-500">Human review required before sharing with students.</p>
          </div>

          <button
            onClick={() => navigate("/review/week4-photosynthesis")}
            className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-700 transition-colors"
          >
            Send to Review
          </button>
        </aside>

        {/* Center: document content */}
        <main className="flex-1 min-w-0 overflow-y-auto p-8">
          <div className="mx-auto max-w-2xl rounded-xl border border-gray-200 p-8">
            <h1 className="text-2xl font-bold text-gray-900 mb-1">Photosynthesis</h1>
            <p className="text-xs text-gray-500 mb-5">
              BIOL 11000 · Week 4 · {view === "original" ? "Original source document" : "Instructor draft for accessibility review"}
            </p>
            <hr className="border-gray-100 mb-5" />

            <h2 className="text-lg font-bold text-gray-900 mb-2">Overview</h2>
            <p className="text-sm text-gray-700 mb-5">
              Plants, algae, and some bacteria use light energy to convert carbon dioxide and water into sugars, releasing oxygen.
            </p>

            <h2 className="text-lg font-bold text-gray-900 mb-2">The Light-Dependent Reactions</h2>
            <p className="text-sm text-gray-700 mb-5">
              Light energy is captured by pigments such as chlorophyll and converted into ATP and NADPH. These energy-rich molecules are then used to drive the light-independent reactions.
            </p>

            <h2 className="text-lg font-bold text-gray-900 mb-2">Key Concepts</h2>
            <ul className="text-sm text-gray-700 list-disc pl-5 flex flex-col gap-1">
              <li>Chloroplasts contain thylakoids and stroma.</li>
              <li>Light intensity, temperature, and CO₂ concentration affect rate.</li>
              <li>Oxygen is released as a byproduct.</li>
            </ul>
          </div>
        </main>

        {/* Right: Audit Log / Changes tabs */}
        <aside className="w-80 flex-shrink-0 border-l border-gray-200 overflow-y-auto p-5">
          <div className="flex items-center gap-6 border-b border-gray-200 pb-2 mb-4">
            <button
              onClick={() => setTab("audit")}
              className={`text-sm font-semibold pb-1 ${tab === "audit" ? "text-gray-900 border-b-2 border-gray-900" : "text-gray-400"}`}
            >
              Audit Log
            </button>
            <button
              onClick={() => setTab("changes")}
              className={`text-sm font-semibold pb-1 ${tab === "changes" ? "text-gray-900 border-b-2 border-gray-900" : "text-gray-400"}`}
            >
              Changes
            </button>
          </div>

          {tab === "audit" ? (
            <div>
              <h3 className="text-base font-bold text-gray-900 mb-1">Audit log</h3>
              <p className="text-xs text-gray-500 mb-4">Recent generation, edits, and saves for this document.</p>
              <ol className="relative border-l border-gray-200 ml-1.5 flex flex-col gap-5">
                {auditEntries.map((e) => (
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

      {/* Context needed dialog — appears when the backend reports an ambiguous item. */}
      <Modal open={contextOpen} onClose={() => setContextOpen(false)} maxWidth="max-w-md">
        <div className="flex items-start justify-between mb-4">
          <h2 className="text-lg font-semibold text-gray-900">Context needed: Equation 1</h2>
          <span className="rounded bg-blue-50 px-2 py-0.5 text-xs font-medium text-blue-700">Page 5</span>
        </div>

        <div className="rounded-lg bg-gray-50 border border-gray-200 p-4 mb-4">
          <div className="text-xs text-blue-700 font-medium mb-2">Equation 1 · Page 5</div>
          <div className="text-lg font-semibold text-gray-900 font-mono leading-relaxed">
            6CO₂ + 6H₂O + light →
            <br />
            C₆H₁₂O₆ + 6O₂
          </div>
        </div>

        <p className="text-sm text-gray-700 mb-4">
          The oxygen subscript is unclear in the scan. Does the product read “6O₂” (six oxygen molecules)?
        </p>

        <textarea
          value={contextAnswer}
          onChange={(e) => setContextAnswer(e.target.value)}
          rows={2}
          placeholder="Type your answer here…"
          className="w-full rounded-lg border border-gray-300 px-4 py-2.5 text-sm text-gray-700 mb-4 focus:border-blue-500 focus:outline-none resize-none"
        />

        <div className="flex gap-3">
          <button
            onClick={resolveContext}
            className="rounded-lg bg-blue-900 px-5 py-2.5 text-sm font-semibold text-white hover:bg-blue-800 transition-colors"
          >
            Add context &amp; resume
          </button>
          <button
            onClick={() => setContextOpen(false)}
            className="rounded-lg border border-gray-300 px-5 py-2.5 text-sm font-medium text-gray-700 hover:bg-gray-50 transition-colors"
          >
            Continue
          </button>
        </div>
      </Modal>
    </div>
  );
}
