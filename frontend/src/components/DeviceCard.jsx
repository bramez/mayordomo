import Gauge from './Gauge'

export default function DeviceCard({ gaugeConfig, gaugeValue, isActive, activeLabel, inactiveLabel, onToggle }) {
  return (
    <div className={`device-card${isActive ? ' is-active' : ''}`} onClick={onToggle}>
      <Gauge {...gaugeConfig} value={gaugeValue} />
      <div className="status-badge">{isActive ? activeLabel : inactiveLabel}</div>
    </div>
  )
}
