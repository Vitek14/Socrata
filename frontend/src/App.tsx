import { useEffect } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { LibraryPage } from "@/pages/LibraryPage";
import { ProgressPage } from "@/pages/ProgressPage";
import { ProjectPage } from "@/pages/ProjectPage";
import { ReadingPage } from "@/pages/ReadingPage";
import { SettingsPage } from "@/pages/SettingsPage";
import { SocraticPage } from "@/pages/SocraticPage";
import { GapsPage } from "@/pages/GapsPage";
import { Introduction } from "@/components/Introduction";
import { BackendGate } from "@/components/BackendGate";
import { useGlobalShortcuts } from "@/hooks/useShortcuts";
import { useBackendStore } from "@/stores/backend";
import { desktopBackendUrl } from "@/lib/desktop";

export default function App() {
  // Navigation shortcuts are available on every screen.
  useGlobalShortcuts();

  // A file dropped outside a drop target would otherwise make the webview
  // open it and throw the app away.  Inside a drop target the handlers have
  // already dealt with the file by the time this runs.
  useEffect(() => {
    const swallow = (event: Event) => event.preventDefault();
    window.addEventListener("dragover", swallow);
    window.addEventListener("drop", swallow);
    return () => {
      window.removeEventListener("dragover", swallow);
      window.removeEventListener("drop", swallow);
    };
  }, []);

  // In the desktop app the backend is a separate process on this machine.
  // A stored address wins, so a user can point the app elsewhere.
  useEffect(() => {
    // Earlier desktop builds persisted their default, which now belongs to
    // AnkiConnect. Only migrate that exact address, and only in Tauri.
    const stored = useBackendStore.getState().baseUrl;
    if (stored && stored !== "http://127.0.0.1:8765") return;
    void desktopBackendUrl().then((url) => {
      if (url) useBackendStore.getState().setBaseUrl(url);
    });
  }, []);

  return (
    <BackendGate>
      <Introduction />
      <Routes>
        <Route path="/" element={<LibraryPage />} />
        <Route path="/settings" element={<SettingsPage />} />
        <Route path="/progress" element={<ProgressPage />} />
        <Route path="/projects/:projectId" element={<ProjectPage />} />
        <Route path="/projects/:projectId/read/:sessionId" element={<ReadingPage />} />
        <Route
          path="/projects/:projectId/socratic/:sessionId"
          element={<SocraticPage />}
        />
        <Route path="/projects/:projectId/gaps" element={<GapsPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BackendGate>
  );
}
