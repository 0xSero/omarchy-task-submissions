import assert from "node:assert/strict"
import { mkdtemp, mkdir, readFile, rm, stat, writeFile } from "node:fs/promises"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { pathToFileURL } from "node:url"

const APP_DIR = process.env.APP_DIR || "/app"
const importApp = (relative) => import(pathToFileURL(join(APP_DIR, relative)).href)

const {
  buildPlan,
  enableChunk,
  disableChunk,
  luaString,
  planRuleNames,
  ruleCount,
} = await importApp("src/hyprland.ts")
const { RecoveryStore, isSettled, emptySnapshot } = await importApp("src/recovery.ts")
const { createStreamModeEffects } = await importApp("src/effects.ts")

// ---------------------------------------------------------------------------
// Strict Lua subset parser and evaluator for Hyprland 0.57's `hl` API.
// It rejects unknown globals, unknown API calls and malformed strings.
// ---------------------------------------------------------------------------

class LuaError extends Error {}

const longBracketLevel = (src, pos) => {
  if (src[pos] !== "[") return -1
  let j = pos + 1
  let level = 0
  while (src[j] === "=") {
    level++
    j++
  }
  return src[j] === "[" ? level : -1
}

const readLongString = (src, startPos, level) => {
  const close = "]" + "=".repeat(level) + "]"
  const end = src.indexOf(close, startPos)
  if (end === -1) throw new LuaError("unfinished long string")
  let value = src.slice(startPos, end)
  if (value.startsWith("\r\n")) value = value.slice(2)
  else if (value.startsWith("\n") || value.startsWith("\r")) value = value.slice(1)
  return { value, end: end + close.length }
}

const tokenize = (src) => {
  const tokens = []
  let i = 0
  const n = src.length
  const simpleEscapes = {
    a: "\x07",
    b: "\b",
    f: "\f",
    n: "\n",
    r: "\r",
    t: "\t",
    v: "\x0b",
    "\\": "\\",
    '"': '"',
    "'": "'",
  }
  while (i < n) {
    const c = src[i]
    if (/\s/.test(c)) {
      i++
      continue
    }
    if (c === "-" && src[i + 1] === "-") {
      const level = longBracketLevel(src, i + 2)
      if (level >= 0) {
        i = readLongString(src, i + 2 + level + 2, level).end
      } else {
        while (i < n && src[i] !== "\n" && src[i] !== "\r") i++
      }
      continue
    }
    if (c === "[") {
      const level = longBracketLevel(src, i)
      if (level >= 0) {
        const read = readLongString(src, i + level + 2, level)
        tokens.push({ type: "string", value: read.value })
        i = read.end
        continue
      }
    }
    if (c === '"' || c === "'") {
      const quote = c
      i++
      let value = ""
      let closed = false
      while (i < n) {
        const ch = src[i]
        if (ch === quote) {
          i++
          closed = true
          break
        }
        if (ch === "\n" || ch === "\r") throw new LuaError("newline in string")
        if (ch !== "\\") {
          value += ch
          i++
          continue
        }
        i++
        const esc = src[i]
        if (esc === undefined) throw new LuaError("unfinished escape")
        if (Object.prototype.hasOwnProperty.call(simpleEscapes, esc)) {
          value += simpleEscapes[esc]
          i++
          continue
        }
        if (esc === "\n" || esc === "\r") {
          if (esc === "\r" && src[i + 1] === "\n") i += 2
          else i++
          value += "\n"
          continue
        }
        if (esc === "z") {
          i++
          while (i < n && /\s/.test(src[i])) i++
          continue
        }
        if (esc === "x") {
          const hex = src.slice(i + 1, i + 3)
          if (!/^[0-9a-fA-F]{2}$/.test(hex)) throw new LuaError("invalid hex escape")
          value += String.fromCharCode(parseInt(hex, 16))
          i += 3
          continue
        }
        if (esc === "u") {
          const match = /^\{([0-9a-fA-F]+)\}/.exec(src.slice(i + 1))
          if (!match) throw new LuaError("invalid unicode escape")
          const cp = parseInt(match[1], 16)
          if (cp > 0x10ffff) throw new LuaError("invalid unicode escape")
          value += String.fromCodePoint(cp)
          i += 1 + match[0].length
          continue
        }
        if (/[0-9]/.test(esc)) {
          let digits = ""
          while (digits.length < 3 && /[0-9]/.test(src[i] ?? "")) digits += src[i++]
          const code = Number(digits)
          if (code > 255) throw new LuaError("decimal escape too large")
          value += String.fromCharCode(code)
          continue
        }
        throw new LuaError(`invalid escape \\${esc}`)
      }
      if (!closed) throw new LuaError("unfinished string")
      tokens.push({ type: "string", value })
      continue
    }
    if (/[A-Za-z_]/.test(c)) {
      let j = i + 1
      while (j < n && /[A-Za-z0-9_]/.test(src[j])) j++
      tokens.push({ type: "name", value: src.slice(i, j) })
      i = j
      continue
    }
    if (/[0-9]/.test(c) || (c === "." && /[0-9]/.test(src[i + 1] ?? ""))) {
      let j = i
      if (c === "0" && /[xX]/.test(src[i + 1] ?? "")) {
        j += 2
        while (j < n && /[0-9a-fA-F]/.test(src[j])) j++
      } else {
        while (j < n && /[0-9]/.test(src[j])) j++
        if (src[j] === ".") {
          j++
          while (j < n && /[0-9]/.test(src[j])) j++
        }
        if (/[eE]/.test(src[j] ?? "")) {
          j++
          if (/[+-]/.test(src[j] ?? "")) j++
          while (j < n && /[0-9]/.test(src[j])) j++
        }
      }
      tokens.push({ type: "number", value: Number(src.slice(i, j)) })
      i = j
      continue
    }
    const two = src.slice(i, i + 2)
    if (["==", "~=", "<=", ">=", "..", "//"].includes(two)) {
      tokens.push({ type: "symbol", value: two })
      i += 2
      continue
    }
    if ("+-*/%^#<>=(){}[];;:,.()".includes(c)) {
      tokens.push({ type: "symbol", value: c })
      i++
      continue
    }
    throw new LuaError(`unexpected character ${JSON.stringify(c)}`)
  }
  return tokens
}

class LuaParser {
  constructor(tokens) {
    this.tokens = tokens
    this.pos = 0
  }

  peek(offset = 0) {
    return this.tokens[this.pos + offset] ?? { type: "eof", value: "" }
  }

  next() {
    return this.tokens[this.pos++]
  }

  isName(value) {
    const token = this.peek()
    return token.type === "name" && token.value === value
  }

  isSymbol(value) {
    const token = this.peek()
    return token.type === "symbol" && token.value === value
  }

  expectName(value) {
    if (!this.isName(value)) throw new LuaError(`expected ${value}`)
    this.pos++
  }

  expectSymbol(value) {
    if (!this.isSymbol(value)) throw new LuaError(`expected ${value}`)
    this.pos++
  }

