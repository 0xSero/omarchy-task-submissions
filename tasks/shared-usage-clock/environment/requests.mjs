export function command(kind, ids) {
  const args = ['omarchy-agent-usage-update']
  if (kind === 'force') args.push('--force')
  if (kind === 'limits') args.push('--limits-only', ...(ids || []))
  return args
}
