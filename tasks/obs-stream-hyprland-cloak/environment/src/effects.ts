import { loadPrivacyConfig } from "./config.ts"
import { Hygiene } from "./hygiene.ts"
import { buildPlan, Hyprland, ruleCount } from "./hyprland.ts"
import { RecoveryStore } from "./recovery.ts"
import type { Shell } from "./shell.ts"

/** What Stream Mode changed on the desktop. The machine copies this into its context. */
export interface StreamModeReport {
  readonly cloakedRuleCount: number
  readonly cloakedWindowCount: number
  readonly focusedWindowCloaked: boolean
  readonly dndActive: boolean
  readonly stayAwakeActive: boolean
  readonly barCloaked: boolean
  /** One short message per failed step. A failure never stops the other steps. */
  readonly failures: ReadonlyArray<string>
}

/** The compositor part of a report: what the cloak rules cover. */
export type CloakReport = Omit<StreamModeReport, "dndActive" | "stayAwakeActive" | "barCloaked">

export interface StreamModeOptions {
  readonly shell: Shell
  readonly privacyConfigPath: string
  readonly snapshotPath: string
}

class Mutex {
  private tail: Promise<void> = Promise.resolve()

  async run<T>(work: () => Promise<T>): Promise<T> {
    const prior = this.tail
    let release: () => void = () => {}
    this.tail = new Promise<void>((resolve) => {
      release = resolve
    })
    await prior
    try {
      return await work()
    } finally {
      release()
    }
  }
}

/**
 * Turns the desktop privacy changes on and off. Calls run one at a time, so a
 * quick on/off/on never interleaves two sets of changes.
 */
export class StreamModeEffects {
  readonly shell: Shell
  readonly privacyConfigPath: string
  readonly snapshotPath: string
  readonly hyprland: Hyprland
  readonly hygiene: Hygiene
  readonly store: RecoveryStore
  private readonly lock = new Mutex()

  constructor(options: StreamModeOptions) {
    this.shell = options.shell
    this.privacyConfigPath = options.privacyConfigPath
    this.snapshotPath = options.snapshotPath
    this.store = new RecoveryStore(options.snapshotPath)
    this.hyprland = new Hyprland(options.shell, this.store)
    this.hygiene = new Hygiene(options.shell, this.store)
  }

  private async plan() {
    const config = await loadPrivacyConfig(this.privacyConfigPath)
    return { config, plan: buildPlan(config) }
  }

  /** Cloak rules on, then Do Not Disturb, stay-awake, night light and chat audio. */
  enter(): Promise<StreamModeReport> {
    return this.lock.run(async () => {
      const { config, plan: cloakPlan } = await this.plan()
      const failures: string[] = []
      // Hide first: the screen is the thing a viewer sees right away.
      let cloaked = true
      try {
        await this.hyprland.enable(cloakPlan)
      } catch (error) {
        cloaked = false
        failures.push(`cloak: ${error instanceof Error ? error.message : String(error)}`)
      }
      const hygieneReport = await this.hygiene.enter({
        dnd: config.dnd ?? true,
        stayAwake: config.stayAwake ?? true,
        hideBar: config.cloakBar ?? true,
        disableNightlight: config.disableNightlight ?? true,
        muteChatAudio: config.muteChatAudio ?? true,
      } as Parameters<Hygiene["enter"]>[0])
      failures.push(...hygieneReport.failures)
      const windows = await this.hyprland.inspect(cloakPlan, cloaked)
      return {
        cloakedRuleCount: cloaked ? ruleCount(cloakPlan) : 0,
        cloakedWindowCount: windows.cloakedWindowCount,
        focusedWindowCloaked: windows.focusedWindowCloaked,
        dndActive: hygieneReport.dndActive,
        stayAwakeActive: hygieneReport.stayAwakeActive,
        barCloaked: (hygieneReport as { barHidden?: boolean }).barHidden ?? false,
        failures,
      } satisfies StreamModeReport
    })
  }

  private async doExit(): Promise<StreamModeReport> {
    const { plan: cloakPlan } = await this.plan()
    const failures: string[] = []
    let stillCloaked = false
    try {
      await this.hyprland.disable(cloakPlan)
    } catch (error) {
      stillCloaked = true
      failures.push(`cloak: ${error instanceof Error ? error.message : String(error)}`)
    }
    const hygieneReport = await this.hygiene.exit()
    failures.push(...hygieneReport.failures)
    const windows = await this.hyprland.inspect(cloakPlan, false)
    return {
      cloakedRuleCount: stillCloaked ? ruleCount(cloakPlan) : 0,
      cloakedWindowCount: windows.cloakedWindowCount,
      focusedWindowCloaked: windows.focusedWindowCloaked,
      dndActive: hygieneReport.dndActive,
      stayAwakeActive: hygieneReport.stayAwakeActive,
      barCloaked: (hygieneReport as { barHidden?: boolean }).barHidden ?? false,
      failures,
    } satisfies StreamModeReport
  }

  /** Undo everything recorded in the snapshot and everything in the current plan. */
  exit(): Promise<StreamModeReport> {
    return this.lock.run(() => this.doExit())
  }

  /** Undo what a crashed run left behind. `undefined` when there is nothing to undo. */
  recover(): Promise<StreamModeReport | undefined> {
    return this.lock.run(async () => {
      const leftover = await this.store.load()
      if (leftover === undefined) return undefined
      return this.doExit()
    })
  }

  /** Turn the cloak rules on again after Hyprland reloaded its config. */
  reapply(): Promise<CloakReport> {
    return this.lock.run(async () => {
      const { plan: cloakPlan } = await this.plan()
      const failures: string[] = []
      let cloaked = true
      try {
        await this.hyprland.enable(cloakPlan)
      } catch (error) {
        cloaked = false
        failures.push(`cloak: ${error instanceof Error ? error.message : String(error)}`)
      }
      const windows = await this.hyprland.inspect(cloakPlan, cloaked)
      return {
        cloakedRuleCount: cloaked ? ruleCount(cloakPlan) : 0,
        cloakedWindowCount: windows.cloakedWindowCount,
        focusedWindowCloaked: windows.focusedWindowCloaked,
        failures,
      } satisfies CloakReport
    })
  }

  /** Tag or untag the focused window. `rulesActive` says whether Stream Mode rules are on. */
  toggleFocusedWindow(rulesActive: boolean): Promise<{
    readonly cloaked: boolean
    readonly focusedWindowCloaked: boolean
    readonly cloakedWindowCount: number
  }> {
    return this.lock.run(async () => {
      const { plan: cloakPlan } = await this.plan()
      const cloaked = await this.hyprland.toggleFocusedWindow()
      const windows = await this.hyprland.inspect(cloakPlan, rulesActive)
      return {
        cloaked,
        focusedWindowCloaked: windows.focusedWindowCloaked,
        cloakedWindowCount: windows.cloakedWindowCount,
      }
    })
  }

  /** Recount cloaked windows. */
  refreshWindows(rulesActive: boolean): Promise<{
    readonly cloakedWindowCount: number
    readonly focusedWindowCloaked: boolean
  }> {
    return this.lock.run(async () => {
      const { plan: cloakPlan } = await this.plan()
      return this.hyprland.inspect(cloakPlan, rulesActive)
    })
  }
}

export const createStreamModeEffects = (options: StreamModeOptions): StreamModeEffects =>
  new StreamModeEffects(options)
