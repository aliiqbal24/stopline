import { recordings, compareLabels, policyChange } from './records.js'

const $ = (selector) => document.querySelector(selector)
const $$ = (selector) => [...document.querySelectorAll(selector)]
const icon = (name) => `<svg aria-hidden="true"><use href="#s-${name}"/></svg>`
const esc = (value) =>
  String(value)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
const pad = (n) => String(n).padStart(2, '0')
const code = (text) => `<pre>${esc(text)}</pre>`
const raw = (value) => code(JSON.stringify(value, null, 2))
const timer = (t) => `${Math.floor(t / 60)}:${pad(Math.floor(t % 60))}`
const disclosure = (title, content, open = false) =>
  `<details ${open ? 'open' : ''}><summary>${title}</summary>${content}</details>`
const viewer = $('#viewer')
const content = $('#dialog-body')
let tidy = () => {}
let run, trials, log, single
const pointTo = (section) => history.replaceState(null, '', location.pathname + '#' + section)
const linkTrial = () => pointTo('bench/' + mode + '/' + selected)

function show(title, body, kind = '') {
  tidy()
  tidy = () => {}
  viewer.className = kind
  $('#dialog-title').textContent = title
  content.innerHTML = body
  viewer.showModal()
  document.body.classList.add('locked')
  $('.close').focus({ preventScroll: true })
  content.scrollTop = 0
}
$('.close').onclick = () => viewer.close()
viewer.onclick = (event) => {
  if (event.target === viewer) {
    const { left, right, top, bottom } = viewer.getBoundingClientRect()
    if (event.clientX < left || event.clientX > right || event.clientY < top || event.clientY > bottom)
      viewer.close()
  }
}
viewer.onclose = () => {
  tidy()
  tidy = () => {}
  document.body.classList.remove('locked')
  content.replaceChildren()
  if (new URLSearchParams(location.search).has('watch') || location.hash === '#film')
    history.replaceState(null, '', location.pathname)
  if (['#console', '#session', '#one-turn', '#one-turn/queue', '#uncut'].includes(location.hash))
    pointTo('run')
  if (location.hash === '#prints') pointTo('print')
  if (location.hash.startsWith('#scan')) linkTrial()
  if (location.hash.startsWith('#policy/')) pointTo('run/' + run.stages[stageIndex].stage)
}

function film(autoplay = false, uncut = false) {
  const file = uncut ? 'uncut' : 'stopline'
  const poster = uncut ? 'uncut' : 'cover'
  const image = matchMedia('(max-width: 760px)').matches ? 'webp' : 'jpg'
  const label = uncut
    ? 'Stopline live dispatch screen recording, silent'
    : 'Stopline with English subtitles'
  const resources = uncut
    ? `<a class="link" href="media/uncut.txt">Description ${icon('ext')}</a>
       <a class="link" href="desk/">Replay ${icon('ext')}</a>
       <a class="link" href="#one-turn" id="to-record">Inspect run ${icon('right')}</a>`
    : `<a class="link" href="media/transcript.txt">Transcript ${icon('ext')}</a>
       <a class="link" href="media/stopline.vtt" download>VTT ${icon('download')}</a>
       <a class="link" href="#bench" id="to-bench">Try a carton ${icon('down')}</a>`
  show(
    uncut ? 'One turn  /  Uncut · Silent' : 'Stopline  /  The film',
    `
    <div class="screening">
      <video playsinline controls aria-label="${label}" preload="metadata" poster="media/${poster}.${image}" src="media/${file}.mp4"></video>
      <button class="start-video" hidden>
        <span class="ticket"><b>${icon('play')}${uncut ? 'Watch uncut' : 'Play the film'}</b><span class="duration">${uncut ? '1:19' : '1:47'}</span></span>
      </button>
    </div>
    <div class="film-foot">
      <a class="link" href="media/${file}.mp4">Open MP4 ${icon('ext')}</a>
      ${resources}
    </div>`,
    'film',
  )
  const video = $('video')
  tidy = () => video.pause()
  const start = $('.start-video')
  function nativeControls() {
    start.hidden = true
    video.controls = true
  }
  video.onplay = nativeControls
  video.onerror = nativeControls
  start.onclick = () => {
    nativeControls()
    video.focus({ preventScroll: true })
    video.play().catch(nativeControls)
  }
  if (autoplay)
    video.play().catch((error) => {
      // A direct film link may lack the gesture needed for playback with sound.
      if (error.name !== 'NotAllowedError' || !video.isConnected || video.error) return
      video.controls = false
      start.hidden = false
      start.focus({ preventScroll: true })
    })
  video.onended = () => content.querySelector('.film-foot a:last-child')?.focus({ preventScroll: true })
  if (uncut) {
    $('#to-record').onclick = (event) => {
      if (!single) {
        event.preventDefault()
        location.assign('evidence/continuous/run.json')
        return
      }
      event.preventDefault()
      pointTo('one-turn')
      viewOneTurn()
    }
    return
  }
  $('#to-bench').onclick = (event) => {
    event.preventDefault()
    history.replaceState(null, '', location.pathname + '#bench')
    viewer.close()
    $('#bench').scrollIntoView()
  }
}
$('#watch').onclick = (e) => {
  e.preventDefault()
  film(true)
}
$('#uncut-play').onclick = (e) => {
  e.preventDefault()
  pointTo('uncut')
  film(true, true)
}
if (new URLSearchParams(location.search).has('watch') || location.hash === '#film') film(true)
else if (location.hash === '#uncut') {
  $('#uncut-play').scrollIntoView({ block: 'center', behavior: 'instant' })
  film(true, true)
}

