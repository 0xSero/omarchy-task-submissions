import { createHash } from "node:crypto"
import type { RecoverySnapshot } from "./protocol.ts"
import { RecoveryStore } from "./recovery.ts"
import { type Shell, ShellError } from "./shell.ts"
import { escapeRegex } from "./text.ts"

export class HyprlandError extends Error {
  constructor(message: string) {
    super(message)
    this.name = "HyprlandError"
  }
}

// --- Defaults ---------------------------------------------------------------

const DEFAULT_BAR_LAYERS = ["omarchy-bar", "omarchy-bar-mist"]

const DEFAULT_OVERLAY_LAYERS = [
  "omarchy-notifications",
  "omarchy-clipboard",
  "omarchy-menu",
  "omarchy-reminders",
  "omarchy-osd",
  "omarchy-polkit",
  "omarchy-fingerprint",
  "omarchy-network-qr",
  "omarchy-dock",
  "omarchy-dock-apps",
  "omarchy-dock-preview",
  "omarchy-keyboard-panel",
  "omarchy-keyboard-panel-dismiss",
  "omarchy-image-selector",
  "omarchy-emojis",
  "omasnap",
  "selection",
  "omacast",
]

const DEFAULT_WINDOW_CLASSES = [
  "1Password",
  "Bitwarden",
  "KeePassXC",
  "Slack",
  "discord",
  "Signal",
  "TelegramDesktop",
  "thunderbird",
]

/** Regexes (RE2 syntax, case-insensitive) matched against live window titles. */
const DEFAULT_WINDOW_TITLES = [
  "Gmail",
  "Proton Mail",
  "Fastmail",
  "1Password",
  "Bitwarden",
  "Infisical",
  "Vault",
  "API Keys",
  "Access Tokens",
  "Billing",
  "(^|[\\s/\\\\])\\.env(\\b|$)",
  "secrets?\\.(json|ya?ml|toml)",
]

export const TAG_NAME = "stream-private"
const TAG_RULE_NAME = "obs-stream-tag"
const LAYER_PREFIX = "obs-stream-layer-"
const MAX_PATTERN_LENGTH = 256

// --- Plan -------------------------------------------------------------------

export interface LayerRule {
  readonly name: string
  /** RE2 pattern matched against the layer namespace. */
  readonly pattern: string
}

export interface WindowRule {
  readonly name: string
  readonly kind: "class" | "title" | "tag"
  /** Regex source. `class` and `title` rules match case-insensitively. */
  readonly source: string
}

export interface CloakPlan {
  readonly layers: ReadonlyArray<LayerRule>
  readonly windows: ReadonlyArray<WindowRule>
  readonly barCloaked: boolean
}

const shortHash = (value: string): string => createHash("sha256").update(value).digest("hex").slice(0, 12)

const usable = (values: ReadonlyArray<string> | undefined): ReadonlyArray<string> =>
  (values ?? []).filter((value) => value.trim() !== "" && value.length <= MAX_PATTERN_LENGTH)

const uniqueByName = <T extends { readonly name: string }>(rules: ReadonlyArray<T>): ReadonlyArray<T> => [
  ...new Map(rules.map((rule) => [rule.name, rule])).values(),
]

/**
 * Work out which rules Stream Mode turns on. Pure: the same config always gives
 * the same plan with the same rule names, so a later run can find and undo them.
 */
export const buildPlan = (config: {
  cloakBar?: boolean
  extraLayers?: ReadonlyArray<string>
  disableDefaultLayers?: boolean
  extraWindowClasses?: ReadonlyArray<string>
  extraWindowTitles?: ReadonlyArray<string>
  disableDefaultWindows?: boolean
}): CloakPlan => {
  const barCloaked = config.cloakBar ?? true
  const namespaces = [
    ...(barCloaked ? DEFAULT_BAR_LAYERS : []),
    ...(config.disableDefaultLayers === true ? [] : DEFAULT_OVERLAY_LAYERS),
    ...usable(config.extraLayers),
  ]
  const layers = uniqueByName(
    namespaces.map((namespace) => {
      const pattern = `^${escapeRegex(namespace)}$`
      return { name: `${LAYER_PREFIX}${shortHash(pattern)}`, pattern }
    }),
  )

  const defaults = config.disableDefaultWindows === true
  const classSources = [
    ...(defaults ? [] : DEFAULT_WINDOW_CLASSES.map(escapeRegex)),
    ...usable(config.extraWindowClasses),
  ].map((raw) => `^(?:${raw})$`)
  const titleSources = [...(defaults ? [] : DEFAULT_WINDOW_TITLES), ...usable(config.extraWindowTitles)]

  const windows = uniqueByName<WindowRule>([
    ...classSources.map((source) => ({
      name: `obs-stream-class-${shortHash(source)}`,
      kind: "class" as const,
      source,
    })),
    ...titleSources.map((source) => ({
      name: `obs-stream-title-${shortHash(source)}`,
      kind: "title" as const,
      source,
    })),
    { name: TAG_RULE_NAME, kind: "tag" as const, source: TAG_NAME },
  ])

  return { layers, windows, barCloaked }
}

