import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { apiGet, apiPost, uploadFiles } from "../lib/api.js";

// File types the backend can convert (see backend/apps/uploads/tasks.py).
const ACCEPTED = ".pdf,.docx,.pptx,.png,.jpg,.jpeg,.gif,.webp";
const MAX_BYTES = 200 * 1024 * 1024; // matches backend MAX_UPLOAD_BYTES

function UploadAreaIcon() {
  return (
    <svg width="32" height="32" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5} className="text-blue-400">
      <path strokeLinecap="round" strokeLinejoin="round" d="M3 16.5v2.25A2.25 2.25 0 005.25 21h13.5A2.25 2.25 0 0021 18.75V16.5m-13.5-9L12 3m0 0l4.5 4.5M12 3v13.5" />
    </svg>
  );
}
function SparklesIcon() {
  return (
    <svg width="16" height="16" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
      <path strokeLinecap="round" strokeLinejoin="round" d="M9.813 15.904L9 18.75l-.813-2.846a4.5 4.5 0 00-3.09-3.09L2.25 12l2.846-.813a4.5 4.5 0 003.09-3.09L9 5.25l.813 2.846a4.5 4.5 0 003.09 3.09L15.75 12l-2.846.813a4.5 4.5 0 00-3.09 3.09zM18.259 8.715L18 9.75l-.259-1.035a3.375 3.375 0 00-2.455-2.456L14.25 6l1.036-.259a3.375 3.375 0 002.455-2.456L18 2.25l.259 1.035a3.375 3.375 0 002.456 2.456L21.75 6l-1.035.259a3.375 3.375 0 00-2.456 2.456z" />
    </svg>
  );
}

