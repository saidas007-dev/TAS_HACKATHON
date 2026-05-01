import React, { useEffect, useState } from 'react'
import { apiRequest } from '../api'

function todayIso(): string {
    const d = new Date()
    const yyyy = d.getFullYear()
    const mm = String(d.getMonth() + 1).padStart(2, '0')
    const dd = String(d.getDate()).padStart(2, '0')
    return `${yyyy}-${mm}-${dd}`
}

export default function Trending() {
    const [loading, setLoading] = useState(true)
    const [error, setError] = useState<string | null>(null)
    const [recs, setRecs] = useState<any[]>([])

    const load = async () => {
        setLoading(true)
        setError(null)
        try {
            const res = await apiRequest<any>(`/analytics/recommendations?date=${todayIso()}&limit=6`)
            setRecs(res.recommendations || [])
        } catch (e: any) {
            setError(e.message)
        } finally {
            setLoading(false)
        }
    }

    useEffect(() => {
        load()
    }, [])

    return (
        <div className="card">
            <h2>Trending Today</h2>
            <button onClick={load} disabled={loading}>
                Refresh
            </button>
            {loading && (
                <div className="gridCards" style={{ marginTop: 12 }}>
                    {Array.from({ length: 6 }).map((_, i) => (
                        <div key={i} className="card muted">Loading…</div>
                    ))}
                </div>
            )}
            {error && <div className="card">{error}</div>}
            {!loading && !error && (
                <div className="gridCards" style={{ marginTop: 12 }}>
                    {recs.map((r) => (
                        <div key={r.productId} className="card">
                            <div><strong>{r.name}</strong></div>
                            <div className="muted">{r.category}</div>
                            <div className="muted">Score: {r.score}</div>
                        </div>
                    ))}
                </div>
            )}
        </div>
    )
}
