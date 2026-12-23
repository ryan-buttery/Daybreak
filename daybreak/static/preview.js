export const gradient = (r) =>
  'linear-gradient(90deg,' + r.frames.map((f) => f.colour + ' ' + f.at + '%').join(',') + ')'
const rgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16))
const mix = (a, b, k) => Math.round(a + (b - a) * k)
export function sample(r, t) {
  const i = r.frames.findIndex((f, i) => i > 0 && f.at >= t)
  const a = r.frames[i - 1],
    b = r.frames[i],
    k = (t - a.at) / (b.at - a.at)
  const end = rgb(b.colour)
  return {
    colour:
      '#' +
      rgb(a.colour)
        .map((v, i) => mix(v, end[i], k).toString(16).padStart(2, '0'))
        .join(''),
    level: Math.round(((a.level + (b.level - a.level) * k) * r.maximum) / 100),
  }
}
function timeAt(r, t) {
  const [hr, min] = (r.finish || '00:00').split(':').map(Number)
  const time = (Math.round(hr * 60 + min - (1 - t / 100) * r.duration) + 1440) % 1440
  return [Math.floor(time / 60), time % 60].map((n) => String(n).padStart(2, '0')).join(':')
}
// Adjacent equilateral panels share edges. The bevel and diffusion are drawn over
// the sampled colour so even a custom transition can be scrubbed in real time.
const panels = [
  [0, 1, 1],
  [0.5, 1, 0],
  [0.5, 0, 1],
  [1, 0, 0],
  [1.5, 0, 1],
  [1.5, 1, 0],
  [2, 1, 1],
  [2.5, 1, 0],
  [2.5, 0, 1],
  [3, 0, 0],
]
function panel([x, y, up], i) {
  const shape = 'M-39 21 Q-43 21 -41 17 L-2 -50 Q0 -53 2 -50 L41 17 Q43 21 39 21Z'
  return `<g transform="translate(${(x + 0.5) * 88} ${y * 76 + (up ? 53 : 23)}) rotate(${up ? 0 : 180})">
 <path d="${shape}" stroke="#20100f" stroke-width="2.8" stroke-opacity=".6"/>
 <path d="${shape}" class="tile" stroke="rgba(255,235,209,.56)" stroke-width="1.3"/>
 <path d="${shape}" fill="url(#diffuser)" opacity="${[0.52, 0.8, 0.42, 0.55, 0.72, 0.44, 0.63, 0.77, 0.45, 0.6][i]}"/>
 </g>`
}
export function preview(icon) {
  return `<div class="preview">
 <div class="readout"><span>Light preview</span><strong>${icon('sun', 17)}<span id="level"></span></strong></div>
 <div class="aura"></div>
 <svg class="panels" aria-label="Simulated light panels" viewBox="-4 -4 360 160">
 <defs><radialGradient id="diffuser" cy="47%" r="62%">
 <stop stop-color="#fff5df" stop-opacity=".63"/><stop offset=".62" stop-color="#ffefe0" stop-opacity=".22"/>
 <stop offset=".92" stop-color="#fff2d6" stop-opacity=".1"/><stop offset="1" stop-color="#ffffff" stop-opacity=".52"/>
 </radialGradient></defs>
 ${panels.map(panel).join('')}</svg>
 <div class="transport"><button type="button" class="listen" aria-label="Play preview" id="play">${icon('play', 17)}</button>
 <div class="track"><input type="range" min="0" max="100" step="0.1" id="scrub" aria-label="Scrub through transition">
 <div class="times"><span id="start"></span><b id="current"></b><span id="end"></span></div></div></div></div>`
}
export function paint(r, t) {
  const root = document.querySelector('.preview')
  if (!root) return
  const { colour, level } = sample(r, t)
  root.style.setProperty('--glow', colour)
  root.style.setProperty('--lit', Math.sqrt(level / 100))
  root.querySelectorAll('.tile').forEach((el, i) => {
    const v = Math.max(0, Math.min(100, t + (panels[i][0] - 1.5) * 12))
    el.style.fill = sample(r, v).colour
  })
  root.querySelector('#level').textContent = level + '%'
  const scrub = root.querySelector('#scrub')
  scrub.style.setProperty('--track', gradient(r))
  scrub.value = t
  root.querySelector('#start').textContent = timeAt(r, 0)
  root.querySelector('#end').textContent = r.finish
  root.querySelector('#current').textContent = timeAt(r, t)
  scrub.setAttribute('aria-valuetext', timeAt(r, t) + ' at ' + level + '%')
}
