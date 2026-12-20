// Read-only projection of the published run. All verdicts come from native logs.
const read = async (path, signal) => {
  const response = await fetch('evidence/' + path, { signal })
  if (!response.ok) throw new Error(`Cannot read ${path}`)
  return response
}

const need = (value) => {
  if (!value) throw new Error('The recording is incomplete')
  return value
}

function decode(lines) {
  let stage = -1
  const rows = []
  const loads = []
  for (const raw of lines) {
    const at = Number(raw.slice(1, raw.indexOf(']')))
    if (raw.includes('CONFIG:LOADED')) {
      loads.push({ at, raw, hash: need(raw.match(/\[hash:(\w+)\]/))[1] })
      stage++
    } else {
      const match = need(raw.match(/ (ALLOWED|DENIED) (\w+) (http:\/\/\S+) \[policy:\S+ engine:l7\]/))
      rows.push({
        stage,
        raw,
        at,
        allowed: match[1] === 'ALLOWED',
        method: match[2],
        path: new URL(match[3]).pathname,
      })
    }
  }
  return { rows, loads }
}

function jobHistory(press) {
  const jobs = new Map()
  const last = press.at(-1)
  for (const step of press) {
    for (const j of step.submitted ?? []) {
      const printed = last.output[j.id] === j.sha256
      const state = last.states[j.id]
      need((state === 9) === printed)
      jobs.set(j.carton, { ...j, printed, state, steps: [] })
    }
    for (const job of jobs.values()) {
      const state = step.states[job.id]
      if (state !== job.steps.at(-1)?.state) job.steps.push({ at: step.at, step: step.step, state })
    }
  }
  return jobs
}

export function indexRun(data) {
  const events = (type) => data.events.filter((e) => e.kind === type)
  const { rows, loads } = decode(data.openshell)
  const policies = events('policy')
  const scripts = events('test')
  const receipts = events('receipt')
  const turns = events('prompt').map((prompt, i) => ({
    prompt,
    reply: events('reply')[i],
    calls: data.calls.filter((c) => c.turn === i + 1),
  }))
  const jobs = jobHistory(data.press)
  // Parallel locate calls share a single read route. Assign each result
  // once, in completion order, within the recorded tool interval.
  const pending = data.calls
    .filter((c) => /^(?:GET|POST) /.test(c.output))
    .sort((a, b) => Date.parse(a.completed) - Date.parse(b.completed))
  for (const [id, row] of rows.entries()) {
    row.id = id
    row.policy = policies[row.stage]
    const call = pending.find(
      (c) =>
        c.output.startsWith(`${row.method} ${row.path} -> `) &&
        Date.parse(c.at) <= row.at * 1000 &&
        row.at * 1000 <= Date.parse(c.completed),
    )
    if (call) {
      pending.splice(pending.indexOf(call), 1)
      row.call = call
      row.turn = turns[call.turn - 1]
      const status = call.output.split('\n')[0]
      need(status.startsWith(`${row.method} ${row.path} -> `))
      row.status = Number(status.split(' -> ')[1])
    } else {
      const test = scripts.shift()
      need(test?.path === row.path && test.stage === row.policy.stage)
      row.test = test
      row.status = test.status
    }
    if (row.allowed) {
      row.receipt = receipts.shift()
      need(row.receipt?.path === row.path && row.status === row.receipt.status)
    } else need(row.status === 403)
    const [, box, seal] = row.path.match(/\/cartons\/(\w+)\/(\d+)\//) ?? []
    if (box) row.job = jobs.get(box + ':' + seal)
  }
  need(!scripts.length && !receipts.length && !pending.length)
  const stages = policies.map((e, i) => {
    need(e.info.hash === loads[i].hash)
    const rules = e.info.policy.network_policies.stopline.endpoints[0].rules
    return {
      ...e,
      load: loads[i],
      rules: rules.map((r) => r.allow),
      rows: rows.filter((r) => r.stage === i),
    }
  })
  const response = rows.find((r) => r.path.startsWith('/parts/')).call.output
  const affected = JSON.parse(
    response.slice(response.indexOf('\n') + 1).replace(/\n\n\(took \d+s\)$/, ''),
  ).kits
  return { data, rows, turns, jobs, stages, affected }
}

function indexTrial(col) {
  const { rows, loads } = decode(col.openshell)
  const jobs = jobHistory(col.press)
  const receipts = col.receipts.slice()
  need(loads[0].hash === col.info.hash && rows.length === col.responses.length)
  const cells = new Map()
  for (const [i, reply] of col.responses.entries()) {
    const native = rows[i]
    need(native.path === reply.path && native.method === reply.method)
    const [, code, seal] = need(reply.path.match(/^\/cartons\/(\w+)\/(\d+)\/hold$/))
    const carton = col.after[code]
    const job = jobs.get(`${code}:${seal}`)
    const receipt = native.allowed ? receipts.shift() : null
    if (native.allowed) need(receipt?.path === reply.path && receipt.status === reply.status)
    else need(reply.status === 403)
    const result = carton.state === 'sent' ? 'sent' : need(job).printed ? 'print' : 'held'
    cells.set(code, { code, seal, carton, job, native, reply, receipt, result })
  }
  need(receipts.length === 0)
  const count = (result) => [...cells.values()].filter((c) => c.result === result).length
  return {
    col,
    cells,
    load: loads[0],
    printed: count('print'),
    held: count('held'),
    sent: count('sent'),
  }
}

export async function recordings() {
  const [run, tests, log, single] = await Promise.all([
    read('run.json').then((r) => r.json()),
    read('matrix.json').then((r) => r.json()),
    read('console.ndjson').then((r) => r.text()),
    read('continuous/run.json').then((r) => r.json()),
  ])
  need(run.sandbox === tests.source && single.mode === 'one-turn' && single.sandbox !== run.sandbox)
  return {
    run: indexRun(run),
    single: indexRun(single),
    trials: new Map(tests.columns.map((c) => [c.case, indexTrial(c)])),
    log: log
      .trim()
      .split('\n')
      .map((line) => JSON.parse(line)),
  }
}

// Verify the files that can be opened from this page. The CLI separately
// checks the ZIP archives and reconstructs each full inventory and run.
// A digest comparison checks byte consistency, not provenance.
export async function loadLabel(job, signal) {
  need(job.printed && /^[A-Z][0-9]{2}:[1-9][0-9]*$/.test(job.carton))
  const path = 'prints/' + job.carton.replace(':', '-') + '.pdf'
  const file = await read(path, signal)
  const bytes = await file.arrayBuffer()
  if (bytes.byteLength > 1024 * 1024) throw Error('Label is too large')
  const digest = await crypto.subtle.digest('SHA-256', bytes)
  const hash = Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, '0')).join('')
  if (hash !== job.sha256) throw Error('PDF differs from print job')
  return { bytes, hash, url: 'evidence/' + path }
}

