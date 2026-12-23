import { gradient, preview, paint, sample } from './preview.js'

const $ = (s) => document.querySelector(s)
const esc = (v) => String(v ?? '').replace(/[<>"'&]/g, (c) => '&#' + c.charCodeAt(0) + ';')
const icon = (name, size = 19) =>
  `<svg width="${size}" height="${size}" class="icon" aria-hidden="true"><use href="/icons.svg#${name}"/></svg>`
const button = (id, label, symbol, cls = '') =>
  `<button type="button" class="${cls}" id="${id}">${symbol ? icon(symbol, 18) : ''}${label}</button>`
const option = (v, label, selected) =>
  `<option value="${esc(v)}" ${selected ? 'selected' : ''}>${esc(label)}</option>`
const kinds = { Sunrise: 'sunrise', Sunset: 'sunset', 'Night light': 'moon', Custom: 'palette' }
const days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
const tabs = { routines: 'clock-3', devices: 'layout-grid', history: 'history' }
let state,
  draft,
  selected = 1,
  tab = 'routines',
  dirty = false,
  t = 54,
  animation,
  toastTimer,
  phoneEditor = false
const dialog = $('dialog')
const mobile = () => window.matchMedia('(max-width: 800px)').matches
const saved = () => state.routines.find((r) => r.id === selected)
const device = () => state.devices.find((d) => d.id === draft?.device) || state.devices[0]
const fmt = (seconds) =>
  new Date(seconds * 1000).toLocaleString('en-GB', {
    timeZone: state.zone,
    dateStyle: 'medium',
    timeStyle: 'short',
  })
const leaving = () => !dirty || confirm('Discard unsaved changes?')
const clone = (v) => JSON.parse(JSON.stringify(v))
const payload = (r) => Object.fromEntries(Object.entries(r).filter(([k]) => k !== 'id'))
function toast(text) {
  const target = dialog.open ? $('#notice') : $('#toast')
  target.textContent = text
  if (dialog.open) return
  clearTimeout(toastTimer)
  target.classList.add('show')
  toastTimer = setTimeout(() => target.classList.remove('show'), 4000)
}
async function api(path, method = 'GET', data) {
  const res = await fetch('/api/' + path, {
    method,
    headers: { 'Content-Type': 'application/json', 'X-Daybreak': '1' },
    body: JSON.stringify(data),
  })
  if (!res.ok) {
    const detail = (await res.json().catch(() => ({}))).detail
    throw new Error(
      Array.isArray(detail)
        ? detail.map((e) => e.loc.at(-1) + ' · ' + e.msg).join(' ')
        : detail || 'Unable to complete that action.',
    )
  }
  return res.json()
}
window.addEventListener('unhandledrejection', (event) => {
  toast(event.reason.message)
  event.preventDefault()
})
window.addEventListener('beforeunload', (event) => {
  if (dirty) {
    event.preventDefault()
    event.returnValue = true
  }
})
const getState = async () => {
  state = await api('state')
}
function modal(title, body) {
  dialog.innerHTML = `<div class="row"><h2 id="modalHeading">${esc(title)}</h2>${button('close', '', 'x', 'plain square')}</div>${body}<div role="alert" id="notice"></div>`
  $('#close').ariaLabel = 'Close'
  $('#close').onclick = () => dialog.close()
  dialog.showModal()
}
function badge(r) {
  return `<span class="badge ${kinds[r.kind]}">${icon(kinds[r.kind], 24)}</span>`
}
function expired(r) {
  const localTime = new Date()
    .toLocaleString('sv-SE', { timeZone: state.zone })
    .replace(' ', 'T')
    .slice(0, 16)
  return r.once + 'T' + r.finish <= localTime
}
function repeats(r) {
  if (r.once)
    return new Date(r.once + 'T12:00').toLocaleDateString('en-GB', {
      day: 'numeric',
      month: 'short',
      year: 'numeric',
    })
  return (
    { '0123456': 'Every day', '01234': 'Weekdays', 56: 'Weekends' }[r.days.join('')] ||
    r.days.map((d) => days[d].slice(0, 3)).join(', ')
  )
}
function header() {
  $('nav').innerHTML = Object.entries(tabs)
    .map(
      ([name, symbol]) =>
        `<a href="#${name}" class="${tab === name ? 'active' : ''}">${icon(symbol)}${name[0].toUpperCase() + name.slice(1)}</a>`,
    )
    .join('')
  $('#device').innerHTML =
    `<i class="dot ${device().connected ? '' : 'offline'}"></i><span>${esc(device().name)}</span>${icon('chevron-down', 16)}`
  $('#device').onclick = () => openControls(device())
  $('#settings').innerHTML = icon('settings', 21)
  $('#settings').onclick = settings
  if (tab === 'routines')
    document.querySelectorAll('a[href="#routines"]').forEach(
      (link) =>
        (link.onclick = (e) => {
          if (mobile() && phoneEditor) {
            e.preventDefault()
            if (leaving()) {
              reset()
              view()
              window.scrollTo(0, 0)
            }
          }
        }),
    )
  else $('.brand').onclick = null
  $('#banner').innerHTML = state.paused
    ? `<div class="alert">Paused until ${fmt(state.paused)} ${button('resume', 'Resume', 'play')}</div>`
    : ''
  if (state.paused) $('#resume').onclick = () => changeSettings({ pause_minutes: 0 })
}
function list() {
  const count = state.routines.filter((r) => r.enabled).length
  $('#list').innerHTML =
    `<div class="row listTitle"><div><h1>Routines</h1><p>${count} active <span class="separator">·</span> ${state.routines.length} total</p></div>
 ${button('add', 'New', 'plus', 'dark')}</div>
 ${
   state.routines
     .map(
       (
         r,
       ) => `<article class="card ${selected === r.id ? 'selected' : ''} ${r.enabled ? '' : 'disabled'}">
 <button class="choose" data-id="${r.id}" aria-label="Edit ${esc(r.name)}" aria-pressed="${selected === r.id}">
 <span class="summary">${badge(r)}<span><b>${esc(r.name)}</b><small>${r.skip ? 'Skipping next · ' : ''}${repeats(r)}</small></span></span>
 <span class="row stats"><strong>${r.finish}</strong><span>${icon('timer', 16)}${r.duration} min<span class="divider"></span>${icon('sun', 17)}${r.maximum}%</span></span>
 <span class="strip" style="background:${gradient(r)}"></span>
 </button><button role="switch" aria-label="Enable ${esc(r.name)}" aria-checked="${r.enabled}" data-toggle="${r.id}"></button></article>`,
     )
     .join('') || '<p class="empty">Create a routine to get started.</p>'
 }
 ${button('pauseAll', state.paused ? 'Resume all routines' : 'Pause all routines', state.paused ? 'circle-play' : 'circle-pause', 'plain pauseAll')}`
  $('#add').onclick = () => {
    if (leaving()) edit(null, { ...clone(state.presets[0]), name: '', device: device().id })
  }
  $('#pauseAll').onclick = () => (state.paused ? changeSettings({ pause_minutes: 0 }) : pause())
  document.querySelectorAll('[data-id]').forEach(
    (el) =>
      (el.onclick = () => {
        if (+el.dataset.id === selected && draft) {
          phoneEditor = true
          view()
          return
        }
        if (leaving()) edit(+el.dataset.id)
      }),
  )
  document.querySelectorAll('[data-toggle]').forEach(
    (el) =>
      (el.onclick = async () => {
        const id = +el.dataset.toggle
        const enabled = el.ariaChecked !== 'true'
        const routine = state.routines.find((r) => r.id === id)
        if (enabled && routine.once && expired(routine))
          return toast('Edit the date and finish time before enabling this routine.')
        await api('routines/' + id, 'PATCH', { enabled })
        if (id === selected) draft.enabled = enabled
        await getState()
        list()
      }),
  )
}
function stop() {
  cancelAnimationFrame(animation)
  animation = null
  if ($('#play')) {
    $('#play').innerHTML = icon('play', 17)
    $('#play').ariaLabel = 'Play preview'
  }
}
function play() {
  if (animation) return stop()
  if (t >= 100) t = 0
  const start = performance.now() - t * 100
  $('#play').innerHTML = icon('pause', 17)
  $('#play').ariaLabel = 'Pause preview'
  const tick = (now) => {
    t = Math.min(100, Math.max(0, (now - start) / 100))
    paint(draft, t)
    if (t < 100) animation = requestAnimationFrame(tick)
    else stop()
  }
  animation = requestAnimationFrame(tick)
}
function edit(id, data) {
  selected = id
  draft = clone(data || saved())
  dirty = !!data
  t = 54
  phoneEditor = true
  view()
  if (mobile()) window.scrollTo(0, 0)
  if (data) $('#name').focus({ preventScroll: true })
}
function reset() {
  if (!saved()) selected = state.routines[0]?.id
  draft = saved() ? clone(saved()) : null
  dirty = false
  phoneEditor = false
  t = 54
}
function view() {
  stop()
  header()
  if (tab === 'devices') return devices()
  if (tab === 'history') return history()
  $('#page').innerHTML =
    `<div class="layout ${phoneEditor ? 'editing' : ''}"><aside id="list"></aside><section id="editor" class="surface"></section></div>`
  list()
  if (draft) editor()
  else $('#editor').innerHTML = '<div class="empty">Select New to set up a lighting routine.</div>'
}
function field(name, id, type, value, extra = '') {
  return `<label>${name}<input id="${id}" type="${type}" value="${esc(value)}" ${extra} required></label>`
}
function select(name, id, options, symbol) {
  return `<label>${name}<span class="select ${symbol ? 'leading' : ''}">${symbol ? icon(symbol, 18) : ''}<select id="${id}">${options}</select>${icon('chevron-down', 17)}</span></label>`
}
function levelSlider(name, id, value) {
  return `<label class="slider"><span class="row">${name}<output id="${id}Value">${value}%</output></span>
 <input id="${id}" type="range" min="1" max="100" value="${value}" style="--pct:${value}%"></label>`
}
function editor() {
  const r = draft
  $('#editor').innerHTML = `<button id="back" class="plain">${icon('chevron-left')}Routines</button>
 <div class="row editorTitle"><h2>${r.id ? esc(r.name) : 'New routine'}</h2>
 ${r.id ? `<div class="actions">${button('duplicate', 'Duplicate', 'copy')}${button('more', '', 'ellipsis', 'square')}</div>` : ''}</div>
 ${preview(icon)}
 <form id="routine">
 <div class="grid">${field('Routine name', 'name', 'text', r.name, 'maxlength="60" placeholder="Name your routine"')}
 ${select(
   'Transition type',
   'kind',
   Object.keys(kinds)
     .map((k) => option(k, k, r.kind === k))
     .join(''),
   kinds[r.kind],
 )}
 ${field('Finish time', 'finish', 'time', r.finish)}
 <label>Duration<span class="minutes" style="--digits:${String(r.duration).length}"><input type="number" id="duration" value="${r.duration}" min="1" max="720" required><span>min</span>${icon('timer', 18)}</span></label>
 </div>
 ${levelSlider('Maximum brightness', 'maximum', r.maximum)}
 <div class="row repeatTitle"><span>${r.once ? 'Date' : 'Repeat on'}</span><span class="select"><select id="repeat" aria-label="Schedule type">${option('weekly', 'Weekly', !r.once)}${option('once', 'Once', r.once)}</select>${icon('chevron-down', 15)}</span></div>
 <div id="repeatFields"></div>
 ${state.devices.length > 1 ? select('Device', 'target', state.devices.map((d) => option(d.id, d.name, d.id === r.device)).join(''), 'lightbulb') : ''}
 <div class="footer">${button('transition', 'Edit transition', 'sliders-horizontal', 'plain')}${button('cancel', 'Cancel')}<button class="dark" type="submit">Save routine</button></div>
 </form>`
  paint(r, t)
  $('#back').onclick = () => {
    if (leaving()) {
      reset()
      view()
    }
  }
  $('#play').onclick = play
  $('#scrub').oninput = (e) => {
    stop()
    t = +e.target.value
    paint(r, t)
  }
  if (r.id) {
    $('#more').ariaLabel = 'More actions'
    $('#more').onclick = actions
    $('#duplicate').ariaLabel = 'Duplicate routine'
    $('#duplicate').onclick = () =>
      edit(null, {
        ...payload(clone(r)),
        name: r.name.slice(0, 53) + ' copy',
        enabled: false,
        skip: false,
      })
  }
  $('#routine').oninput = () => (dirty = true)
  for (const key of ['name', 'finish', 'duration', 'maximum'])
    $('#' + key).oninput = (e) => {
      const value = e.target.value
      r[key] = ['duration', 'maximum'].includes(key) ? Number(value) : value
      if (key === 'maximum') updateSlider(e.target)
      if (key === 'duration') e.target.parentElement.style.setProperty('--digits', value.length || 1)
      paint(r, t)
    }
  $('#kind').onchange = (e) => {
    r.kind = e.target.value
    const preset = state.presets.find((p) => p.kind === r.kind)
    if (preset) r.frames = clone(preset.frames)
    e.target.previousElementSibling.outerHTML = icon(kinds[r.kind], 18)
    paint(r, t)
    if (!preset) transition()
  }
  if ($('#target'))
    $('#target').onchange = (e) => {
      r.device = +e.target.value
      header()
    }
  $('#repeat').onchange = (e) => {
    r.once =
      e.target.value === 'once' ? new Date().toLocaleDateString('sv-SE', { timeZone: state.zone }) : null
    r.days = r.once ? [] : [0, 1, 2, 3, 4, 5, 6]
    schedule()
  }
  schedule()
  $('#transition').onclick = () => transition()
  $('#cancel').onclick = () => {
    reset()
    view()
  }
  $('#routine').onsubmit = async (e) => {
    e.preventDefault()
    if (!r.days.length && !r.once) return toast('Select at least one weekday.')
    if (r.once && expired(r)) return toast('Choose a future finish time.')
    const submit = e.target.querySelector('[type=submit]')
    submit.disabled = true
    try {
      const result = await api('routines' + (r.id ? '/' + r.id : ''), r.id ? 'PUT' : 'POST', payload(r))
      await getState()
      selected = result.id
      reset()
      view()
      toast(
        r.id ? 'Routine saved' : r.enabled ? 'Routine created' : 'Copy saved · Switch it on when ready',
      )
    } finally {
      submit.disabled = false
    }
  }
}
function updateSlider(el) {
  el.style.setProperty('--pct', el.value + '%')
  $('#' + el.id + 'Value').textContent = el.value + '%'
}
function schedule() {
  $('.repeatTitle span').textContent = draft.once ? 'Date' : 'Repeat on'
  if (draft.once) {
    $('#repeatFields').innerHTML =
      `<input id="date" type="date" aria-label="Date" value="${esc(draft.once)}" required>`
    $('#date').oninput = (e) => (draft.once = e.target.value)
  } else {
    $('#repeatFields').innerHTML =
      `<div class="days">${days.map((day, i) => `<button type="button" aria-pressed="${draft.days.includes(i)}" aria-label="${day}">${day.slice(0, 3)}</button>`).join('')}</div>`
    document.querySelectorAll('.days button').forEach(
      (el, i) =>
        (el.onclick = () => {
          const set = new Set(draft.days)
          if (set.has(i)) set.delete(i)
          else set.add(i)
          draft.days = [...set].sort()
          el.ariaPressed = String(set.has(i))
          dirty = true
        }),
    )
  }
}
function actions() {
  modal(
    draft.name,
    `<div class="menu">${button('skip', draft.skip ? 'Undo skip' : 'Skip next occurrence', 'skip-forward')}${button('remove', 'Delete routine', 'trash-2', 'danger')}</div>`,
  )
  $('#skip').onclick = async () => {
    const skip = !draft.skip
    await api('routines/' + draft.id, 'PATCH', { skip })
    draft.skip = skip
    await getState()
    list()
    dialog.close()
    toast(skip ? 'Next occurrence will be skipped' : 'Skip cancelled')
  }
  $('#remove').onclick = async () => {
    if (!confirm('Delete “' + draft.name + '” and its schedule?')) return
    await api('routines/' + draft.id, 'DELETE')
    dialog.close()
    await getState()
    reset()
    view()
    toast('Routine deleted')
  }
}
function transition() {
  stop()
  const temp = clone(draft)
  let index = 0
  modal(
    'Edit transition',
    `<p>Set the colour and brightness at each point. Brightness is relative to the routine maximum.</p><div id="timeline"></div><div class="row"><label for="point">Keyframe</label>${button('insert', 'Add point', 'plus')}</div><div id="point"></div><div class="footer">${button('drop', 'Remove', 'trash-2', 'plain danger')}${button('discard', 'Cancel')}${button('apply', 'Apply', '', 'dark')}</div>`,
  )
  function draw() {
    const frames = temp.frames
    $('#timeline').innerHTML =
      `<div class="strip" style="background:${gradient(temp)}"></div><div class="points">${frames.map((f, i) => `<button aria-pressed="${index === i}" style="--colour:${f.colour}">${f.at}%</button>`).join('')}</div>`
    document.querySelectorAll('.points button').forEach(
      (el, i) =>
        (el.onclick = () => {
          index = i
          render()
        }),
    )
  }
  function render() {
    draw()
    const frames = temp.frames,
      f = frames[index],
      fixed = !index || index === frames.length - 1
    const min = fixed ? f.at : frames[index - 1].at + 1,
      max = fixed ? f.at : frames[index + 1].at - 1
    $('#point').innerHTML =
      `<div class="grid">${field('Position (%)', 'at', 'number', f.at, `min="${min}" max="${max}" ${fixed ? 'disabled' : ''}`)}${field('Colour', 'colour', 'color', f.colour)}</div>${levelSlider('Brightness', 'levelInput', f.level)}`
    $('#levelInput').min = 0
    $('#at').onchange = (e) => {
      f.at = Math.min(max, Math.max(min, Math.round(+e.target.value)))
      e.target.value = f.at
      draw()
    }
    $('#colour').oninput = (e) => {
      f.colour = e.target.value
      draw()
    }
    $('#levelInput').oninput = (e) => {
      f.level = +e.target.value
      updateSlider(e.target)
    }
    $('#drop').disabled = fixed
    $('#insert').disabled = frames.length >= 20
    $('#drop').onclick = () => {
      frames.splice(index, 1)
      index--
      render()
    }
    $('#insert').onclick = () => {
      const gaps = frames.slice(1).map((b, i) => b.at - frames[i].at)
      const i = gaps[index] > 1 ? index : gaps.indexOf(Math.max(...gaps))
      const at = frames[i].at + Math.floor(gaps[i] / 2)
      frames.splice(i + 1, 0, { at, ...sample({ ...temp, maximum: 100 }, at) })
      index = i + 1
      render()
    }
  }
  render()
  $('#discard').onclick = () => dialog.close()
  $('#apply').onclick = () => {
    draft.frames = temp.frames
    draft.kind = 'Custom'
    dirty = true
    if (index > 0) t = draft.frames[index].at
    dialog.close()
    editor()
  }
}
function pause() {
  modal(
    'Pause all routines',
    `<p>Running routines will stop. The lights will stay at their current brightness.</p><div class="menu">${[60, 480, 1440, 10080].map((n, i) => button('p' + n, ['1 hour', '8 hours', '24 hours', '7 days'][i], 'clock')).join('')}</div>`,
  )
  for (const n of [60, 480, 1440, 10080])
    $('#p' + n).onclick = () => changeSettings({ pause_minutes: n })
}
async function changeSettings(data) {
  await api('settings', 'PUT', data)
  dialog.close()
  await getState()
  if (!dirty) {
    const open = phoneEditor
    reset()
    phoneEditor = open && !!draft
  }
  view()
}
async function settings() {
  const zones = await api('zones')
  modal(
    'Settings',
    `<p>All schedules use the same local time.</p>${select('Household time zone', 'zone', zones.map((z) => option(z, z.replaceAll('_', ' '), z === state.zone)).join(''))}
 <div class="footer">${button('saveZone', 'Save settings', 'check', 'dark')}</div>`,
  )
  $('#saveZone').onclick = () => changeSettings({ zone: $('#zone').value })
}
function devices() {
  $('#page').innerHTML =
    `<div class="row heading"><h1>Devices</h1>${button('pair', 'Add device', 'plus', 'dark')}</div><div class="devices">
 ${state.devices
   .map(
     (
       d,
     ) => `<section class="surface"><div class="row"><h2>${esc(d.name)}</h2><i class="dot ${d.connected ? '' : 'offline'}"></i></div>
 <p>${esc(d.address || 'Simulated Nanoleaf Light Panels')}</p><p>${d.running ? 'Running · ' + esc(d.running) : d.connected ? 'Connected' : 'Connection failed'}</p>
 <div class="footer">${button('test' + d.id, 'Test', 'wifi')}${button('control' + d.id, 'Control', 'sliders-horizontal', 'dark')}</div></section>`,
   )
   .join('')}</div>`
  $('#pair').onclick = pair
  for (const d of state.devices) {
    $('#control' + d.id).onclick = () => openControls(d)
    $('#test' + d.id).onclick = async (e) => {
      const el = e.currentTarget
      el.disabled = true
      try {
        const info = await api('devices/' + d.id + '/test', 'POST')
        modal(
          d.name,
          `<p>Connected · ${esc(info.model)} ${esc(info.firmware)}</p><p>${info.power ? 'On · ' + esc(info.brightness) + '% brightness' : 'Off'}</p><p>Supported controls</p>${info.capabilities.map((k) => ({ on: 'Power', brightness: 'Brightness', hue: 'Hue', sat: 'Saturation', ct: 'Colour temperature' })[k]).join(', ')}`,
        )
      } finally {
        el.disabled = false
        await getState()
        if (tab === 'devices') view()
      }
    }
  }
}
function openControls(d) {
  modal(
    d.name,
    `<p>${d.address ? esc(d.address) : 'Preview controls on the demo device.'}</p>
 ${d.running ? `<p>Running · ${esc(d.running)}</p>${button('stopRun', 'Stop routine', 'circle-stop')}` : ''}
 ${field('Light colour', 'manualColour', 'color', d.colour)}
 ${levelSlider('Brightness', 'manualLight', d.brightness || 50)}
 <p>Manual changes stop any running routine on this device.</p>
 <div class="footer">${button('off', 'Turn off', 'power')}${button('set', 'Apply light', 'sun', 'dark')}</div>
 ${d.address ? button('forget', 'Forget controller', 'trash-2', 'plain danger') : button('manage', 'Manage devices', 'layout-grid', 'plain')}`,
  )
  $('#manualLight').oninput = (e) => updateSlider(e.target)
  const send = async (level) => {
    await api('devices/' + d.id + '/light', 'PUT', {
      colour: $('#manualColour').value,
      brightness: level,
    })
    dialog.close()
    await getState()
    view()
    toast(level ? 'Light updated' : 'Light switched off')
  }
  $('#off').onclick = () => send(0)
  $('#set').onclick = () => send(+$('#manualLight').value)
  if ($('#stopRun'))
    $('#stopRun').onclick = async () => {
      await api('devices/' + d.id + '/stop', 'POST')
      dialog.close()
      await getState()
      view()
    }
  if ($('#forget'))
    $('#forget').onclick = async () => {
      if (!confirm('Remove this controller from Daybreak?')) return
      await api('devices/' + d.id, 'DELETE')
      dialog.close()
      await getState()
      view()
    }
  if ($('#manage'))
    $('#manage').onclick = () => {
      dialog.close()
      location.hash = 'devices'
    }
}
function pair() {
  modal(
    'Pair a controller',
    `<p>Find panels on your home network or enter their IP address.</p>
 ${button('discover', 'Find devices', 'search')}<div id="results"></div>
 <form id="pairForm">${field('Device name', 'deviceName', 'text', 'Nanoleaf Light Panels', 'maxlength="60"')}${field('Local IP address', 'address', 'text', '', 'placeholder="192.168.1.42"')}
 <p>Hold the controller’s power button for 5–7 seconds until the LED flashes, then pair within 30 seconds.</p>
 <div class="footer"><button class="dark" type="submit">Pair device</button></div></form>`,
  )
  $('#discover').onclick = async (e) => {
    const el = e.currentTarget
    el.disabled = true
    el.textContent = 'Searching…'
    try {
      const ips = await api('discover', 'POST')
      if (!$('#results')) return
      $('#results').innerHTML =
        ips.map((ip) => `<button>${esc(ip)}</button>`).join('') ||
        '<p>No panels found. Try the IP address instead.</p>'
      document
        .querySelectorAll('#results button')
        .forEach((btn) => (btn.onclick = () => ($('#address').value = btn.textContent)))
    } finally {
      el.disabled = false
      el.textContent = 'Find devices'
    }
  }
  $('#pairForm').onsubmit = async (e) => {
    e.preventDefault()
    await api('devices', 'POST', { name: $('#deviceName').value, address: $('#address').value })
    dialog.close()
    await getState()
    view()
    toast('Controller paired')
  }
}
async function history() {
  const runs = await api('history')
  if (tab !== 'history') return
  $('#page').innerHTML =
    `<div class="row heading"><h1>History</h1>${button('refresh', 'Refresh', 'refresh-cw')}</div><section class="surface">
 ${runs.map((run) => `<div class="run row"><div><b>${esc(run.name)}</b><small>${fmt(run.started)} · ${esc(state.devices.find((d) => d.id === run.device)?.name || 'Removed device')}</small><small>${esc(run.detail)}</small></div><span class="status ${run.status}">${run.status}</span></div>`).join('') || '<div class="empty">' + icon('history', 36) + '<h2>No runs yet</h2><p>Scheduled routines will appear here when they run.</p></div>'}
 </section>`
  $('#refresh').onclick = history
}
async function route() {
  const next = location.hash.slice(1)
  if (dialog.open) dialog.close()
  if (!leaving()) {
    window.history.replaceState(null, '', '#' + tab)
    return
  }
  tab = Object.hasOwn(tabs, next) ? next : 'routines'
  await getState()
  reset()
  view()
}
window.onhashchange = route
try {
  await route()
  if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js')
  setInterval(async () => {
    if (document.hidden || dirty || animation || dialog.open) return
    const update = await api('state').catch(() => null)
    if (!update || dirty || animation || dialog.open) return
    const comparable = (s) =>
      JSON.stringify({
        ...s,
        devices: s.devices.map(({ id, running, connected }) => ({ id, running, connected })),
      })
    const changed = comparable(state) !== comparable(update)
    state = update
    if (changed) {
      const open = phoneEditor
      reset()
      phoneEditor = open && !!draft
      view()
    } else if (tab === 'history') history()
  }, 15000)
} catch (err) {
  $('#page').textContent = 'Could not load Daybreak. ' + err.message
}