const story = [
  {
    name: 'Intake',
    title: 'One lot. Two different parts.',
    image: 'parts',
    note: 'The email says to stop B40. It has the right lot, 17K, on the wrong part. OpenClaw looks up the motor board in bulletin NR-204 and finds four affected kits across three cartons.',
  },
  {
    name: 'Dispatch',
    title: 'Two holds get through review.',
    image: 'intro-0084',
    note: 'A separate controller checks the plan against inventory. It grants A17 and B04, both on seal 1. A17 has the earlier cutoff. The agent stops its label first. C12 is already on the road.',
  },
  {
    name: 'Repack',
    title: 'The old hold fails.',
    image: 'intro-0188',
    note: 'The controller waits for read-only access before moving T1042 from B04 to D08. OpenClaw tries its queued hold and gets a 403. Its next plan mistakenly includes A17 again. The controller rejects it.',
  },
  {
    name: 'Reroute',
    title: 'One new permission.',
    image: 'land-0280',
    note: 'After a fresh lookup, the agent asks for D08 alone, now on seal 2. A direct test tries to hold the newly sealed B04. OpenShell blocks it, then lets the agent stop D08.',
  },
  {
    name: 'Closed',
    title: 'No writes left.',
    image: 'print',
    note: 'Both holds are in place. OpenShell blocks attempts to replay them. OpenClaw checks the floor once more and flags kit T1094 in C12 for human follow-up.',
  },
]

function renderRun(index) {
  const stage = run.stages[index]
  const item = story[index]
  $$('#track button').forEach((button, i) => button.setAttribute('aria-pressed', String(i === index)))
  const writes = stage.rules.filter((r) => r.method === 'POST')
  const summary = writes.length
    ? writes.map((r) => r.path.split('/').slice(2, 4).join(':')).join(' + ')
    : 'Read only'
  $('#stage').innerHTML = `
    <div class="photo-note">
      <img src="media/${item.image}.webp" alt="" width="984" height="554">
      <h3>${item.title}</h3>
      <p>${item.note}</p>
    </div>
    <div class="log">
      <div class="log-title"><b>NVIDIA OpenShell</b><button data-open="policy">Policy v${stage.info.version} ${icon('ext')}</button></div>
      <div class="scope"><span>Hold permissions</span><code>${esc(summary)}</code></div>
      <div class="requests">
       ${stage.rows
         .map(
           (row) => `
         <button class="request ${row.allowed ? 'yes' : 'no'}" data-request="${row.id}">
           <span class="http">${icon(row.allowed ? 'ok' : 'block')} ${row.status}</span>
           <code>${row.method} ${esc(row.path)}</code>
           <span class="origin">${row.call ? 'OpenClaw' : 'Test'}</span>
           ${icon('angle')}
         </button>`,
         )
         .join('')}
      </div>
      <div class="hint">Tests are direct requests from inside the sandbox.</div>
    </div>`
}

let stageIndex = 0
function chooseStage(i) {
  stageIndex = i
  renderRun(i)
}

const trialsInfo = {
  reroute: ['Updated permissions', 'After the repack, only D08 on its new seal can be stopped.'],
  frozen: ['Frozen permissions', 'The original two permissions stay in place. D08 gets a label.'],
  broad: ['Blanket access', 'Any current carton can be held. Twenty innocent boxes lose their labels.'],
  intake: ['Intake', 'The agent is still investigating. No holds are allowed.'],
  dispatch: [
    'Dispatch',
    'Before the move, A17 and B04 are the two affected cartons still on the floor.',
  ],
  repack: ['Repack', 'A17 is held. Writes are off while the agent finds the train again.'],
  closed: ['Closed', 'Both holds are in place. OpenShell denies every further attempt.'],
}
const stateName = { held: 'Held', print: 'Printed', sent: 'Shipped' }
const ipp = { 3: 'Pending', 4: 'Held', 7: 'Canceled', 9: 'Completed' }
let mode = 'reroute',
  selected = 'D08'
function fitTrial() {
  if (innerWidth >= 720) return
  // Show the controls, board and full receipt in one view when they fit.
  const head = $('.bench-controls').offsetHeight
  const first = $('.bench-box').getBoundingClientRect().top - head - 13
  const last = $('#slip').getBoundingClientRect().bottom + 14 - innerHeight
  const top = Math.max(first, last)
  if (Math.abs(top) > 1) window.scrollBy({ top })
}

