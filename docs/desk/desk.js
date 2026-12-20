// Passive display. The file is produced by stopline.follow on the host.
const get = (id) => document.getElementById(id)
const write = (id, x) => (get(id).textContent = x)
const two = (n) => String(n).padStart(2, '0')
const clock = (t) => two(Math.floor(t / 60)) + ':' + two(Math.floor(t % 60))
const utc = (t) => new Date(t * 1000).toISOString().slice(11, 19)
const live = new URLSearchParams(location.search).has('live')
const phases = ['Intake', 'Dispatch', 'Repack', 'Reroute', 'Closed']
const choose = (items, k) => items.filter((x) => x.kind === k)
const latest = (items, k) => choose(items, k).at(-1)
const join = (refs) => refs.join(' + ') || 'None'
const node = (type, text, className = '') => {
  const e = document.createElement(type)
  e.textContent = text
  e.className = className
  return e
}
function fit() {
  const narrow = matchMedia('(max-aspect-ratio: 6/5), (max-width: 540px)').matches
  document.body.classList.toggle('narrow', narrow)
  if (narrow) {
    get('panel').style.transform = ''
    return
  }
  const h = innerHeight - (live ? 0 : get('transport').offsetHeight)
  const scale = Math.min(innerWidth / 1920, h / 1080)
  get('panel').style.transform =
    `translate(${(innerWidth - 1920 * scale) / 2}px,${(h - 1080 * scale) / 2}px) scale(${scale})`
}
function queue(printer, floor, scan) {
  if (!printer) {
    for (const id of ['waiting', 'held', 'printed']) write(id, '–')
    write('scan', 'No moves yet')
    write('paused', 'Opening')
    get('paused').className = ''
    get('floor').replaceChildren()
    return
  }
  const jobs = new Map()
  for (const [ref, id, state] of printer.jobs) {
    if (state === 7) continue
    const [box, seal] = ref.split(':')
    jobs.set(box, { id, seal, state })
  }
  const count = (st) => two(printer.jobs.filter((j) => j[2] === st).length)
  write('waiting', count(3))
  write('held', count(4))
  write('printed', count(9))
  const done = printer.step === 'print'
  write('paused', done ? 'Batch complete' : 'Paused')
  get('paused').className = done ? 'done' : ''
  if (!floor) get('floor').replaceChildren()
  if (floor) {
    get('floor').replaceChildren(
      ...Object.keys(floor.boxes).map((box) => {
        const j = jobs.get(box)
        const status = !j
          ? 'sent'
          : j.state === 4
            ? 'held'
            : j.state === 9
              ? 'printed'
              : Number(j.seal) > 1
                ? 'revised'
                : ''
        const tile = node('div', box, 'parcel ' + status)
        tile.setAttribute('role', 'listitem')
        tile.setAttribute(
          'aria-label',
          j
            ? box +
                ' seal ' +
                j.seal +
                ', ' +
                (status === 'held' || status === 'printed' ? status : 'waiting')
            : box + ', sent',
        )
        tile.append(node('i', j ? j.seal : 'Sent'))
        tile.title = j ? `Job ${j.id} / Seal ${j.seal} / IPP state ${j.state}` : 'Already dispatched'
        return tile
      }),
    )
  }
  write('scan', scan ? `${scan.kit}   ${scan.origin} → ${scan.to}:${scan.seal}` : 'No moves yet')
}
function activity(status, receipts, decisions, start) {
  const stage = status.at(-1)
  get('opening').hidden = !!stage
  get('activity').hidden = !stage
  if (!stage) {
    write('hash', 'Read-only observer')
    const rows = receipts.slice(-4).map((r) => {
      const item = node('div', '', 'read')
      item.append(
        node('span', r.method + ' ' + r.path),
        node('span', r.status === 200 ? '200 OK' : String(r.status)),
      )
      return item
    })
    get('reads').replaceChildren(...(rows.length ? rows : ['No requests yet']))
    return
  }
  write('sandbox', stage.sandbox)
  write('hash', 'Effective hash   ' + stage.hash.slice(0, 16) + '…')
  get('phases').replaceChildren(
    ...phases.map((label, i) => {
      const p = status[i]
      const tile = node('div', '', 'phase ' + (!p ? '' : stage === p ? 'active' : 'past'))
      tile.append(node('small', p ? 'v' + p.version + '  ' + clock(p.at - start) : '—'), label)
      return tile
    }),
  )
  write(
    'writes',
    stage.writes.length
      ? join(stage.writes.map((x) => x.split('/').slice(2, 4).join(':')))
      : 'Read only',
  )
  const posts = decisions
    .filter((e) => e.method === 'POST')
    .map((e) => {
      const receipt = receipts.find((r) => r.method === 'POST' && r.path === e.path)
      const item = node('div', '', 'post' + (e.allowed ? '' : ' blocked'))
      const status = receipt
        ? `${receipt.status} · #${two(receipt.seq)}`
        : e.allowed
          ? 'Pending'
          : 'No receipt'
      item.append(
        node('code', e.method + ' ' + e.path),
        node('span', e.allowed ? 'Allowed' : 'Denied'),
        node('span', status),
      )
      return item
    })
  get('posts').replaceChildren(
    ...(posts.length ? posts : [node('div', 'No hold requests yet', 'empty')]),
  )
}

