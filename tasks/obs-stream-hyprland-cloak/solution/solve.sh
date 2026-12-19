#!/bin/bash
set -eu

cat > /app/src/hyprland.ts <<'OBS_STREAM_EOF'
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

const DEFAULT_OVERLAY_LAYERS = [
  // Only ephemeral secret-bearing overlays that are unmapped while closed.
  // Permanently-mapped transparent surfaces (omarchy-notifications, omarchy-dock,
  // omarchy-bar, omarchy-keyboard-panel-dismiss) must never get no_screen_share
  // because Hyprland paints their entire bounding box solid black on capture.
  "omarchy-clipboard",
  "omarchy-polkit",
  "omarchy-fingerprint",
  "omarchy-network-qr",
  "omarchy-reminders",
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

const windowPattern = (rule: WindowRule): string => {
  if (rule.kind === "tag") return rule.source
  // Hyprland 0.57+ matches window titles with RE2 FullMatch, so wrap title
  // regexes with `.*(?:...).*` to match substrings anywhere in the title.
  if (rule.kind === "title") return `(?i).*(?:${rule.source}).*`
  return `(?i)${rule.source}`
}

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
    const tagLine = `hl.dispatch(hl.dsp.window.tag({ tag = ${luaString(`${next ? "+" : "-"}${TAG_NAME}`)}, window = ${luaString(`address:${address}`)} }))`
    if (next) {
      // Ensure the tag-matching rule is active even if Stream Mode itself is off,
      // so an ad-hoc cloaked window is genuinely hidden from capture right away.
      await this.persist((s) => ({
        ...s,
        cloakRules: [...new Set([...(s.cloakRules ?? []), TAG_RULE_NAME])],
      }))
      const ruleLine = `hl.window_rule({ name = ${luaString(TAG_RULE_NAME)}, match = { tag = ${luaString(TAG_NAME)} }, no_screen_share = true, enabled = true })`
      await this.hyprctl(["eval", `${ruleLine}\n${tagLine}`])
    } else {
      await this.hyprctl(["eval", tagLine])
    }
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

OBS_STREAM_EOF
cat > /app/src/hygiene.ts <<'OBS_STREAM_EOF'
import type { RecoverySnapshot } from "./protocol.ts"
import { RecoveryStore } from "./recovery.ts"
import { runOk, type Shell, ShellError } from "./shell.ts"

/** Chat apps muted in PipeWire while Stream Mode is active. */
const CHAT_APP_PATTERN = /slack|discord|signal|telegram|element|thunderbird/i

export interface HygieneReport {
  readonly dndActive: boolean
  readonly stayAwakeActive: boolean
  readonly barHidden: boolean
  /** One short message per step that failed. Failures never stop other steps. */
  readonly failures: ReadonlyArray<string>
}

type StepError = ShellError | Error

type SnapshotKey = "dnd" | "stayAwake" | "barHidden" | "nightlight"

const dropKey =
  (key: SnapshotKey) =>
  (snapshot: RecoverySnapshot): RecoverySnapshot => {
    const { dnd, stayAwake, barHidden, nightlight, ...rest } = snapshot
    return {
      ...rest,
      ...(key !== "dnd" && dnd !== undefined ? { dnd } : {}),
      ...(key !== "stayAwake" && stayAwake !== undefined ? { stayAwake } : {}),
      ...(key !== "barHidden" && barHidden !== undefined ? { barHidden } : {}),
      ...(key !== "nightlight" && nightlight !== undefined ? { nightlight } : {}),
    }
  }

const setSinkInputs =
  (inputs: ReadonlyArray<{ readonly index: number; readonly app: string }>) =>
  (snapshot: RecoverySnapshot): RecoverySnapshot => {
    const { mutedSinkInputs: _previous, ...rest } = snapshot
    return inputs.length === 0 ? rest : { ...rest, mutedSinkInputs: inputs }
  }

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value)

