import React, { useState } from 'react'
import { apiRequest } from '../api'

export default function Availability() {
    const [productId, setProductId] = useState('')
    const [from, setFrom] = useState('')
    const [to, setTo] = useState('')
    const [loading, setLoading] = useState(false)
    const [error, setError] = useState<string | null>(null)
    const [result, setResult] = useState<any>(null)

    return (
        <div className="card">
            <h2>Availability</h2>
            <div className="row">
                <div className="input">
                    <label>Product ID</label>
                    <input value={productId} onChange={(e) => setProductId(e.target.value)} />
                </div>
                <div className="input">
                    <label>From</label>
                    <input type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
                </div>
                <div className="input">
                    <label>To</label>
                    <input type="date" value={to} onChange={(e) => setTo(e.target.value)} />
                </div>
            </div>
            <button
                disabled={loading}
                onClick={async () => {
                    setLoading(true)
                    setError(null)
                    setResult(null)
                    try {
                        const res = await apiRequest<any>(
                            `/rentals/products/${encodeURIComponent(productId)}/availability?from=${encodeURIComponent(from)}&to=${encodeURIComponent(to)}`
                        )
                        setResult(res)
                    } catch (e: any) {
                        setError(e.message)
                    } finally {
                        setLoading(false)
                    }
                }}
            >
                {loading ? 'Checking…' : 'Check'}
            </button>
            {error && <div className="card">{error}</div>}
            {result && (
                <div style={{ marginTop: 12 }}>
                    <div className="card">
                        <div><strong>Available:</strong> {String(result.available)}</div>
                    </div>
                    <h3>Busy Periods</h3>
                    {(result.busyPeriods || []).map((b: any, idx: number) => (
                        <div key={idx} className="card">
                            {b.start} → {b.end}
                        </div>
                    ))}
                    <h3>Free Windows</h3>
                    {(result.freeWindows || []).map((f: any, idx: number) => (
                        <div key={idx} className="card">
                            {f.start} → {f.end}
                        </div>
                    ))}
                </div>
            )}
        </div>
    )
}
