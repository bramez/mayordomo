import { useCallback, useEffect, useMemo, useState } from 'react'
import { getHistory } from '../../api/mayordomo'
import { StackedColumns, TemperatureChart, TemperatureDetailChart, Timeline } from './charts'
import {
  DEVICE_BY_NAME, HISTORY_DEVICES, SOURCE_LABELS, STACKED_DEVICES,
  formatDateTime, formatDurationCompact, formatTemp, isCurrentPeriod, periodTitle, shiftAnchor, todayISO,
} from './format'
import './History.css'

const VIEWS = [
  { id: 'day', label: 'Por horas', bucket: 'hora' },
  { id: 'month', label: 'Diario', bucket: 'día' },
  { id: 'year', label: 'Mensual', bucket: 'mes' },
]

const REFRESH_MS = 60000

export default function HistoryDashboard() {
  const [view, setView] = useState('day')
  const [anchor, setAnchor] = useState(todayISO())
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [mode, setMode] = useState('relay') // 'relay' (real) | 'request' (pedido)

  const load = useCallback(() => {
    setLoading(true)
    getHistory(view, anchor)
      .then((result) => { setData(result); setError(null) })
      .catch(() => setError('No se ha podido cargar el historial. ¿Está el servicio en marcha?'))
      .finally(() => setLoading(false))
  }, [view, anchor])

  useEffect(() => {
    load()
    if (!isCurrentPeriod(view, anchor)) return undefined
    const id = setInterval(load, REFRESH_MS)
    return () => clearInterval(id)
  }, [load, view, anchor])

  const changeView = (next) => {
    setView(next)
    setAnchor((current) => (next === 'day' ? current : shiftAnchor(next, current, 0)))
  }

  const viewInfo = VIEWS.find((v) => v.id === view)
  const current = isCurrentPeriod(view, anchor)
  // Solo mostrar datos que correspondan a la vista seleccionada
  const shown = data && data.view === view ? data : null

  return (
    <div className="history">
      <div className="history-filters">
        <div className="segmented" role="tablist" aria-label="Agrupación">
          {VIEWS.map((v) => (
            <button key={v.id} type="button" role="tab" aria-selected={view === v.id}
              className={view === v.id ? 'is-selected' : ''} onClick={() => changeView(v.id)}>
              {v.label}
            </button>
          ))}
        </div>

        <div className="period-nav">
          <button type="button" className="icon-button" aria-label="Periodo anterior"
            onClick={() => setAnchor(shiftAnchor(view, anchor, -1))}>‹</button>
          <span className="period-title">{periodTitle(view, anchor)}</span>
          <button type="button" className="icon-button" aria-label="Periodo siguiente" disabled={current}
            onClick={() => setAnchor(shiftAnchor(view, anchor, 1))}>›</button>
          {!current && (
            <button type="button" className="text-button" onClick={() => setAnchor(shiftAnchor(view, todayISO(), 0))}>
              Hoy
            </button>
          )}
        </div>
      </div>

      {error && <div className="history-error" role="alert">{error}</div>}

      {shown && (
        <div className={loading ? 'history-body is-loading' : 'history-body'}>
          <SummaryTiles data={shown} />

          <section className="history-card">
            <header className="card-header">
              <div>
                <h2>Temperatura del agua caliente</h2>
                <p className="card-subtitle">
                  {view === 'day'
                    ? 'Todas las lecturas del día (una cada 30 segundos)'
                    : `Media por ${viewInfo.bucket} · la banda clara va de la mínima a la máxima`}
                </p>
              </div>
            </header>
            {!shown.temperature.some((b) => b.count > 0)
              ? <Empty text="Sin lecturas de temperatura en este periodo. Se guarda una lectura cada 30 segundos desde que se instaló el historial." />
              : view === 'day' && shown.temperature_samples
                ? <TemperatureDetailChart key={shown.anchor} samples={shown.temperature_samples} start={shown.start} end={shown.end} />
                : <TemperatureChart buckets={shown.temperature} />}
          </section>

          <section className="history-card">
            <header className="card-header">
              <div>
                <h2>{view === 'day' ? 'Encendidos del día' : `Horas encendido por ${viewInfo.bucket}`}</h2>
                <p className="card-subtitle">
                  {view === 'day'
                    ? 'Barra clara: encendido pedido (app, botón o programado) · barra sólida: relé encendido de verdad'
                    : mode === 'relay'
                      ? 'Tiempo con el relé encendido de verdad (la caldera no se suma: se enciende con cualquiera de ellos)'
                      : 'Tiempo encendido según lo pedido desde la app, los botones o la programación'}
                </p>
              </div>
              {view !== 'day' && (
                <div className="segmented segmented--small" role="tablist" aria-label="Qué medir">
                  <button type="button" role="tab" aria-selected={mode === 'relay'}
                    className={mode === 'relay' ? 'is-selected' : ''} onClick={() => setMode('relay')}>Relé real</button>
                  <button type="button" role="tab" aria-selected={mode === 'request'}
                    className={mode === 'request' ? 'is-selected' : ''} onClick={() => setMode('request')}>Pedido</button>
                </div>
              )}
            </header>
            {view === 'day' ? (
              <Timeline devices={HISTORY_DEVICES} start={shown.start} end={shown.end} now={shown.now}
                relayPeriods={shown.relay_periods} requestPeriods={shown.request_periods} />
            ) : (
              <>
                <Legend devices={STACKED_DEVICES} />
                <StackedColumns buckets={shown.on_time} devices={STACKED_DEVICES}
                  field={mode === 'relay' ? 'seconds' : 'request_seconds'} />
              </>
            )}
          </section>

          <EventsTable events={shown.events} total={shown.events_total} />
        </div>
      )}

      {!shown && !error && <div className="history-loading">Cargando historial…</div>}
    </div>
  )
}

