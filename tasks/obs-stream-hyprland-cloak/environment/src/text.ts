/** Small text helpers shared by the engine. */

export const MAX_STR_LEN = 160

/** Escape a literal string for use inside an RE2 / JS regular expression. */
export const escapeRegex = (text: string): string => text.replace(/[.*+?^${}()|[\]\\/-]/g, "\\$&")