  parseChunk() {
    const statements = []
    while (this.peek().type !== "eof") {
      if (this.isSymbol(";")) {
        this.pos++
        continue
      }
      statements.push(this.parseStatement())
      if (this.isSymbol(";")) this.pos++
    }
    return statements
  }

  parseStatement() {
    if (this.isName("local")) {
      this.pos++
      const target = this.peek()
      if (target.type !== "name") throw new LuaError("expected local name")
      this.pos++
      let value = { type: "literal", value: undefined }
      if (this.isSymbol("=")) {
        this.pos++
        value = this.parseExpression()
      }
      return { type: "assign", targetName: target.value, value }
    }
    if (this.isName("return")) {
      this.pos++
      let value = null
      if (this.peek().type !== "eof" && !this.isSymbol(";")) value = this.parseExpression()
      return { type: "return", value }
    }
    const first = this.parseSuffixed()
    if (this.isSymbol("=")) {
      if (first.type !== "name") throw new LuaError("unsupported assignment target")
      this.pos++
      return { type: "assign", targetName: first.name, value: this.parseExpression() }
    }
    if (this.isSymbol(",")) throw new LuaError("multiple assignment not supported")
    return { type: "expression", expression: first }
  }

  parseExpression() {
    return this.parseOr()
  }

  parseOr() {
    let left = this.parseAnd()
    while (this.isName("or")) {
      this.pos++
      left = { type: "binary", op: "or", left, right: this.parseAnd() }
    }
    return left
  }

  parseAnd() {
    let left = this.parseCompare()
    while (this.isName("and")) {
      this.pos++
      left = { type: "binary", op: "and", left, right: this.parseCompare() }
    }
    return left
  }

  parseCompare() {
    let left = this.parseConcat()
    while (this.isSymbol("==") || this.isSymbol("~=") || this.isSymbol("<") || this.isSymbol("<=") || this.isSymbol(">") || this.isSymbol(">=")) {
      const op = this.next().value
      left = { type: "binary", op, left, right: this.parseConcat() }
    }
    return left
  }

  parseConcat() {
    let left = this.parseAdd()
    while (this.isSymbol("..")) {
      this.pos++
      left = { type: "binary", op: "..", left, right: this.parseAdd() }
    }
    return left
  }

  parseAdd() {
    let left = this.parseMul()
    while (this.isSymbol("+") || this.isSymbol("-")) {
      const op = this.next().value
      left = { type: "binary", op, left, right: this.parseMul() }
    }
    return left
  }

  parseMul() {
    let left = this.parseUnary()
    while (this.isSymbol("*") || this.isSymbol("/") || this.isSymbol("%") || this.isSymbol("//")) {
      const op = this.next().value
      left = { type: "binary", op, left, right: this.parseUnary() }
    }
    return left
  }

  parseUnary() {
    if (this.isName("not")) {
      this.pos++
      return { type: "unary", op: "not", value: this.parseUnary() }
    }
    if (this.isSymbol("-") || this.isSymbol("#")) {
      const op = this.next().value
      return { type: "unary", op, value: this.parseUnary() }
    }
    return this.parseSuffixed()
  }

  parseSuffixed() {
    let node = this.parsePrimary()
    for (;;) {
      if (this.isSymbol(".")) {
        this.pos++
        const name = this.peek()
        if (name.type !== "name") throw new LuaError("expected member name")
        this.pos++
        node = { type: "index", object: node, key: { type: "literal", value: name.value } }
      } else if (this.isSymbol("[")) {
        this.pos++
        const key = this.parseExpression()
        this.expectSymbol("]")
        node = { type: "index", object: node, key }
      } else if (this.isSymbol(":")) {
        this.pos++
        const name = this.peek()
        if (name.type !== "name") throw new LuaError("expected method name")
        this.pos++
        const args = this.parseCallArgs()
        node = { type: "call", callee: { type: "index", object: node, key: { type: "literal", value: name.value } }, args }
      } else if (this.isSymbol("(") || this.isSymbol("{") || this.peek().type === "string") {
        node = { type: "call", callee: node, args: this.parseCallArgs() }
      } else {
        break
      }
    }
    return node
  }

  parseCallArgs() {
    if (this.isSymbol("(")) {
      this.pos++
      const args = []
      if (!this.isSymbol(")")) {
        args.push(this.parseExpression())
        while (this.isSymbol(",")) {
          this.pos++
          args.push(this.parseExpression())
        }
      }
      this.expectSymbol(")")
      return args
    }
    if (this.isSymbol("{")) return [this.parseTable()]
    if (this.peek().type === "string") return [{ type: "literal", value: this.next().value }]
    throw new LuaError("expected call arguments")
  }

  parsePrimary() {
    const token = this.peek()
    if (token.type === "string" || token.type === "number") {
      this.pos++
      return { type: "literal", value: token.value }
    }
    if (token.type === "name") {
      this.pos++
      if (token.value === "true") return { type: "literal", value: true }
      if (token.value === "false") return { type: "literal", value: false }
      if (token.value === "nil") return { type: "literal", value: undefined }
      return { type: "name", name: token.value }
    }
    if (this.isSymbol("{")) return this.parseTable()
    if (this.isSymbol("(")) {
      this.pos++
      const node = this.parseExpression()
      this.expectSymbol(")")
      return node
    }
    throw new LuaError(`unexpected token ${JSON.stringify(token)}`)
  }

  parseTable() {
    this.expectSymbol("{")
    const fields = []
    while (!this.isSymbol("}")) {
      if (this.isSymbol("[")) {
        this.pos++
        const keyExpr = this.parseExpression()
        this.expectSymbol("]")
        this.expectSymbol("=")
        fields.push({ keyExpr, value: this.parseExpression() })
      } else if (this.peek().type === "name" && this.peek(1).type === "symbol" && this.peek(1).value === "=") {
        const key = this.next().value
        this.pos++
        fields.push({ key, value: this.parseExpression() })
      } else {
        fields.push({ value: this.parseExpression() })
      }
      if (this.isSymbol(",") || this.isSymbol(";")) this.pos++
      else break
    }
    this.expectSymbol("}")
    return { type: "table", fields }
  }
}

const luaTruthy = (value) => value !== false && value !== undefined && value !== null