function SummaryTiles({ data }) {
  const t = data.temperature_stats
  return (
    <div className="tiles">
      <div className="tile">
        <div className="tile-label">Temperatura ACS</div>
        <div className="tile-value">{formatTemp(t.avg)}</div>
        <div className="tile-detail">media · mín {formatTemp(t.min)} · máx {formatTemp(t.max)}</div>
      </div>
      {HISTORY_DEVICES.map((d) => {
        const total = data.totals[d.name]
        return (
          <div className="tile" key={d.name}>
            <div className="tile-label"><span className="viz-key viz-key--dot" style={{ background: d.color }} />{d.label}</div>
            <div className="tile-value">{formatDurationCompact(total.on_seconds)}</div>
            <div className="tile-detail">
              {total.activations} {total.activations === 1 ? 'activación' : 'activaciones'} del relé
            </div>
            {d.name !== 'caldera' && (
              <div className="tile-detail">pedido {formatDurationCompact(total.request_seconds)}</div>
            )}
          </div>
        )
      })}
    </div>
  )
}

function Legend({ devices }) {
  return (
    <ul className="legend">
      {devices.map((d) => (
        <li key={d.name}><span className="viz-key" style={{ background: d.color }} />{d.label}</li>
      ))}
    </ul>
  )
}

function Empty({ text }) {
  return <div className="empty">{text}</div>
}

const KIND_LABELS = { relay: 'Relé', request: 'Pedido' }

function EventsTable({ events, total }) {
  const [device, setDevice] = useState('all')
  const [kind, setKind] = useState('all')

  const rows = useMemo(
    () => events.filter((e) => (device === 'all' || e.device === device) && (kind === 'all' || e.kind === kind)),
    [events, device, kind],
  )

  return (
    <section className="history-card">
      <header className="card-header">
        <div>
          <h2>Activaciones y desactivaciones</h2>
          <p className="card-subtitle">
            {total > events.length
              ? `Últimos ${events.length} de ${total} cambios del periodo`
              : `${total} cambios en el periodo`}
          </p>
        </div>
        <div className="table-filters">
          <label>
            <span className="visually-hidden">Dispositivo</span>
            <select value={device} onChange={(e) => setDevice(e.target.value)}>
              <option value="all">Todos los dispositivos</option>
              {HISTORY_DEVICES.map((d) => <option key={d.name} value={d.name}>{d.label}</option>)}
            </select>
          </label>
          <label>
            <span className="visually-hidden">Tipo</span>
            <select value={kind} onChange={(e) => setKind(e.target.value)}>
              <option value="all">Pedido y relé</option>
              <option value="request">Solo pedido</option>
              <option value="relay">Solo relé</option>
            </select>
          </label>
        </div>
      </header>

      {rows.length === 0 ? <Empty text="No hay cambios con estos filtros." /> : (
        <div className="table-scroll">
          <table className="events-table">
            <thead>
              <tr><th>Fecha y hora</th><th>Dispositivo</th><th>Estado</th><th>Tipo</th><th>Origen</th></tr>
            </thead>
            <tbody>
              {rows.map((e, i) => {
                const meta = DEVICE_BY_NAME[e.device] || { label: e.device, color: '#898781' }
                return (
                  <tr key={`${e.ts}-${e.device}-${e.kind}-${i}`}>
                    <td className="num">{formatDateTime(e.ts)}</td>
                    <td>
                      <span className="device-cell">
                        <span className="viz-key viz-key--dot" style={{ background: meta.color }} />{meta.label}
                      </span>
                    </td>
                    <td>
                      <span className={e.state ? 'state state--on' : 'state state--off'}>
                        <span aria-hidden="true">{e.state ? '●' : '○'}</span> {e.state ? 'Encendido' : 'Apagado'}
                      </span>
                    </td>
                    <td>{KIND_LABELS[e.kind] || e.kind}</td>
                    <td>{SOURCE_LABELS[e.source] || e.source}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}