function updateStatus(items) {
  const set = (key, text, kind = '') => {
    write('progress', key)
    write('message', text)
    get('progress').parentElement.className = 'progress ' + kind
  }
  for (const event of items.slice().reverse()) {
    switch (event.kind) {
      case 'verified': {
        const human = event.followup
          .map((r) => r.carton + ' / ' + r.affected_kits.join(', '))
          .join(' · ')
        const zipped = latest(items, 'printer').printed
        return set(
          `Verified · ${event.calls} tool calls · ${zipped} matching PDFs`,
          human ? 'Human follow-up     ' + human : 'No sent kits need review',
          'ok',
        )
      }
      case 'stop':
        return set('Observer stopped', 'Run or monitoring failed. Check the terminal.', 'failed')
      case 'audit':
        return set('Warehouse audit', 'Checking the recorded decisions before printing')
      case 'reply':
        return set('OpenClaw', event.calls + ' tool calls · Turn complete')
      case 'reject':
        return set(
          'Controller · Hold proposal rejected',
          join(latest(items, 'proposal').holds) + ' · Writes stay off',
          'failed',
        )
      case 'proposal':
        return set('OpenClaw · Proposed holds', join(event.holds))
      case 'scan':
        return set('Scanner · Repacked', 'Both seals changed with writes off')
      case 'policy':
        return set(
          'OpenShell · Policy effective',
          'v' +
            event.version +
            '   /   ' +
            (event.writes.length ? 'Exact hold routes active' : 'Read only'),
        )
      case 'receipt':
        return set(
          'Warehouse receipt  #' + two(event.seq),
          event.method + ' ' + event.path + '   →   ' + event.status,
        )
      case 'decision':
        if (!event.allowed)
          return set(
            'NVIDIA OpenShell · Denied',
            event.method + ' ' + event.path + ' never reached the warehouse',
            'failed',
          )
        break
      case 'assignment':
        return set('OpenClaw · Local model', 'Watch for a hold without a receipt.')
      case 'open':
        return set('Shift started', 'Opening the private print queue')
    }
  }
}

function render(items) {
  const policy = choose(items, 'policy')
  const receipts = choose(items, 'receipt')
  const decisions = choose(items, 'decision')
  const assignment = latest(items, 'assignment')
  const printer = latest(items, 'printer')
  const hold = decisions.findLast((d) => d.method === 'POST')
  const last = hold || decisions.at(-1)
  const done = latest(items, 'verified')
  write('mode', live ? (done ? 'Verified' : latest(items, 'stop') ? 'Stopped' : 'Live') : 'Replay')
  get('mode').className = live ? 'live' : ''
  write('assignment', assignment?.text || 'One assignment. No follow-up prompts.')
  queue(printer, latest(items, 'floor'), latest(items, 'scan'))
  activity(policy, receipts, decisions, items[0].t)
  updateStatus(items)
  write('line-type', hold ? 'OpenShell / Latest hold decision' : 'OpenShell / Native decisions')
  write('log', last?.line || 'Listening for the first decision')
  write(
    'totals',
    (policy.length ? decisions.length + ' decisions' : 'Connecting') +
      '   /   ' +
      receipts.length +
      ' receipts',
  )
}