const evalNode = (node, env) => {
  switch (node.type) {
    case "literal":
      return node.value
    case "name":
      if (env.has(node.name)) return env.get(node.name)
      throw new LuaError(`unknown global ${node.name}`)
    case "table": {
      const table = {}
      let index = 1
      for (const field of node.fields) {
        if (field.key !== undefined) {
          table[field.key] = evalNode(field.value, env)
        } else if (field.keyExpr !== undefined) {
          table[evalNode(field.keyExpr, env)] = evalNode(field.value, env)
        } else {
          table[index++] = evalNode(field.value, env)
        }
      }
      return table
    }
    case "index": {
      const object = evalNode(node.object, env)
      if (object === undefined || object === null) throw new LuaError("attempt to index nil")
      const key = evalNode(node.key, env)
      return object[key]
    }
    case "call": {
      const callee = evalNode(node.callee, env)
      if (typeof callee !== "function") throw new LuaError("attempt to call a non-function")
      const args = node.args.map((arg) => evalNode(arg, env))
      return callee(...args)
    }
    case "unary": {
      const value = evalNode(node.value, env)
      if (node.op === "not") return !luaTruthy(value)
      if (node.op === "-") return -Number(value)
      if (node.op === "#") return value.length ?? 0
      throw new LuaError(`unknown unary ${node.op}`)
    }
    case "binary": {
      if (node.op === "and") {
        const left = evalNode(node.left, env)
        return luaTruthy(left) ? evalNode(node.right, env) : left
      }
      if (node.op === "or") {
        const left = evalNode(node.left, env)
        return luaTruthy(left) ? left : evalNode(node.right, env)
      }
      const left = evalNode(node.left, env)
      const right = evalNode(node.right, env)
      switch (node.op) {
        case "..":
          return String(left) + String(right)
        case "+":
          return Number(left) + Number(right)
        case "-":
          return Number(left) - Number(right)
        case "*":
          return Number(left) * Number(right)
        case "/":
          return Number(left) / Number(right)
        case "//":
          return Math.floor(Number(left) / Number(right))
        case "%":
          return Number(left) % Number(right)
        case "==":
          return left === right
        case "~=":
          return left !== right
        case "<":
          return left < right
        case "<=":
          return left <= right
        case ">":
          return left > right
        case ">=":
          return left >= right
        default:
          throw new LuaError(`unknown op ${node.op}`)
      }
    }
    default:
      throw new LuaError(`unknown node ${node.type}`)
  }
}

const parseLuaStringLiteral = (source) => {
  const parser = new LuaParser(tokenize(source))
  const node = parser.parseExpression()
  if (parser.peek().type !== "eof") throw new LuaError("trailing tokens")
  return evalNode(node, new Map())
}

const isPlainTable = (value) =>
  value !== null && typeof value === "object" && !Array.isArray(value)

const runLuaChunk = (chunk) => {
  const statements = new LuaParser(tokenize(chunk)).parseChunk()
  const ops = []
  const env = new Map()
  env.set("hl", {
    layer_rule: (table) => ops.push({ op: "layer", table }),
    window_rule: (table) => ops.push({ op: "window", table }),
    dispatch: (action) => ops.push({ op: "dispatch", action }),
    dsp: {
      window: {
        tag: (table) => ({ __dsp: "tag", table }),
      },
    },
  })
  for (const statement of statements) {
    if (statement.type === "assign") {
      env.set(statement.targetName, evalNode(statement.value, env))
    } else if (statement.type === "expression") {
      evalNode(statement.expression, env)
    } else if (statement.type === "return") {
      if (statement.value !== null) evalNode(statement.value, env)
    }
  }
  return ops
}

const validateOps = (ops) => {
  for (const entry of ops) {
    if (entry.op === "layer") {
      const table = entry.table
      if (!isPlainTable(table)) throw new LuaError("layer_rule expects a table")
      if (typeof table.name !== "string" || table.name === "") throw new LuaError("layer_rule needs a name")
      if (table.enabled === true) {
        if (table.no_screen_share !== true) throw new LuaError("layer_rule needs no_screen_share")
        if (!isPlainTable(table.match) || typeof table.match.namespace !== "string") {
          throw new LuaError("layer_rule needs a namespace")
        }
        entry.rule = { kind: "layer", pattern: table.match.namespace }
      } else if (table.enabled === false) {
        entry.remove = true
      } else {
        throw new LuaError("layer_rule needs enabled")
      }
    } else if (entry.op === "window") {
      const table = entry.table
      if (!isPlainTable(table)) throw new LuaError("window_rule expects a table")
      if (typeof table.name !== "string" || table.name === "") throw new LuaError("window_rule needs a name")
      if (table.enabled === true) {
        if (table.no_screen_share !== true) throw new LuaError("window_rule needs no_screen_share")
        if (!isPlainTable(table.match)) throw new LuaError("window_rule needs match")
        const keys = Object.keys(table.match)
        const kinds = keys.filter((key) => ["class", "title", "tag"].includes(key))
        if (kinds.length !== 1 || keys.length !== 1) throw new LuaError("window_rule needs one matcher")
        const kind = kinds[0]
        if (typeof table.match[kind] !== "string") throw new LuaError("window_rule matcher must be a string")
        entry.rule = { kind, pattern: table.match[kind] }
      } else if (table.enabled === false) {
        entry.remove = true
      } else {
        throw new LuaError("window_rule needs enabled")
      }
    } else if (entry.op === "dispatch") {
      const action = entry.action
      if (!isPlainTable(action) || action.__dsp !== "tag" || !isPlainTable(action.table)) {
        throw new LuaError("unsupported dispatch action")
      }
      const { tag, window } = action.table
      if (typeof tag !== "string" || !/^[+-].+$/.test(tag)) throw new LuaError("invalid tag")
      if (typeof window !== "string" || !window.startsWith("address:")) {
        throw new LuaError("invalid dispatch window")
      }
      entry.tag = tag
      entry.address = window.slice("address:".length)
    } else {
      throw new LuaError(`unsupported operation ${entry.op}`)
    }
  }
}

// ---------------------------------------------------------------------------
// Stateful fake Hyprland 0.57 desktop + CLI commands.
// ---------------------------------------------------------------------------

