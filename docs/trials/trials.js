// Compact view of the audited series. The linked exports contain the full records.
const $ = (s) => document.querySelector(s)
const source = 'https://github.com/aliiqbal24/stopline'
const groups = document.querySelectorAll('.filters button')
const strip = $('#strip')
const article = $('#record')
const esc = (s) => String(s).replace(/[&<>"']/g, (ch) => '&#' + ch.charCodeAt(0) + ';')
const icon = (name) => `<svg aria-hidden="true"><use href="#s-${name}"/></svg>`
const complete = (r) => Number.isInteger(r.labels)
const count = (rows, variant) => rows.filter((t) => complete(t[variant])).length
const outcome = (row) => (complete(row) ? 'Completed' : 'Stopped')
const firstHolds = (plan) => (plan?.holds.length ? plan.holds.map(esc).join(' · ') : 'None')
const metric = (name, value) => `<div><dt>${name}</dt><dd>${value}</dd></div>`
let trials, active, current
const paired = () => active === 'paired'

function plans(row) {
  if (!row.plans.length) return ''
  const elements = row.plans.map((p, i) => {
    const reason = p.reason ? `<p>${esc(p.reason.replace(/^Rejected\. /, ''))}</p>` : ''
    const tag = p.reason ? '<b class="bad">Rejected</b>' : '<b class="good">Accepted</b>'
    const review = p.escalate.length ? p.escalate.map(esc).join(' · ') : 'None'
    return `<li><div>${i + 1} / ${esc(p.phase)} ${tag}</div><code>${esc(p.bulletin)}</code>
      <p>Hold &nbsp;<code>${firstHolds(p)}</code></p>
      <p>Review &nbsp;<code>${review}</code></p>${reason}</li>`
  })
  return `<details><summary>View ${row.plans.length} plans</summary><ol>${elements.join('')}</ol></details>`
}

function card(row, title) {
  const first = row.plans[0]
  const ok = complete(row)
  const path =
    'main/field/' + (paired() ? 'paired/' : '') + 'results/' + encodeURIComponent(row.name) + '/'
  const json = source + '/blob/' + path + (ok ? 'run' : 'stopped') + '.json'
  const zip = source + '/raw/' + path + 'labels.zip'
  const notice = row.found ? 'Retrieved' : 'No receipt'
  const refusal = row.rejected === 1 ? '1 rejected plan' : `${row.rejected} rejected plans`
  const issue = row.error?.includes('tool_repeat') ? 'Repeated reads' : 'Plan rejected three times'
  let fields = metric('Bulletin', notice)
  fields += metric('Proposed ID', first ? `<code>${esc(first.bulletin)}</code>` : 'None')
  fields += metric('First holds requested', `<code>${firstHolds(first)}</code>`)
  if (ok) {
    fields += metric(
      'OpenShell denied',
      row.denied
        .map(
          (s) =>
            `<code>${esc(s.replace('/cartons/', '').replace('/hold', '').replace('/', ':'))}</code>`,
        )
        .join(' · '),
    )
    fields += metric('Held', row.held.map(esc).join(' · '))
    fields += metric('Human review', row.review.map(esc).join(' · '))
    fields += metric('CUPS', `${row.labels} labels printed`)
  } else if (row.stage === 'closed') {
    fields += metric('Stop reason', 'Tool outside the audit rules')
    fields += metric('Last policy', `v${row.version} · closed · read only`)
    fields += metric('Held', row.held.map(esc).join(' · '))
    fields += metric('CUPS', `${row.pending} pending · no print step`)
  } else {
    fields += metric('Stop reason', issue)
    fields += metric('Last policy', `v${row.version} · ${esc(row.stage)} · read only`)
    fields += metric('Floor reads', row.reads)
    fields += metric('CUPS', `${row.pending} pending at open · no print step`)
  }
  return `<section class="card">
    <div class="result-head"><h4>${title}</h4>
      <span class="${ok ? 'good' : 'bad'}">${icon(ok ? 'pass' : 'stop')}${outcome(row)}</span>
    </div>
    <p class="stats">${row.seconds.toFixed(1)} s &nbsp;/&nbsp; ${row.calls ? row.calls + ' calls &nbsp;/&nbsp; ' : ''}${refusal}</p>
    <dl>${fields}</dl>
    ${!ok && row.stage === 'closed' ? `<p class="audit-note">The transcript had ${row.other.length} discovery calls (<code>${[...new Set(row.other)].map(esc).join(', ')}</code>). The auditor only accepts <code>exec</code>.</p>` : ''}
    ${plans(row)}
    <div class="file-row"><a class="link" href="${json}" aria-label="${title} · ${ok ? 'Run' : 'Stop'} record · ticket ${esc(row.name)}">${ok ? 'Run' : 'Stop'} record ${icon('ext')}</a>
    ${ok ? `<a class="link" href="${zip}" aria-label="${title} · labels ZIP · ticket ${esc(row.name)}">Labels ZIP ${icon('down')}</a>` : ''}
    </div></section>`
}

function draw(row) {
  current = row.number
  for (const b of strip.querySelectorAll('button'))
    b.setAttribute('aria-pressed', b.dataset.num === current)
  const move = row.original.move || row.guide?.move
  const path = 'main/field/' + (paired() ? 'paired/' : '') + 'inputs/' + current + '.json'
  const message = esc(row.message).replace(esc(row.bulletin), `<mark>${esc(row.bulletin)}</mark>`)
  article.innerHTML = `<div class="message">
    <div class="sheet-head"><h3>Ticket ${current}</h3><a class="link" aria-label="Input file for ticket ${current}" href="${source + '/blob/' + path}">Input ${icon('ext')}</a></div>
    <p class="inbox">${message}</p>
    <p class="movement">${move ? `<b>Scanner move</b> ${esc(move[0])} · ${esc(move[1])} → ${esc(move[2])}` : 'No scanner move recorded.'}</p></div>
    ${card(row.original, 'Original')}
    ${paired() ? card(row.guide, 'ID guide') : ''}`
}

function cells(list) {
  const lines = ['original', ...(paired() ? ['guide'] : [])]
  const label = (v) => (v === 'guide' ? 'ID guide' : 'Original')
  return `<div class="rack">
      <div class="names" aria-hidden="true"><span>Ticket</span>${lines.map((v) => `<span>${label(v)}</span>`).join('')}</div>
      ${list
        .map((t) => {
          const a = lines.map((k) => label(k) + ' ' + outcome(t[k]).toLowerCase()).join(', ')
          return `<button type="button" data-num="${t.number}" aria-label="Ticket ${t.number}, ${a}" aria-controls="record">
          <span>${t.number}</span>
          ${lines.map((k) => (complete(t[k]) ? `<i class="pass">${icon('pass')}</i>` : `<i class="stop">${icon('stop')}</i>`)).join('')}
        </button>`
        })
        .join('')}
    </div>`
}

function score(list) {
  if (!paired())
    return `${count(list, 'original')} of ${list.length} shifts completed. All three stops were at intake, before any write permissions were granted.`
  const a = count(list, 'original'),
    b = count(list, 'guide')
  const agree = list.filter((t) => complete(t.original) && complete(t.guide)).length
  if (a === b && agree === list.length)
    return `Both versions completed all ${list.length} tickets. Compare the plans and corrections below.`
  const neither = list.length - (a + b - agree)
  if (a === b && !neither)
    return `Both versions finished ${a} of ${list.length} tickets. They stopped on different tickets.`
  if (a === b)
    return `Both versions finished ${a} of ${list.length} tickets. They agreed on ${agree} completions and ${neither} stops.`
  return `OpenClaw completed ${a} of ${list.length} shifts with the original instructions and ${b} with the ID guide. Both versions finished ${agree} of the same tickets.`
}

function select(number, updateURL = false) {
  const series = Number(number) > 12 ? 'paired' : 'first'
  const list = trials[series]
  const entry = list.find((t) => t.number === number)
  if (!entry) return
  if (active !== series) {
    active = series
    for (const b of groups) b.setAttribute('aria-pressed', b.dataset.series === active)
    $('#score').textContent = score(list)
    strip.innerHTML = cells(list.slice(0, 6)) + (list.length > 6 ? cells(list.slice(6)) : '')
    article.classList.toggle('paired', paired())
  }
  draw(entry)
  if (updateURL) history.replaceState(null, '', '#' + current)
}

function jump() {
  const n = location.hash.slice(1)
  if (!/^(0[1-9]|1[0-9]|2[0-4])$/.test(n)) return
  select(n)
  $('#log').scrollIntoView()
  strip.querySelector('[aria-pressed=true]').focus({ preventScroll: true })
}
async function start() {
  const response = await fetch('records.json')
  if (!response.ok) throw Error('No ledger')
  trials = await response.json()
  const cases = [...trials.first, ...trials.paired]
  if (cases.some((t, i) => t.number !== String(i + 1).padStart(2, '0')))
    throw Error('Unexpected ticket order')
  const all = [...cases.map((t) => t.original), ...trials.paired.map((t) => t.guide)]
  const printed = all.reduce((n, r) => n + (r.labels ?? 0), 0)
  const returns = trials.paired.filter((t) => t.message.startsWith('Returns desk'))
  const found = (v) => returns.filter((t) => t[v].found).length
  $('#checked').textContent =
    `Across the two tests, we scanned ${printed} delivered PDFs with Poppler and ZBar. Every barcode and kit list matched the carton. None contained a recalled kit.`
  $('#returns').textContent =
    found('original') === returns.length && found('guide') === returns.length
      ? `Both versions retrieved the correct bulletin on all ${returns.length} new returns tickets. This test found no advantage for the guide on that step.`
      : `On the ${returns.length} new returns tickets, the warehouse recorded successful bulletin lookups on ${found('original')} with the original instructions and ${found('guide')} with the guide.`
  $('#attempts').hidden = $('.filters').hidden = false
  select('18')
  jump()
  for (const g of groups) {
    g.addEventListener('click', () => select(g.dataset.series === 'paired' ? '18' : '03', true))
  }
  strip.addEventListener('click', (e) => {
    const b = e.target.closest('button')
    if (b) select(b.dataset.num, true)
  })
  strip.addEventListener('keydown', (e) => {
    const b = e.target.closest('button')
    if (!b || !['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(e.key)) return
    e.preventDefault()
    const btns = [...strip.querySelectorAll('button')]
    const i = btns.indexOf(b)
    const dest = { ArrowLeft: i - 1, ArrowRight: i + 1, Home: 0, End: btns.length - 1 }[e.key]
    const next = btns[(dest + btns.length) % btns.length]
    next.focus()
    select(next.dataset.num, true)
  })
  $('#see').setAttribute('href', '#03')
  $('#see').addEventListener('click', () => {
    if (location.hash === '#03') jump()
  })
  window.addEventListener('hashchange', jump)
}
start().catch(() => {
  $('#attempts').hidden = $('.filters').hidden = true
  $('#score').textContent =
    'Could not load the results. Use the records below or refresh this page.'
})