const decodeIdleStatus = (text: string): { enabled: boolean } => {
  const value: unknown = JSON.parse(text)
  if (!isRecord(value) || typeof value.enabled !== "boolean") throw new Error("invalid idle status")
  return { enabled: value.enabled }
}

const decodeNightlightStatus = (text: string): { enabled: boolean; temperature: number | null } => {
  const value: unknown = JSON.parse(text)
  if (
    !isRecord(value) ||
    typeof value.enabled !== "boolean" ||
    !(
      value.temperature === null ||
      (typeof value.temperature === "number" && Number.isFinite(value.temperature))
    )
  ) {
    throw new Error("invalid nightlight status")
  }
  return { enabled: value.enabled, temperature: value.temperature }
}

interface SinkInput {
  readonly index: number
  readonly mute: boolean
  readonly properties?: Record<string, unknown>
}

const decodeSinkInputs = (text: string): SinkInput[] => {
  const value: unknown = JSON.parse(text)
  if (!Array.isArray(value)) throw new Error("invalid sink inputs")
  return value.map((entry) => {
    if (
      !isRecord(entry) ||
      typeof entry.index !== "number" ||
      !Number.isFinite(entry.index) ||
      typeof entry.mute !== "boolean"
    ) {
      throw new Error("invalid sink input")
    }
    if (entry.properties !== undefined && !isRecord(entry.properties)) {
      throw new Error("invalid sink input properties")
    }
    return {
      index: entry.index,
      mute: entry.mute,
      ...(entry.properties !== undefined ? { properties: entry.properties } : {}),
    }
  })
}

const messageOf = (error: unknown): string =>
  error !== null && typeof error === "object" && "message" in error
    ? String((error as { message: unknown }).message)
    : String(error)

const appNameOf = (properties: Readonly<Record<string, unknown>> | undefined): string => {
  const name = properties?.["application.name"]
  const binary = properties?.["application.process.binary"]
  return [name, binary].filter((value): value is string => typeof value === "string").join(" ")
}

/**
 * Quiet the desktop while streaming (Do Not Disturb, stay-awake, night light,
 * chat audio) and put every setting back afterwards. Each change is recorded
 * in the recovery snapshot before it is made.
 */
export interface HygieneOptions {
  readonly dnd: boolean
  readonly stayAwake: boolean
  readonly hideBar: boolean
  readonly disableNightlight: boolean
  readonly muteChatAudio: boolean
}

export class Hygiene {
  readonly shell: Shell
  readonly store: RecoveryStore

  constructor(shell: Shell, store: RecoveryStore) {
    this.shell = shell
    this.store = store
  }

  private probeDnd(): Promise<boolean> {
    return runOk(this.shell, "omarchy-shell", ["notifications", "isDnd"]).then((out) => out === "on")
  }

  private probeStayAwake(): Promise<boolean> {
    return runOk(this.shell, "omarchy-toggle-idle", ["--status"]).then(
      (out) => decodeIdleStatus(out).enabled,
    )
  }

  private probeBarHidden(): Promise<boolean> {
    return this.shell
      .run("omarchy-toggle-enabled", ["bar-off"])
      .then((result) => result.exitCode === 0)
  }

  private probeNightlight(): Promise<{ enabled: boolean; temperature: number | null }> {
    return runOk(this.shell, "omarchy-toggle-nightlight", ["--status"]).then(decodeNightlightStatus)
  }

  private listSinkInputs(): Promise<SinkInput[]> {
    return runOk(this.shell, "pactl", ["-f", "json", "list", "sink-inputs"]).then(decodeSinkInputs)
  }

  private async step(label: string, effect: () => Promise<void>): Promise<ReadonlyArray<string>> {
    try {
      await effect()
      return []
    } catch (error) {
      return [`${label}: ${messageOf(error)}`]
    }
  }

