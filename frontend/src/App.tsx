import { Sidebar } from "./components/Sidebar";
import { ChatPanel } from "./components/ChatPanel";
import { BottomBar } from "./components/BottomBar";
import { Toasts } from "./components/Toasts";
import { LandingPage } from "./pages/LandingPage";
import { LoginPage } from "./pages/LoginPage";
import { RegisterPage } from "./pages/RegisterPage";
import { VisionAnalysisPage } from "./pages/VisionAnalysisPage";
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
    if (p === "/app" && view !== "chat") setView("chat");
    if ((p === "/" || p === "") && view !== "landing") setView("landing");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (view === "landing") history.replaceState(null, "", "/");
    if (view === "chat" || view === "vision") history.replaceState(null, "", "/app");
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
