/**
 * Feature Constants
 *
 * Application-wide feature flags and limits.
 */

export const THREAD_FETCH_LIMIT = 100;

/** Texto colado acima deste limite é enviado como anexo `pasted.txt`. */
export const LARGE_PASTE_THRESHOLD = 4_000;

export const IMAGE_UNSUPPORTED_MODEL_MESSAGE =
  "Selected model does not support image uploads";

export const STORAGE_KEYS = {
  CLIENT_PROFILE: "client-profile",
} as const;

export const FEEDBACK_KEY = "ux.thumb_vote" as const;
