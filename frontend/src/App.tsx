import { Sidebar } from "./components/Sidebar";
import { ChatPanel } from "./components/ChatPanel";
import { BottomBar } from "./components/BottomBar";

export default function App() {
  return (
    <div className="h-screen w-screen bg-council-bg font-sans text-council-text antialiased">
      <div className="flex h-full">
        <Sidebar />

        <main className="flex h-full flex-1 flex-col">
          <ChatPanel />
          <BottomBar />
        </main>
      </div>
    </div>
  );
}
