import { execFile } from "node:child_process"

export class ShellError extends Error {
  readonly command: string
  constructor(command: string, message: string) {
    super(message)
    this.name = "ShellError"
    this.command = command
  }
}

export interface ShellResult {
  readonly exitCode: number
  readonly stdout: string
}

/** Runs one external command and collects its output. A missing binary is a `ShellError`. */
export interface Shell {
  run(command: string, args: ReadonlyArray<string>): Promise<ShellResult>
}

/** The real desktop shell: runs a process with a 5 second timeout. */
export const processShell = (): Shell => ({
  run: (command, args) =>
    new Promise<ShellResult>((resolve, reject) => {
      execFile(
        command,
        [...args],
        { encoding: "utf8", timeout: 5000, maxBuffer: 16 * 1024 * 1024 },
        (error, stdout) => {
          if (error) {
            const code = (error as { code?: unknown }).code
            if (typeof code === "number") {
              resolve({ exitCode: code, stdout: stdout ?? "" })
              return
            }
            reject(new ShellError(command, error.message))
            return
          }
          resolve({ exitCode: 0, stdout: stdout ?? "" })
        },
      )
    }),
})

/** Run a command and succeed with trimmed stdout only when it exits with code 0. */
export const runOk = async (
  shell: Shell,
  command: string,
  args: ReadonlyArray<string>,
): Promise<string> => {
  const result = await shell.run(command, args)
  if (result.exitCode !== 0) throw new ShellError(command, `exit code ${result.exitCode}`)
  return result.stdout.trim()
}