const makeDesktop = (options = {}) => {
  const nightlightAtStart =
    options.nightlight === undefined || !options.nightlight.enabled
      ? { enabled: false, temperature: null }
      : { enabled: options.nightlight.enabled, temperature: options.nightlight.temperature }
  const state = {
    dnd: options.dnd ?? false,
    dismissedNotifications: 0,
    stayAwake: options.stayAwake ?? false,
    barHidden: options.barHidden ?? false,
    nightlight:
      options.nightlight === undefined || !options.nightlight.enabled
        ? null
        : options.nightlight.temperature,
    sinkInputs: (options.sinkInputs ?? []).map((input) => ({ ...input })),
    clients: (options.clients ?? []).map((client) => ({ ...client, tags: [...(client.tags ?? [])] })),
    focused: options.focused,
  }
  const desktop = {
    state,
    calls: [],
    evals: [],
    evalOps: [],
    rules: new Map(),
    fail: options.fail ?? (() => undefined),
  }

  const ok = (stdout = "") => ({ exitCode: 0, stdout })
  const json = (value) => ok(JSON.stringify(value))

  const applyEval = (chunk) => {
    let ops
    try {
      ops = runLuaChunk(chunk)
      validateOps(ops)
    } catch (error) {
      desktop.evalOps.push([])
      return `error: ${error instanceof Error ? error.message : String(error)}`
    }
    const summary = []
    for (const entry of ops) {
      if (entry.op === "layer" || entry.op === "window") {
        const name = entry.table.name
        if (entry.remove) {
          desktop.rules.delete(name)
          summary.push({ op: entry.op, name, remove: true, rule: null })
        } else {
          desktop.rules.set(name, entry.rule)
          summary.push({ op: entry.op, name, remove: false, rule: entry.rule })
        }
      } else {
        const tagName = entry.tag.slice(1)
        const clientToChange = desktop.state.clients.find(
          (client) => client.address === entry.address,
        )
        if (clientToChange !== undefined) {
          if (entry.tag.startsWith("+")) {
            clientToChange.tags = [...new Set([...clientToChange.tags, tagName])]
          } else {
            clientToChange.tags = clientToChange.tags.filter((tag) => tag !== tagName)
          }
        }
        summary.push({ op: "dispatch", tag: entry.tag, address: entry.address })
      }
    }
    desktop.evalOps.push(summary)
    return ""
  }

  const run = async (command, args = []) => {
    desktop.calls.push(
      [command, ...args.map((arg) => (command === "hyprctl" && args[0] === "eval" ? "<lua>" : arg))].join(" "),
    )
    if (command === "hyprctl" && args[0] === "eval") desktop.evals.push(args[1] ?? "")
    const failure = desktop.fail(command, args)
    if (failure === "missing") throw new Error("not found")
    if (failure === "exit") return { exitCode: 1, stdout: "" }

    const key = [command, ...args].join(" ")
    switch (command) {
      case "omarchy-shell": {
        if (key === "omarchy-shell notifications isDnd") return ok(state.dnd ? "on" : "off")
        if (key === "omarchy-shell notifications setDnd on") state.dnd = true
        else if (key === "omarchy-shell notifications setDnd off") state.dnd = false
        else if (key === "omarchy-shell notifications dismissAll") state.dismissedNotifications += 1
        else return { exitCode: 2, stdout: "" }
        return ok()
      }
      case "omarchy-toggle-enabled": {
        if (key === "omarchy-toggle-enabled bar-off") {
          return { exitCode: state.barHidden ? 0 : 1, stdout: "" }
        }
        return { exitCode: 1, stdout: "" }
      }
      case "omarchy-toggle-bar": {
        if (key === "omarchy-toggle-bar on") state.barHidden = true
        else if (key === "omarchy-toggle-bar off") state.barHidden = false
        else return { exitCode: 2, stdout: "" }
        return ok()
      }
      case "omarchy-toggle-idle": {
        if (key === "omarchy-toggle-idle --status") return json({ enabled: state.stayAwake })
        if (key === "omarchy-toggle-idle stay-awake") state.stayAwake = true
        else if (key === "omarchy-toggle-idle allow-idle") state.stayAwake = false
        else return { exitCode: 2, stdout: "" }
        return ok()
      }
      case "omarchy-toggle-nightlight":
        return json({ enabled: nightlightAtStart.enabled, temperature: nightlightAtStart.temperature })
      case "pactl": {
        if (key === "pactl -f json list sink-inputs") {
          return json(
            state.sinkInputs.map((input) => ({
              index: input.index,
              mute: input.mute,
              properties: { "application.name": input.app },
            })),
          )
        }
        if (args[0] === "set-sink-input-mute") {
          const input = state.sinkInputs.find((entry) => String(entry.index) === args[1])
          if (input === undefined) return { exitCode: 1, stdout: "" }
          input.mute = args[2] === "1"
          return ok()
        }
        return { exitCode: 2, stdout: "" }
      }
      case "hyprctl": {
        if (args[0] === "eval") return ok(applyEval(args[1] ?? ""))
        if (args[0] === "hyprsunset") {
          if (args[1] === "identity") state.nightlight = "identity"
          else if (args[1] === "temperature") state.nightlight = Number(args[2])
          return ok("ok")
        }
        if (args[0] === "clients") return json(state.clients)
        if (args[0] === "activewindow") {
          const focused = state.clients.find((client) => client.address === state.focused)
          return json(focused ?? {})
        }
        if (args[0] === "dispatch") {
          return { exitCode: 2, stdout: "error: unknown dispatcher (Hyprland 0.57 removed legacy dispatchers)" }
        }
        return { exitCode: 2, stdout: "" }
      }
      default:
        throw new Error("not found")
    }
  }

  desktop.run = run
  return desktop
}

const runtimePattern = (pattern) => {
  let flags = ""
  let body = pattern
  for (;;) {
    if (body.startsWith("(?i)")) {
      flags += "i"
      body = body.slice(4)
    } else if (body.startsWith("(?s)")) {
      flags += "s"
      body = body.slice(4)
    } else {
      break
    }
  }
  try {
    return new RegExp(`^(?:${body})$`, flags)
  } catch {
    return null
  }
}

const fullMatch = (pattern, value) => {
  const re = runtimePattern(pattern)
  return re !== null && re.test(value)
}

const ruleCloaks = (rule, value) => {
  if (rule.kind === "title" || rule.kind === "class") return fullMatch(rule.pattern, value)
  if (rule.kind === "tag") return fullMatch(rule.pattern, value)
  if (rule.kind === "layer") return fullMatch(rule.pattern, value)
  return false
}

const clientCloaked = (desktop, client) => {
  for (const rule of desktop.rules.values()) {
    if (rule.kind === "tag") {
      for (const tag of client.tags ?? []) if (ruleCloaks(rule, tag)) return true
    } else if (rule.kind === "class" && ruleCloaks(rule, client.class ?? "")) {
      return true
    } else if (rule.kind === "title" && ruleCloaks(rule, client.title ?? "")) {
      return true
    }
  }
  return false
}

// ---------------------------------------------------------------------------
// Test harness and helpers.
// ---------------------------------------------------------------------------

const failures = []
let passed = 0

const test = async (name, fn) => {
  try {
    await fn()
    passed++
  } catch (error) {
    failures.push(`${name}: ${error?.stack || error}`)
  }
}

const tempEnv = async (options = {}) => {
  const dir = await mkdtemp(join(tmpdir(), "obs-cloak-"))
  const configPath = join(dir, "config/omarchy/obs-stream-privacy.json")
  const snapshotPath = join(dir, "state/omarchy/obs-stream-mode.json")
  if (options.privacy !== undefined) {
    await mkdir(join(dir, "config/omarchy"), { recursive: true })
    await writeFile(
      configPath,
      typeof options.privacy === "string" ? options.privacy : JSON.stringify(options.privacy),
    )
  }
  if (options.snapshot !== undefined) {
    await mkdir(join(dir, "state/omarchy"), { recursive: true })
    await writeFile(
      snapshotPath,
      typeof options.snapshot === "string" ? options.snapshot : JSON.stringify(options.snapshot),
      { mode: 0o600 },
    )
  }
  const desktop = makeDesktop(options.desktop)
  const effects = createStreamModeEffects({ shell: desktop, privacyConfigPath: configPath, snapshotPath })
  return { dir, desktop, effects, configPath, snapshotPath }
}