  private async hasEntry(key: SnapshotKey): Promise<boolean> {
    const loaded = await this.store.load()
    return loaded !== undefined && loaded[key] !== undefined
  }

  // --- enter ---------------------------------------------------------

  private enterDnd(): Promise<ReadonlyArray<string>> {
    return this.step("dnd", async () => {
      const ours = await this.hasEntry("dnd")
      if (!ours) {
        const alreadyOn = await this.probeDnd()
        if (!alreadyOn) {
          await this.store.modify((s) => ({ ...s, dnd: { priorOn: false } }))
          try {
            await runOk(this.shell, "omarchy-shell", ["notifications", "setDnd", "on"])
          } catch (error) {
            await this.store.modify(dropKey("dnd")).catch(() => {})
            throw error
          }
        }
      } else {
        await runOk(this.shell, "omarchy-shell", ["notifications", "setDnd", "on"])
      }
      // Clear any already-visible notification toasts so nothing lingers on stream.
      await runOk(this.shell, "omarchy-shell", ["notifications", "dismissAll"]).catch(() => {})
    })
  }

  private enterBar(): Promise<ReadonlyArray<string>> {
    return this.step("bar", async () => {
      const ours = await this.hasEntry("barHidden")
      if (!ours) {
        if (await this.probeBarHidden()) return
        await this.store.modify((s) => ({ ...s, barHidden: { priorHidden: false } }))
      }
      try {
        await runOk(this.shell, "omarchy-toggle-bar", ["on"])
      } catch (error) {
        if (!ours) await this.store.modify(dropKey("barHidden")).catch(() => {})
        throw error
      }
    })
  }

  private enterStayAwake(): Promise<ReadonlyArray<string>> {
    return this.step("stay-awake", async () => {
      const ours = await this.hasEntry("stayAwake")
      if (!ours) {
        if (await this.probeStayAwake()) return
        await this.store.modify((s) => ({ ...s, stayAwake: { priorActive: false } }))
      }
      try {
        await runOk(this.shell, "omarchy-toggle-idle", ["stay-awake"])
      } catch (error) {
        if (!ours) await this.store.modify(dropKey("stayAwake")).catch(() => {})
        throw error
      }
    })
  }

  private enterNightlight(): Promise<ReadonlyArray<string>> {
    return this.step("nightlight", async () => {
      if (await this.hasEntry("nightlight")) {
        await runOk(this.shell, "hyprctl", ["hyprsunset", "identity"])
        return
      }
      const status = await this.probeNightlight()
      if (!status.enabled) return
      await this.store.modify((s) => ({
        ...s,
        nightlight: { priorEnabled: true, temperature: status.temperature },
      }))
      try {
        await runOk(this.shell, "hyprctl", ["hyprsunset", "identity"])
      } catch (error) {
        await this.store.modify(dropKey("nightlight")).catch(() => {})
        throw error
      }
    })
  }

  private enterChat(): Promise<ReadonlyArray<string>> {
    return this.step("chat-audio", async () => {
      // `pactl` may be missing or PipeWire may be down: that is a quiet no-op.
      const inputs = await this.listSinkInputs().catch(() => [] as SinkInput[])
      const targets = inputs
        .filter((input) => !input.mute && CHAT_APP_PATTERN.test(appNameOf(input.properties)))
        .map((input) => ({ index: input.index, app: appNameOf(input.properties) }))
      if (targets.length === 0) return
      await this.store.modify((s) => {
        const known = new Set((s.mutedSinkInputs ?? []).map((entry) => entry.index))
        return {
          ...s,
          mutedSinkInputs: [
            ...(s.mutedSinkInputs ?? []),
            ...targets.filter((target) => !known.has(target.index)),
          ],
        }
      })
      let failed = ""
      for (const target of targets) {
        try {
          await runOk(this.shell, "pactl", ["set-sink-input-mute", String(target.index), "1"])
        } catch (error) {
          failed = messageOf(error)
        }
      }
      if (failed !== "") throw new ShellError("pactl", failed)
    })
  }

