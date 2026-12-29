import { command } from './requests.mjs'

export function mount(shell, output, render) {
  let busy = false
  let active = true
  let pending = ''
  let cancel = null

  function arm() {
    cancel?.()
    const interval = shell.nearLimit ? 180 : 900
    cancel = shell.at(shell.now + interval, () => {
      request(shell.nearLimit ? 'limits' : 'normal')
      arm()
    })
  }

  function request(kind, ids) {
    if (!active || shell.locked) return
    if (busy) {
      if (kind === 'force' || !pending) pending = kind
      return
    }
    busy = true
    shell.collect(command(kind, ids), snapshot => {
      busy = false
      if (active) render(snapshot)
      const next = pending
      pending = ''
      if (next) request(next)
    })
  }

  const unwatch = shell.onChange(arm)
  arm()
  request('normal')
  return {
    request,
    close() {
      active = false
      cancel?.()
      unwatch()
    }
  }
}
