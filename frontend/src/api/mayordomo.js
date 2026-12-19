const API_BASE = import.meta.env.VITE_API_URL || 'http://mayordomo.bramez.com:8080'

export async function getDevices() {
  const response = await fetch(`${API_BASE}/devices`)
  if (!response.ok) {
    throw new Error(`GET /devices failed: ${response.status}`)
  }
  return response.json()
}

export async function getHistory(view, date) {
  const params = new URLSearchParams({ view, date })
  const response = await fetch(`${API_BASE}/history?${params}`)
  if (!response.ok) {
    throw new Error(`GET /history failed: ${response.status}`)
  }
  return response.json()
}

export async function setRele(name, device) {
  const response = await fetch(`${API_BASE}/devices/${name}/rele`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(device),
  })
  if (!response.ok) {
    throw new Error(`PUT /devices/${name}/rele failed: ${response.status}`)
  }
  return response
}
