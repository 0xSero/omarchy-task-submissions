import type { RecoverySnapshot } from "./protocol.ts"
import { RecoveryStore } from "./recovery.ts"
import { runOk, type Shell, ShellError } from "./shell.ts"

/** Chat apps muted in PipeWire while Stream Mode is active. */
const CHAT_APP_PATTERN = /slack|discord|signal|telegram|element|thunderbird/i

export interface HygieneReport {
  readonly dndActive: boolean
  readonly stayAwakeActive: boolean
  /** One short message per step that failed. Failures never stop other steps. */
  readonly failures: ReadonlyArray<string>
}

type StepError = ShellError | Error

type SnapshotKey = "dnd" | "stayAwake" | "nightlight"

const dropKey =
  (key: SnapshotKey) =>
  (snapshot: RecoverySnapshot): RecoverySnapshot => {
    const { dnd, stayAwake, nightlight, ...rest } = snapshot
    return {
      ...rest,
      ...(key !== "dnd" && dnd !== undefined ? { dnd } : {}),
      ...(key !== "stayAwake" && stayAwake !== undefined ? { stayAwake } : {}),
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
        if (await this.probeDnd()) return
        await this.store.modify((s) => ({ ...s, dnd: { priorOn: false } }))
      }
      try {
        await runOk(this.shell, "omarchy-shell", ["notifications", "setDnd", "on"])
      } catch (error) {
        if (!ours) await this.store.modify(dropKey("dnd")).catch(() => {})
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
    return { dndActive, stayAwakeActive, failures }
  }

  async enter(options: HygieneOptions): Promise<HygieneReport> {
    const { dnd, stayAwake, disableNightlight, muteChatAudio } = options
    const failures = [
      ...(dnd ? await this.enterDnd() : []),
      ...(stayAwake ? await this.enterStayAwake() : []),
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
