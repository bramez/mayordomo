// Dispositivos en orden fijo de color (paleta categórica validada para CVD).
export const HISTORY_DEVICES = [
  { name: 'jordi', label: 'Jordi', color: '#2a78d6' },
  { name: 'nuri', label: 'Nuri', color: '#eb6834' },
  { name: 'papa', label: 'Papa', color: '#1baf7a' },
  { name: 'acs', label: 'Agua caliente', color: '#eda100' },
  { name: 'caldera', label: 'Caldera', color: '#e87ba4' },
]

// Las columnas apiladas solo suman los servicios: la caldera está encendida
// siempre que lo está alguno de ellos y se mostraría por duplicado.
export const STACKED_DEVICES = HISTORY_DEVICES.filter((d) => d.name !== 'caldera')

export const DEVICE_BY_NAME = Object.fromEntries(HISTORY_DEVICES.map((d) => [d.name, d]))

export const ACS_THRESHOLDS = [
  { value: 42, label: 'Prioridad ACS' },
  { value: 45, label: 'ACS enciende' },
  { value: 52, label: 'ACS enciende con calefacción' },
  { value: 60, label: 'ACS apaga' },
]

export const SOURCE_LABELS = {
  app: 'App',
  boton: 'Botón',
  programado: 'Programado',
  automatico: 'Automático',
  manual: 'Modo manual',
  emergencia: 'Emergencia',
  journal: 'Histórico (log)',
}

const TZ = 'Europe/Madrid'

const timeFmt = new Intl.DateTimeFormat('es-ES', { timeZone: TZ, hour: '2-digit', minute: '2-digit' })
const dateTimeFmt = new Intl.DateTimeFormat('es-ES', {
  timeZone: TZ, day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit',
})
const dayFmt = new Intl.DateTimeFormat('es-ES', { timeZone: TZ, weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })
const monthFmt = new Intl.DateTimeFormat('es-ES', { timeZone: TZ, month: 'long', year: 'numeric' })

export const formatTime = (ts) => timeFmt.format(new Date(ts * 1000))
export const formatDateTime = (ts) => dateTimeFmt.format(new Date(ts * 1000))

export function formatDuration(seconds) {
  if (!seconds) return '0 min'
  const minutes = Math.round(seconds / 60)
  if (minutes < 60) return `${minutes} min`
  const hours = Math.floor(minutes / 60)
  const rest = minutes % 60
  return rest ? `${hours} h ${rest} min` : `${hours} h`
}

// Para las tarjetas: a partir de 10 h se muestran horas con un decimal ("62,5 h")
export const formatDurationCompact = (seconds) =>
  seconds >= 36000 ? formatHours(seconds) : formatDuration(seconds)

export const formatHours =(seconds) => `${(seconds / 3600).toLocaleString('es-ES', { maximumFractionDigits: 1 })} h`

export const formatTemp = (value) =>
  value === null || value === undefined ? '–' : `${value.toLocaleString('es-ES', { minimumFractionDigits: 1, maximumFractionDigits: 1 })}°`

// --- Fechas del selector (YYYY-MM-DD en hora local) ---

export function todayISO() {
  const d = new Date()
  return toISO(d.getFullYear(), d.getMonth() + 1, d.getDate())
}

const toISO = (y, m, d) => `${y}-${String(m).padStart(2, '0')}-${String(d).padStart(2, '0')}`

export function shiftAnchor(view, iso, step) {
  const [y, m, d] = iso.split('-').map(Number)
  if (view === 'day') {
    const date = new Date(y, m - 1, d + step)
    return toISO(date.getFullYear(), date.getMonth() + 1, date.getDate())
  }
  if (view === 'month') {
    const date = new Date(y, m - 1 + step, 1)
    return toISO(date.getFullYear(), date.getMonth() + 1, 1)
  }
  return toISO(y + step, 1, 1)
}

export function periodTitle(view, iso) {
  const [y, m, d] = iso.split('-').map(Number)
  const date = new Date(Date.UTC(y, m - 1, d, 12))
  if (view === 'day') return capitalize(dayFmt.format(date))
  if (view === 'month') return capitalize(monthFmt.format(date))
  return String(y)
}

export function isCurrentPeriod(view, iso) {
  const today = todayISO()
  if (view === 'day') return iso === today
  if (view === 'month') return iso.slice(0, 7) === today.slice(0, 7)
  return iso.slice(0, 4) === today.slice(0, 4)
}

const capitalize = (s) => s.charAt(0).toUpperCase() + s.slice(1)
