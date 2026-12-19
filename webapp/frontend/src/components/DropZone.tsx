import { Upload } from "lucide-react";
import { useRef, useState, type ReactNode } from "react";
import { cn } from "@/lib/utils";

export const ACCEPT =
  "image/*,.heic,.step,.stp,.stl,.brep,.iges,.igs,.f3d,.3mf,.obj,.md,.txt";

/** Drag-and-drop target plus a file picker. Images → input/images, CAD files → input/refs. */
export function DropZone({
  onFiles,
  children,
  className,
  disabled,
}: {
  onFiles: (files: File[]) => void;
  children?: ReactNode;
  className?: string;
  disabled?: boolean;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  return (
    <div
      role="button"
      tabIndex={0}
      aria-disabled={disabled}
      className={cn(
        "flex cursor-pointer flex-col items-center justify-center gap-1 rounded-md border border-dashed border-input p-2 text-center text-[11px] text-muted-foreground hover:bg-muted",
        over && "border-primary bg-accent",
        disabled && "pointer-events-none opacity-50",
        className,
      )}
      onClick={() => input.current?.click()}
      onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && input.current?.click()}
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        const files = Array.from(e.dataTransfer.files);
        if (files.length) onFiles(files);
      }}
    >
      {children ?? (
        <>
          <Upload className="size-4" />
          <span>Drop photos or STEP/STL/F3D here, or click</span>
        </>
      )}
      <input
        ref={input}
        type="file"
        multiple
        accept={ACCEPT}
        className="hidden"
        onChange={(e) => {
          const files = Array.from(e.target.files ?? []);
          e.target.value = "";
          if (files.length) onFiles(files);
        }}
      />
    </div>
  );
}
