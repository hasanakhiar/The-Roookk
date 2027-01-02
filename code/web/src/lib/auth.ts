"use client";

import { useSyncExternalStore } from "react";

/** localStorage key holding the staff JWT. /login must write to this same key. */
export const STAFF_TOKEN_KEY = "roook_token";

function subscribe(onChange: () => void) {
  window.addEventListener("storage", onChange);
  return () => window.removeEventListener("storage", onChange);
}

/**
 * The staff token, or null for the public. Only decides which controls to show;
 * the API checks the token itself on every staff request.
 */
export function useStaffToken(): string | null {
  return useSyncExternalStore(
    subscribe,
    () => localStorage.getItem(STAFF_TOKEN_KEY),
    () => null
  );
}