export const ruleCount = (plan: CloakPlan): number => plan.layers.length + plan.windows.length

export const planRuleNames = (plan: CloakPlan): ReadonlyArray<string> => [
  ...plan.layers.map((rule) => rule.name),
  ...plan.windows.map((rule) => rule.name),
]

// --- Lua generation ---------------------------------------------------------

/**
 * Quote a value as a Lua string literal. Backslash, double quote and every
 * control character are escaped, so no input can end the literal or start a
 * new statement.
 */
export const luaString = (value: string): string => {
  let out = '"'
  for (const char of value) {
    const code = char.codePointAt(0) ?? 0
    if (char === "\\") out += "\\\\"
    else if (char === '"') out += '\\"'
    else if (code < 0x20 || code === 0x7f) out += `\\${String(code).padStart(3, "0")}`
    else out += char
  }
  return `${out}"`
}

const windowPattern = (rule: WindowRule): string => (rule.kind === "tag" ? rule.source : `(?i)${rule.source}`)

export const enableChunk = (plan: CloakPlan): string =>
  [
    ...plan.layers.map(
      (rule) =>
        `hl.layer_rule({ name = ${luaString(rule.name)}, match = { namespace = ${luaString(rule.pattern)} }, no_screen_share = true, enabled = true })`,
    ),
    ...plan.windows.map(
      (rule) =>
        `hl.window_rule({ name = ${luaString(rule.name)}, match = { ${rule.kind} = ${luaString(windowPattern(rule))} }, no_screen_share = true, enabled = true })`,
    ),
  ].join("\n")

export const disableChunk = (names: ReadonlyArray<string>): string =>
  names
    .map(
      (name) =>
        `hl.${name.startsWith(LAYER_PREFIX) ? "layer_rule" : "window_rule"}({ name = ${luaString(name)}, enabled = false })`,
    )
    .join("\n")

// --- Window matching (for counts) -------------------------------------------

interface Client {
  address?: string
  class?: string
  title?: string
  tags?: string[]
}

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value)

const decodeClient = (text: string): Client => {
  const value: unknown = JSON.parse(text)
  if (!isRecord(value)) throw new Error("invalid client")
  const client: Client = {}
  if (value.address !== undefined) {
    if (typeof value.address !== "string") throw new Error("invalid address")
    client.address = value.address
  }
  if (value.class !== undefined) {
    if (typeof value.class !== "string") throw new Error("invalid class")
    client.class = value.class
  }
  if (value.title !== undefined) {
    if (typeof value.title !== "string") throw new Error("invalid title")
    client.title = value.title
  }
  if (value.tags !== undefined) {
    if (!Array.isArray(value.tags) || !value.tags.every((tag) => typeof tag === "string")) {
      throw new Error("invalid tags")
    }
    client.tags = [...value.tags]
  }
  return client
}

const decodeClients = (text: string): Client[] => {
  const value: unknown = JSON.parse(text)
  if (!Array.isArray(value)) throw new Error("invalid clients")
  return value.map((entry) => {
    if (!isRecord(entry)) throw new Error("invalid client")
    return decodeClient(JSON.stringify(entry))
  })
}

const compile = (rule: WindowRule): RegExp | undefined => {
  try {
    return new RegExp(rule.source, "i")
  } catch {
    return undefined // RE2-only syntax that JS cannot read: Hyprland still applies it.
  }
}

const isTagged = (client: Client): boolean => (client.tags ?? []).includes(TAG_NAME)

const matchesPlan = (
  client: Client,
  rules: ReadonlyArray<{ readonly rule: WindowRule; readonly re: RegExp | undefined }>,
) =>
  rules.some(({ rule, re }) => {
    if (re === undefined) return false
    if (rule.kind === "class") return re.test(client.class ?? "")
    if (rule.kind === "title") return re.test(client.title ?? "")
    return false
  })

