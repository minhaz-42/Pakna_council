import React from "react";

type Props = {
  children: React.ReactNode;
};

type State = {
  error: Error | null;
};

export class ErrorBoundary extends React.Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: React.ErrorInfo) {
    // eslint-disable-next-line no-console
    console.error("App crashed", error, info);
  }

  render() {
    if (this.state.error) {
      return (
        <div className="min-h-screen w-full bg-council-bg text-council-text flex items-center justify-center p-6">
          <div className="max-w-xl w-full rounded-xl border border-council-border bg-council-panel p-5">
            <div className="text-lg font-semibold">UI failed to load</div>
            <div className="mt-2 text-sm text-council-muted">
              Open Chrome DevTools → Console to see the underlying error.
            </div>
            <pre className="mt-4 max-h-60 overflow-auto rounded-lg bg-black/30 p-3 text-xs">
              {String(this.state.error?.message || this.state.error)}
            </pre>
          </div>
        </div>
      );
    }

    return this.props.children;
  }
}
