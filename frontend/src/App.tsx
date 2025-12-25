import { Sidebar } from "./components/Sidebar";
import { ChatPanel } from "./components/ChatPanel";
import { BottomBar } from "./components/BottomBar";

export default function App() {
  return (
    <div className="h-screen w-screen overflow-hidden bg-council-bg font-sans text-council-text antialiased">
      <div className="flex h-full min-h-0 overflow-hidden">
        <Sidebar />

        <main className="flex h-full min-h-0 flex-1 flex-col overflow-hidden">
          <ChatPanel />
          <BottomBar />
        </main>
      </div>
    </div>
  );
}
