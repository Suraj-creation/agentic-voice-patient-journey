import * as React from "react";

import { cn } from "@/lib/utils";

export const controlClass =
  "flex h-10 w-full rounded-md border border-input bg-surface px-3 py-2 text-base text-ink transition-colors placeholder:text-ink-3 hover:border-brand-600 focus-visible:border-brand-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/30 disabled:cursor-not-allowed disabled:bg-slate-100 disabled:opacity-70 sm:text-sm aria-[invalid=true]:border-danger";

export const Input = React.forwardRef<
  HTMLInputElement,
  React.InputHTMLAttributes<HTMLInputElement>
>(({ className, type, ...props }, ref) => (
  <input type={type} className={cn(controlClass, className)} ref={ref} {...props} />
));
Input.displayName = "Input";

export const Select = React.forwardRef<
  HTMLSelectElement,
  React.SelectHTMLAttributes<HTMLSelectElement>
>(({ className, children, ...props }, ref) => (
  <select ref={ref} className={cn(controlClass, "cursor-pointer pr-8", className)} {...props}>
    {children}
  </select>
));
Select.displayName = "Select";
