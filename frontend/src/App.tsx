import { Sidebar } from "./components/Sidebar";
import { ChatPanel } from "./components/ChatPanel";
import { BottomBar } from "./components/BottomBar";
import { Toasts } from "./components/Toasts";
import { LandingPage } from "./pages/LandingPage";
import { LoginPage } from "./pages/LoginPage";
import { RegisterPage } from "./pages/RegisterPage";
import { VisionAnalysisPage } from "./pages/VisionAnalysisPage";
import VLMPage from "./pages/VLMPage";
import React, { useEffect } from "react";
import { useCouncilStore } from "./store/councilStore";

export default function App() {
  const view = useCouncilStore((s) => s.view);
  const setView = useCouncilStore((s) => s.setView);

  // Sync view with simple path routing: / -> landing, /app -> chat
  // Vision is accessed from chat view via the bottom bar button
  // This avoids adding a router while keeping URLs meaningful.
  useEffect(() => {
    const p = window.location.pathname;
    if (p === "/vlm") setView("vlm");
    else if (p === "/vision") setView("vision");
    else if (p === "/app" && view !== "chat") setView("chat");
    else if ((p === "/" || p === "") && view !== "landing") setView("landing");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (view === "landing") history.replaceState(null, "", "/");
    else if (view === "chat") history.replaceState(null, "", "/app");
    else if (view === "vision") history.replaceState(null, "", "/vision");
    else if (view === "vlm") history.replaceState(null, "", "/vlm");
  }, [view]);

  return (
    <div className="h-screen w-screen overflow-hidden bg-council-bg font-sans text-council-text antialiased">
      <div className="flex h-full min-h-0 overflow-hidden">
        {view === "chat" || view === "vision" ? <Sidebar /> : null}

        <main className="flex h-full min-h-0 flex-1 flex-col overflow-hidden">
          {view === "landing" ? (
            <LandingPage />
          ) : view === "login" ? (
            <LoginPage />
          ) : view === "register" ? (
            <RegisterPage />
          ) : view === "vision" ? (
            <>
              <VisionAnalysisPage />
              <BottomBar />
            </>
          ) : view === "vlm" ? (
            <VLMPage />
          ) : (
            <>
              <ChatPanel />
              <BottomBar />
            </>
          )}
        </main>
      </div>
      <Toasts />
    </div>
  );
}
