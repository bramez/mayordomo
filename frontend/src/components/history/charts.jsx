import { useLayoutEffect, useRef, useState } from 'react'
import { ACS_THRESHOLDS, formatDuration, formatHours, formatTemp, formatTime } from './format'

const MARGIN = { top: 12, right: 16, bottom: 28, left: 40 }

// Ancho del contenedor (los gráficos se adaptan al ancho disponible).
function useWidth() {
  const ref = useRef(null)
  const [width, setWidth] = useState(0)
  useLayoutEffect(() => {
    if (!ref.current) return undefined
    const observer = new ResizeObserver(([entry]) => setWidth(Math.floor(entry.contentRect.width)))
    observer.observe(ref.current)
    return () => observer.disconnect()
  }, [])
  return [ref, width]
}

function Tooltip({ tip, width }) {
  if (!tip) return null
  const left = Math.min(Math.max(tip.x, 90), width - 90)
  return (
    <div className="viz-tooltip" style={{ left, top: tip.y }} role="status">
      {tip.content}
    </div>
  )
}

// Marcas de eje "limpias": 0/5/10... o 0/10/20...
function niceTicks(min, max, target = 5) {
  const span = max - min || 1
  const raw = span / target
  const pow = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 2.5, 5, 10].map((f) => f * pow).find((s) => s >= raw) || pow * 10
  const ticks = []
  for (let v = Math.ceil(min / step) * step; v <= max + 1e-9; v += step) ticks.push(Math.round(v * 100) / 100)
  // La última marca siempre cubre el máximo (la barra más alta no sobresale del eje)
  if (ticks[ticks.length - 1] < max) ticks.push(Math.round((ticks[ticks.length - 1] + step) * 100) / 100)
  return ticks
}

// Muestra solo una de cada N etiquetas del eje X para que no se solapen.
const labelEvery = (count, plotWidth, minSpacing = 34) => Math.max(1, Math.ceil((count * minSpacing) / Math.max(plotWidth, 1)))

// ---------------------------------------------------------------------------
// Temperatura: línea de la media + banda mín–máx de cada periodo
// ---------------------------------------------------------------------------