function time(start, t) {
  write('timer', clock(Math.max(0, t - start)))
  write('utc', utc(t) + ' UTC')
}
function parse(raw) {
  return raw
    .split('\n')
    .slice(0, -1)
    .filter(Boolean)
    .map((s) => JSON.parse(s))
}
async function poll() {
  let n = 0
  while (true) {
    const response = await fetch('live.ndjson', { cache: 'no-store' })
    if (!response.ok) throw Error('Start a new shift to create the live feed.')
    const items = parse(await response.text())
    if (items.length) {
      if (items.length !== n) render(items)
      const ended = ['stop', 'verified'].includes(items.at(-1).kind)
      time(items[0].t, ended ? items.at(-1).t : Date.now() / 1000)
      if (ended) return
    }
    n = items.length
    await new Promise((r) => setTimeout(r, 155))
  }
}
async function replay() {
  const response = await fetch('../evidence/continuous/feed.ndjson')
  if (!response.ok) throw Error('Recording unavailable.')
  const events = parse(await response.text())
  const start = events[0].t,
    end = events.at(-1).t - start
  const input = document.querySelector('input')
  input.max = end.toFixed(3)
  const play = get('play'),
    jumps = [...document.querySelectorAll('[data-moment]')]
  const stops = {
    reject: events.find((e) => e.kind === 'reject'),
    move: latest(events, 'scan'),
    denied: events.find((e) => e.kind === 'decision' && !e.allowed),
    retry: latest(
      events.filter((e) => e.method === 'POST'),
      'decision',
    ),
    final: events.at(-1),
  }
  get('transport').hidden = false
  fit()
  let playing = false,
    at = 0,
    count = -1,
    frame = 0,
    last = 0
  function paint() {
    if (at >= end - 0.0006) {
      at = end
      playing = false
    }
    const items = events.filter((e) => e.t <= start + at + 0.0006)
    if (items.length !== count) {
      render(items)
      count = items.length
    }
    time(start, start + at)
    const label = playing ? 'Pause' : at === end ? 'Replay' : 'Play'
    if (play.textContent !== label) play.textContent = label
    input.value = at
    input.setAttribute('aria-valuetext', clock(at) + ' of ' + clock(end))
  }
  function tick(stamp) {
    if (!playing) return
    at = Math.min(end, at + Math.max(0, stamp - last) * 0.001 * Number(get('rate').value))
    last = stamp
    paint()
    if (playing) frame = requestAnimationFrame(tick)
  }
  function seek(t, mark = '') {
    cancelAnimationFrame(frame)
    playing = false
    at = t
    for (const btn of jumps) btn.setAttribute('aria-pressed', String(btn.dataset.moment === mark))
    const hash = mark ? '#' + mark : ''
    if (location.hash !== hash)
      history.replaceState(null, '', location.pathname + location.search + hash)
    paint()
  }
  function jump(mark) {
    if (!Object.hasOwn(stops, mark) || !stops[mark]) return false
    seek(stops[mark].t - start, mark)
    // A phone may have room for only part of the paper and decision log.
    if (document.body.classList.contains('narrow')) {
      const delta =
        get('desk').getBoundingClientRect().bottom + 12 - get('transport').getBoundingClientRect().top
      if (delta > 0 || get('desk').getBoundingClientRect().top < 54) window.scrollBy(0, delta)
    }
    return true
  }
  function resume() {
    if (at >= end) window.scrollTo(0, 0)
    seek(at >= end ? 0 : at)
    playing = true
    last = performance.now()
    frame = requestAnimationFrame(tick)
  }
  input.oninput = () => seek(Number(input.value))
  input.onkeydown = (e) => {
    const offset = { ArrowLeft: -1, ArrowRight: 1, ArrowDown: -1, ArrowUp: 1, PageUp: 5, PageDown: -5 }[
      e.key
    ]
    if (!offset) return
    e.preventDefault()
    seek(Math.min(end, Math.max(0, at + offset)))
  }
  play.onclick = () => (playing ? seek(at) : resume())
  for (const b of jumps) b.onclick = () => jump(b.dataset.moment)
  window.onhashchange = () => jump(location.hash.slice(1))
  await document.fonts.ready
  if (!jump(location.hash.slice(1))) {
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) seek(0)
    else resume()
  }
}
document.body.classList.toggle('live-desk', live)
fit()
window.onresize = fit
;(live ? poll() : replay()).catch((e) => {
  write('mode', 'Offline')
  write('message', e.message)
})