export default function Upload() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const [classes, setClasses] = useState([]);
  const [lectures, setLectures] = useState([]);
  const [course, setCourse] = useState("");
  const [lecture, setLecture] = useState("");
  const [newLectureTitle, setNewLectureTitle] = useState("");
  const [creatingLecture, setCreatingLecture] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [files, setFiles] = useState([]);
  const [context, setContext] = useState("");
  const [options, setOptions] = useState({
    figures: true,
    headings: true,
    video: true,
  });
  const [loadError, setLoadError] = useState(null);
  const [needsLogin, setNeedsLogin] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState(null);

  // Load the courses this user belongs to.
  useEffect(() => {
    let cancelled = false;
    apiGet("/classes")
      .then((data) => {
        if (cancelled) return;
        setClasses(data);
        // Default the course to ?course=… (set by a course page's Upload button).
        const wanted = searchParams.get("course");
        if (wanted && data.some((c) => c.id === wanted)) setCourse(wanted);
      })
      .catch((err) => {
        if (cancelled) return;
        if (err.status === 401 || err.status === 403) setNeedsLogin(true);
        else setLoadError(err.message);
      });
    return () => { cancelled = true; };
  }, [searchParams]);

  // Load lectures whenever the course changes.
  useEffect(() => {
    setLecture("");
    setLectures([]);
    if (!course) return;
    let cancelled = false;
    apiGet(`/classes/${course}/lectures`)
      .then((data) => { if (!cancelled) setLectures(data); })
      .catch((err) => { if (!cancelled) setLoadError(err.message); });
    return () => { cancelled = true; };
  }, [course]);

  const addFiles = (fileList) => {
    const picked = Array.from(fileList || []);
    if (!picked.length) return;
    setUploadError(null);
    setFiles((current) => {
      const names = new Set(current.map((f) => f.name));
      return [...current, ...picked.filter((f) => !names.has(f.name))];
    });
  };

  const removeFile = (name) => setFiles((current) => current.filter((f) => f.name !== name));

  const handleDrop = (e) => {
    e.preventDefault();
    setDragging(false);
    addFiles(e.dataTransfer.files);
  };

  const handleFileInput = (e) => {
    addFiles(e.target.files);
    e.target.value = ""; // allow picking the same file again after removing it
  };

  const handleGenerate = async () => {
    setUploadError(null);
    if (!course) return setUploadError("Choose a course.");

    setUploading(true);
    try {
      // If the user chose "Create new lecture", make it now and upload into it.
      let lectureId = lecture;
      if (lecture === "__new__") {
        if (!newLectureTitle.trim()) {
          setUploading(false);
          return setUploadError("Type a title for the new lecture, then try again.");
        }
        const created = await apiPost(`/classes/${course}/lectures`, {
          title: newLectureTitle.trim(),
          order: lectures.length + 1,
        });
        setLectures((prev) => [...prev, created]);
        setLecture(created.id);
        setNewLectureTitle("");
        lectureId = created.id;
      }

      if (!lectureId) return setUploadError("Choose a lecture.");
      if (!files.length) return setUploadError("Add at least one file.");
      const tooBig = files.find((f) => f.size > MAX_BYTES);
      if (tooBig) return setUploadError(`${tooBig.name} is larger than 200 MB.`);

      const data = await uploadFiles(course, lectureId, files);
      setFiles([]);
      // Move straight to the next page: track the first document's progress.
      if (data.results?.length) {
        navigate(`/draft-progress/${data.results[0].id}`);
      } else {
        navigate("/documents");
      }
    } catch (err) {
      if (err.status === 401 || err.status === 403) setNeedsLogin(true);
      setUploadError(err.message);
    } finally {
      setUploading(false);
    }
  };

  const formatSize = (bytes) =>
    bytes >= 1024 * 1024 ? `${(bytes / (1024 * 1024)).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;

  return (
    <div className="p-8">
      <div className="mx-auto max-w-3xl">
      <h1 className="text-2xl font-bold text-gray-900 mb-6">Upload file(s)</h1>

      {needsLogin && (
        <div role="alert" className="mb-4 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
          You need to be logged in to upload. <Link to="/login" className="font-semibold underline">Log in</Link>
        </div>
      )}
      {loadError && (
        <div role="alert" className="mb-4 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {loadError}
        </div>
      )}

      <div className="rounded-xl border border-gray-200 bg-white p-6 flex flex-col gap-5">
        {/* Course selector */}
        <div>
          <label htmlFor="upload-course" className="block text-sm font-semibold text-gray-700 mb-2">Course</label>
          <div className="relative">
            <select
              id="upload-course"
              value={course}
              onChange={(e) => setCourse(e.target.value)}
              className="w-full appearance-none rounded-lg border border-gray-300 px-4 py-2.5 text-sm text-gray-700 bg-white pr-8 focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
            >
              <option value="">{classes.length ? "Choose a course" : "No courses yet"}</option>
              {classes.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}{c.course_code ? ` — ${c.course_code}` : ""}
                </option>
              ))}
            </select>
            <svg className="pointer-events-none absolute right-3 top-3 text-gray-400" width="14" height="14" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M19 9l-7 7-7-7" /></svg>
          </div>
        </div>

        {/* Lecture selector */}
        <div>
          <label htmlFor="upload-lecture" className="block text-sm font-semibold text-gray-700 mb-2">Lecture</label>
          <div className="relative">
            <select
              id="upload-lecture"
              value={lecture}
              onChange={(e) => setLecture(e.target.value)}
              disabled={!course}
              className="w-full appearance-none rounded-lg border border-gray-300 px-4 py-2.5 text-sm text-gray-700 bg-white pr-8 focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500 disabled:bg-gray-50 disabled:text-gray-400"
            >
              <option value="">
                {!course ? "Choose a course first" : lectures.length ? "Choose a lecture" : "This course has no lectures yet"}
              </option>
              {lectures.map((l) => (
                <option key={l.id} value={l.id}>{l.title}</option>
              ))}
              {course && <option value="__new__">+ Create new lecture…</option>}
            </select>
            <svg className="pointer-events-none absolute right-3 top-3 text-gray-400" width="14" height="14" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M19 9l-7 7-7-7" /></svg>
          </div>
          {lecture === "__new__" && (
            <div className="mt-2 flex gap-2">
              <label htmlFor="new-lecture-title" className="sr-only">New lecture title</label>
              <input
                id="new-lecture-title"
                value={newLectureTitle}
                onChange={(e) => setNewLectureTitle(e.target.value)}
                placeholder="e.g. Lecture 5. Momentum"
                className="flex-1 rounded-lg border border-gray-300 px-3 py-2 text-sm text-gray-900 focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
              />
              <button
                type="button"
                disabled={creatingLecture || !newLectureTitle.trim()}
                onClick={async () => {
                  setCreatingLecture(true);
                  setUploadError(null);
                  try {
                    const created = await apiPost(`/classes/${course}/lectures`, {
                      title: newLectureTitle.trim(),
                      order: lectures.length + 1,
                    });
                    setLectures((prev) => [...prev, created]);
                    setLecture(created.id);
                    setNewLectureTitle("");
                  } catch (err) {
                    setUploadError(err.message);
                  } finally {
                    setCreatingLecture(false);
                  }
                }}
                className="rounded-lg bg-blue-900 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
              >
                {creatingLecture ? "Creating…" : "Create"}
              </button>
            </div>
          )}
        </div>

        {/* Drop zone */}
        <div
          onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
          onDragLeave={() => setDragging(false)}
          onDrop={handleDrop}
          className={`flex flex-col items-center justify-center rounded-xl border-2 border-dashed py-10 cursor-pointer transition-colors ${
            dragging ? "border-blue-400 bg-blue-50" : "border-gray-300 bg-gray-50 hover:border-blue-300 hover:bg-blue-50/30"
          }`}
          onClick={() => document.getElementById("file-input").click()}
        >
          <input id="file-input" type="file" multiple className="hidden" accept={ACCEPTED} onChange={handleFileInput} />
          <UploadAreaIcon />
          <p className="mt-2 text-sm font-semibold text-blue-700">
            {files.length ? "Add more files" : "Upload File Here"}
          </p>
        </div>
        <p className="text-xs text-gray-500 -mt-3">Accepted file types: .pdf, .docx, .pptx, images · Maximum 200 MB each</p>

        {files.length > 0 && (
          <ul className="-mt-2 flex flex-col gap-1.5">
            {files.map((f) => (
              <li key={f.name} className="flex items-center justify-between rounded-lg border border-gray-200 px-3 py-2 text-sm">
                <span className="truncate text-gray-800">{f.name}</span>
                <span className="ml-3 flex shrink-0 items-center gap-3">
                  <span className="text-xs text-gray-500">{formatSize(f.size)}</span>
                  <button
                    type="button"
                    onClick={() => removeFile(f.name)}
                    className="text-xs font-medium text-gray-500 hover:text-red-600"
                    aria-label={`Remove ${f.name}`}
                  >
                    Remove
                  </button>
                </span>
              </li>
            ))}
          </ul>
        )}

        {/* Context */}
        <div>
          <label className="block text-sm font-semibold text-gray-700 mb-2">
            Context <span className="font-normal text-gray-400">· optional</span>
          </label>
          <textarea
            value={context}
            onChange={(e) => setContext(e.target.value)}
            rows={3}
            className="w-full rounded-lg border border-gray-300 px-4 py-2.5 text-sm text-gray-700 focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500 resize-none"
            placeholder="Add any notes to help the AI generate a better accessible draft…"
          />
        </div>

        {/* Conversion options */}
        <div>
          <div className="text-sm font-semibold text-gray-700 mb-2">Conversion options</div>
          <div className="flex flex-col gap-2">
            {[
              { key: "figures", label: "Include figure descriptions and equation narration" },
              { key: "headings", label: "Preserve headings and reading order" },
              { key: "video", label: "Create a video transcript when media is present" },
            ].map(({ key, label }) => (
              <label key={key} className="flex items-center gap-2.5 cursor-pointer">
                <input
                  type="checkbox"
                  checked={options[key]}
                  onChange={(e) => setOptions((o) => ({ ...o, [key]: e.target.checked }))}
                  className="h-4 w-4 rounded border-gray-300 text-blue-700 focus:ring-blue-500"
                />
                <span className="text-sm text-gray-700">{label}</span>
              </label>
            ))}
          </div>
        </div>

        <p className="-mt-2 text-xs text-gray-400">
          Context and conversion options aren't sent to the backend yet; the pipeline uses its defaults.
        </p>

        {uploadError && (
          <p role="alert" className="text-sm text-red-600">{uploadError}</p>
        )}

        {/* Actions */}
        <div className="flex justify-between pt-2">
          <button
            onClick={() => navigate("/documents")}
            className="rounded-lg border border-gray-300 px-5 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 transition-colors"
          >
            Cancel
          </button>
          <button
            onClick={handleGenerate}
            disabled={uploading}
            className="flex items-center gap-2 rounded-lg bg-blue-900 px-5 py-2 text-sm font-semibold text-white hover:bg-blue-800 transition-colors disabled:opacity-50"
          >
            <SparklesIcon />
            {uploading ? "Uploading…" : "Generate draft"}
          </button>
        </div>
      </div>
      </div>
    </div>
  );
}
