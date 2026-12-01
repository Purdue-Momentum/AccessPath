import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { reviewQueueDocuments } from "../data/demo.js";

// File-type chip (PDF / VID / etc.) shown at the left of each card.
function FileChip({ type }) {
  return (
    <div className="flex h-11 w-11 items-center justify-center rounded-lg bg-blue-50 text-xs font-bold text-blue-700 flex-shrink-0">
      {type}
    </div>
  );
}

function FilterChip({ label }) {
  return (
    <button className="flex items-center gap-1.5 rounded-lg border border-gray-300 bg-white px-3 py-1.5 text-xs font-medium text-gray-700 hover:bg-gray-50 transition-colors">
      <svg width="10" height="10" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
        <path strokeLinecap="round" strokeLinejoin="round" d="M19 9l-7 7-7-7" />
      </svg>
      {label}
    </button>
  );
}

function InfoIcon() {
  return (
    <svg width="16" height="16" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2} className="text-blue-600 flex-shrink-0">
      <path strokeLinecap="round" strokeLinejoin="round" d="M13 16h-1v-4h-1m1-4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
    </svg>
  );
}

function StatusBadge({ status }) {
  if (status === "awaiting_review")
    return <span className="rounded-full bg-yellow-100 px-2.5 py-0.5 text-xs font-medium text-yellow-800">Awaiting review</span>;
  if (status === "flagged")
    return <span className="rounded-full bg-red-100 px-2.5 py-0.5 text-xs font-medium text-red-800">Flagged</span>;
  return null;
}

export default function HumanReviewQueue() {
  const navigate = useNavigate();
  const [docs] = useState(reviewQueueDocuments);

  const awaitingCount = docs.filter((d) => d.status === "awaiting_review").length;
  const flaggedCount = docs.filter((d) => d.status === "flagged").length;

  const handleReview = (doc) => {
    navigate(`/review/${doc.id}`);
  };

  // First card uses the filled primary button; the rest are outlined.
  const buttonStyle = (index) => {
    const base = "rounded-lg px-5 py-2.5 text-sm font-semibold transition-colors whitespace-nowrap";
    return index === 0
      ? `${base} bg-blue-900 text-white hover:bg-blue-800`
      : `${base} border border-gray-300 text-gray-700 hover:bg-gray-50`;
  };

  return (
    <div className="p-8">
      {/* Breadcrumb */}
      <div className="text-xs text-blue-700 font-medium mb-2">
        Instructor workspace · Oct 17, 2026 · 09:18 EDT
      </div>

      <h1 className="text-3xl font-bold text-gray-900 mb-1">Human review queue</h1>
      <p className="text-sm text-gray-500 mb-4">
        Review complete documents and their accessible drafts before publication.
      </p>

      {/* Summary pills */}
      <div className="flex items-center gap-3 mb-4">
        <span className="rounded-full bg-blue-100 px-3 py-1 text-xs font-semibold text-blue-800">
          {docs.length} documents to review
        </span>
        <span className="text-xs font-medium text-gray-600">{awaitingCount} awaiting review</span>
        <span className="text-xs font-medium text-gray-600">{flaggedCount} flagged</span>
      </div>

      {/* Filters */}
      <div className="flex items-center gap-2 mb-6">
        <FilterChip label="Course: All courses" />
        <FilterChip label="Status: Open" />
        <FilterChip label="Type: All documents" />
        <FilterChip label="Reviewer: All staff" />
      </div>

      {/* Document cards */}
      <div className="flex flex-col gap-3 mb-6">
        {docs.map((doc, index) => (
          <div
            key={doc.id}
            className="flex items-center gap-4 rounded-xl border border-gray-200 bg-white p-5 hover:border-gray-300 transition-colors"
          >
            <FileChip type={doc.fileType} />
            <div className="flex-1 min-w-0">
              <div className="font-semibold text-gray-900">{doc.title}</div>
              <div className="text-xs text-gray-500 mt-0.5">{doc.meta}</div>
              <div className="text-sm text-gray-600 mt-1">{doc.checks}</div>
            </div>
            <div className="flex flex-col items-end gap-1 min-w-max">
              <StatusBadge status={doc.status} />
              <div className="text-xs text-gray-400">Assigned: {doc.assignee}</div>
            </div>
            <button onClick={() => handleReview(doc)} className={buttonStyle(index)}>
              Review document
            </button>
          </div>
        ))}
      </div>

      {/* Info note */}
      <div className="rounded-xl border border-blue-200 bg-blue-50 p-4 mb-4">
        <div className="flex items-center gap-2 font-semibold text-blue-800 text-sm mb-1">
          <InfoIcon />
          Review the whole document before publishing
        </div>
        <p className="text-xs text-gray-600">
          Resolve all checks and flags in each accessible draft. Only a professor or instructor can approve and publish it.
        </p>
      </div>

      <div className="flex items-center justify-between text-xs text-gray-400">
        <span>
          Showing all {docs.length} documents · {awaitingCount} awaiting review · {flaggedCount} flagged · BIOL 11000
        </span>
        <button onClick={() => navigate("/documents")} className="text-blue-700 hover:underline">
          View course documents →
        </button>
      </div>
    </div>
  );
}