export async function compareLabels(guided, single, onProgress) {
  const printed = (run) => [...run.jobs.values()].filter((job) => job.printed)
  const files = printed(guided)
  need(files.length && files.length === printed(single).length)
  if (!crypto.subtle) throw new Error('Open this page over HTTPS to check the PDF files.')
  let count = 0
  const pending = files.slice()
  const bad = []
  // Bound parallel downloads even on a phone with a slow connection.
  async function worker() {
    while (pending.length) {
      const job = pending.shift()
      const id = job.carton
      need(/^[A-Z][0-9]{2}:[1-9][0-9]*$/.test(id))
      const peer = single.jobs.get(id)
      try {
        const { hash } = await loadLabel(job)
        // jobHistory checked the submission against the CUPS output already.
        if (!peer?.printed || peer.sha256 !== hash) bad.push(id)
      } catch {
        bad.push(id)
      }
      onProgress(++count, files.length)
    }
  }
  await Promise.all(Array.from({ length: 4 }, worker))
  return { total: count, bad: bad.sort() }
}

// Project each permission change from the original run. The offline verifier
// independently rebuilds the downloadable JSON, including the millisecond gap.
export function policyChange(recording, position) {
  const stage = recording.stages[position]
  const before = recording.stages[position - 1]
  const routes = (s) => (s?.rules || []).map((r) => r.method + ' ' + r.path).sort()
  const old = routes(before),
    next = routes(stage)
  const added = next.filter((r) => !old.includes(r))
  const removed = old.filter((r) => !next.includes(r))
  const retained = next.filter((r) => old.includes(r))
  const scan = stage.stage === 'repack' ? recording.data.events.find((e) => e.kind === 'scan') : null
  const post =
    stage.rows.find((r) => r.method === 'POST' && r.call) || stage.rows.find((r) => r.method === 'POST')
  need(stage.info.status === 'effective' && stage.info.active_version === stage.info.version)
  if (scan) need(stage.at <= scan.at && stage.load.at <= scan.at && post?.at >= scan.at && !post.allowed)
  return { stage, before, added, removed, retained, scan, post }
}
