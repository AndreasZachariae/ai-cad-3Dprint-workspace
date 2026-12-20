// Three resizable panes (spec §13.2): project browser ~15 %, project panel ~30 %, viewer.
import { Group, Panel, Separator, useDefaultLayout } from "react-resizable-panels";
import { ErrorBoundary } from "@/components/ErrorBoundary";
import { ProjectBrowser } from "@/components/ProjectBrowser";
import { ProjectPanel } from "@/components/panel/ProjectPanel";
import { TooltipProvider } from "@/components/ui/tooltip";
import { ViewerPane } from "@/components/viewer/ViewerPane";
import { cn } from "@/lib/utils";
import { StoreProvider, useStore } from "@/store";

function Handle() {
  return <Separator className="w-px bg-border transition-colors hover:bg-primary data-[separator=active]:bg-primary" />;
}

function Toasts() {
  const { toasts } = useStore();
  return (
    <div className="pointer-events-none fixed right-3 bottom-3 z-[60] flex max-w-md flex-col gap-1.5" role="status" aria-live="polite">
      {toasts.map((t) => (
        <div key={t.id} className={cn("pointer-events-auto rounded-md border px-3 py-2 text-xs shadow-lg", t.kind === "error" ? "border-bad/50 bg-background text-bad" : "border-border bg-background")}>
          {t.text}
        </div>
      ))}
    </div>
  );
}

function Layout() {
  const layout = useDefaultLayout({ id: "cad-main", storage: localStorage });
  const { slug } = useStore();
  return (
    <Group orientation="horizontal" className="h-full" defaultLayout={layout.defaultLayout} onLayoutChanged={layout.onLayoutChanged}>
      <Panel id="browser" defaultSize="15%" minSize="140px" maxSize="35%">
        <ErrorBoundary name="project list">
          <ProjectBrowser />
        </ErrorBoundary>
      </Panel>
      <Handle />
      <Panel id="panel" defaultSize="30%" minSize="280px" maxSize="60%">
        <ErrorBoundary name="project panel" resetKey={slug}>
          <ProjectPanel />
        </ErrorBoundary>
      </Panel>
      <Handle />
      <Panel id="viewer" minSize="320px">
        <ErrorBoundary name="viewer" resetKey={slug}>
          <ViewerPane />
        </ErrorBoundary>
      </Panel>
    </Group>
  );
}

export function App() {
  return (
    <StoreProvider>
      <TooltipProvider delayDuration={350}>
        <Layout />
        <Toasts />
      </TooltipProvider>
    </StoreProvider>
  );
}