  // --- exit ----------------------------------------------------------

  private restoring(label: string, key: SnapshotKey, restore: () => Promise<void>) {
    return this.step(label, async () => {
      await restore()
      await this.store.modify(dropKey(key))
    })
  }

  private async exitChat(
    entries: ReadonlyArray<{ readonly index: number; readonly app: string }>,
  ): Promise<string[]> {
    let listed: SinkInput[]
    try {
      listed = await this.listSinkInputs()
    } catch (error) {
      return [`chat-audio: ${messageOf(error)}`]
    }
    const remaining: Array<{ readonly index: number; readonly app: string }> = []
    const failures: string[] = []
    for (const entry of entries) {
      const live = listed.find(
        (input) => input.index === entry.index && appNameOf(input.properties) === entry.app,
      )
      // Stream gone, replaced or already unmuted: nothing left to undo.
      if (live === undefined || !live.mute) continue
      try {
        await runOk(this.shell, "pactl", ["set-sink-input-mute", String(entry.index), "0"])
      } catch (error) {
        remaining.push(entry)
        failures.push(`chat-audio: ${messageOf(error)}`)
      }
    }
    try {
      await this.store.modify(setSinkInputs(remaining))
    } catch (error) {
      failures.push(`chat-audio: ${messageOf(error)}`)
    }
    return failures
  }

  private async exitSteps(): Promise<string[]> {
    const snapshot = await this.store.load()
    const failures: string[] = []
    if (snapshot !== undefined) {
      if (snapshot.dnd !== undefined) {
        const dnd = snapshot.dnd
        failures.push(
          ...(await this.restoring("dnd", "dnd", async () => {
            if (dnd.priorOn) return
            await runOk(this.shell, "omarchy-shell", ["notifications", "setDnd", "off"])
          })),
        )
      }
      if (snapshot.stayAwake !== undefined) {
        const stay = snapshot.stayAwake
        failures.push(
          ...(await this.restoring("stay-awake", "stayAwake", async () => {
            if (stay.priorActive) return
            await runOk(this.shell, "omarchy-toggle-idle", ["allow-idle"])
          })),
        )
      }
      if (snapshot.barHidden !== undefined) {
        const bar = snapshot.barHidden
        failures.push(
          ...(await this.restoring("bar", "barHidden", async () => {
            if (bar.priorHidden) return
            await runOk(this.shell, "omarchy-toggle-bar", ["off"])
          })),
        )
      }
      if (snapshot.nightlight !== undefined) {
        const night = snapshot.nightlight
        failures.push(
          ...(await this.restoring("nightlight", "nightlight", async () => {
            if (!(night.priorEnabled && night.temperature !== null)) return
            await runOk(this.shell, "hyprctl", [
              "hyprsunset",
              "temperature",
              String(Math.round(night.temperature)),
            ])
          })),
        )
      }
      if (snapshot.mutedSinkInputs !== undefined && snapshot.mutedSinkInputs.length > 0) {
        failures.push(...(await this.exitChat(snapshot.mutedSinkInputs)))
      }
    }
    return failures
  }

  // --- reports -------------------------------------------------------

  // A probe that cannot answer reports "not active": the panel must not claim a state we cannot confirm.
  private async report(failures: ReadonlyArray<string>): Promise<HygieneReport> {
    const dndActive = await this.probeDnd().catch(() => false)
    const stayAwakeActive = await this.probeStayAwake().catch(() => false)
    const barHidden = await this.probeBarHidden().catch(() => false)
    return { dndActive, stayAwakeActive, barHidden, failures }
  }

