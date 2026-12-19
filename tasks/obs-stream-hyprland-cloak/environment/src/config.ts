import { readFile } from "node:fs/promises"
import { decodePrivacyConfig, type PrivacyConfig } from "./protocol.ts"

/**
 * Read `obs-stream-privacy.json`. A missing, unreadable or invalid file gives
 * the defaults, which cloak the most: a typo never turns privacy off.
 */
export const loadPrivacyConfig = async (path: string): Promise<PrivacyConfig> => {
  try {
    return decodePrivacyConfig(await readFile(path, "utf8"))
  } catch {
    return {}
  }
}
