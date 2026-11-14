"use client";

import { QueryClientProvider } from "@tanstack/react-query";
import { ThemeProvider } from "next-themes";
import type { ReactNode } from "react";

import { Toaster } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import { getQueryClient } from "@/lib/query-client";

export function Providers({ children }: { children: ReactNode }) {
  const queryClient = getQueryClient();
  return (
    <ThemeProvider attribute="class" defaultTheme="light" enableSystem disableTransitionOnChange>
      <QueryClientProvider client={queryClient}>
        <TooltipProvider delayDuration={200}>
          {children}
          {/*
            Toasts start below the sticky 64px header (76px = header + 12px), so they never cover the
            logo, navigation, bell or account menu: at Sonner's default offset a click on the account
            menu landed on the toast (hardening batch 4A). Phones use the same top clearance.
          */}
          <Toaster
            richColors
            closeButton
            position="top-right"
            offset={{ top: 76, right: 24 }}
            mobileOffset={{ top: 76, right: 16, left: 16 }}
          />
        </TooltipProvider>
      </QueryClientProvider>
    </ThemeProvider>
  );
}
