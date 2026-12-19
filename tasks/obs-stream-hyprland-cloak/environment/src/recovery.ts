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