  async enter(options: HygieneOptions): Promise<HygieneReport> {
    const { dnd, stayAwake, hideBar, disableNightlight, muteChatAudio } = options
    const failures = [
      ...(dnd ? await this.enterDnd() : []),
      ...(stayAwake ? await this.enterStayAwake() : []),
      ...(hideBar ? await this.enterBar() : []),
      ...(disableNightlight ? await this.enterNightlight() : []),
      ...(muteChatAudio ? await this.enterChat() : []),
    ]
    return this.report(failures)
  }

  async exit(): Promise<HygieneReport> {
    const failures = await this.exitSteps()
    return this.report(failures)
  }
}

OBS_STREAM_EOF
cat > /app/src/recovery.ts <<'OBS_STREAM_EOF'
import { randomBytes } from "node:crypto"
import { chmod, mkdir, readFile, rename, rm, stat, writeFile } from "node:fs/promises"
import { dirname, join } from "node:path"
import { decodeSnapshot, encodeSnapshot, type RecoverySnapshot } from "./protocol.ts"

export class RecoveryError extends Error {
  constructor(message: string) {
    super(message)
    this.name = "RecoveryError"
  }
}

export const emptySnapshot = (createdAt: string): RecoverySnapshot => ({ version: 1, createdAt })

/** True when the snapshot has nothing left to restore. */
export const isSettled = (snapshot: RecoverySnapshot): boolean =>
  snapshot.dnd === undefined &&
  snapshot.stayAwake === undefined &&
  snapshot.barHidden === undefined &&
  snapshot.nightlight === undefined &&
  (snapshot.mutedSinkInputs ?? []).length === 0 &&
  (snapshot.cloakRules ?? []).length === 0

const writeAtomic = async (path: string, text: string, mode: number): Promise<void> => {
  await mkdir(dirname(path), { recursive: true })
  const temp = join(dirname(path), `.${randomBytes(6).toString("hex")}.tmp`)
  try {
    await writeFile(temp, text, { mode })
    await chmod(temp, mode)
    await rename(temp, path)
  } catch (error) {
    await rm(temp, { force: true }).catch(() => {})
    throw error
  }
}

/**
 * Crash-recovery snapshot on disk (`obs-stream-mode.json`, mode 0600).
 * Every change is written before the matching system change happens.
 */
export class RecoveryStore {
  readonly path: string
  private queue: Promise<unknown> = Promise.resolve()

  constructor(path: string) {
    this.path = path
  }

  private serialize<T>(work: () => Promise<T>): Promise<T> {
    const next = this.queue.then(work, work)
    this.queue = next.then(
      () => undefined,
      () => undefined,
    )
    return next
  }

  private async read(): Promise<RecoverySnapshot | undefined> {
    let exists = false
    try {
      await stat(this.path)
      exists = true
    } catch {
      exists = false
    }
    if (!exists) return undefined
    let text: string
    try {
      text = await readFile(this.path, "utf8")
    } catch {
      return undefined
    }
    try {
      return decodeSnapshot(text)
    } catch {
      await rm(this.path, { force: true }).catch(() => {})
      return undefined
    }
  }

  /** `undefined` when there is no snapshot. A corrupt file counts as no snapshot and is removed. */
  load(): Promise<RecoverySnapshot | undefined> {
    return this.serialize(() => this.read())
  }

  /** Read-modify-write under a lock. An empty result deletes the file. */
  modify(change: (snapshot: RecoverySnapshot) => RecoverySnapshot): Promise<void> {
    return this.serialize(async () => {
      try {
        const current = await this.read()
        const base = current ?? emptySnapshot(new Date().toISOString())
        const next = change(base)
        if (isSettled(next)) {
          await rm(this.path, { force: true })
          return
        }
        await writeAtomic(this.path, encodeSnapshot(next), 0o600)
      } catch (error) {
        const message = error instanceof Error ? error.message : String(error)
        throw new RecoveryError(message)
      }
    })
  }
}

OBS_STREAM_EOF
node --experimental-strip-types -e "import('/app/src/effects.ts').then(() => console.log('ok'))"
