import './Gauge.css'

const START_ANGLE = -130
const END_ANGLE = 130

const CX = 100
const CY = 108
const BAND_RADIUS = 86
const TICK_OUTER = 80
const TICK_INNER = 72
const NEEDLE_LENGTH = 68

function polarToCartesian(cx, cy, r, angleDeg) {
  const rad = (angleDeg * Math.PI) / 180
  return { x: cx + r * Math.sin(rad), y: cy - r * Math.cos(rad) }
}

function describeArc(cx, cy, r, startAngle, endAngle) {
  const start = polarToCartesian(cx, cy, r, startAngle)
  const end = polarToCartesian(cx, cy, r, endAngle)
  const largeArc = endAngle - startAngle <= 180 ? 0 : 1
  return `M ${start.x} ${start.y} A ${r} ${r} 0 ${largeArc} 1 ${end.x} ${end.y}`
}

function angleForValue(value, min, max) {
  const clamped = Math.min(Math.max(value, min), max)
  return START_ANGLE + ((clamped - min) / (max - min)) * (END_ANGLE - START_ANGLE)
}

const TICK_STEPS = [0, 0.25, 0.5, 0.75, 1]

export default function Gauge({ title, min, max, bands, value }) {
  const hasValue = value !== null && value !== undefined
  const needleAngle = angleForValue(hasValue ? value : min, min, max)

  return (
    <div className="chart-container">
      <div className="gauge-title">{title}</div>

      <svg viewBox="0 0 200 190" className="gauge-svg">
        {bands.map((band) => (
          <path
            key={`${band.from}-${band.to}`}
            d={describeArc(CX, CY, BAND_RADIUS, angleForValue(band.from, min, max), angleForValue(band.to, min, max))}
            stroke={band.color}
            strokeWidth="7"
            fill="none"
          />
        ))}

        {TICK_STEPS.map((t) => {
          const angle = START_ANGLE + t * (END_ANGLE - START_ANGLE)
          const p1 = polarToCartesian(CX, CY, TICK_INNER, angle)
          const p2 = polarToCartesian(CX, CY, TICK_OUTER, angle)
          return <line key={t} x1={p1.x} y1={p1.y} x2={p2.x} y2={p2.y} stroke="#e5e5ea" strokeWidth="1.5" />
        })}

        <g style={{ transform: `rotate(${needleAngle}deg)`, transformOrigin: `${CX}px ${CY}px` }}>
          <line
            x1={CX}
            y1={CY}
            x2={CX}
            y2={CY - NEEDLE_LENGTH}
            stroke={hasValue ? '#1d1d1f' : 'transparent'}
            strokeWidth="4"
            strokeLinecap="round"
          />
        </g>
        <circle cx={CX} cy={CY} r="4" fill="#1d1d1f" />
      </svg>

      <div className={`gauge-value${hasValue ? '' : ' gauge-value--empty'}`}>
        {hasValue ? (
          <>
            {value.toFixed(1)}
            <span className="gauge-degree">°</span>
          </>
        ) : (
          '–'
        )}
      </div>
    </div>
  )
}
