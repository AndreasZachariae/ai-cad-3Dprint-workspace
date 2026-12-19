import { cva, type VariantProps } from "class-variance-authority";
import type { ButtonHTMLAttributes } from "react";
import { cn } from "@/lib/utils";

const buttonVariants = cva(
  "inline-flex items-center justify-center gap-1.5 whitespace-nowrap rounded-md font-medium transition-colors disabled:pointer-events-none disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-primary [&_svg]:size-3.5 [&_svg]:shrink-0 cursor-pointer",
  {
    variants: {
      variant: {
        default: "bg-primary text-primary-foreground hover:bg-primary/90",
        outline: "border border-input bg-background hover:bg-muted",
        ghost: "hover:bg-muted",
        danger: "bg-bad text-white hover:bg-bad/90",
        toggle:
          "border border-input bg-background hover:bg-muted data-[on=true]:bg-accent data-[on=true]:border-primary/60 data-[on=true]:text-primary",
      },
      size: {
        default: "h-7 px-2.5 text-xs",
        sm: "h-6 px-2 text-xs",
        icon: "h-6 w-6",
        lg: "h-8 px-3 text-sm",
      },
    },
    defaultVariants: { variant: "default", size: "default" },
  },
);

export interface ButtonProps
  extends ButtonHTMLAttributes<HTMLButtonElement>, VariantProps<typeof buttonVariants> {
  on?: boolean;
}

export function Button({ className, variant, size, on, type = "button", ...props }: ButtonProps) {
  return (
    <button
      type={type}
      data-on={on === undefined ? undefined : on ? "true" : "false"}
      aria-pressed={on}
      className={cn(buttonVariants({ variant, size }), className)}
      {...props}
    />
  );
}
