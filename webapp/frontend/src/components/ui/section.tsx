import { ChevronDown, ChevronRight } from "lucide-react";
import { useState, type ReactNode } from "react";

/** A collapsible panel section with a dense header (spec §13.2 "─ Inputs ───"). */
export function Section({
  title,
  right,
  children,
  defaultOpen = true,
}: {
  title: string;
  right?: ReactNode;
  children: ReactNode;
  defaultOpen?: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <section className="border-b border-border">
      <div className="flex h-7 items-center gap-1 px-2">
        <button
          type="button"
          className="flex flex-1 cursor-pointer items-center gap-1 text-[11px] font-semibold tracking-wider text-muted-foreground uppercase"
          onClick={() => setOpen(!open)}
          aria-expanded={open}
        >
          {open ? <ChevronDown className="size-3" /> : <ChevronRight className="size-3" />}
          {title}
        </button>
        {right}
      </div>
      {open && <div className="px-3 pb-3">{children}</div>}
    </section>
  );
}
