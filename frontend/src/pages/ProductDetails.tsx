import React, { useEffect, useState } from 'react'
import { apiRequest } from '../api'
import { Link, useParams } from 'react-router-dom'

export default function ProductDetails() {
    const { id } = useParams()
    const [product, setProduct] = useState<any>(null)
    const [loading, setLoading] = useState(false)
    const [error, setError] = useState<string | null>(null)

    useEffect(() => {
        if (!id) return
        setLoading(true)
        setError(null)
        apiRequest<any>(`/rentals/products/${id}`)
            .then((res) => setProduct(res))
            .catch((e) => setError(e.message))
            .finally(() => setLoading(false))
    }, [id])

    return (
        <div className="card">
            <h2>Product Details</h2>
            <div style={{ marginBottom: 10 }}>
                <Link to="/products">← Back</Link>
            </div>
            {loading && <div className="muted">Loading…</div>}
            {error && <div className="card">{error}</div>}
            {product && (
                <div>
                    <div><strong>{product.name}</strong></div>
                    <div className="muted">Category: {product.category}</div>
                    <div className="muted">Price/day: ${product.pricePerDay}</div>
                    <div className="muted">Owner ID: {product.ownerId}</div>
                </div>
            )}
        </div>
    )
}
