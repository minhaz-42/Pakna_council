import React, { useEffect } from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import "./styles.css";
import { useCouncilStore } from "./store/councilStore";
import { ErrorBoundary } from "./components/ErrorBoundary";

function Root() {
  const setHasHydrated = useCouncilStore((s) => s.setHasHydrated);

  useEffect(() => {
    // `hasHydrated` is set via Zustand persist rehydration.
    // Keep a tiny fallback for environments where storage access is blocked.
    const id = setTimeout(() => setHasHydrated(true), 500);
    return () => clearTimeout(id);
  }, [setHasHydrated]);

  // Auth init is triggered after store rehydration (see persist config).

  return <App />;
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <ErrorBoundary>
      <Root />
    </ErrorBoundary>
  </React.StrictMode>
);
