import React, { useEffect, useState } from 'react'
import { apiRequest, getToken } from '../api'

export default function Profile() {
    const token = getToken()
    const [me, setMe] = useState<any>(null)
    const [discount, setDiscount] = useState<any>(null)
    const [loading, setLoading] = useState(false)
    const [error, setError] = useState<string | null>(null)

    useEffect(() => {
        if (!token) return
        setLoading(true)
        setError(null)
        apiRequest<any>('/users/me')
            .then(async (m) => {
                setMe(m)
                const d = await apiRequest<any>(`/users/${m.id}/discount`)
                setDiscount(d)
            })
            .catch((e) => setError(e.message))
            .finally(() => setLoading(false))
    }, [token])

    if (!token) {
        return <div className="card">Login to view your profile.</div>
    }

    return (
        <div className="card">
            <h2>Profile</h2>
            {loading && <div className="muted">Loading…</div>}
            {error && <div className="card">{error}</div>}
            {me && (
                <div className="card">
                    <div><strong>{me.name}</strong></div>
                    <div className="muted">{me.email}</div>
                    <div className="muted">User ID: {me.id}</div>
                </div>
            )}
            {discount && (
                <div className="card">
                    <div><strong>Discount Tier</strong></div>
                    <div className="muted">Security score: {discount.securityScore}</div>
                    <div className="muted">Discount: {discount.discountPercent}%</div>
                </div>
            )}
        </div>
    )
}
