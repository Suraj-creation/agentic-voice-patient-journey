import { cva, type VariantProps } from "class-variance-authority";
import * as React from "react";
import { Link, type LinkProps } from "react-router-dom";

import { cn } from "@/lib/utils";

export const buttonVariants = cva(
  "inline-flex shrink-0 cursor-pointer items-center justify-center gap-2 whitespace-nowrap rounded-md text-sm font-semibold transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 disabled:pointer-events-none disabled:opacity-50",
  {
    variants: {
      variant: {
        default: "bg-primary text-primary-foreground hover:bg-brand-800",
        destructive: "bg-destructive text-destructive-foreground hover:bg-danger-ink",
        outline: "border border-line-strong bg-surface text-ink hover:bg-brand-50 hover:border-brand-300",
        secondary: "bg-brand-50 text-brand-800 hover:bg-brand-100",
        ghost: "text-ink-2 hover:bg-brand-50 hover:text-brand-800",
        warm: "bg-warm-100 text-warm-700 hover:bg-warm-200",
      },
      size: {
        default: "h-10 px-4",
        sm: "h-9 px-3 text-[13px]",
        lg: "h-11 px-6 text-[15px]",
        icon: "h-10 w-10",
      },
    },
    defaultVariants: {
      variant: "default",
      size: "default",
    },
  }
);

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant, size, type = "button", ...props }, ref) => (
    <button
      ref={ref}
      type={type}
      className={cn(buttonVariants({ variant, size, className }))}
      {...props}
    />
  )
);
Button.displayName = "Button";

/** A router link that looks like a button (avoids invalid <a><button/></a> nesting). */
export function ButtonLink({
  className,
  variant,
  size,
  ...props
}: LinkProps & VariantProps<typeof buttonVariants>) {
  return <Link className={cn(buttonVariants({ variant, size, className }))} {...props} />;
}