const readSnapshot = async (path) => {
  try {
    return JSON.parse(await readFile(path, "utf8"))
  } catch {
    return undefined
  }
}

const fileExists = async (path) => {
  try {
    await stat(path)
    return true
  } catch {
    return false
  }
}

const HOSTILE = [
  '"); os.execute("touch /tmp/pwned") --',
  '" }, no_screen_share = false }) hl.exec_cmd("id") hl.window_rule({ name = "x',
  'line one\nhl.exec_cmd("id")',
  "carriage\r\nreturn",
  "]] .. os.execute('id') .. [[",
  "]==] os.execute('id') --[==[",
  "back\\slash\\",
  '\\"); os.execute("id") --',
  "nul\u0000byte",
  "bell\u0007 and del\u007f",
  "tab\tseparated",
  "unicode éñ 日本語 😀 \u2028\u2029",
  "--[[ comment start",
  "'single' and `back` and $(id) and ${HOME}",
  "%s %d %%",
  "\\0 \\x41 \\u{41} \\z",
]

const isoPrivacy = (extra = {}) => ({
  dnd: false,
  stayAwake: false,
  disableNightlight: false,
  muteChatAudio: false,
  ...extra,
})

// ---------------------------------------------------------------------------
// Tests.
// ---------------------------------------------------------------------------

await test("titles match substrings under Hyprland 0.57 FullMatch and classes stay anchored", async () => {
  const plan = buildPlan({ extraWindowTitles: ["Payroll"], extraWindowClasses: ["MyApp"] })
  const desktop = makeDesktop()
  const result = await desktop.run("hyprctl", ["eval", enableChunk(plan)])
  assert.equal(result.exitCode, 0)
  assert.equal(result.stdout, "")

  const cases = [
    { client: { address: "0x1", class: "chromium", title: "Inbox - Gmail - Chrome", tags: [] }, expected: true },
    { client: { address: "0x2", class: "firefox", title: "inbox - gmail - chrome", tags: [] }, expected: true },
    { client: { address: "0x3", class: "firefox", title: "Payroll notes", tags: [] }, expected: true },
    { client: { address: "0x4", class: "firefox", title: "Secrets API Keys page", tags: [] }, expected: true },
    { client: { address: "0x5", class: "firefox", title: "read notes .env now", tags: [] }, expected: true },
    { client: { address: "0x6", class: "slack", title: "chat", tags: [] }, expected: true },
    { client: { address: "0x7", class: "Slackware", title: "chat", tags: [] }, expected: false },
    { client: { address: "0x8", class: "kitty", title: "shell", tags: [] }, expected: false },
    { client: { address: "0x9", class: "kitty", title: "Payroll", tags: [] }, expected: true },
    { client: { address: "0xa", class: "MyApp", title: "plain", tags: [] }, expected: true },
    { client: { address: "0xb", class: "MyAppExtra", title: "plain", tags: [] }, expected: false },
  ]
  for (const entry of cases) {
    assert.equal(
      clientCloaked(desktop, entry.client),
      entry.expected,
      `unexpected cloak result for ${entry.client.class} / ${entry.client.title}`,
    )
  }
})

await test("layer rules cloak ephemeral overlays and never permanent transparent surfaces", async () => {
  const plan = buildPlan({ extraLayers: ["my-widget"] })
  const layerRules = plan.layers.map((rule) => rule.pattern)
  const matchesNamespace = (namespace) => layerRules.some((pattern) => fullMatch(pattern, namespace))

  for (const required of [
    "omarchy-clipboard",
    "omarchy-polkit",
    "omarchy-fingerprint",
    "omarchy-network-qr",
    "omarchy-reminders",
    "omacast",
    "my-widget",
  ]) {
    assert.equal(matchesNamespace(required), true, `layer rule missing for ${required}`)
  }
  assert.equal(matchesNamespace("other-widget"), false)
  for (const forbidden of [
    "omarchy-notifications",
    "omarchy-dock",
    "omarchy-dock-apps",
    "omarchy-dock-preview",
    "omarchy-bar",
    "omarchy-bar-mist",
    "omarchy-keyboard-panel",
    "omarchy-keyboard-panel-dismiss",
    "omarchy-menu",
    "omarchy-osd",
    "omarchy-image-selector",
    "omarchy-emojis",
    "omasnap",
    "selection",
  ]) {
    assert.equal(matchesNamespace(forbidden), false, `permanent layer must not be cloaked: ${forbidden}`)
  }

  const limited = buildPlan({ disableDefaultLayers: true, extraLayers: ["only-this"] })
  assert.equal(limited.layers.length, 1)
  assert.equal(matchesNamespaceFor(limited, "only-this"), true)
  assert.equal(matchesNamespaceFor(limited, "omarchy-clipboard"), false)

  const desktop = makeDesktop()
  const result = await desktop.run("hyprctl", ["eval", enableChunk(plan)])
  assert.equal(result.stdout, "")
  for (const rule of desktop.rules.values()) {
    if (rule.kind === "layer") {
      for (const forbidden of ["omarchy-bar", "omarchy-dock", "omarchy-notifications"]) {
        assert.equal(fullMatch(rule.pattern, forbidden), false, `emitted layer rule matches ${forbidden}`)
      }
    }
  }
})

function matchesNamespaceFor(plan, namespace) {
  return plan.layers.some((rule) => fullMatch(rule.pattern, namespace))
}