export interface WindowReport {
  readonly cloakedWindowCount: number
  readonly focusedWindowCloaked: boolean
}

const ADDRESS = /^0x[0-9a-f]+$/i

const failed = (output: string): boolean => /error/i.test(output)

/** Talks to the compositor with `hyprctl`. It never reloads the config. */
export class Hyprland {
  readonly shell: Shell
  readonly store: RecoveryStore

  constructor(shell: Shell, store: RecoveryStore) {
    this.shell = shell
    this.store = store
  }

  private async hyprctl(args: ReadonlyArray<string>): Promise<string> {
    let result
    try {
      result = await this.shell.run("hyprctl", args)
    } catch (error) {
      if (error instanceof ShellError) throw new HyprlandError(error.message)
      throw new HyprlandError(error instanceof Error ? error.message : String(error))
    }
    if (result.exitCode === 0 && !failed(result.stdout)) return result.stdout
    throw new HyprlandError(`hyprctl ${args[0] ?? ""} failed (${result.exitCode})`)
  }

  private async persist(change: (snapshot: RecoverySnapshot) => RecoverySnapshot): Promise<void> {
    try {
      await this.store.modify(change)
    } catch (error) {
      throw new HyprlandError(error instanceof Error ? error.message : String(error))
    }
  }

  /** Record the rule names, then turn the rules on with one `hyprctl eval`. */
  async enable(plan: CloakPlan): Promise<void> {
    const names = planRuleNames(plan)
    // Write the names first: a crash after this point can still undo the rules.
    await this.persist((s) => ({ ...s, cloakRules: [...new Set([...(s.cloakRules ?? []), ...names])] }))
    await this.hyprctl(["eval", enableChunk(plan)])
  }

  /** Turn off the rules in `plan` and any rule a crashed run left in the snapshot. */
  async disable(plan: CloakPlan): Promise<void> {
    const loaded = await this.store.load()
    const remembered = loaded?.cloakRules ?? []
    const names = [...new Set([...remembered, ...planRuleNames(plan)])]
    if (names.length === 0) return
    await this.hyprctl(["eval", disableChunk(names)])
    await this.persist((s) => {
      const rest = { ...s }
      delete rest.cloakRules
      return rest
    })
  }

  /** Add or remove the ad-hoc privacy tag on the focused window. Returns the new state. */
  async toggleFocusedWindow(): Promise<boolean> {
    const raw = await this.hyprctl(["activewindow", "-j"])
    let client: Client
    try {
      client = decodeClient(raw)
    } catch {
      throw new HyprlandError("No focused window")
    }
    const address = client.address
    if (address === undefined || !ADDRESS.test(address)) {
      throw new HyprlandError("No focused window")
    }
    const next = !isTagged(client)
    if (next) {
      // Ensure the tag-matching rule is active even if Stream Mode itself is off,
      // so an ad-hoc cloaked window is genuinely hidden from capture right away.
      await this.persist((s) => ({
        ...s,
        cloakRules: [...new Set([...(s.cloakRules ?? []), TAG_RULE_NAME])],
      }))
      await this.hyprctl([
        "eval",
        `hl.window_rule({ name = ${luaString(TAG_RULE_NAME)}, match = { tag = ${luaString(TAG_NAME)} }, no_screen_share = true, enabled = true })`,
      ])
    }
    await this.hyprctl(["dispatch", "tagwindow", `${next ? "+" : "-"}${TAG_NAME}`, `address:${address}`])
    return next
  }

  /** Count windows the rules hide. Never fails: a missing compositor reports zeros. */
  async inspect(plan: CloakPlan, rulesActive: boolean): Promise<WindowReport> {
    try {
      const clients = decodeClients(await this.hyprctl(["clients", "-j"]))
      let active: Client | undefined
      try {
        active = decodeClient(await this.hyprctl(["activewindow", "-j"]))
      } catch {
        active = undefined
      }
      const rules = plan.windows.map((rule) => ({ rule, re: compile(rule) }))
      const cloaked = (client: Client) => isTagged(client) || (rulesActive && matchesPlan(client, rules))
      return {
        cloakedWindowCount: clients.filter(cloaked).length,
        focusedWindowCloaked: active !== undefined && cloaked(active),
      }
    } catch {
      return { cloakedWindowCount: 0, focusedWindowCloaked: false }
    }
  }
}