export function TemperatureChart({ buckets, height = 280 }) {
  const [ref, width] = useWidth()
  const [hover, setHover] = useState(null)

  const values = buckets.filter((b) => b.count > 0)
  const plotW = Math.max(width - MARGIN.left - MARGIN.right, 0)
  const plotH = height - MARGIN.top - MARGIN.bottom
  const thresholdValues = ACS_THRESHOLDS.map((t) => t.value)
  const dataMin = Math.min(...values.map((b) => b.min), ...thresholdValues)
  const dataMax = Math.max(...values.map((b) => b.max), ...thresholdValues)
  const yMin = Math.floor((dataMin - 3) / 5) * 5
  const yMax = Math.ceil((dataMax + 3) / 5) * 5
  const band = plotW / buckets.length
  const x = (i) => MARGIN.left + band * (i + 0.5)
  const y = (v) => MARGIN.top + plotH - ((v - yMin) / (yMax - yMin)) * plotH

  // Tramos contiguos con datos (los huecos cortan la línea)
  const segments = []
  let current = []
  buckets.forEach((b, i) => {
    if (b.count > 0) current.push(i)
    else if (current.length) { segments.push(current); current = [] }
  })
  if (current.length) segments.push(current)

  const every = labelEvery(buckets.length, plotW)
  const hovered = hover !== null ? buckets[hover] : null

  const onMove = (event) => {
    const rect = event.currentTarget.getBoundingClientRect()
    const i = Math.floor((event.clientX - rect.left - MARGIN.left) / band)
    setHover(i >= 0 && i < buckets.length ? i : null)
  }

  return (
    <div className="viz-chart" ref={ref}>
      {width > 0 && (
        <svg width={width} height={height} onPointerMove={onMove} onPointerLeave={() => setHover(null)}
          role="img" aria-label="Temperatura del agua caliente: media, mínima y máxima por periodo">
          {niceTicks(yMin, yMax).filter((t) => t <= yMax).map((t) => (
            <g key={t}>
              <line className="viz-grid" x1={MARGIN.left} x2={width - MARGIN.right} y1={y(t)} y2={y(t)} />
              <text className="viz-axis-label" x={MARGIN.left - 8} y={y(t)} dy="0.32em" textAnchor="end">{t}°</text>
            </g>
          ))}

          {ACS_THRESHOLDS.map((t) => (
            <g key={t.value}>
              <line className="viz-threshold" x1={MARGIN.left} x2={width - MARGIN.right} y1={y(t.value)} y2={y(t.value)} />
              <text className="viz-threshold-label" x={width - MARGIN.right - 4} y={y(t.value) - 4} textAnchor="end">
                {t.label} · {t.value}°
              </text>
            </g>
          ))}

          {segments.map((seg) => (
            <g key={seg[0]}>
              <path className="viz-band"
                d={`M${seg.map((i) => `${x(i)},${y(buckets[i].max)}`).join('L')}L${[...seg].reverse().map((i) => `${x(i)},${y(buckets[i].min)}`).join('L')}Z`} />
              <path className="viz-line" d={`M${seg.map((i) => `${x(i)},${y(buckets[i].avg)}`).join('L')}`} />
              {seg.length === 1 && <circle className="viz-dot" cx={x(seg[0])} cy={y(buckets[seg[0]].avg)} r="4" />}
            </g>
          ))}

          {buckets.map((b, i) => i % every === 0 && (
            <text key={b.key} className="viz-axis-label" x={x(i)} y={height - 8} textAnchor="middle">{b.label}</text>
          ))}
          <line className="viz-baseline" x1={MARGIN.left} x2={width - MARGIN.right} y1={MARGIN.top + plotH} y2={MARGIN.top + plotH} />

          {hovered && (
            <g pointerEvents="none">
              <line className="viz-crosshair" x1={x(hover)} x2={x(hover)} y1={MARGIN.top} y2={MARGIN.top + plotH} />
              {hovered.count > 0 && <circle className="viz-dot" cx={x(hover)} cy={y(hovered.avg)} r="5" />}
            </g>
          )}
        </svg>
      )}
      <Tooltip width={width} tip={hovered && {
        x: x(hover),
        y: MARGIN.top,
        content: (
          <>
            <div className="viz-tooltip-title">{hovered.label}</div>
            {hovered.count > 0 ? (
              <>
                <div><strong>{formatTemp(hovered.avg)}</strong> media</div>
                <div className="viz-tooltip-muted">mín {formatTemp(hovered.min)} · máx {formatTemp(hovered.max)}</div>
                <div className="viz-tooltip-muted">{hovered.count} lecturas</div>
              </>
            ) : <div className="viz-tooltip-muted">Sin lecturas</div>}
          </>
        ),
      }} />
    </div>
  )
}

// ---------------------------------------------------------------------------
// Temperatura del día: todas las lecturas, con zoom arrastrando el ratón
// ---------------------------------------------------------------------------

const MIN_ZOOM_SECONDS = 5 * 60   // no se puede ampliar a menos de 5 minutos
const MIN_DRAG_PX = 6             // arrastres más cortos cuentan como clic
const GAP_SECONDS = 5 * 60        // sin lecturas durante más de esto, la línea se corta
const TIME_STEPS = [1, 2, 5, 10, 15, 30, 60, 120, 180, 360].map((m) => m * 60)

// Marcas de hora redondas (cada 5 min, 15 min, 1 h...) en hora local.
function timeTicks(t0, t1, plotWidth) {
  const target = Math.max(2, Math.floor(plotWidth / 70))
  const step = TIME_STEPS.find((s) => (t1 - t0) / s <= target) || TIME_STEPS[TIME_STEPS.length - 1]
  // El desfase horario local permite alinear las marcas a la hora local
  const offset = -new Date(t0 * 1000).getTimezoneOffset() * 60
  const ticks = []
  for (let t = Math.ceil((t0 + offset) / step) * step - offset; t <= t1; t += step) ticks.push(t)
  return ticks
}

