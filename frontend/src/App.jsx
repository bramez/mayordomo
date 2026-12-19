import { useEffect, useState } from 'react'
import DeviceCard from './components/DeviceCard'
import HistoryDashboard from './components/history/HistoryDashboard'
import { getDevices, setRele } from './api/mayordomo'
import './App.css'

const bandsACS = [
  { from: 10, to: 40, color: '#5ac8fa' },
  { from: 40, to: 50, color: '#ffcc00' },
  { from: 50, to: 60, color: '#ff9500' },
  { from: 60, to: 80, color: '#ff3b30' },
]

const bandsCalefaccion = [
  { from: 10, to: 18, color: '#5ac8fa' },
  { from: 18, to: 20, color: '#ffcc00' },
  { from: 20, to: 22, color: '#ff9500' },
  { from: 22, to: 25, color: '#ff3b30' },
]

const DEVICES = [
  { name: 'acs', title: 'Agua Caliente', min: 10, max: 80, bands: bandsACS, activeLabel: 'Activo', inactiveLabel: 'Inactivo', row: 'main' },
  { name: 'jordi', title: 'Jordi', min: 15, max: 25, bands: bandsCalefaccion, activeLabel: 'On', inactiveLabel: 'Off', row: 'secondary' },
  { name: 'nuri', title: 'Nuri', min: 15, max: 25, bands: bandsCalefaccion, activeLabel: 'On', inactiveLabel: 'Off', row: 'secondary' },
  { name: 'papa', title: 'Papa', min: 15, max: 25, bands: bandsCalefaccion, activeLabel: 'On', inactiveLabel: 'Off', row: 'secondary' },
]

const POLL_INTERVAL_MS = 5000

const PAGES = [
  { id: 'control', label: 'Control' },
  { id: 'historial', label: 'Historial' },
]

const pageFromHash = () => (window.location.hash === '#historial' ? 'historial' : 'control')

function usePage() {
  const [page, setPage] = useState(pageFromHash)
  useEffect(() => {
    const onHashChange = () => setPage(pageFromHash())
    window.addEventListener('hashchange', onHashChange)
    return () => window.removeEventListener('hashchange', onHashChange)
  }, [])
  return page
}

function App() {
  const page = usePage()
  const [devices, setDevices] = useState({})
  const [gaugeValues, setGaugeValues] = useState({})

  const refreshDevices = () => {
    getDevices()
      .then((data) => {
        setDevices(data)
        const values = {}
        DEVICES.forEach(({ name }) => {
          values[name] = data[name] ? data[name].temperature : null
        })
        setGaugeValues(values)
      })
      .catch(() => {
        const values = {}
        DEVICES.forEach(({ name }) => {
          values[name] = null
        })
        setGaugeValues(values)
      })
  }

  useEffect(() => {
    refreshDevices()
    const id = setInterval(refreshDevices, POLL_INTERVAL_MS)
    return () => clearInterval(id)
  }, [])

  const toggleDevice = (name) => {
    const device = devices[name]
    if (!device) return

    const nextStatus = !device.soft_status
    setDevices((prev) => ({ ...prev, [name]: { ...prev[name], soft_status: nextStatus } }))

    setRele(name, { ...device, soft_status: nextStatus })
      .then(() => refreshDevices())
      .catch(() => {
        setDevices((prev) => ({ ...prev, [name]: { ...prev[name], soft_status: !nextStatus } }))
      })
  }

  const renderCard = ({ name, title, min, max, bands, activeLabel, inactiveLabel }) => (
    <DeviceCard
      key={name}
      gaugeConfig={{ title, min, max, bands }}
      gaugeValue={gaugeValues[name] ?? null}
      isActive={!!devices[name]?.soft_status}
      activeLabel={activeLabel}
      inactiveLabel={inactiveLabel}
      onToggle={() => toggleDevice(name)}
    />
  )

  return (
    <>
      <h1>Mayordomo</h1>

      <nav className="page-nav" aria-label="Secciones">
        {PAGES.map((p) => (
          <a key={p.id} href={`#${p.id}`} className={page === p.id ? 'is-current' : ''}
            aria-current={page === p.id ? 'page' : undefined}>
            {p.label}
          </a>
        ))}
      </nav>

      {page === 'historial' ? (
        <HistoryDashboard />
      ) : (
        <div className="dashboard-container">
          <div className="row-main">
            {DEVICES.filter((d) => d.row === 'main').map(renderCard)}
          </div>

          <div className="row-secondary">
            {DEVICES.filter((d) => d.row === 'secondary').map(renderCard)}
          </div>
        </div>
      )}
    </>
  )
}

export default App
