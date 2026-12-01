import { Navigate, Route, Routes, useParams } from "react-router-dom";
import Shell from "./components/Shell.jsx";
import ReviewShell from "./components/ReviewShell.jsx";
import CourseDocuments from "./pages/CourseDocuments.jsx";
import DocumentDetail from "./pages/DocumentDetail.jsx";
import Upload from "./pages/Upload.jsx";
import DraftProgress from "./pages/DraftProgress.jsx";
import ReviewEditor from "./pages/ReviewEditor.jsx";
import ApprovedPublished from "./pages/ApprovedPublished.jsx";
import AuditLog from "./pages/AuditLog.jsx";
import HumanReviewQueue from "./pages/HumanReviewQueue.jsx";
import Profile from "./pages/Profile.jsx";
import Login from "./pages/Login.jsx";
import SignUp from "./pages/SignUp.jsx";
import AcceptInvite from "./pages/AcceptInvite.jsx";
import { RequireLogin } from "./lib/session.jsx";

function EditRedirect() {
  const { id } = useParams();
  return <Navigate to={`/review/${id}`} replace />;
}

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<Navigate to="/documents" replace />} />
      <Route path="*" element={<Navigate to="/documents" replace />} />

      <Route path="/documents" element={<RequireLogin><Shell><CourseDocuments /></Shell></RequireLogin>} />
      <Route path="/document/:id" element={<RequireLogin><Shell><DocumentDetail /></Shell></RequireLogin>} />
      <Route path="/upload" element={<RequireLogin><Shell><Upload /></Shell></RequireLogin>} />
      <Route path="/draft-progress/:id" element={<RequireLogin><Shell><DraftProgress /></Shell></RequireLogin>} />
      <Route path="/approved/:id" element={<RequireLogin><Shell><ApprovedPublished /></Shell></RequireLogin>} />
      <Route path="/audit/:id" element={<RequireLogin><Shell><AuditLog /></Shell></RequireLogin>} />
      <Route path="/review-queue" element={<RequireLogin><Shell><HumanReviewQueue /></Shell></RequireLogin>} />
      <Route path="/profile" element={<RequireLogin><Shell><Profile /></Shell></RequireLogin>} />

      {/* Review editor has its own shell (no sidebar, full-height 3-col layout) */}
      <Route path="/review/:id" element={<RequireLogin><ReviewShell><ReviewEditor /></ReviewShell></RequireLogin>} />
      {/* Editing happens piece by piece in the review editor. */}
      <Route path="/edit/:id" element={<EditRedirect />} />

      {/* Real auth pages from feature/auth-ui (replace the AuthPlaceholder stubs) */}
      <Route path="/login" element={<Login />} />
      <Route path="/signup" element={<SignUp />} />
      <Route path="/invite/:token" element={<RequireLogin><AcceptInvite /></RequireLogin>} />
      {/* Old post-login placeholder; the real app starts at /documents. */}
      <Route path="/dashboard" element={<Navigate to="/documents" replace />} />
    </Routes>
  );
}
