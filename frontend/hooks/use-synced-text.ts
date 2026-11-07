"use client";

import { useState } from "react";

/**
 * Editable text that follows a value from the URL (a search box, a filter field). The local
 * value is re-seeded only when *that* URL value changes (e.g. a search from the header), so a
 * navigation triggered by another field never wipes what the user is typing here.
 */
export function useSyncedText(urlValue: string): [string, (value: string) => void] {
  const [value, setValue] = useState(urlValue);
  const [seen, setSeen] = useState(urlValue);
  if (seen !== urlValue) {
    // Adjusting state during render on prop change (react.dev "you might not need an effect").
    setSeen(urlValue);
    setValue(urlValue);
  }
  return [value, setValue];
}
