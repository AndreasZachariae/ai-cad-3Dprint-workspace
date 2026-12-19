import { Slider as S } from "radix-ui";

export function Slider({
  value,
  min,
  max,
  step,
  onChange,
  disabled,
  label,
}: {
  value: number;
  min: number;
  max: number;
  step: number;
  onChange: (v: number) => void;
  disabled?: boolean;
  label: string;
}) {
  return (
    <S.Root
      className="relative flex h-4 w-full touch-none items-center select-none data-[disabled]:opacity-50"
      value={[value]}
      min={min}
      max={max}
      step={step}
      disabled={disabled}
      onValueChange={(v) => onChange(v[0])}
    >
      <S.Track className="relative h-1 grow rounded-full bg-muted">
        <S.Range className="absolute h-full rounded-full bg-primary/70" />
      </S.Track>
      <S.Thumb
        aria-label={label}
        className="block size-3 rounded-full border border-primary bg-background shadow focus:ring-2 focus:ring-primary/40 focus:outline-none"
      />
    </S.Root>
  );
}
