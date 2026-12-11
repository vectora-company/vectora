/**
 * String Utilities
 *
 * String manipulation and formatting functions.
 */

/**
 * Truncate text to a maximum length.
 * Appends "..." if truncated.
 */
export const truncate = (text: string, max: number): string =>
  text.length > max ? `${text.slice(0, max)}...` : text;
