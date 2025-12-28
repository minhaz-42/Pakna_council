import { Sidebar } from "./components/Sidebar";
import { ChatPanel } from "./components/ChatPanel";
import { BottomBar } from "./components/BottomBar";
import { Toasts } from "./components/Toasts";
import { LandingPage } from "./pages/LandingPage";
import { LoginPage } from "./pages/LoginPage";
import { RegisterPage } from "./pages/RegisterPage";
import { useCouncilStore } from "./store/councilStore";

export default function App() {
  const view = useCouncilStore((s) => s.view);

  return (
    <div className="h-screen w-screen overflow-hidden bg-council-bg font-sans text-council-text antialiased">
      <div className="flex h-full min-h-0 overflow-hidden">
        {view === "chat" ? <Sidebar /> : null}

        <main className="flex h-full min-h-0 flex-1 flex-col overflow-hidden">
          {view === "landing" ? (
            <LandingPage />
          ) : view === "login" ? (
            <LoginPage />
          ) : view === "register" ? (
            <RegisterPage />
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