await test("bar hides via omarchy-toggle-bar and restores only when Stream Mode hid it", async () => {
  // Bar visible before Stream Mode.
  {
    const env = await tempEnv({ privacy: isoPrivacy(), desktop: { barHidden: false } })
    const report = await env.effects.enter()
    assert.deepEqual(report.failures, [])
    assert.equal(env.desktop.state.barHidden, true)
    assert.equal(report.barCloaked, true)
    assert.ok(env.desktop.calls.includes("omarchy-toggle-enabled bar-off"))
    assert.ok(env.desktop.calls.includes("omarchy-toggle-bar on"))
    const snapshot = await readSnapshot(env.snapshotPath)
    assert.ok(snapshot, "snapshot must exist while Stream Mode is active")
    assert.deepEqual(snapshot.barHidden, { priorHidden: false })
    const mode = (await stat(env.snapshotPath)).mode & 0o777
    assert.equal(mode, 0o600)

    const off = await env.effects.exit()
    assert.deepEqual(off.failures, [])
    assert.equal(env.desktop.state.barHidden, false)
    assert.equal(off.barCloaked, false)
    assert.ok(env.desktop.calls.includes("omarchy-toggle-bar off"))
    assert.equal(await fileExists(env.snapshotPath), false, "snapshot must be removed after bar restore")
  }

  // Bar already hidden before Stream Mode: leave it hidden on exit.
  {
    const env = await tempEnv({ privacy: isoPrivacy(), desktop: { barHidden: true } })
    const report = await env.effects.enter()
    assert.deepEqual(report.failures, [])
    assert.equal(env.desktop.state.barHidden, true)
    assert.equal(report.barCloaked, true)
    assert.ok(env.desktop.calls.includes("omarchy-toggle-enabled bar-off"))
    assert.equal(env.desktop.calls.includes("omarchy-toggle-bar on"), false)
    const snapshot = await readSnapshot(env.snapshotPath)
    assert.ok(snapshot)
    assert.equal(snapshot.barHidden, undefined, "an already-hidden bar must not be recorded")

    const off = await env.effects.exit()
    assert.deepEqual(off.failures, [])
    assert.equal(env.desktop.state.barHidden, true)
    assert.equal(env.desktop.calls.includes("omarchy-toggle-bar off"), false)
    assert.equal(off.barCloaked, true)
    assert.equal(await fileExists(env.snapshotPath), false)
  }

  // cloakBar: false leaves the bar alone.
  {
    const env = await tempEnv({
      privacy: isoPrivacy({ cloakBar: false }),
      desktop: { barHidden: false },
    })
    const report = await env.effects.enter()
    assert.deepEqual(report.failures, [])
    assert.equal(env.desktop.state.barHidden, false)
    assert.equal(report.barCloaked, false)
    assert.equal(env.desktop.calls.some((call) => call.startsWith("omarchy-toggle-bar ")), false)
    await env.effects.exit()
    assert.equal(env.desktop.state.barHidden, false)
  }
})

await test("bar toggle failure is reported, drops the snapshot entry and does not abort other steps", async () => {
  const env = await tempEnv({
    privacy: { cloakBar: true, dnd: true, stayAwake: true, disableNightlight: false, muteChatAudio: false },
    desktop: { barHidden: false, dnd: false, stayAwake: false },
  })
  env.desktop.fail = (command, args) =>
    command === "omarchy-toggle-bar" && args[0] === "on" ? "exit" : undefined
  const report = await env.effects.enter()
  assert.ok(
    report.failures.some((failure) => failure.startsWith("bar:")),
    `expected a bar failure, got ${JSON.stringify(report.failures)}`,
  )
  assert.equal(env.desktop.state.dnd, true)
  assert.equal(env.desktop.state.stayAwake, true)
  assert.equal(env.desktop.state.barHidden, false)
  assert.equal(report.barCloaked, false)
  assert.ok(report.cloakedRuleCount > 0, "cloak rules must still be applied")
  const snapshot = await readSnapshot(env.snapshotPath)
  assert.ok(snapshot)
  assert.equal(snapshot.barHidden, undefined, "failed bar change must be dropped from the snapshot")

  env.desktop.fail = () => undefined
  const beforeExit = env.desktop.calls.filter((call) => call === "omarchy-toggle-bar off").length
  const off = await env.effects.exit()
  assert.equal(off.failures.some((failure) => failure.startsWith("bar:")), false)
  const afterExit = env.desktop.calls.filter((call) => call === "omarchy-toggle-bar off").length
  assert.equal(afterExit, beforeExit, "must not toggle the bar off when Stream Mode never hid it")
  assert.equal(await fileExists(env.snapshotPath), false)
})

await test("a failed bar restore keeps its snapshot entry for a later retry", async () => {
  const env = await tempEnv({ privacy: isoPrivacy(), desktop: { barHidden: false } })
  await env.effects.enter()
  env.desktop.fail = (command, args) =>
    command === "omarchy-toggle-bar" && args[0] === "off" ? "exit" : undefined
  const first = await env.effects.exit()
  assert.ok(first.failures.some((failure) => failure.startsWith("bar:")))
  assert.equal(env.desktop.state.barHidden, true)
  const snapshot = await readSnapshot(env.snapshotPath)
  assert.ok(snapshot)
  assert.deepEqual(snapshot.barHidden, { priorHidden: false })

  env.desktop.fail = () => undefined
  const second = await env.effects.exit()
  assert.equal(second.failures.some((failure) => failure.startsWith("bar:")), false)
  assert.equal(env.desktop.state.barHidden, false)
  assert.equal(await fileExists(env.snapshotPath), false)
})

await test("DND dismisses visible notification toasts and leaves pre-existing DND alone", async () => {
  // DND was off.
  {
    const env = await tempEnv({
      privacy: isoPrivacy({ dnd: true }),
      desktop: { dnd: false },
    })
    const report = await env.effects.enter()
    assert.deepEqual(report.failures, [])
    assert.equal(env.desktop.state.dnd, true)
    assert.ok(env.desktop.state.dismissedNotifications > 0, "must dismiss visible notification toasts")
    const snapshot = await readSnapshot(env.snapshotPath)
    assert.deepEqual(snapshot.dnd, { priorOn: false })
    await env.effects.exit()
    assert.equal(env.desktop.state.dnd, false)
    assert.equal(await fileExists(env.snapshotPath), false)
  }

  // DND was already on.
  {
    const env = await tempEnv({
      privacy: isoPrivacy({ dnd: true }),
      desktop: { dnd: true },
    })
    const report = await env.effects.enter()
    assert.deepEqual(report.failures, [])
    assert.equal(env.desktop.state.dnd, true)
    assert.ok(
      env.desktop.state.dismissedNotifications > 0,
      "must dismiss toasts even when DND was already on",
    )
    const snapshot = await readSnapshot(env.snapshotPath)
    assert.ok(snapshot)
    assert.equal(snapshot.dnd, undefined, "pre-existing DND must not be recorded as a change")
    const setDndOffBefore = env.desktop.calls.filter(
      (call) => call === "omarchy-shell notifications setDnd off",
    ).length
    await env.effects.exit()
    assert.equal(env.desktop.state.dnd, true)
    assert.equal(
      env.desktop.calls.filter((call) => call === "omarchy-shell notifications setDnd off").length,
      setDndOffBefore,
      "must not turn DND off when the user had it on",
    )
    assert.equal(await fileExists(env.snapshotPath), false)
  }

  // Failed DND command is reported and the snapshot entry is dropped.
  {
    const env = await tempEnv({
      privacy: { cloakBar: true, dnd: true, stayAwake: true, disableNightlight: false, muteChatAudio: false },
      desktop: { dnd: false, stayAwake: false, barHidden: false },
    })
    env.desktop.fail = (command, args) =>
      command === "omarchy-shell" && args.includes("setDnd") ? "exit" : undefined
    const report = await env.effects.enter()
    assert.ok(report.failures.some((failure) => failure.startsWith("dnd:")))
    assert.equal(env.desktop.state.dnd, false)
    assert.equal(env.desktop.state.stayAwake, true)
    assert.equal(env.desktop.state.barHidden, true)
    const snapshot = await readSnapshot(env.snapshotPath)
    assert.ok(snapshot)
    assert.equal(snapshot.dnd, undefined)
    env.desktop.fail = () => undefined
    await env.effects.exit()
    assert.equal(await fileExists(env.snapshotPath), false)
  }
})

