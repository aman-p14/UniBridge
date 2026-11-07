"use client";

import { Eye, EyeOff } from "lucide-react";
import { useState, type ComponentProps, type KeyboardEvent } from "react";

import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";

/**
 * A password input with a show/hide toggle and a Caps Lock hint. The toggle's name is visually
 * hidden text rather than an aria-label, so the field stays the only thing labelled "Password".
 */
export function PasswordInput({ className, onBlur, onKeyDown, onKeyUp, ...props }: Omit<ComponentProps<typeof Input>, "type">) {
  const [visible, setVisible] = useState(false);
  const [capsLock, setCapsLock] = useState(false);
  const checkCapsLock = (event: KeyboardEvent<HTMLInputElement>) => setCapsLock(event.getModifierState("CapsLock"));
  return (
    <>
      <div className="relative">
        <Input
          type={visible ? "text" : "password"}
          className={cn("pr-10", className)}
          spellCheck={false}
          onKeyDown={(event) => {
            checkCapsLock(event);
            onKeyDown?.(event);
          }}
          onKeyUp={(event) => {
            checkCapsLock(event);
            onKeyUp?.(event);
          }}
          onBlur={(event) => {
            setCapsLock(false);
            onBlur?.(event);
          }}
          {...props}
        />
        <button
          type="button"
          aria-pressed={visible}
          aria-controls={props.id}
          onClick={() => setVisible((value) => !value)}
          className="absolute inset-y-0 right-0 flex w-10 items-center justify-center rounded-r-lg text-muted-foreground transition-colors hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none"
        >
          {visible ? <EyeOff className="size-4" aria-hidden="true" /> : <Eye className="size-4" aria-hidden="true" />}
          <span className="sr-only">Show password</span>
        </button>
      </div>
      {capsLock ? (
        <p role="status" className="text-xs font-medium text-warning-foreground dark:text-warning">
          Caps Lock is on.
        </p>
      ) : null}
    </>
  );
}
