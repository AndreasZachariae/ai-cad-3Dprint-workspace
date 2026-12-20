// Catches a render error in one pane, so the rest of the UI keeps working (without it React
// unmounts everything: a white page). Shows the error with Copy and "Try again"; `resetKey`
// (the selected project) clears it on a project switch.
import { Component, type ErrorInfo, type ReactNode } from "react";
import { copyText } from "@/lib/utils";

interface Props {
  name: string;
  resetKey?: string | null;
  children: ReactNode;
}

interface State {
  error: Error | null;
  stack: string;
}

export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null, stack: "" };

  static getDerivedStateFromError(error: Error): Partial<State> {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error(`UI error in the ${this.props.name}:`, error, info.componentStack);
    this.setState({ stack: info.componentStack ?? "" });
  }

  componentDidUpdate(prev: Props): void {
    if (this.state.error && prev.resetKey !== this.props.resetKey) this.setState({ error: null, stack: "" });
  }

  render(): ReactNode {
    const { error, stack } = this.state;
    if (!error) return this.props.children;
    const text = `UI error in the ${this.props.name}${this.props.resetKey ? ` (project ${this.props.resetKey})` : ""}: ${error.message}\n${(error.stack ?? "").split("\n").slice(1, 8).join("\n")}\n${stack.trim().split("\n").slice(0, 8).join("\n")}`;
    return (
      <div className="flex h-full flex-col gap-2 overflow-auto p-3 text-xs" role="alert" data-testid="ui-error">
        <div className="font-semibold text-bad">The {this.props.name} hit an error and stopped drawing.</div>
        <div className="text-muted-foreground">The rest of the page still works. Copy the error and give it to Claude, then try again.</div>
        <pre className="max-h-60 overflow-auto rounded bg-bad/10 p-2 text-[11px] whitespace-pre-wrap text-bad select-text">{text}</pre>
        <div className="flex gap-2">
          <button type="button" className="rounded border border-border px-2 py-1 hover:bg-muted" onClick={() => copyText(text)}>
            Copy error
          </button>
          <button type="button" className="rounded border border-border px-2 py-1 hover:bg-muted" onClick={() => this.setState({ error: null, stack: "" })}>
            Try again
          </button>
        </div>
      </div>
    );
  }
}
