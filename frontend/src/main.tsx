import React, { useEffect } from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import "./styles.css";
import { useCouncilStore } from "./store/councilStore";
import { ErrorBoundary } from "./components/ErrorBoundary";

function Root() {
  const setHasHydrated = useCouncilStore((s) => s.setHasHydrated);

  useEffect(() => {
    const key = "pakna-council-store";
    const check = () => {
      try {
        if (localStorage.getItem(key)) {
          setHasHydrated(true);
          return true;
        }
      } catch {
        // ignore
      }
      return false;
    };

    if (check()) return;
    const id = setInterval(() => {
      if (check()) clearInterval(id);
    }, 200);
    return () => clearInterval(id);
  }, [setHasHydrated]);

  // Initialize auth from persisted storage (if any)
  useEffect(() => {
    // Call initAuth without hooks to avoid requiring components to call it.
    // It's safe to call even if it does network IO.
    try {
      const init = useCouncilStore.getState().initAuth;
      if (init) void init();
    } catch (e) {
      // ignore
    }
  }, []);

  return <App />;
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <ErrorBoundary>
      <Root />
    </ErrorBoundary>
  </React.StrictMode>
);