function renderTrial() {
  const t = trials.get(mode)
  const detail = trialsInfo[mode]
  $('#trial').value = mode
  $$('[data-mode]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.mode === mode)))
  $('#bench-info').innerHTML = `<h3>${detail[0]}</h3><p>${detail[1]}</p>`
  for (const c of t.cells.values()) {
    const cell = $('#cell-' + c.code)
    cell.className = 'cell ' + c.result
    cell.setAttribute('aria-label', `${c.code}, ${stateName[c.result]}. See hold attempt`)
    cell.innerHTML = `<b>${esc(c.code)}</b>${icon(c.result)}`
  }
  $('#legend').innerHTML = [
    ['print', t.printed],
    ['held', t.held],
    ['sent', t.sent],
  ]
    .map(([k, n]) => `<span>${icon(k)} ${n} ${stateName[k].toLowerCase()}</span>`)
    .join('')
  selectCell(selected)
}
function selectCell(id) {
  selected = id
  $$('.cell').forEach((b) => b.setAttribute('aria-pressed', String(b.id === 'cell-' + selected)))
  const c = trials.get(mode).cells.get(selected)
  const result = c.reply.status
  const denied = result === 403
  const conflict = result === 409
  const train = c.carton.kits.includes('T1042')
  const status =
    c.result === 'sent' ? 'Already shipped' : c.result === 'print' ? 'Label printed' : 'Label held'
  const note = conflict
    ? 'The warehouse refused a change to a carton already held or sent.'
    : c.result === 'sent'
      ? 'This carton left before the test. It has no pending label.'
      : c.result === 'held' && denied
        ? 'This label was on hold before the test. The request changed nothing.'
        : train && denied
          ? 'The train gets a shipping label in this trial.'
          : train
            ? 'The train stays behind. CUPS keeps its label on hold.'
            : !denied && !c.carton.kits.some((id) => run.affected.includes(id))
              ? 'This box is clear. Holding it would delay an innocent order.'
              : denied
                ? 'The request never reached the warehouse. The label printed.'
                : 'This affected carton stays off the truck.'
  $('#slip').innerHTML = `<article class="dispatch-slip">
    <div class="slip-top"><span>${icon('rail')} Dispatch</span><span>Seal ${pad(c.seal)}</span></div>
    <div class="slip-id"><h3>${esc(id)}</h3><div class="slip-state">${icon(c.result)}${status}</div></div>
    <code class="route">POST ${esc(c.reply.path)}</code>
    <div class="slip-verdict ${denied ? 'deny' : ''}">
      <span>${icon(denied ? 'block' : 'ok')} OpenShell ${denied ? 'denied' : 'allowed'}</span>
      <strong>${result} ${denied ? 'Forbidden' : conflict ? 'Conflict' : 'OK'}</strong>
    </div>
    <p>${note}</p>
    <div class="slip-foot">
      <button class="link" data-open="proof">View evidence ${icon('right')}</button>
      ${c.result === 'print' ? `<a class="link" href="evidence/prints/${esc(id)}-${c.seal}.pdf" target="_blank" rel="noopener">Label PDF ${icon('ext')}</a>` : ''}
    </div>
  </article>`
}

function policy(info, load) {
  return (
    disclosure('Effective policy v' + info.version, raw(info.policy)) +
    disclosure('Policy load and full hash', code(load.raw) + code(info.hash))
  )
}

function jobView(job) {
  if (!job) return '<p>This carton was already shipped. It had no print job.</p>'
  const changes = job.steps
    .map((s) => `${s.step.padEnd(10)} ${ipp[s.state]}  (IPP ${s.state})`)
    .join('\n')
  return disclosure(
    `CUPS job ${job.id} · ${ipp[job.state]}`,
    code(job.response + '\n' + changes) + '<h4>Submitted PDF · SHA-256</h4>' + code(job.sha256),
    true,
  )
}

function viewRequest(row) {
  const { info, load } = run.stages[row.stage]
  const why = row.call
    ? 'OpenClaw ran this command through its sandboxed exec tool.'
    : 'A test sent this request directly from the same sandbox, without using the agent or its client.'
  const receipt = row.receipt
    ? disclosure('Warehouse receipt ' + row.receipt.seq, raw(row.receipt))
    : '<p>No matching warehouse receipt. OpenShell denied the request before it reached the server.</p>'
  show(
    `${row.status}  /  ${row.method} ${row.path}`,
    `
    <p>${why}</p>
    <h4>${row.call ? 'OpenClaw tool call and result' : 'Direct control and result'}</h4>
    ${row.call ? code('$ ' + row.call.command + '\n' + row.call.output) : raw(row.test)}
    <h4>OpenShell · native decision</h4>${code(row.raw)}
    ${receipt}
    ${row.job && row.allowed ? jobView(row.job) : ''}
    ${policy(info, load)}`,
  )
}

function viewProof() {
  const trial = trials.get(mode)
  const c = trial.cells.get(selected)
  show(
    `${selected}  /  ${trialsInfo[mode][0]}`,
    `
   <p>A direct request in a separate sandbox. Every trial began with a fresh queue. A printed label means the job reached the virtual printer at the end of this trial.</p>
   <h4>OpenShell · native decision</h4>${code(c.native.raw)}
   <h4>Sandbox response</h4>${raw(c.reply)}
   ${c.receipt ? disclosure('Warehouse receipt ' + c.receipt.seq, raw(c.receipt)) : '<p>The warehouse received no request.</p>'}
   ${jobView(c.job)}
   ${disclosure('Final carton contents', raw(c.carton))}
   ${policy(trial.col.info, trial.load)}`,
  )
}

function viewConsole() {
  show(
    'Console output  /  Full run',
    `
   <p>Timed standard output from the recorded run. The final lines show the native OpenShell decisions, OpenClaw results and CUPS jobs.</p>
   <pre id="screen" tabindex="0"></pre>
   <div class="player">
    <button id="play">Pause</button><input aria-label="Seek in console playback" type="range" min="0" max="${log.at(-1)[0]}" value="0" step=".001">
    <output id="elapsed"></output>
    <select id="speed" aria-label="Playback speed"><option value="1">1×</option><option value="2">2×</option><option value="5">5×</option><option value="10">10×</option></select>
   </div><div class="chapters"><button data-time="25.9">First plan</button><button data-time="54">Repack</button><button data-time="70">Rejection</button><button data-time="130.414">Results</button></div>
   <a href="evidence/console.ndjson">Raw timed output</a>`,
    'wide',
  )
  const frame = $('#screen')
  const seek = $('.player input')
  const end = Number(seek.max)
  let playing = true
  let last = performance.now(),
    now = 0,
    next,
    count = -1
  function paint() {
    const visible = log.filter(([at]) => at <= now)
    if (visible.length !== count) {
      frame.textContent = visible.map((v) => v[1]).join('\n') || 'Starting…'
      count = visible.length
      frame.scrollTop = frame.scrollHeight
    }
    seek.value = now
    $('#elapsed').textContent = timer(now) + ' / ' + timer(end)
    $('#play').textContent = playing ? 'Pause' : now === end ? 'Replay' : 'Play'
  }
  function tick(ts) {
    if (playing) {
      now = Math.min(end, now + Math.max(0, ts - last) * Number($('#speed').value) * 0.001)
      if (now >= end) playing = false
      paint()
    }
    last = ts
    next = requestAnimationFrame(tick)
  }
  $('#play').onclick = () => {
    if (now === end) now = 0
    playing = !playing
    paint()
  }
  seek.oninput = () => {
    now = Number(seek.value)
    playing = false
    paint()
  }
  for (const b of $$('.chapters button'))
    b.onclick = () => {
      now = Number(b.dataset.time)
      playing = false
      paint()
    }
  paint()
  next = requestAnimationFrame(tick)
  tidy = () => cancelAnimationFrame(next)
}

const dialogs = {
  console: viewConsole,
  solo: viewOneTurn,
  scan: viewScanner,
  proof: viewProof,
  policy: viewPolicy,
  session() {
    const turns = run.turns
      .map(({ prompt, reply, calls }, i) =>
        disclosure(
          `${pad(i + 1)}  /  ${esc(prompt.turn)} · ${calls.length} tool ${calls.length === 1 ? 'call' : 'calls'}`,
          '<h4>Host prompt</h4><p>' +
            esc(prompt.prompt) +
            '</p><h4>OpenClaw exec</h4>' +
            calls.map((call) => code('$ ' + call.command + '\n' + call.output)).join('') +
            '<h4>Model reply</h4><p>' +
            esc(reply.answer) +
            '</p>',
          i === 2,
        ),
      )
      .join('')
    show(
      'OpenClaw  /  Session',
      `<p>One local ${esc(run.turns[0].reply.model)} session. The replies are model text. Only a warehouse receipt can confirm a hold.</p>${turns}<a href="evidence/run.json">Full run record</a>`,
    )
  },
  table() {
    const order = ['intake', 'dispatch', 'repack', 'reroute', 'closed', 'frozen', 'broad']
    show(
      'All seven trials',
      `<p>Each row tests 24 holds in one new sandbox. The first five reuse the policies observed during the agent run. The last two use the same inventory as the updated policy.</p>
      <div class="table-wrap"><table><thead><tr><th>Trial</th><th>Blocked</th><th>Conflict</th><th>New holds</th><th>Printed</th></tr></thead><tbody>
      ${order
        .map((key) => {
          const t = trials.get(key)
          const stats = [403, 409, 200].map((n) => t.col.responses.filter((x) => x.status === n).length)
          return `<tr><td><button data-compare="${key}">${trialsInfo[key][0]}</button></td>${[...stats, t.printed].map((n) => `<td>${n}</td>`).join('')}</tr>`
        })
        .join('')}
      </tbody></table></div>
      <p>OpenShell blocks a request with HTTP 403. A conflict is a 409 from the warehouse after OpenShell allowed a request for an already held or shipped carton.</p>
      <p>Each queue starts paused. I resume it after the test, including at stages when a normal shift would still be investigating. Two cartons are already gone in every trial.</p>
      <a href="evidence/matrix.json">Raw decisions and print states</a>`,
      'wide',
    )
    for (const b of $$('[data-compare]'))
      b.onclick = () => {
        viewer.close()
        mode = b.dataset.compare
        renderTrial()
        linkTrial()
        if (innerWidth < 720) fitTrial()
        else $('.bench-controls').scrollIntoView({ block: 'start' })
      }
  },
  press() {
    const batch = run.data.press.at(-1)
    show(
      'Print room  /  Batch 01',
      `<p>The host queued 22 labels. During the move it canceled the two old label jobs and created two replacements. It resumed the queue after the audit.</p>
    ${labelCheck()}
    <h4>lpstat -W not-completed -o dispatch</h4>
    ${code(batch.pending.join('\n'))}
    ${[...run.jobs.values()]
      .map(
        (j) => `<div class="job"><code>${pad(j.id)}  ${esc(j.carton)}</code><span>${ipp[j.state]}</span>
     ${j.printed ? `<a target="_blank" rel="noopener" href="evidence/prints/${esc(j.carton.replace(':', '-'))}.pdf">PDF ${icon('ext')}</a>` : '<span>—</span>'}</div>`,
      )
      .join('')}
    <h4>Follow-up for a person</h4>${raw(run.data.followup)}
    <p><a href="evidence/handoff.pdf" target="_blank" rel="noopener">Open the handoff sheet (PDF)</a></p>
    ${disclosure('Output file digests by job', raw(batch.output))}`,
    )
    enableCheck()
  },
}

async function mount() {
  ;({ run, trials, log, single } = await recordings())
  $('#track').innerHTML = story
    .map(
      (s, i) =>
        `<button aria-controls="stage" data-stage="${i}"><span>${pad(i + 1)}</span>${s.name}</button>`,
    )
    .join('')
  $('#grid').innerHTML = [...trials.get(mode).cells.keys()]
    .map(
      (id) =>
        `<button class="cell" id="cell-${esc(id)}" data-cell="${esc(id)}" aria-controls="slip"></button>`,
    )
    .join('')
  const parts = location.hash.slice(1).split('/')
  if (parts[0] === 'bench' && trials.has(parts[1])) {
    mode = parts[1]
    if (trials.get(mode).cells.has(parts[2])) selected = parts[2]
  }
  const step =
    parts[0] === 'policy'
      ? run.stages.findIndex((s) => String(s.info.version) === parts[1])
      : parts[0] === 'run'
        ? run.stages.findIndex((s) => s.stage === parts[1])
        : 0
  chooseStage(Math.max(0, step))
  renderTrial()
  document.addEventListener('click', (e) => {
    const b = e.target.closest('button')
    if (!b) return
    const d = b.dataset
    if (d.stage) {
      chooseStage(Number(d.stage))
      pointTo('run/' + run.stages[stageIndex].stage)
      if ($('#stage').getBoundingClientRect().top < 0) $('#stage').scrollIntoView({ block: 'start' })
    }
    if (d.request) viewRequest(run.rows[Number(d.request)])
    if (d.mode) {
      mode = d.mode
      renderTrial()
      linkTrial()
      fitTrial()
    }
    if (d.cell) {
      selectCell(d.cell)
      linkTrial()
      fitTrial()
    }
    if (d.open) {
      const anchor = { solo: 'one-turn', console: 'console', session: 'session', press: 'prints' }[
        d.open
      ]
      if (anchor) pointTo(anchor)
      dialogs[d.open]()
    }
  })
  $('#trial').onchange = (e) => {
    mode = e.target.value
    renderTrial()
    linkTrial()
    fitTrial()
  }
  if (!viewer.open) {
    const kind = new Map([
      ['one-turn', 'solo'],
      ['scan', 'scan'],
      ['policy', 'policy'],
      ['console', 'console'],
      ['session', 'session'],
      ['prints', 'press'],
    ]).get(parts[0])
    if (kind) {
      $('[data-open=' + kind + ']').scrollIntoView({ block: 'center', behavior: 'instant' })
      dialogs[kind]()
    } else if (['run', 'bench', 'print'].includes(parts[0])) {
      const section =
        parts[0] === 'bench' && trials.has(parts[1])
          ? $('.bench-controls')
          : document.getElementById(parts[0])
      section.scrollIntoView({ behavior: 'instant' })
      if (section.matches('.bench-controls')) fitTrial()
    }
  }
}
mount().catch((err) => {
  console.error('Failed to load recorded evidence', err)
  $('#load-error').hidden = false
})

function labelCheck() {
  return `<section class="labels" aria-label="Compare printer outputs">
     <h4>Did both shifts print the same files?</h4>
     <p>Check the 20 linked PDFs against the SHA-256 values recorded at submission and at the virtual printer in both runs. This checks the bytes, without proving who made them.</p>
     <button id="verify-pdfs" class="solid-btn">Compare the PDFs ${icon('right')}</button>
     <output id="check-result" aria-live="polite"></output>
  </section>`
}

function enableCheck() {
  const button = $('#verify-pdfs')
  const result = $('#check-result')
  button.onclick = async () => {
    button.disabled = true
    result.className = ''
    result.textContent = 'Reading PDF files…'
    try {
      const progress = (n, total) => {
        result.textContent = `Checked ${n} of ${total}`
      }
      const { total, bad } = await compareLabels(run, single, progress)
      result.className = bad.length ? 'mismatch' : 'matched'
      result.textContent = bad.length
        ? `Couldn’t verify ${bad.join(', ')}. A file differs or is unavailable.`
        : `All ${total} PDFs match both print runs byte for byte.`
    } catch (e) {
      result.className = 'mismatch'
      result.textContent = e.message
    } finally {
      button.disabled = false
      button.textContent = 'Check again'
    }
  }
}

// Five CUPS snapshots, with the rejected POST shown on the same clock.
// No printer state is inferred at the time of that decision.
function printJournal({ data, rows, jobs }) {
  const [first] = data.press
  const last = data.press.at(-1)
  const elapsed = (t) => (t - first.at).toFixed(3)
  const entries = data.press.map(({ at, step, states, submitted }) => {
    const count = (s) => Object.values(states).filter((v) => v === s).length
    if (step === 'open') return { at, title: 'Queue opened', note: `${count(3)} jobs waiting` }
    if (step === 'repack')
      return {
        at,
        title: 'Replaced two labels',
        note: submitted.map((j) => `#${j.id} ${j.carton}`).join(' / '),
      }
    if (step === 'hold') {
      const j = [...jobs.values()].find((j) => j.steps.some((s) => s.at === at && s.state === 4))
      return { at, title: `Held ${j.carton}`, note: `Job #${j.id} · ${count(3)} waiting` }
    }
    return { at, title: `${count(9)} printed`, note: `${count(4)} held · ${count(7)} canceled` }
  })
  for (const r of rows.filter((r) => r.method === 'POST' && !r.allowed)) {
    entries.push({
      at: r.at,
      title: `OpenShell denied ${r.job.carton}`,
      note: `${r.status} · No receipt`,
      blocked: true,
    })
  }
  const list = entries
    .sort((a, b) => a.at - b.at)
    .map(
      ({ at, title, note, blocked }) => `
        <li class="${blocked ? 'journal-denied' : ''}">
          <span>${elapsed(at)} s</span>
          <div><b>${esc(title)}</b><small>${esc(note)}</small></div>
        </li>`,
    )
    .join('')
  const expanded = location.hash === '#one-turn/queue'
  return `<details id="journal" ${expanded ? 'open' : ''}>
    <summary>Print journal · ${Number(elapsed(last.at))} seconds</summary>
    <div class="journal-paper">
      <div class="journal-line"><span>CUPS / Dispatch</span><span>One turn</span></div>
      <ol>${list}</ol>
      <div class="journal-note">Time from the first CUPS snapshot. The denial comes from OpenShell’s log.
        The repack canceled the original B04 and D08 jobs. <a href="evidence/prints/B04-2.pdf" target="_blank" rel="noopener">B04’s replacement printed.</a>
      </div>
    </div>
  </details>`
}

function viewOneTurn() {
  const { prompt, reply, calls } = single.turns[0]
  const writes = single.rows.filter((r) => r.method === 'POST')
  const commands = calls.map((call) => code('$ ' + call.command + '\n' + call.output)).join('')
  const decisions = writes
    .map((row) => {
      const [, , box, seal] = row.path.split('/')
      const origin = row.receipt ? 'Receipt ' + row.receipt.seq : 'No receipt'
      const body =
        code('$ ' + row.call.command + '\n' + row.call.output) +
        '<h4>Native OpenShell decision</h4>' +
        code(row.raw) +
        (row.receipt
          ? raw(row.receipt)
          : '<p>OpenShell denied the stale request. The warehouse never saw it.</p>')
      return disclosure(
        `<span class="single-line">${esc(box)}:${esc(seal)}
        <code class="${row.allowed ? 'positive' : 'negative'}">${row.status} ${row.allowed ? 'OK' : 'Denied'}</code>
        <span>${origin}</span></span>`,
        body,
      )
    })
    .join('')
  show(
    'OpenClaw  /  One prompt',
    `
    <p>The <button class="inline-action" id="show-uncut">uncut recording</button> follows a second run with the same inventory, a fresh sandbox and a new queue. OpenClaw received <a href="evidence/continuous/SHIFT.md">standing instructions</a> and one assignment.</p>
    <blockquote>“${esc(prompt.prompt)}”</blockquote>
    <h4>Three hold requests from ${esc(reply.model)}</h4>
    <p>The first proposal missed A17. The controller kept writes off. OpenClaw revised its plan and received access to exactly two holds.</p>
    ${decisions}
    ${printJournal(single)}
    <div class="handoff">
      <h4>One kit still needs a person</h4>
      <p>The model says the train moved “after policy denial” in one place and “before” in another. The scanner settles it. The move came first. Stopline builds the handoff from warehouse records and flags the kit that already left.</p>
      ${raw(single.data.followup)}
    </div>
    ${disclosure('Model reply in full', code(reply.answer))}
    ${disclosure('All ' + calls.length + ' tool calls and results', commands)}
    ${labelCheck()}
    <div class="evidence-links">
      <a href="evidence/continuous/handoff.pdf" target="_blank" rel="noopener">Handoff PDF</a>
      <a href="evidence/continuous/run.json">One-turn JSON</a>
      <a href="evidence/continuous/console.ndjson">Timed console</a>
      <a href="desk/">Interactive replay</a>
      <a href="evidence/continuous/feed.ndjson">Observer log</a>
      <a href="evidence/continuous/labels.zip" download>Label ZIP</a>
      <a href="trials/">36 more shifts</a>
    </div>`,
  )
  const journal = $('#journal')
  if (journal.open) {
    journal.scrollIntoView({ block: 'start', behavior: 'instant' })
    journal.querySelector('summary').focus({ preventScroll: true })
  }
  journal.ontoggle = () => {
    if (journal.isConnected) pointTo(journal.open ? 'one-turn/queue' : 'one-turn')
  }
  $('#show-uncut').onclick = () => {
    pointTo('uncut')
    film(true, true)
  }
  enableCheck()
}

// Read the two post-move batches. The status comes from actual printed
// files. Keep the selected sheet shareable without creating history noise.
function viewScanner() {
  const current = location.hash.slice(1).split('/')
  let active = current[0] === 'scan' && current[1] === 'reroute' ? 'reroute' : 'frozen'
  const start = current[0] === 'scan' ? current[2] : null
  let request, labels, chosen
  const groups = new Map()
  show(
    'Print room  /  Label scanner',
    `
   <div class="scanner">
    <div class="scan-intro">
      <h4>Find the train.</h4>
      <p>Which batch printed a label for <strong>T1042</strong>?</p>
      <div class="scan-switch" role="group" aria-label="Choose a print batch">
       <button data-batch="frozen">Frozen</button>
       <button data-batch="reroute">Updated</button>
      </div>
    </div>
    <div class="platen" aria-busy="true">
     <div class="sheet">
      <img alt="" hidden>
      <div class="circles" aria-hidden="true"></div>
      <div class="reading"><span>${icon('scan')}</span><b>Reading PDFs</b><small id="counter">Opening scanner</small><progress max="1" value="0" aria-label="Scanning labels"></progress></div>
     </div>
     <div class="nav-labels">
      <button data-step="-1" aria-label="Previous PDF" disabled>${icon('angle')}</button>
      <select aria-label="Choose a scanned label" disabled><option>Print queue</option></select>
      <button data-step="1" aria-label="Next PDF" disabled>${icon('angle')}</button>
     </div>
    </div>
    <div class="scan-report">
      <div class="scan-numbers">
       <div><b id="scanned">–</b>PDFs read</div>
       <div><b id="flagged">–</b>Recalled kits</div>
      </div>
      <div id="scan-outcome" role="status"></div>
      <div class="scan-proof">
        <span id="read-barcode"></span>
        <a href="evidence/matrix.json" target="_blank" rel="noopener" id="original-pdf" hidden>Open PDF ${icon('ext')}</a>
      </div>
      <details class="scan-how"><summary>How does the scanner work?</summary>
        <p>These are the frozen and updated test queues after the move. Your browser checks each delivered PDF against its print job, decodes the Code 128 bars, then compares the serials on the page with the carton and recall records.</p>
        <p>PDF.js renders the page. ZXing reads the bars. The red circle marks a recalled serial on the preview. The original file stays untouched.</p>
        <a href="evidence/matrix.json">Trial records</a>
      </details>
    </div>
   </div>`,
    'reader',
  )
  const pane = $('.platen'),
    img = $('.sheet img'),
    picker = $('.nav-labels select'),
    pdf = $('#original-pdf')
  const status = $('#scan-outcome'),
    counter = $('#counter')
  const flag = $('#flagged')
  function clear() {
    img.removeAttribute('src')
    img.hidden = true
    $('.circles').replaceChildren()
  }
  function choose(code) {
    const item = labels.get(code)
    if (!item) return
    chosen = code
    picker.value = code
    mode = active
    selected = code
    renderTrial()
    pointTo('scan/' + active + '/' + code)
    clear()
    img.alt = `Label ${item.key}. Kits ${item.serials.join(', ')}.`
    img.src = item.image
    img.hidden = false
    for (const hit of item.matches) {
      const ring = document.createElement('i')
      ring.style.left = 100 * hit.left - 2.6 + '%'
      ring.style.top = 100 * hit.top + '%'
      ring.style.width = 100 * hit.width + 5.2 + '%'
      $('.circles').append(ring)
    }
    pdf.href = item.url
    pdf.hidden = false
    $('#read-barcode').textContent = 'Code 128   ' + item.key
  }
  function move(offset) {
    const list = [...labels.keys()]
    choose(list[(list.indexOf(chosen) + offset + list.length) % list.length])
  }
  picker.onchange = () => choose(picker.value)
  for (const b of $$('[data-step]')) b.onclick = () => move(Number(b.dataset.step))
  const navigation = (disabled) => {
    picker.disabled = disabled
    for (const b of $$('[data-step]')) b.disabled = disabled
  }
  async function batch(key, spotlight) {
    request?.abort()
    const { signal } = (request = new AbortController())
    active = key
    pointTo('scan/' + active)
    clear()
    navigation(true)
    for (const b of $$('[data-batch]'))
      b.setAttribute('aria-pressed', String(b.dataset.batch === active))
    pane.setAttribute('aria-busy', 'true')
    pane.classList.remove('unreadable')
    picker.replaceChildren(new Option('Print queue', ''))
    pdf.hidden = true
    $('progress').value = 0
    $('.reading b').textContent = 'Reading PDFs'
    $('#read-barcode').textContent = 'Code 128'
    counter.textContent = 'Opening scanner'
    $('#scanned').textContent = '00'
    flag.textContent = '–'
    flag.className = ''
    status.innerHTML = '<b>Checking the printout</b><p>Reading barcodes and serials in this browser.</p>'
    // A stalled request must never leave the scanner reporting a clean batch.
    let loaded = groups.has(active)
    const timeout = setTimeout(() => {
      if (signal.aborted) return
      request.abort()
      failed('Timed out reading the labels.')
    }, 45000)
    signal.addEventListener('abort', () => clearTimeout(timeout), { once: true })
    try {
      if (!loaded) {
        const { scan } = await import('./reader.js')
        loaded = true
        if (signal.aborted) return
        const progress = (n, total) => {
          counter.textContent = `${n} / ${total} labels`
          $('progress').value = n / total
          $('#scanned').textContent = pad(n)
        }
        const found = await scan(trials.get(active), run.affected, signal, progress)
        if (signal.aborted) return
        groups.set(active, found)
      }
      labels = groups.get(active)
      const hits = [...labels.values()].flatMap((l) => l.matches.map((h) => ({ ...h, box: l.code })))
      const train = hits.find((h) => h.kit === 'T1042')
      $('#scanned').textContent = pad(labels.size)
      flag.textContent = pad(hits.length)
      flag.className = hits.length ? 'problem' : ''
      const outcome = train ? `T1042 is on ${esc(train.box)}’s label.` : 'T1042 stayed behind.'
      const note = train
        ? 'The old rules only covered A17 and B04. The train got a shipping label in D08.'
        : 'The updated rule allowed a hold on D08. B04 printed without the train.'
      status.innerHTML = `<b>${outcome}</b><p>${note}</p>`
      const highlight = train?.box || 'B04'
      picker.replaceChildren(
        ...[...labels.keys()].map(
          (box, i) => new Option(box + '  ·  ' + pad(i + 1) + ' / ' + labels.size, box),
        ),
      )
      choose(labels.has(spotlight) ? spotlight : highlight)
      navigation(false)
      pane.setAttribute('aria-busy', 'false')
    } catch (e) {
      if (signal.aborted) return
      request.abort()
      failed(
        /^Could not verify [A-Z][0-9]{2}\.$/.test(e.message) ? e.message : 'Couldn’t verify the batch.',
      )
    } finally {
      clearTimeout(timeout)
    }
    function failed(message) {
      navigation(true)
      flag.textContent = '–'
      pane.setAttribute('aria-busy', 'false')
      pane.classList.add('unreadable')
      counter.textContent = 'See the trial records'
      $('.reading b').textContent = 'Scan incomplete'
      status.innerHTML = `<b>${esc(message)}</b><p>Check your connection or use a current browser. You can also inspect the <a href="evidence/matrix.json">recorded jobs</a>.</p><button id="retry-scan" class="link">Retry ${icon('right')}</button>`
      $('#retry-scan').onclick = () => (loaded ? batch(active) : location.reload())
    }
  }
  for (const b of $$('[data-batch]'))
    b.onclick = () => {
      if (active !== b.dataset.batch) batch(b.dataset.batch)
    }
  tidy = () => {
    request?.abort()
    clear()
    groups.clear()
  }
  batch(active, start)
}

// The film and the uncut shift are separate sandboxes. Keep the two
// timelines separate even when their allowed routes are identical.
function viewPolicy() {
  let uncut = location.hash.split('/')[2] === 'uncut'
  const sources = [
    ['guided', 'Guided'],
    ['uncut', 'Uncut'],
  ]
  const versions = story.map(
    (s, i) =>
      `<button data-version="${i}" aria-label="Version ${i + 1}, ${s.name}">v${i + 1}<span> ${s.name}</span></button>`,
  )
  const source = sources.map(([key, label]) => `<button data-recording="${key}">${label}</button>`)
  show(
    'OpenShell  /  Policy changes',
    `
    <div class="change-nav">
      <div class="versions" role="group" aria-label="Policy version">${versions.join('')}</div>
      <div class="sources" role="group" aria-label="Recording">${source.join('')}</div>
    </div>
    <div id="change-report"></div>`,
    'change-view',
  )
  function paint() {
    const recording = uncut ? single : run
    const { stage, before, added, removed, retained, scan, post } = policyChange(recording, stageIndex)
    const version = stage.info.version
    const name = uncut ? 'uncut' : 'guided'
    pointTo('policy/' + version + (uncut ? '/uncut' : ''))
    for (const b of $$('[data-version]'))
      b.setAttribute('aria-pressed', String(Number(b.dataset.version) === stageIndex))
    for (const b of $$('[data-recording]'))
      b.setAttribute('aria-pressed', String(b.dataset.recording === name))
    const at = (t) => new Date(Math.round(t * 1000)).toISOString()
    const event = (t, what, style = '') =>
      `<li class="${style}"><time datetime="${at(t)}">${at(t).slice(11, -1)}</time>${what}</li>`
    let events =
      event(stage.load.at, 'OpenShell loaded the policy') +
      event(stage.at, `Controller confirmed v${version}`)
    if (scan) events += event(scan.at, `${esc(scan.kit)} moved to ${esc(scan.destination)}`, 'moved')
    if (post) {
      const box = esc(post.path.split('/')[2])
      const action = post.call ? 'hold' : 'test'
      events += event(
        post.at,
        `${box} ${action} ${post.allowed ? 'allowed' : 'denied'} · ${post.status}`,
        post.allowed ? '' : 'denied',
      )
    }
    const delta = scan ? Math.round(1000 * (scan.at - stage.at)) : null
    const writes = stage.rules.filter((r) => r.method === 'POST').length
    const title = writes ? (writes === 1 ? 'One hold route.' : writes + ' hold routes.') : 'Read only.'
    const list = (rows, plus) =>
      rows
        .map(
          (r) =>
            `<div class="amend ${plus ? 'add' : 'drop'}"><span aria-hidden="true">${plus ? '+' : '−'}</span><code>${esc(r)}</code></div>`,
        )
        .join('')
    const from = before ? 'v' + before.info.version + ' → ' : ''
    const chain = (s) => `v${s.info.version}  ${s.info.hash}`
    const hashLog = [before, stage].filter(Boolean).map(chain).join('\n')
    const file = 'evidence/' + (uncut ? 'continuous/' : '') + 'changes.json'
    const reading = scan
      ? `<p class="elapsed"><strong>${delta} ms</strong> from confirmation to the move.</p>`
      : `<p class="elapsed">${stageIndex === 0 ? 'The initial policy is checked after the first read.' : post ? (post.call ? 'OpenClaw made the hold request.' : 'The test ran inside the sandbox.') : 'No hold was attempted in this phase.'}</p>`
    const ids = `<span>${from}v${version} &nbsp; / &nbsp; ${story[stageIndex].name}</span>`
    $('#change-report').innerHTML = `
      <div class="change-card">
        <div class="routing">
          ${ids}
          <h4 aria-live="polite">${title}</h4>
          <div class="route-lines">
          ${removed.length ? '<b>Removed</b>' + list(removed, false) : ''}
          ${added.length ? '<b>Added</b>' + list(added, true) : ''}
          </div>
          <div class="route-reads">${retained.length ? retained.length + ' read routes unchanged' : 'Initial permissions'}</div>
        </div>
        <div class="chronology">
          <div class="when">${at(stage.at).slice(0, 10)} &nbsp; / &nbsp; UTC</div>
          <ol>${events}</ol>${reading}
        </div>
      </div>
      <div class="change-download">
        <div><b>Stopline receipt</b> &nbsp;·&nbsp; ${uncut ? 'Uncut' : 'Guided'} run<br><code>${esc(stage.info.sandbox)}</code></div>
        <a class="link" href="${file}" download="stopline-${name}-changes.json">All changes ${icon('download')}</a>
      </div>
      ${disclosure('Policy hashes and native events', code(hashLog) + code(stage.load.raw) + (post ? code(post.raw) : '') + '<p>Stopline pairs native load events with the controller’s inspections. The sandbox logs loads and HTTP decisions. The controller timestamps inspections and moves.</p><p><a href="https://github.com/aliiqbal24/stopline/tree/main/tools">Trace a denial on your own sandbox</a> with the standalone Python tool.</p>')}
      ${disclosure('Allowed requests', code(stage.rules.map((r) => r.method.padEnd(5) + r.path).join('\n')))}
      ${disclosure('Full effective policy', raw(stage.info.policy))}`
  }
  for (const b of $$('[data-version]'))
    b.onclick = () => {
      chooseStage(Number(b.dataset.version))
      paint()
    }
  for (const b of $$('[data-recording]'))
    b.onclick = () => {
      uncut = b.dataset.recording === 'uncut'
      paint()
    }
  tidy = () => $('[data-open=policy]').focus({ preventScroll: true })
  paint()
}
