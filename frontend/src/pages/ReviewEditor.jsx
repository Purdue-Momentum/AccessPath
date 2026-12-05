import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { apiGet, apiPatch, apiPost, originalUrl, pageImageUrl } from "../lib/api.js";
import { COURSE_LABEL, NODE_KIND, NODE_STATE, formatDateTime, formatTime } from "../lib/format.js";
import { displayName, useSession } from "../lib/session.jsx";
import Modal from "../components/Modal.jsx";

// Kinds a reviewer can always switch to (no image/media asset needed). image, graph,
// audio and video are only offered when the node already carries an asset, because the
// backend rejects changing to those without one (PATCH /nodes/:id/kind).
const ASSET_FREE_KINDS = ["text", "code", "equation", "table"];
const ASSET_KINDS = ["image", "graph", "audio", "video"];

// First-pass editor for changing a node's kind. The frontend team can restyle/relocate this;
// it maps 1:1 to the backend contract in docs/ (per-kind `extra` fields) so it just works.
function ChangeTypeForm({ node, onDone, onCancel }) {
  const hasAsset = Boolean(node.source_ref?.asset_key || node.source_ref?.asset_id);
  const options = hasAsset ? [...ASSET_FREE_KINDS, ...ASSET_KINDS] : ASSET_FREE_KINDS;
  const v = node.current_version;
  const [kind, setKind] = useState(ASSET_FREE_KINDS.includes(node.kind) ? node.kind : "text");
  const [content, setContent] = useState(v?.content || "");
  const [language, setLanguage] = useState(v?.extra?.language || "python");
  const [headingLevel, setHeadingLevel] = useState(v?.extra?.heading_level ?? "");
  const [headers, setHeaders] = useState((v?.extra?.headers || []).join(", "));
  const [rows, setRows] = useState((v?.extra?.rows || []).map((r) => r.join(" | ")).join("\n"));
  const [longDesc, setLongDesc] = useState(v?.extra?.long_description || "");
  const [transcript, setTranscript] = useState(v?.extra?.transcript || "");
  const [visualDesc, setVisualDesc] = useState(v?.extra?.visual_description || "");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  // Build the `extra` object the backend requires for the chosen kind.
  const buildExtra = () => {
    if (kind === "text") return headingLevel === "" ? { heading_level: null } : { heading_level: Number(headingLevel) };
    if (kind === "code") return { language: language.trim() };
    if (kind === "equation") return {};
    if (kind === "table") {
      const hs = headers.split(",").map((h) => h.trim()).filter(Boolean);
      const rs = rows.split("\n").map((line) => line.trim()).filter(Boolean)
        .map((line) => line.split("|").map((c) => c.trim()));
      return { headers: hs, rows: rs };
    }
    if (kind === "image" || kind === "graph") return { long_description: longDesc.trim() };
    if (kind === "audio") return { transcript: transcript.trim() };
    if (kind === "video") return { transcript: transcript.trim(), visual_description: visualDesc.trim() };
    return {};
  };

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      await apiPatch(`/nodes/${node.id}/kind`, { kind, content, extra: buildExtra(), note: note.trim() });
      await onDone();
    } catch (err) {
      // The backend's extra/kind/detail messages are reviewer-friendly; show them as-is.
      setError(err.message);
      setBusy(false);
    }
  };

  const field = "w-full rounded-lg border border-gray-300 px-3 py-2 text-sm text-gray-800 focus:border-blue-400 focus:outline-none";

  return (
    <div className="mt-3 rounded-lg border border-blue-200 bg-blue-50/40 p-3">
      <p className="text-xs font-semibold text-gray-700 mb-2">Change this piece's type</p>
      <label htmlFor={`kind-${node.id}`} className="sr-only">New type</label>
      <select id={`kind-${node.id}`} value={kind} onChange={(e) => setKind(e.target.value)} className={field}>
        {options.map((k) => <option key={k} value={k}>{NODE_KIND[k]}</option>)}
      </select>
      {!hasAsset && (
        <p className="mt-1 text-xs text-gray-500">Image, graph, audio and video aren't options here because this piece has no attached file.</p>
      )}

      <label htmlFor={`ct-content-${node.id}`} className="mt-2 block text-xs text-gray-600">
        {kind === "equation" ? "LaTeX" : kind === "image" || kind === "graph" ? "Alt text" : "Content"}
      </label>
      <textarea id={`ct-content-${node.id}`} value={content} onChange={(e) => setContent(e.target.value)} rows={3} className={`${field} font-mono`} />

      {kind === "text" && (
        <div className="mt-2">
          <label htmlFor={`ct-hl-${node.id}`} className="block text-xs text-gray-600">Heading level (blank = body text)</label>
          <select id={`ct-hl-${node.id}`} value={headingLevel} onChange={(e) => setHeadingLevel(e.target.value)} className={field}>
            <option value="">Body text</option>
            {[1, 2, 3, 4, 5, 6].map((n) => <option key={n} value={n}>Heading {n}</option>)}
          </select>
        </div>
      )}
      {kind === "code" && (
        <div className="mt-2">
          <label htmlFor={`ct-lang-${node.id}`} className="block text-xs text-gray-600">Language</label>
          <input id={`ct-lang-${node.id}`} value={language} onChange={(e) => setLanguage(e.target.value)} className={field} />
        </div>
      )}
      {kind === "table" && (
        <div className="mt-2 flex flex-col gap-2">
          <div>
            <label htmlFor={`ct-h-${node.id}`} className="block text-xs text-gray-600">Headers (comma-separated)</label>
            <input id={`ct-h-${node.id}`} value={headers} onChange={(e) => setHeaders(e.target.value)} placeholder="Object, Work (J)" className={field} />
          </div>
          <div>
            <label htmlFor={`ct-r-${node.id}`} className="block text-xs text-gray-600">Rows (one per line, cells separated by |)</label>
            <textarea id={`ct-r-${node.id}`} value={rows} onChange={(e) => setRows(e.target.value)} rows={3} placeholder={"Block A | 40\nBlock B | 60"} className={`${field} font-mono`} />
          </div>
        </div>
      )}
      {(kind === "image" || kind === "graph") && (
        <div className="mt-2">
          <label htmlFor={`ct-ld-${node.id}`} className="block text-xs text-gray-600">Long description</label>
          <textarea id={`ct-ld-${node.id}`} value={longDesc} onChange={(e) => setLongDesc(e.target.value)} rows={2} className={field} />
        </div>
      )}
      {(kind === "audio" || kind === "video") && (
        <div className="mt-2">
          <label htmlFor={`ct-t-${node.id}`} className="block text-xs text-gray-600">Transcript</label>
          <textarea id={`ct-t-${node.id}`} value={transcript} onChange={(e) => setTranscript(e.target.value)} rows={2} className={field} />
        </div>
      )}
      {kind === "video" && (
        <div className="mt-2">
          <label htmlFor={`ct-vd-${node.id}`} className="block text-xs text-gray-600">Visual description</label>
          <textarea id={`ct-vd-${node.id}`} value={visualDesc} onChange={(e) => setVisualDesc(e.target.value)} rows={2} className={field} />
        </div>
      )}

      <label htmlFor={`ct-note-${node.id}`} className="mt-2 block text-xs text-gray-600">Note (optional)</label>
      <input id={`ct-note-${node.id}`} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Why you changed the type…" className={field} />

      {error && <p role="alert" className="mt-2 text-sm text-red-600">{error}</p>}
      <div className="mt-3 flex gap-2">
        <button onClick={submit} disabled={busy || !content.trim()}
          className="rounded-lg bg-blue-900 px-4 py-1.5 text-sm font-semibold text-white disabled:opacity-50">
          {busy ? "Saving…" : "Change type"}
        </button>
        <button onClick={onCancel} disabled={busy} className="rounded-lg border border-gray-300 px-4 py-1.5 text-sm text-gray-700">Cancel</button>
      </div>
    </div>
  );
}