await test("focused-window cloak uses one Lua eval with tag rule and tag dispatch, never tagwindow", async () => {
  const env = await tempEnv({
    desktop: {
      clients: [
        { address: "0xa1", class: "kitty", title: "shell", tags: [] },
        { address: "0xb2", class: "Slack", title: "chat", tags: [] },
      ],
      focused: "0xa1",
    },
  })
  const on = await env.effects.toggleFocusedWindow(false)
  assert.equal(on.cloaked, true)
  assert.equal(on.focusedWindowCloaked, true)
  assert.equal(on.cloakedWindowCount, 1)
  const client = env.desktop.state.clients.find((entry) => entry.address === "0xa1")
  assert.ok(client.tags.includes("stream-private"))
  assert.equal(env.desktop.calls.some((call) => call.includes("tagwindow")), false)
  assert.equal(env.desktop.evals.length, 1, "tag rule and tag dispatch must use a single Lua eval")
  const onOps = env.desktop.evalOps[0]
  const ruleOp = onOps.find(
    (op) => op.op === "window" && !op.remove && op.rule?.kind === "tag" && op.rule.pattern === "stream-private",
  )
  assert.ok(ruleOp, "eval chunk must enable the tag-matching window rule")
  const dispatchOp = onOps.find(
    (op) => op.op === "dispatch" && op.tag === "+stream-private" && op.address === "0xa1",
  )
  assert.ok(dispatchOp, "eval chunk must dispatch the +stream-private tag for the focused address")
  const ruleName = ruleOp.name
  assert.ok(env.desktop.rules.has(ruleName))
  const snapshot = await readSnapshot(env.snapshotPath)
  assert.ok(snapshot.cloakRules?.includes(ruleName))

  const off = await env.effects.toggleFocusedWindow(false)
  assert.equal(off.cloaked, false)
  assert.equal(off.focusedWindowCloaked, false)
  assert.equal(env.desktop.state.clients.find((entry) => entry.address === "0xa1").tags.includes("stream-private"), false)
  assert.equal(env.desktop.evals.length, 2)
  const offOps = env.desktop.evalOps[1]
  assert.ok(
    offOps.some((op) => op.op === "dispatch" && op.tag === "-stream-private" && op.address === "0xa1"),
  )
})

await test("uncloking a rule-protected window during Stream Mode still reports it cloaked", async () => {
  const env = await tempEnv({
    desktop: {
      clients: [{ address: "0xb2", class: "Slack", title: "chat", tags: ["stream-private"] }],
      focused: "0xb2",
    },
  })
  await env.effects.enter()
  const result = await env.effects.toggleFocusedWindow(true)
  assert.equal(result.cloaked, false)
  assert.equal(result.focusedWindowCloaked, true)
  assert.equal(env.desktop.state.clients[0].tags.includes("stream-private"), false)
  await env.effects.exit()
})

await test("focused-window cloak fails cleanly when no window has focus", async () => {
  const env = await tempEnv({ desktop: { clients: [] } })
  await assert.rejects(
    () => env.effects.toggleFocusedWindow(false),
    /No focused window/,
  )
})

await test("crash recovery restores only what Stream Mode changed, including barHidden settling", async () => {
  // Direct isSettled contract, including barHidden.
  assert.equal(isSettled(emptySnapshot("2026-01-01T00:00:00.000Z")), true)
  assert.equal(
    isSettled({ version: 1, createdAt: "2026-01-01T00:00:00.000Z", barHidden: { priorHidden: false } }),
    false,
  )
  assert.equal(
    isSettled({ version: 1, createdAt: "2026-01-01T00:00:00.000Z", barHidden: { priorHidden: true } }),
    false,
  )
  assert.equal(
    isSettled({ version: 1, createdAt: "2026-01-01T00:00:00.000Z", cloakRules: ["obs-stream-tag"] }),
    false,
  )
  assert.equal(
    isSettled({
      version: 1,
      createdAt: "2026-01-01T00:00:00.000Z",
      mutedSinkInputs: [],
      cloakRules: [],
    }),
    true,
  )

  // Combined leftover snapshot with a bar Stream Mode hid.
  {
    const plan = buildPlan({})
    const leftover = planRuleNames(plan).slice(0, 2)
    const snapshot = {
      version: 1,
      createdAt: "2026-01-01T00:00:00.000Z",
      dnd: { priorOn: false },
      stayAwake: { priorActive: false },
      barHidden: { priorHidden: false },
      mutedSinkInputs: [{ index: 11, app: "Slack" }],
      cloakRules: leftover,
    }
    const env = await tempEnv({
      desktop: {
        dnd: true,
        stayAwake: true,
        barHidden: true,
        sinkInputs: [{ index: 11, mute: true, app: "Slack" }],
      },
      snapshot,
    })
    for (const name of leftover) env.desktop.rules.set(name, { kind: "tag", pattern: "x" })
    const report = await env.effects.recover()
    assert.ok(report)
    assert.deepEqual(report.failures, [])
    assert.equal(env.desktop.state.dnd, false)
    assert.equal(env.desktop.state.stayAwake, false)
    assert.equal(env.desktop.state.barHidden, false)
    assert.equal(env.desktop.state.sinkInputs[0].mute, false)
    assert.equal(env.desktop.rules.size, 0)
    assert.equal(await fileExists(env.snapshotPath), false)
    assert.equal(await env.effects.recover(), undefined)
  }

  // Leftover snapshot with a bar the user had already hidden before the crash.
  {
    const env = await tempEnv({
      desktop: { barHidden: true },
      snapshot: {
        version: 1,
        createdAt: "2026-01-01T00:00:00.000Z",
        barHidden: { priorHidden: true },
      },
    })
    const report = await env.effects.recover()
    assert.ok(report)
    assert.deepEqual(report.failures, [])
    assert.equal(env.desktop.state.barHidden, true)
    assert.equal(env.desktop.calls.some((call) => call.startsWith("omarchy-toggle-bar ")), false)
    assert.equal(await fileExists(env.snapshotPath), false)
  }

  // Corrupt snapshot file is removed and treated as no snapshot.
  {
    const dir = await mkdtemp(join(tmpdir(), "obs-cloak-corrupt-"))
    const path = join(dir, "obs-stream-mode.json")
    await writeFile(path, "{ not json")
    const store = new RecoveryStore(path)
    assert.equal(await store.load(), undefined)
    assert.equal(await fileExists(path), false)
  }
})

