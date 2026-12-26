import { Component, type ReactNode } from "react";

/** Without this, any render error unmounts the whole app and leaves a blank page. */
export class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <div role="alert" className="panel m-6 space-y-3 p-6">
        <h2 className="text-lg font-bold">This screen stopped working</h2>
        <p className="text-sm text-[var(--text-secondary)]">
          Your seat and team are saved on the server. Reload, then pick the room under My rooms.
        </p>
        <button type="button" className="field cursor-pointer" onClick={() => window.location.reload()}>
          Reload
        </button>
      </div>
    );
  }
}
