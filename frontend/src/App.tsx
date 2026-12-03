import { Navigate, Route, Routes } from "react-router-dom";
import { LibraryPage } from "@/pages/LibraryPage";
import { ProjectPage } from "@/pages/ProjectPage";
import { ReadingPage } from "@/pages/ReadingPage";
import { SettingsPage } from "@/pages/SettingsPage";
import { SocraticPage } from "@/pages/SocraticPage";
import { GapsPage } from "@/pages/GapsPage";
import { Introduction } from "@/components/Introduction";
import { useGlobalShortcuts } from "@/hooks/useShortcuts";

export default function App() {
  // Navigation shortcuts are available on every screen.
  useGlobalShortcuts();

  return (
    <>
      <Introduction />
      <Routes>
        <Route path="/" element={<LibraryPage />} />
        <Route path="/settings" element={<SettingsPage />} />
        <Route path="/projects/:projectId" element={<ProjectPage />} />
        <Route path="/projects/:projectId/read/:sessionId" element={<ReadingPage />} />
        <Route
          path="/projects/:projectId/socratic/:sessionId"
          element={<SocraticPage />}
        />
        <Route path="/projects/:projectId/gaps" element={<GapsPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </>
  );
}