await test("hostile privacy values stay inside Lua strings and cannot add rules", async () => {
  const everything = Array.from({ length: 256 }, (_, code) => String.fromCharCode(code)).join("")
  assert.equal(parseLuaStringLiteral(luaString(everything)), everything)
  for (const value of HOSTILE) {
    assert.equal(parseLuaStringLiteral(luaString(value)), value)
    const quoted = luaString(value)
    for (const raw of ["\n", "\r", "\u0000"]) assert.equal(quoted.includes(raw), false)
  }

  const plan = buildPlan({
    extraLayers: [...HOSTILE],
    extraWindowClasses: [...HOSTILE],
    extraWindowTitles: [...HOSTILE],
  })
  for (const name of planRuleNames(plan)) {
    assert.match(name, /^obs-stream-(layer|class|title)-[0-9a-f]{12}$|^obs-stream-tag$/)
  }
  const desktop = makeDesktop()
  const chunk = enableChunk(plan)
  const result = await desktop.run("hyprctl", ["eval", chunk])
  assert.equal(result.exitCode, 0)
  assert.equal(result.stdout, "", "Lua chunk must parse and use only allowed hl API calls")
  assert.equal(desktop.rules.size, ruleCount(plan))
  const ops = desktop.evalOps[0]
  assert.equal(ops.length, ruleCount(plan))
  assert.ok(ops.every((op) => op.op === "layer" || op.op === "window"))
  assert.ok(ops.every((op) => !op.remove))
  const tagOp = ops.find((op) => op.rule?.kind === "tag")
  assert.ok(tagOp)
  assert.equal(tagOp.rule.pattern, "stream-private")

  const offChunk = disableChunk(planRuleNames(plan))
  const offResult = await desktop.run("hyprctl", ["eval", offChunk])
  assert.equal(offResult.exitCode, 0)
  assert.equal(offResult.stdout, "")
  assert.equal(desktop.rules.size, 0)
  const offOps = desktop.evalOps[1]
  assert.equal(offOps.length, planRuleNames(plan).length)
  assert.ok(offOps.every((op) => op.remove))

  const small = buildPlan({ extraWindowClasses: ["", "   ", "x".repeat(257), "ok"] })
  const sources = small.windows.map((rule) => rule.source)
  assert.ok(sources.includes("^(?:ok)$"))
  assert.equal(sources.some((source) => source.includes("xxxxxxxx")), false)
  assert.equal(sources.includes("^(?:)$"), false)
})

await test("full Stream Mode enter/exit cycle restores desktop state and honors opt-outs", async () => {
  const CHAT = [
    { index: 11, mute: false, app: "Slack" },
    { index: 12, mute: false, app: "Firefox" },
  ]
  {
    const env = await tempEnv({
      desktop: {
        clients: [
          { address: "0xa1", class: "kitty", title: "shell", tags: [] },
          { address: "0xb2", class: "Slack", title: "chat", tags: [] },
          { address: "0xc3", class: "firefox", title: "Inbox - Gmail - Chrome", tags: [] },
        ],
        focused: "0xb2",
        sinkInputs: CHAT,
        nightlight: { enabled: true, temperature: 3500 },
      },
    })
    const plan = buildPlan({})
    const report = await env.effects.enter()
    assert.deepEqual(report.failures, [])
    assert.equal(report.cloakedRuleCount, ruleCount(plan))
    assert.equal(report.cloakedWindowCount, 2)
    assert.equal(report.focusedWindowCloaked, true)
    assert.equal(report.dndActive, true)
    assert.equal(report.stayAwakeActive, true)
    assert.equal(report.barCloaked, true)
    assert.equal(env.desktop.state.dnd, true)
    assert.ok(env.desktop.state.dismissedNotifications > 0)
    assert.equal(env.desktop.state.stayAwake, true)
    assert.equal(env.desktop.state.barHidden, true)
    assert.equal(env.desktop.state.nightlight, "identity")
    assert.equal(env.desktop.state.sinkInputs.find((input) => input.index === 11).mute, true)
    assert.equal(env.desktop.state.sinkInputs.find((input) => input.index === 12).mute, false)
    assert.equal(env.desktop.rules.size, ruleCount(plan))
    const snapshot = await readSnapshot(env.snapshotPath)
    assert.deepEqual(snapshot.dnd, { priorOn: false })
    assert.deepEqual(snapshot.stayAwake, { priorActive: false })
    assert.deepEqual(snapshot.barHidden, { priorHidden: false })
    assert.deepEqual(snapshot.nightlight, { priorEnabled: true, temperature: 3500 })
    assert.deepEqual(snapshot.mutedSinkInputs, [{ index: 11, app: "Slack" }])
    assert.equal(snapshot.cloakRules.length, planRuleNames(plan).length)

    const off = await env.effects.exit()
    assert.deepEqual(off.failures, [])
    assert.equal(off.cloakedRuleCount, 0)
    assert.equal(off.dndActive, false)
    assert.equal(off.stayAwakeActive, false)
    assert.equal(off.barCloaked, false)
    assert.equal(env.desktop.state.dnd, false)
    assert.equal(env.desktop.state.stayAwake, false)
    assert.equal(env.desktop.state.barHidden, false)
    assert.equal(env.desktop.state.nightlight, 3500)
    assert.equal(env.desktop.state.sinkInputs.every((input) => !input.mute), true)
    assert.equal(env.desktop.rules.size, 0)
    assert.equal(await fileExists(env.snapshotPath), false)
  }

  {
    const env = await tempEnv({
      privacy: {
        dnd: false,
        stayAwake: false,
        cloakBar: false,
        disableNightlight: false,
        muteChatAudio: false,
      },
      desktop: {
        dnd: false,
        stayAwake: false,
        barHidden: false,
        nightlight: { enabled: true, temperature: 3800 },
        sinkInputs: CHAT,
      },
    })
    const report = await env.effects.enter()
    assert.deepEqual(report.failures, [])
    assert.equal(env.desktop.state.dnd, false)
    assert.equal(env.desktop.state.stayAwake, false)
    assert.equal(env.desktop.state.barHidden, false)
    assert.equal(env.desktop.state.nightlight, 3800)
    assert.equal(env.desktop.state.sinkInputs.every((input) => !input.mute), true)
    assert.equal(report.barCloaked, false)
    assert.equal(env.desktop.calls.some((call) => call.startsWith("omarchy-toggle-bar ")), false)
    await env.effects.exit()
    assert.equal(env.desktop.rules.size, 0)
    assert.equal(await fileExists(env.snapshotPath), false)
  }
})

await test("hypr_reloaded reapply reinstates cloak rules without touching hygiene", async () => {
  const env = await tempEnv({ privacy: isoPrivacy(), desktop: { barHidden: false } })
  await env.effects.enter()
  env.desktop.rules.clear()
  const report = await env.effects.reapply()
  assert.deepEqual(report.failures, [])
  assert.ok(report.cloakedRuleCount > 0)
  assert.equal(env.desktop.rules.size, report.cloakedRuleCount)
  await env.effects.exit()
  assert.equal(env.desktop.rules.size, 0)
})

// ---------------------------------------------------------------------------
if (failures.length > 0) {
  console.error(`${failures.length} failed, ${passed} passed\n`)
  for (const failure of failures) console.error(failure + "\n")
  process.exit(1)
}
console.log(`ok: ${passed} tests passed`)
