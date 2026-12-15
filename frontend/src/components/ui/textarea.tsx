import * as React from "react";

import { controlClass } from "@/components/ui/input";
import { cn } from "@/lib/utils";

export const Textarea = React.forwardRef<
  HTMLTextAreaElement,
  React.TextareaHTMLAttributes<HTMLTextAreaElement>
>(({ className, ...props }, ref) => (
  <textarea ref={ref} className={cn(controlClass, "h-auto min-h-[88px]", className)} {...props} />
));
Textarea.displayName = "Textarea";