// Índice de la primera lectura con ts >= t (búsqueda binaria).
function lowerBound(samples, t) {
  let lo = 0
  let hi = samples.length
  while (lo < hi) {
    const mid = (lo + hi) >> 1
    if (samples[mid][0] < t) lo = mid + 1
    else hi = mid
  }
  return lo
}

export function TemperatureDetailChart({ samples, start, end, height = 280 }) {
  const [ref, width] = useWidth()
  const [domain, setDomain] = useState(null) // null = día completo; si no, [t0, t1]
  const [drag, setDrag] = useState(null)     // { from, to } en píxeles mientras se arrastra
  const [hover, setHover] = useState(null)   // índice de la lectura bajo el cursor

  const [t0, t1] = domain || [start, end]
  const plotW = Math.max(width - MARGIN.left - MARGIN.right, 0)
  const plotH = height - MARGIN.top - MARGIN.bottom
  const plotLeft = MARGIN.left
  const plotRight = MARGIN.left + plotW

  // Lecturas visibles (más una a cada lado para que la línea llegue al borde)
  const first = Math.max(lowerBound(samples, t0) - 1, 0)
  const last = Math.min(lowerBound(samples, t1) + 1, samples.length)
  const visible = samples.slice(first, last)
  const inRange = visible.filter(([t]) => t >= t0 && t <= t1)

  // Con zoom, el eje Y se ajusta a las lecturas visibles; sin zoom incluye los umbrales
  const yValues = (inRange.length ? inRange : visible).map(([, v]) => v)
  if (!domain || !yValues.length) yValues.push(...ACS_THRESHOLDS.map((t) => t.value))
  const pad = domain ? 1 : 3
  const step = domain ? 1 : 5
  let yMin = Math.floor((Math.min(...yValues) - pad) / step) * step
  let yMax = Math.ceil((Math.max(...yValues) + pad) / step) * step
  if (yMax - yMin < 2) { yMin -= 1; yMax += 1 }

  const x = (t) => plotLeft + ((t - t0) / (t1 - t0)) * plotW
  const tAt = (px) => t0 + ((Math.min(Math.max(px, plotLeft), plotRight) - plotLeft) / Math.max(plotW, 1)) * (t1 - t0)
  const y = (v) => MARGIN.top + plotH - ((v - yMin) / (yMax - yMin)) * plotH

  // Tramos sin huecos largos
  const segments = []
  let current = []
  visible.forEach((p, i) => {
    if (i > 0 && p[0] - visible[i - 1][0] > GAP_SECONDS) { segments.push(current); current = [] }
    current.push(p)
  })
  if (current.length) segments.push(current)

  const localX = (event) => event.clientX - event.currentTarget.getBoundingClientRect().left

  const onPointerDown = (event) => {
    if (event.button !== 0) return
    const px = localX(event)
    if (px < plotLeft || px > plotRight) return
    event.currentTarget.setPointerCapture(event.pointerId)
    setDrag({ from: px, to: px })
    setHover(null)
  }

  const onPointerMove = (event) => {
    const px = localX(event)
    if (drag) {
      setDrag({ ...drag, to: Math.min(Math.max(px, plotLeft), plotRight) })
      return
    }
    if (px < plotLeft || px > plotRight || !inRange.length) { setHover(null); return }
    const t = tAt(px)
    const i = lowerBound(samples, t)
    const nearest = [i - 1, i].filter((j) => j >= 0 && j < samples.length)
      .reduce((a, b) => (Math.abs(samples[b][0] - t) < Math.abs(samples[a][0] - t) ? b : a))
    setHover(Math.abs(x(samples[nearest][0]) - px) < 24 ? nearest : null)
  }

  const onPointerUp = () => {
    if (!drag) return
    const a = tAt(Math.min(drag.from, drag.to))
    const b = tAt(Math.max(drag.from, drag.to))
    setDrag(null)
    if (Math.abs(drag.to - drag.from) < MIN_DRAG_PX) return
    const mid = (a + b) / 2
    const span = Math.max(b - a, MIN_ZOOM_SECONDS)
    setDomain([Math.max(start, mid - span / 2), Math.min(end, mid + span / 2)])
  }

  const ticks = timeTicks(t0, t1, plotW)
  const showSeconds = t1 - t0 <= 30 * 60
  const hovered = hover !== null ? samples[hover] : null

  return (
    <div className="viz-chart" ref={ref}>
      <div className="viz-zoom-bar">
        {domain ? (
          <>
            <span className="viz-tooltip-muted">{formatTime(t0)} – {formatTime(t1)}</span>
            <button type="button" className="text-button" onClick={() => setDomain(null)}>Quitar zoom</button>
          </>
        ) : (
          <span className="viz-tooltip-muted">Arrastra sobre la gráfica para ampliar · doble clic para volver al día completo</span>
        )}
      </div>
      {width > 0 && (
        <svg width={width} height={height} className="viz-zoomable"
          onPointerDown={onPointerDown} onPointerMove={onPointerMove} onPointerUp={onPointerUp}
          onPointerCancel={() => setDrag(null)} onPointerLeave={() => !drag && setHover(null)}
          onDoubleClick={() => setDomain(null)}
          role="img" aria-label={`Temperatura del agua caliente, ${samples.length} lecturas`}>
          <defs>
            <clipPath id="temp-detail-clip">
              <rect x={plotLeft} y={MARGIN.top - 4} width={plotW} height={plotH + 8} />
            </clipPath>
          </defs>

          {niceTicks(yMin, yMax).filter((t) => t >= yMin && t <= yMax).map((t) => (
            <g key={t}>
              <line className="viz-grid" x1={plotLeft} x2={plotRight} y1={y(t)} y2={y(t)} />
              <text className="viz-axis-label" x={plotLeft - 8} y={y(t)} dy="0.32em" textAnchor="end">{t}°</text>
            </g>
          ))}

          {ACS_THRESHOLDS.filter((t) => t.value >= yMin && t.value <= yMax).map((t) => (
            <g key={t.value}>
              <line className="viz-threshold" x1={plotLeft} x2={plotRight} y1={y(t.value)} y2={y(t.value)} />
              <text className="viz-threshold-label" x={plotRight - 4} y={y(t.value) - 4} textAnchor="end">
                {t.label} · {t.value}°
              </text>
            </g>
          ))}

          <g clipPath="url(#temp-detail-clip)">
            {segments.map((seg) => (
              seg.length > 1
                ? <path key={seg[0][0]} className="viz-line viz-line--thin"
                    d={`M${seg.map(([t, v]) => `${x(t).toFixed(1)},${y(v).toFixed(1)}`).join('L')}`} />
                : <circle key={seg[0][0]} className="viz-dot" cx={x(seg[0][0])} cy={y(seg[0][1])} r="3" />
            ))}
          </g>

          {ticks.map((t) => (
            <text key={t} className="viz-axis-label" x={x(t)} y={height - 8} textAnchor="middle">{formatTime(t)}</text>
          ))}
          <line className="viz-baseline" x1={plotLeft} x2={plotRight} y1={MARGIN.top + plotH} y2={MARGIN.top + plotH} />

          {drag && Math.abs(drag.to - drag.from) > 0 && (
            <rect className="viz-brush" x={Math.min(drag.from, drag.to)} y={MARGIN.top}
              width={Math.abs(drag.to - drag.from)} height={plotH} />
          )}

          {hovered && (
            <g pointerEvents="none">
              <line className="viz-crosshair" x1={x(hovered[0])} x2={x(hovered[0])} y1={MARGIN.top} y2={MARGIN.top + plotH} />
              <circle className="viz-dot" cx={x(hovered[0])} cy={y(hovered[1])} r="5" />
            </g>
          )}
        </svg>
      )}
      <Tooltip width={width} tip={hovered && {
        x: x(hovered[0]),
        y: MARGIN.top + 28,
        content: (
          <>
            <div className="viz-tooltip-title">
              {showSeconds ? new Date(hovered[0] * 1000).toLocaleTimeString('es-ES', { timeZone: 'Europe/Madrid' }) : formatTime(hovered[0])}
            </div>
            <div><strong>{formatTemp(hovered[1])}</strong></div>
          </>
        ),
      }} />
    </div>
  )
}

