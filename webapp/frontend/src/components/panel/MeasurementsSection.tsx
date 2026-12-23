// Photo measurements (D-063): lengths Claude measured in the owner's photos with
// `cad photo ... --save <name>`. Each shows its check image (the photo with the corners,
// reference and points used, the rectified view with its grid, close-ups of every point), so
// the owner can see whether a point sits on the part or on an artifact. Nothing is hidden:
// values, method, plane and resolution are all on the card.
import { Ruler } from "lucide-react";
import { fileUrl } from "@/lib/api";
import type { Measurement } from "@/lib/types";
import { useStore } from "@/store";
import { Section } from "../ui/section";

export function MeasurementsSection() {
  const { detail, version } = useStore();
  const all = detail?.measurements ?? [];
  if (!detail || all.length === 0) return null;
  return (
    <Section title={`Photo measurements (${all.length})`}>
      <div className="flex flex-col gap-2">
        {all.map((m) => (
          <MeasurementCard key={m.name} m={m} slug={detail.slug} version={version} />
        ))}
      </div>
    </Section>
  );
}

export function valueText(v: Measurement["values"][number]): string {
  if (v.mm !== null) return `${v.name} = ${v.mm.toFixed(1)} mm`;
  return `${v.name} = ${v.length ?? "?"} ${v.unit}`.trim();
}

export function MeasurementCard({ m, slug, version }: { m: Measurement; slug: string; version: number }) {
  return (
    <figure className="flex flex-col gap-1 rounded-md border border-border bg-panel p-2 text-xs" data-testid="measurement-card">
      <figcaption className="flex flex-col gap-0.5">
        <span className="flex items-center gap-1.5 font-semibold">
          <Ruler className="size-3.5 text-primary" />
          {m.values.map(valueText).join(" · ") || m.name}
        </span>
        <span className="text-muted-foreground">
          {m.name} · {m.photo}
          {m.created ? ` · ${m.created.replace("T", " ")}` : ""}
        </span>
        <span>how: {m.method}</span>
        {m.plane && <span>plane: {m.plane}</span>}
        {m.resolution && <span className="text-muted-foreground">photo resolves {m.resolution}</span>}
      </figcaption>
      {m.image ? (
        <a href={fileUrl(slug, m.image, version)} target="_blank" rel="noreferrer" title="Open the check image full size">
          <img
            src={fileUrl(slug, m.image, version)}
            alt={`Check image for ${m.name}: the photo with the points used, the rectified view and close-ups`}
            className="w-full rounded border border-border object-contain"
            loading="lazy"
          />
        </a>
      ) : (
        <span className="text-warn">check image {m.name}.png is missing</span>
      )}
      <span className="text-[11px] text-muted-foreground">
        Check the close-ups: each crosshair must sit on the real corner, edge or tick, not on a shadow, a rounded corner or a
        reflection. If one is off, say so in a change request.
      </span>
    </figure>
  );
}