function CheckIcon() {
  return (
    <svg width="14" height="14" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2.5} aria-hidden="true">
      <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
    </svg>
  );
}


// Accessibility checks for one page's pieces. Each check is something a screen-reader
// user depends on; the score is the share that pass. Human approval counts, so the
// score rises as reviewers sign off.
function adaChecklist(nodes) {
  const checks = [];
  const add = (ok, msg) => checks.push({ ok, msg });
  const content = (n) => n.current_version?.content || "";
  const extra = (n) => n.current_version?.extra || {};
  const texts = nodes.filter((n) => n.kind === "text" || n.kind === "heading");
  if (texts.length) add(texts.some((n) => n.kind === "heading" || /^#{1,6} /m.test(content(n))), "Page has no heading");
  for (const n of nodes.filter((n) => n.kind === "image" || n.kind === "graph")) {
    add(content(n).trim().length > 0, "A figure has no alt text");
    add((extra(n).long_description || "").trim().length > 0, "A figure has no long description");
  }
  for (const n of nodes.filter((n) => n.kind === "table" || /^\|.*\|\s*$/m.test(content(n)))) {
    add(/about this table/i.test(content(n)) || !!extra(n).summary, "A table has no summary");
  }
  for (const n of nodes.filter((n) => n.kind === "code")) add(!!extra(n).language, "Code has no language label");
  const human = ["prof_review", "approved", "exported"];
  add(nodes.every((n) => human.includes(n.state)), "Not every piece is approved by a person yet");
  const passed = checks.filter((c) => c.ok).length;
  return { passed, total: checks.length, percent: checks.length ? Math.round((passed / checks.length) * 100) : 100,
           missing: [...new Set(checks.filter((c) => !c.ok).map((c) => c.msg))] };
}

// Small donut chart showing a page's accessibility checklist score.
function AdaDonut({ percent, label }) {
  const r = 16;
  const c = 2 * Math.PI * r;
  const offset = c * (1 - percent / 100);
  const color = percent >= 80 ? "#16a34a" : percent >= 60 ? "#ca8a04" : "#dc2626";
  return (
    <div className="flex items-center gap-2">
      <svg width="44" height="44" viewBox="0 0 44 44" aria-hidden="true" className="flex-shrink-0">
        <circle cx="22" cy="22" r={r} fill="none" stroke="#e5e7eb" strokeWidth="5" />
        <circle
          cx="22" cy="22" r={r} fill="none" stroke={color} strokeWidth="5" strokeLinecap="round"
          strokeDasharray={c} strokeDashoffset={offset} transform="rotate(-90 22 22)"
        />
        <text x="22" y="22" dominantBaseline="central" textAnchor="middle" fontSize="11" fontWeight="700" fill="#374151">
          {percent}%
        </text>
      </svg>
      <span className="text-xs text-gray-600">{label}</span>
    </div>
  );
}

// Guide for writing ADA-compliant alt text, shown in a dialog. (Static content.)
const ALT_TEXT_GUIDE = [
  "Alt text should be short and to the point.",
  "Alt text should communicate the same information as the visual content.",
  "Alt text should refer to relevant content provided by the image, rather than simply describing how the image looks.",
  "Alt text should not contain any extra or unnecessary information, and should not repeat information that is already provided in the text.",
  "Alt text must be in the same language as the main content. For example, if you translate an English document into Spanish, you must also translate the alt text into Spanish.",
];

// What each role may do in each state. Mirrors backend review/state_machine.py TRANSITIONS.
const ACTIONS = {
  ta_review: { approve: ["ta", "professor"], edit: ["ta", "professor"], flag: ["ta", "professor"], regenerate: ["ta", "professor"] },
  flagged: { unflag: ["ta", "professor"] },
  prof_review: { approve: ["professor"], edit: ["professor"], send_back: ["professor"] },
};
const AI_WORKING = new Set(["processing", "revising"]);

function NodeCard({ node, role, onChanged }) {
  const allowed = Object.entries(ACTIONS[node.state] || {}).filter(([, roles]) => roles.includes(role)).map(([a]) => a);
  const can = (a) => allowed.includes(a);
  const [editing, setEditing] = useState(false);
  const [changingType, setChangingType] = useState(false);
  const [draft, setDraft] = useState(node.current_version?.content || "");
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState(null);
  const st = NODE_STATE[node.state] || { label: node.state, cls: "bg-gray-100 text-gray-700" };
  const v = node.current_version;
  const label = `${NODE_KIND[node.kind] || node.kind} ${node.order + 1}`;
  const longDescription = v?.extra?.long_description;

  const run = async (action, body = {}) => {
    setBusy(action);
    setError(null);
    try {
      const path = action === "save" ? `/nodes/${node.id}/versions` : `/nodes/${node.id}/${action.replace("_", "-")}`;
      await apiPost(path, body);
      setComment("");
      setEditing(false);
      await onChanged();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(null);
    }
  };

  const needsComment = (a) => (a === "send_back" || a === "flag") && !comment.trim();

  return (
    <section aria-label={label} className={`rounded-xl border bg-white p-5 ${node.state === "flagged" ? "border-red-200" : "border-gray-200"}`}>
      <div className="flex items-start justify-between gap-3">
        <div>
          <h3 className="text-sm font-semibold text-gray-900">{label}</h3>
          <p className="text-xs text-gray-500 mt-0.5">
            {v ? `v${v.number} · ${v.author_type === "ai" ? "AI draft" : "Human edit"} · ${formatDateTime(v.created_at)}` : "No content yet"}
            {node.confidence != null ? ` · AI confidence ${Math.round(node.confidence * 100)}%` : ""}
            {node.source_ref?.page ? ` · Page ${node.source_ref.page}` : ""}
          </p>
        </div>
        <span className={`rounded-full px-2.5 py-0.5 text-xs font-medium whitespace-nowrap ${st.cls}`}>
          {AI_WORKING.has(node.state) ? "⟳ " : ""}{st.label}
        </span>
      </div>

      {node.flag_reason && ["ta_review", "revising"].includes(node.state) && (
        <p className="mt-3 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900"><strong>Professor's note:</strong> {node.flag_reason}</p>
      )}
      {node.flag_reason && node.state === "flagged" && (
        <p className="mt-3 rounded-lg bg-red-50 px-3 py-2 text-xs text-red-800"><strong>Flag:</strong> {node.flag_reason}</p>
      )}

      {changingType ? (
        <ChangeTypeForm node={node} onDone={async () => { setChangingType(false); await onChanged(); }} onCancel={() => setChangingType(false)} />
      ) : editing ? (
        <div className="mt-3">
          <label htmlFor={`edit-${node.id}`} className="sr-only">Edit {label}</label>
          <textarea id={`edit-${node.id}`} value={draft} onChange={(e) => setDraft(e.target.value)} rows={Math.min(12, Math.max(3, draft.split("\n").length + 1))}
            className="w-full rounded-lg border border-blue-300 px-3 py-2 text-sm text-gray-900 focus:border-blue-500 focus:outline-none font-mono" />
          <div className="mt-2 flex gap-2">
            <button onClick={() => run("save", { content: draft, note: comment.trim() })} disabled={busy || !draft.trim() || draft === v?.content}
              className="rounded-lg bg-blue-900 px-4 py-1.5 text-sm font-semibold text-white disabled:opacity-50">
              {busy === "save" ? "Saving…" : `Save as v${(v?.number || 0) + 1}`}
            </button>
            <button onClick={() => { setEditing(false); setDraft(v?.content || ""); }} className="rounded-lg border border-gray-300 px-4 py-1.5 text-sm text-gray-700">Cancel</button>
          </div>
        </div>
      ) : (
        <div className="mt-3 rounded-lg bg-gray-50 px-3 py-2 text-sm text-gray-900 whitespace-pre-wrap">
          {v?.content || <span className="text-gray-400">The AI is still drafting this piece.</span>}
          {longDescription && <p className="mt-2 text-xs text-gray-600"><strong>Long description:</strong> {longDescription}</p>}
        </div>
      )}

      {allowed.length > 0 && !changingType && (
        <div className="mt-3">
          {(can("flag") || can("send_back") || can("regenerate") || editing) && (
            <>
              <label htmlFor={`comment-${node.id}`} className="sr-only">Comment for {label}</label>
              <input id={`comment-${node.id}`} value={comment} onChange={(e) => setComment(e.target.value)}
                placeholder={editing ? "Optional note about this edit…" : "Comment (required to flag or send back; tells the AI what to fix)…"}
                className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm text-gray-800 focus:border-blue-400 focus:outline-none" />
            </>
          )}
          {!editing && (
            <div className="mt-2 flex flex-wrap gap-2">
              {can("approve") && (
                <button onClick={() => run("approve", { comment: comment.trim() })} disabled={!!busy}
                  className="flex items-center gap-1 rounded-lg bg-blue-900 px-3 py-1.5 text-sm font-semibold text-white hover:bg-blue-800 disabled:opacity-50">
                  <CheckIcon /> {busy === "approve" ? "Approving…" : role === "professor" && node.state === "prof_review" ? "Final approve" : "Approve"}
                </button>
              )}
              {can("edit") && (
                <button onClick={() => { setDraft(v?.content || ""); setEditing(true); }} disabled={!!busy}
                  className="rounded-lg border border-gray-300 px-3 py-1.5 text-sm text-gray-700 hover:bg-gray-50">Edit</button>
              )}
              {can("edit") && v && (
                <button onClick={() => setChangingType(true)} disabled={!!busy}
                  title="Fix a piece the AI labelled as the wrong type"
                  className="rounded-lg border border-gray-300 px-3 py-1.5 text-sm text-gray-700 hover:bg-gray-50">Change type</button>
              )}
              {can("flag") && (
                <button onClick={() => run("flag", { comment: comment.trim() })} disabled={!!busy || needsComment("flag")}
                  title={needsComment("flag") ? "Add a comment first" : undefined}
                  className="rounded-lg border border-red-300 px-3 py-1.5 text-sm text-red-700 hover:bg-red-50 disabled:opacity-50">Flag error</button>
              )}
              {can("unflag") && (
                <button onClick={() => run("unflag", { comment: comment.trim() })} disabled={!!busy}
                  className="rounded-lg border border-gray-300 px-3 py-1.5 text-sm text-gray-700 hover:bg-gray-50">Resolve flag</button>
              )}
              {can("regenerate") && (
                <button onClick={() => run("regenerate", { comment: comment.trim() })} disabled={!!busy}
                  className="rounded-lg border border-gray-300 px-3 py-1.5 text-sm text-gray-700 hover:bg-gray-50">
                  {busy === "regenerate" ? "Asking AI…" : "Regenerate with AI"}
                </button>
              )}
              {can("send_back") && (
                <button onClick={() => run("send_back", { comment: comment.trim() })} disabled={!!busy || needsComment("send_back")}
                  title={needsComment("send_back") ? "Add a comment first" : undefined}
                  className="rounded-lg border border-orange-300 px-3 py-1.5 text-sm text-orange-700 hover:bg-orange-50 disabled:opacity-50">Send back to AI</button>
              )}
            </div>
          )}
        </div>
      )}
      {error && <p role="alert" className="mt-2 text-sm text-red-600">{error}</p>}
    </section>
  );
}

// Pieces grouped by the page they came from, in reading order. Pieces without a page number
// (e.g. from a Word file) are kept together in one group with page null.
function groupByPage(nodes) {
  const groups = [];
  for (const n of nodes) {
    const page = n.source_ref?.page ?? null;
    const last = groups[groups.length - 1];
    if (last && last.page === page) last.nodes.push(n);
    else groups.push({ page, nodes: [n] });
  }
  return groups;
}

// One page of the original beside the pieces drafted from it (PIPELINE_REWORK.md R1).
function PageGroup({ docId, page, total, ada, children }) {
  const [missing, setMissing] = useState(false);
  return (
    <section aria-label={`Page ${page}`} className="grid grid-cols-5 gap-5 items-start">
      <div className="col-span-2 sticky top-4 flex flex-col gap-3">
        {/* Accessibility checklist score for this page, computed from its pieces. */}
        {ada && ada.total > 0 && (
          <div className="rounded-xl border border-gray-200 bg-white p-3">
            <AdaDonut percent={ada.percent} label={`ADA checklist · ${ada.passed} of ${ada.total} checks`} />
            {ada.missing.length > 0 && (
              <ul className="mt-2 flex flex-col gap-0.5 pl-1 text-xs text-gray-500">
                {ada.missing.map((m) => <li key={m}>• {m}</li>)}
              </ul>
            )}
          </div>
        )}
        <div className="rounded-xl border border-gray-200 bg-white p-3">
          <h2 className="text-xs font-semibold text-gray-700 mb-2">Page {page}{total ? ` of ${total}` : ""} of the original</h2>
          {missing ? (
            <p className="text-xs text-gray-500">No picture of this page. Open the original file to compare.</p>
          ) : (
            <a href={pageImageUrl(docId, page)} target="_blank" rel="noreferrer" title="Open this page full size">
              <img src={pageImageUrl(docId, page)} alt={`Page ${page} of the original file, for comparing with the pieces beside it.`}
                loading="lazy" onError={() => setMissing(true)} className="w-full rounded border border-gray-200" />
            </a>
          )}
        </div>
      </div>
      <div className="col-span-3 flex flex-col gap-4">{children}</div>
    </section>
  );
}

function LectureContext({ classId, lecture, onSaved }) {
  const [text, setText] = useState(lecture.ta_context || "");
  const [state, setState] = useState(null);
  const save = async () => {
    setState("saving");
    try {
      await apiPatch(`/classes/${classId}/lectures/${lecture.id}`, { ta_context: text });
      setState("saved");
      onSaved?.();
    } catch (err) {
      setState(err.message);
    }
  };
  return (
    <div className="rounded-xl border border-gray-200 bg-white p-5">
      <label htmlFor="ta-context" className="text-sm font-semibold text-gray-900">Context for the AI</label>
      <p className="text-xs text-gray-500 mt-0.5 mb-2">Notes about {lecture.title} (terms, symbols, what figures show). Used when the AI regenerates pieces.</p>
      <textarea id="ta-context" value={text} onChange={(e) => { setText(e.target.value); setState(null); }} rows={4}
        className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm text-gray-800 focus:border-blue-400 focus:outline-none resize-y" />
      <div className="mt-2 flex items-center gap-3">
        <button onClick={save} disabled={state === "saving" || text === (lecture.ta_context || "")}
          className="rounded-lg border border-gray-300 px-4 py-1.5 text-sm font-medium text-gray-700 hover:bg-gray-50 disabled:opacity-50">Save context</button>
        {state === "saved" && <span className="text-xs text-green-700" role="status">Saved</span>}
        {state && !["saving", "saved"].includes(state) && <span className="text-xs text-red-600" role="alert">{state}</span>}
      </div>
    </div>
  );
}

export default function ReviewEditor() {
  const { id } = useParams();
  const { classes, roleIn } = useSession();
  const [doc, setDoc] = useState(null);
  const [nodes, setNodes] = useState(null);
  const [lecture, setLecture] = useState(null);
  const [events, setEvents] = useState([]);
  const [error, setError] = useState(null);
  const [activityOpen, setActivityOpen] = useState(false);
  const [guideOpen, setGuideOpen] = useState(false);
  const [bulkBusy, setBulkBusy] = useState(false);
  const [bulkError, setBulkError] = useState(null);

  const load = useCallback(async () => {
    try {
      const d = await apiGet(`/documents/${id}`);
      const [n, a, l] = await Promise.all([
        apiGet(`/classes/${d.class_id}/nodes?source_file=${id}`),
        apiGet(`/documents/${id}/audit`),
        apiGet(`/classes/${d.class_id}/lectures/${d.lecture.id}`),
      ]);
      setDoc(d);
      setNodes(n);
      setEvents(a);
      setLecture(l);
      setError(null);
      return n;
    } catch (err) {
      setError(err.status === 404 ? "This document doesn't exist or isn't in your courses." : err.message);
      return null;
    }
  }, [id]);

  // Load, and keep polling while the AI is working on any piece.
  useEffect(() => {
    let cancelled = false;
    let timer;
    const tick = async () => {
      const n = await load();
      if (!cancelled && n?.some((x) => AI_WORKING.has(x.state))) timer = setTimeout(tick, 3000);
    };
    tick();
    return () => { cancelled = true; clearTimeout(timer); };
  }, [load]);

  const refreshAndPoll = useCallback(async () => {
    const n = await load();
    if (n?.some((x) => AI_WORKING.has(x.state))) {
      const again = async () => {
        const m = await load();
        if (m?.some((x) => AI_WORKING.has(x.state))) setTimeout(again, 3000);
      };
      setTimeout(again, 3000);
    }
  }, [load]);

  if (error) return <div className="p-8" role="alert"><p className="text-sm text-red-700">{error}</p><Link to="/documents" className="text-sm text-blue-700 hover:underline">← Back to documents</Link></div>;
  if (!doc || !nodes) return <div className="p-8 text-sm text-gray-500" role="status">Loading review…</div>;

  const role = roleIn(doc.class_id);
  const course = classes.find((c) => c.id === doc.class_id);
  const count = (s) => nodes.filter((n) => n.state === s).length;
  const waitingForProf = nodes.filter((n) => n.state === "prof_review");
  const done = nodes.filter((n) => n.state === "approved" || n.state === "exported").length;
  const allApproved = nodes.length > 0 && done === nodes.length;
  // Decide from the type sniffed from the file's bytes, never the filename: an HTML file
  // renamed .pdf must not be embedded (PIPELINE_REWORK.md item S1).
  const isPdf = doc.detected_type === "application/pdf";
  // Page pictures are rendered for PDFs at upload; every piece from one carries its page number.
  const groups = groupByPage(nodes);
  const byPage = isPdf && nodes.length > 0 && groups.every((g) => g.page != null);
  const pageCount = Math.max(0, ...nodes.map((n) => n.source_ref?.page || 0));
  // Per-page accessibility checklist, computed from the page's own pieces (not a legal audit).
  const adaScores = groups.map((g) => ({ page: g.page, ...adaChecklist(g.nodes) }));
  const card = (n) => <NodeCard key={`${n.id}-${n.current_version?.id}-${n.state}`} node={n} role={role} onChanged={refreshAndPoll} />;

  const bulkApprove = async () => {
    setBulkBusy(true);
    setBulkError(null);
    try {
      await apiPost(`/classes/${doc.class_id}/nodes/bulk-approve`, { node_ids: waitingForProf.map((n) => n.id) });
      await load();
    } catch (err) {
      setBulkError(err.message);
    } finally {
      setBulkBusy(false);
    }
  };

  return (
    <div className="flex-1 overflow-y-auto bg-gray-50">
      <div className="mx-auto max-w-7xl px-6 py-6">
        {/* Header */}
        <div className="text-xs text-blue-700 font-medium mb-1">{COURSE_LABEL(course)}</div>
        <div className="flex items-start justify-between">
          <div>
            <h1 className="text-3xl font-bold text-gray-900">Review before publish</h1>
            <p className="text-xs text-gray-500 mt-1">{doc.filename} · {doc.lecture.title} · You are a {role === "ta" ? "TA" : "professor"} in this course</p>
            <p className="text-xs text-gray-500">TAs approve each piece first; then a professor gives final approval.</p>
          </div>
          <div className="flex flex-col items-end gap-1">
            <span className={`rounded-full px-3 py-1 text-xs font-semibold ${allApproved ? "bg-green-100 text-green-800" : "bg-blue-100 text-blue-800"}`}>
              {allApproved ? "All pieces approved" : `${done} of ${nodes.length} approved`}
            </span>
            <span className="text-xs text-gray-400">
              {count("ta_review")} waiting for TA · {count("prof_review")} for professor · {count("flagged")} flagged
            </span>
            <div className="mt-1 flex items-center gap-3">
              <button onClick={() => setGuideOpen(true)} className="text-xs font-medium text-blue-700 hover:underline">
                Alt text guide
              </button>
              <button onClick={() => setActivityOpen((o) => !o)} className="text-xs font-medium text-blue-700 hover:underline">
                {activityOpen ? "Hide activity" : "View activity"}
              </button>
            </div>
          </div>
        </div>

        {/* Approval bar */}
        <div className="mt-5 rounded-xl border border-gray-200 bg-white p-5 flex items-center justify-between gap-4">
          <div>
            <h2 className="text-sm font-semibold text-gray-900">{allApproved ? "Ready to publish" : "Instructor approval"}</h2>
            <p className="text-xs text-gray-500 mt-0.5">
              {allApproved
                ? "Every piece is approved. Build the accessible HTML for this lecture."
                : role === "professor"
                  ? `${waitingForProf.length} piece${waitingForProf.length === 1 ? " is" : "s are"} waiting for your final approval.`
                  : "Approve, edit or flag each piece. A professor gives final approval."}
            </p>
            {bulkError && <p role="alert" className="mt-1 text-xs text-red-600">{bulkError}</p>}
          </div>
          {allApproved ? (
            <Link to={`/approved/${doc.id}`} className="flex items-center gap-1.5 rounded-lg bg-blue-900 px-4 py-2.5 text-sm font-semibold text-white hover:bg-blue-800 whitespace-nowrap">
              <CheckIcon /> Publish
            </Link>
          ) : role === "professor" && waitingForProf.length > 0 ? (
            <button onClick={bulkApprove} disabled={bulkBusy} className="flex items-center gap-1.5 rounded-lg bg-blue-900 px-4 py-2.5 text-sm font-semibold text-white hover:bg-blue-800 disabled:opacity-50 whitespace-nowrap">
              <CheckIcon /> {bulkBusy ? "Approving…" : `Approve all ${waitingForProf.length}`}
            </button>
          ) : null}
        </div>

        {/* Original file and AI context */}
        <div className="mt-5 grid grid-cols-5 gap-5 items-start">
          <div className="col-span-2 rounded-xl border border-gray-200 bg-white p-5">
            <div className="flex items-center justify-between mb-2">
              <h2 className="text-sm font-semibold text-gray-900">Original file</h2>
              <a href={originalUrl(doc.id)} target="_blank" rel="noreferrer" className="text-xs text-blue-700 hover:underline">Open in new tab ↗</a>
            </div>
            {byPage ? (
              <p className="text-xs text-gray-500">Each page of {doc.filename} is shown below, next to the pieces the AI drafted from it.</p>
            ) : isPdf ? (
              <iframe title={`Original: ${doc.filename}`} src={originalUrl(doc.id)} className="h-[32rem] w-full rounded-lg border border-gray-200" />
            ) : (
              <p className="text-sm text-gray-600">
                {doc.filename} can't be previewed here. <a href={originalUrl(doc.id, { download: true })} className="font-semibold text-blue-700 hover:underline">Download it</a> to compare.
              </p>
            )}
          </div>
          <div className="col-span-3">{lecture && <LectureContext classId={doc.class_id} lecture={lecture} />}</div>
        </div>

        {/* Pieces, page by page beside the page they came from */}
        <div className="mt-5 flex flex-col gap-8">
          {nodes.length === 0 && (
            <div className="rounded-xl border border-gray-200 bg-white p-6 text-sm text-gray-600">
              {doc.pipeline_status === "processing"
                ? <>The AI is still drafting. <Link to={`/draft-progress/${doc.id}`} className="font-semibold text-blue-700 hover:underline">Track progress</Link></>
                : doc.pipeline_status === "failed" ? `Processing failed: ${doc.error}` : "The AI found nothing to review in this file."}
            </div>
          )}
          {byPage
            ? groups.map((g) => (
                <PageGroup key={`page-${g.page}-${g.nodes[0].id}`} docId={doc.id} page={g.page} total={pageCount} ada={adaScores.find((s) => s.page === g.page)}>
                  {g.nodes.map(card)}
                </PageGroup>
              ))
            : <div className="flex flex-col gap-4">{nodes.map(card)}</div>}
        </div>
      </div>

      {/* Activity side panel */}
      {activityOpen && (
        <div className="fixed inset-0 z-40 flex justify-end" role="presentation" onClick={() => setActivityOpen(false)}>
          <div className="absolute inset-0 bg-black/20" />
          <aside aria-label="Activity" className="relative h-full w-96 overflow-y-auto border-l border-gray-200 bg-white p-6 shadow-xl" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-base font-bold text-gray-900">Activity</h3>
              <Link to={`/audit/${doc.id}`} className="text-xs text-blue-700 hover:underline">Full audit log →</Link>
            </div>
            <ol className="relative border-l border-gray-200 ml-1.5 flex flex-col gap-5">
              {events.map((e, i) => (
                <li key={i} className="ml-4">
                  <span className="absolute -left-1.5 h-3 w-3 rounded-full bg-blue-500 border-2 border-white" />
                  <div className="text-sm font-semibold text-gray-900">
                    {e.actor_type === "ai" ? "AccessPath AI" : e.actor_type === "system" ? "AccessPath" : displayName(e.actor)}
                  </div>
                  <p className="text-xs text-gray-500 mt-0.5">{e.detail}</p>
                  <span className="text-xs text-gray-400">{formatTime(e.at)}</span>
                </li>
              ))}
            </ol>
          </aside>
        </div>
      )}


      {/* Alt text ADA guide dialog */}
      <Modal open={guideOpen} onClose={() => setGuideOpen(false)} maxWidth="max-w-lg">
        <h2 className="text-lg font-semibold text-gray-900 mb-1">Writing ADA-compliant alt text</h2>
        <p className="text-xs text-gray-500 mb-4">A quick guide for describing figures accessibly.</p>
        <ul className="list-disc space-y-2 pl-5 text-sm text-gray-700">
          {ALT_TEXT_GUIDE.map((item, i) => (
            <li key={i}>{item}</li>
          ))}
        </ul>
        <a
          href="https://www.section508.gov/create/alternative-text/"
          target="_blank"
          rel="noreferrer"
          className="mt-4 inline-block text-sm font-semibold text-blue-700 hover:underline"
        >
          Click here for more information ↗
        </a>
        <div className="mt-5 flex justify-end">
          <button
            onClick={() => setGuideOpen(false)}
            className="rounded-lg border border-gray-300 px-4 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50"
          >
            Close
          </button>
        </div>
      </Modal>
    </div>
  );
}