// ---------------------------------------------------------------------------
// Columnas apiladas: horas encendido por servicio en cada día / mes
// ---------------------------------------------------------------------------

export function StackedColumns({ buckets, devices, field, height = 260 }) {
  const [ref, width] = useWidth()
  const [hover, setHover] = useState(null)

  const plotW = Math.max(width - MARGIN.left - MARGIN.right, 0)
  const plotH = height - MARGIN.top - MARGIN.bottom
  const totals = buckets.map((b) => devices.reduce((sum, d) => sum + (b[field][d.name] || 0), 0))
  const maxHours = Math.max(1, ...totals.map((s) => s / 3600))
  const ticks = niceTicks(0, maxHours, 4)
  const yMax = ticks[ticks.length - 1]
  const band = plotW / buckets.length
  const barW = Math.min(24, Math.max(band - 4, 2))
  const x = (i) => MARGIN.left + band * (i + 0.5)
  const y = (hours) => MARGIN.top + plotH - (hours / yMax) * plotH
  const every = labelEvery(buckets.length, plotW)
  const hovered = hover !== null ? buckets[hover] : null

  return (
    <div className="viz-chart" ref={ref}>
      {width > 0 && (
        <svg width={width} height={height} role="img" aria-label="Horas encendido por servicio" onPointerLeave={() => setHover(null)}>
          {ticks.map((t) => (
            <g key={t}>
              <line className="viz-grid" x1={MARGIN.left} x2={width - MARGIN.right} y1={y(t)} y2={y(t)} />
              <text className="viz-axis-label" x={MARGIN.left - 8} y={y(t)} dy="0.32em" textAnchor="end">{t} h</text>
            </g>
          ))}

          {buckets.map((b, i) => {
            let base = 0
            const stack = devices
              .map((d) => ({ device: d, hours: (b[field][d.name] || 0) / 3600 }))
              .filter((s) => s.hours > 0)
            return (
              <g key={b.key} className={hover === i ? 'viz-column is-hovered' : 'viz-column'}>
                {stack.map((s, j) => {
                  const top = y(base + s.hours)
                  const bottom = y(base)
                  base += s.hours
                  // 2 px de hueco entre segmentos; esquinas redondeadas solo arriba del todo
                  const h = Math.max(bottom - top - (j > 0 ? 2 : 0), 1)
                  const isTop = j === stack.length - 1
                  const r = isTop ? Math.min(4, h, barW / 2) : 0
                  const x0 = x(i) - barW / 2
                  const y0 = bottom - (j > 0 ? 2 : 0) - h
                  return (
                    <path key={s.device.name} fill={s.device.color}
                      d={`M${x0},${y0 + h}V${y0 + r}Q${x0},${y0} ${x0 + r},${y0}H${x0 + barW - r}Q${x0 + barW},${y0} ${x0 + barW},${y0 + r}V${y0 + h}Z`} />
                  )
                })}
                <rect className="viz-hit" x={MARGIN.left + band * i} y={MARGIN.top} width={band} height={plotH}
                  tabIndex={0} onPointerEnter={() => setHover(i)} onFocus={() => setHover(i)} onBlur={() => setHover(null)}
                  aria-label={`${b.label}: ${devices.map((d) => `${d.label} ${formatHours(b[field][d.name] || 0)}`).join(', ')}`} />
              </g>
            )
          })}

          {buckets.map((b, i) => i % every === 0 && (
            <text key={b.key} className="viz-axis-label" x={x(i)} y={height - 8} textAnchor="middle">{b.label}</text>
          ))}
          <line className="viz-baseline" x1={MARGIN.left} x2={width - MARGIN.right} y1={MARGIN.top + plotH} y2={MARGIN.top + plotH} />
        </svg>
      )}
      <Tooltip width={width} tip={hovered && {
        x: x(hover),
        y: MARGIN.top,
        content: (
          <>
            <div className="viz-tooltip-title">{hovered.label}</div>
            {devices.map((d) => (
              <div key={d.name} className="viz-tooltip-row">
                <span className="viz-key" style={{ background: d.color }} />
                <strong>{formatHours(hovered[field][d.name] || 0)}</strong>
                <span className="viz-tooltip-muted">{d.label}</span>
              </div>
            ))}
          </>
        ),
      }} />
    </div>
  )
}

