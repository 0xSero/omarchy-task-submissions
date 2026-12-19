/**
 * Wire and file formats. Everything that crosses a process or disk boundary is
 * validated here.
 */

// --- Stream Mode -----------------------------------------------------------

export type StreamModeMode = "off" | "auto" | "manual"

// --- Privacy config: ~/.config/omarchy/obs-stream-privacy.json --------------

export interface PrivacyConfig {
  /** `false` keeps Stream Mode off until the user turns it on manually. */
  autoActivate?: boolean
  /** Cloak the Omarchy bar from screen share while Stream Mode is active. */
  cloakBar?: boolean
  /** Extra layer-shell namespaces to cloak, matched literally. */
  extraLayers?: string[]
  /** Only cloak `extraLayers` and the bar. Skip the built-in overlay list. */
  disableDefaultLayers?: boolean
  /** Extra window class regexes (RE2, matched case-insensitively and anchored). */
  extraWindowClasses?: string[]
  /** Extra window title regexes (RE2, case-insensitive, unanchored). */
  extraWindowTitles?: string[]
  /** Skip the built-in window class and title lists. */
  disableDefaultWindows?: boolean
  /** Turn on Do Not Disturb while Stream Mode is active. */
  dnd?: boolean
  /** Turn on stay-awake while Stream Mode is active. */
  stayAwake?: boolean
  /** Turn off night light while Stream Mode is active. */
  disableNightlight?: boolean
  /** Mute chat apps (Slack, Discord, ...) in PipeWire while Stream Mode is active. */
  muteChatAudio?: boolean
  /** OBS scene used by the panic button. */
  panicScene?: string
}

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value)

const optionalBoolean = (source: Record<string, unknown>, key: string): boolean | undefined => {
  const value = source[key]
  if (value === undefined) return undefined
  if (typeof value !== "boolean") throw new Error(`invalid ${key}`)
  return value
}

const optionalString = (source: Record<string, unknown>, key: string): string | undefined => {
  const value = source[key]
  if (value === undefined) return undefined
  if (typeof value !== "string") throw new Error(`invalid ${key}`)
  return value
}

const optionalStringArray = (source: Record<string, unknown>, key: string): string[] | undefined => {
  const value = source[key]
  if (value === undefined) return undefined
  if (!Array.isArray(value) || !value.every((entry) => typeof entry === "string")) {
    throw new Error(`invalid ${key}`)
  }
  return [...value]
}

export const decodePrivacyConfig = (text: string): PrivacyConfig => {
  const parsed: unknown = JSON.parse(text)
  if (!isRecord(parsed)) throw new Error("invalid privacy config")
  const config: PrivacyConfig = {}
  const set = <K extends keyof PrivacyConfig>(key: K, value: PrivacyConfig[K] | undefined) => {
    if (value !== undefined) config[key] = value
  }
  set("autoActivate", optionalBoolean(parsed, "autoActivate"))
  set("cloakBar", optionalBoolean(parsed, "cloakBar"))
  set("extraLayers", optionalStringArray(parsed, "extraLayers"))
  set("disableDefaultLayers", optionalBoolean(parsed, "disableDefaultLayers"))
  set("extraWindowClasses", optionalStringArray(parsed, "extraWindowClasses"))
  set("extraWindowTitles", optionalStringArray(parsed, "extraWindowTitles"))
  set("disableDefaultWindows", optionalBoolean(parsed, "disableDefaultWindows"))
  set("dnd", optionalBoolean(parsed, "dnd"))
  set("stayAwake", optionalBoolean(parsed, "stayAwake"))
  set("disableNightlight", optionalBoolean(parsed, "disableNightlight"))
  set("muteChatAudio", optionalBoolean(parsed, "muteChatAudio"))
  set("panicScene", optionalString(parsed, "panicScene"))
  return config
}

// --- Crash-recovery snapshot: ~/.local/state/omarchy/obs-stream-mode.json ----

export interface RecoverySnapshot {
  version: 1
  createdAt: string
  /** Do Not Disturb was off before Stream Mode turned it on. */
  dnd?: { priorOn: boolean }
  /** Stay-awake was off before Stream Mode turned it on. */
  stayAwake?: { priorActive: boolean }
  /** Top bar was visible before Stream Mode hid it via `omarchy-toggle-bar`. */
  barHidden?: { priorHidden: boolean }
  /** Night light state before Stream Mode switched it off. */
  nightlight?: { priorEnabled: boolean; temperature: number | null }
  /** Chat sink-inputs that Stream Mode muted. */
  mutedSinkInputs?: Array<{ index: number; app: string }>
  /** Names of Hyprland rules that Stream Mode enabled. */
  cloakRules?: string[]
}

export const decodeSnapshot = (text: string): RecoverySnapshot => {
  const parsed: unknown = JSON.parse(text)
  if (!isRecord(parsed)) throw new Error("invalid snapshot")
  if (parsed.version !== 1) throw new Error("invalid snapshot version")
  if (typeof parsed.createdAt !== "string") throw new Error("invalid snapshot createdAt")
  const snapshot: RecoverySnapshot = { version: 1, createdAt: parsed.createdAt }

  if (parsed.dnd !== undefined) {
    const value = parsed.dnd
    if (!isRecord(value) || typeof value.priorOn !== "boolean") throw new Error("invalid snapshot dnd")
    snapshot.dnd = { priorOn: value.priorOn }
  }
  if (parsed.stayAwake !== undefined) {
    const value = parsed.stayAwake
    if (!isRecord(value) || typeof value.priorActive !== "boolean") {
      throw new Error("invalid snapshot stayAwake")
    }
    snapshot.stayAwake = { priorActive: value.priorActive }
  }
  if (parsed.barHidden !== undefined) {
    const value = parsed.barHidden
    if (!isRecord(value) || typeof value.priorHidden !== "boolean") {
      throw new Error("invalid snapshot barHidden")
    }
    snapshot.barHidden = { priorHidden: value.priorHidden }
  }
  if (parsed.nightlight !== undefined) {
    const value = parsed.nightlight
    if (
      !isRecord(value) ||
      typeof value.priorEnabled !== "boolean" ||
      !(value.temperature === null || (typeof value.temperature === "number" && Number.isFinite(value.temperature)))
    ) {
      throw new Error("invalid snapshot nightlight")
    }
    snapshot.nightlight = { priorEnabled: value.priorEnabled, temperature: value.temperature }
  }
  if (parsed.mutedSinkInputs !== undefined) {
    const value = parsed.mutedSinkInputs
    if (
      !Array.isArray(value) ||
      !value.every(
        (entry) =>
          isRecord(entry) &&
          typeof entry.index === "number" &&
          Number.isFinite(entry.index) &&
          typeof entry.app === "string",
      )
    ) {
      throw new Error("invalid snapshot mutedSinkInputs")
    }
    snapshot.mutedSinkInputs = value.map((entry) => ({
      index: (entry as { index: number }).index,
      app: (entry as { app: string }).app,
    }))
  }
  if (parsed.cloakRules !== undefined) {
    const value = parsed.cloakRules
    if (!Array.isArray(value) || !value.every((entry) => typeof entry === "string")) {
      throw new Error("invalid snapshot cloakRules")
    }
    snapshot.cloakRules = [...value]
  }
  return snapshot
}

export const encodeSnapshot = (snapshot: RecoverySnapshot): string => JSON.stringify(snapshot)