// ---------------------------------------------------------------------------
// Cronología del día: barra clara = pedido, barra sólida = relé encendido
// ---------------------------------------------------------------------------

const ROW_H = 34
const LABEL_W = 110

export function Timeline({ devices, start, end, now, relayPeriods, requestPeriods }) {
  const [ref, width] = useWidth()
  const [tip, setTip] = useState(null)

  const plotW = Math.max(width - LABEL_W - MARGIN.right, 0)
  const height = devices.length * ROW_H + 26
  const x = (ts) => LABEL_W + ((Math.min(Math.max(ts, start), end) - start) / (end - start)) * plotW
  const hours = [0, 3, 6, 9, 12, 15, 18, 21, 24]
  const showNow = now > start && now < end

  const show = (event, device, kind, [s, e]) => {
    const rect = ref.current.getBoundingClientRect()
    setTip({
      x: event.clientX - rect.left,
      y: event.clientY - rect.top + 16,
      content: (
        <>
          <div className="viz-tooltip-title">{device.label}</div>
          <div><strong>{formatDuration(e - s)}</strong> {kind === 'relay' ? 'relé encendido' : 'pedido'}</div>
          <div className="viz-tooltip-muted">{formatTime(s)} – {e >= now ? 'ahora' : formatTime(e)}</div>
        </>
      ),
    })
  }

  return (
    <div className="viz-chart" ref={ref}>
      {width > 0 && (
        <svg width={width} height={height} role="img" aria-label="Cronología de encendidos del día" onPointerLeave={() => setTip(null)}>
          {hours.map((h) => {
            const hx = LABEL_W + (h / 24) * plotW
            return (
              <g key={h}>
                <line className="viz-grid" x1={hx} x2={hx} y1={0} y2={devices.length * ROW_H} />
                <text className="viz-axis-label" x={hx} y={height - 6} textAnchor="middle">{String(h).padStart(2, '0')}h</text>
              </g>
            )
          })}

          {devices.map((d, row) => {
            const cy = row * ROW_H + ROW_H / 2
            return (
              <g key={d.name}>
                <circle cx={10} cy={cy} r={4} fill={d.color} />
                <text className="viz-row-label" x={22} y={cy} dy="0.32em">{d.label}</text>
                <line className="viz-baseline" x1={LABEL_W} x2={LABEL_W + plotW} y1={cy} y2={cy} />
                {(requestPeriods[d.name] || []).map((p) => (
                  <rect key={`q${p[0]}`} x={x(p[0])} y={cy - 9} width={Math.max(x(p[1]) - x(p[0]), 2)} height={18} rx={4}
                    fill={d.color} fillOpacity={0.22}
                    onPointerMove={(ev) => show(ev, d, 'request', p)} />
                ))}
                {(relayPeriods[d.name] || []).map((p) => (
                  <rect key={`r${p[0]}`} x={x(p[0])} y={cy - 4} width={Math.max(x(p[1]) - x(p[0]), 2)} height={8} rx={4}
                    fill={d.color} onPointerMove={(ev) => show(ev, d, 'relay', p)} />
                ))}
              </g>
            )
          })}

          {showNow && (
            <line className="viz-now" x1={x(now)} x2={x(now)} y1={0} y2={devices.length * ROW_H}>
              <title>Ahora</title>
            </line>
          )}
        </svg>
      )}
      <Tooltip width={width} tip={tip} />
    </div>
  )
}
