import React, { useEffect, useMemo, useState } from 'react'
import { apiRequest } from '../api'
import { Link } from 'react-router-dom'

type Product = {
    id: number
    name: string
    category: string
    pricePerDay: number
    ownerId: number
}

export default function Products() {
    const [categories, setCategories] = useState<string[]>([])
    const [category, setCategory] = useState<string>('')
    const [page, setPage] = useState(1)
    const [limit] = useState(20)
    const [data, setData] = useState<Product[]>([])
    const [totalPages, setTotalPages] = useState<number>(1)
    const [loading, setLoading] = useState(false)
    const [error, setError] = useState<string | null>(null)

    useEffect(() => {
        apiRequest<any>('/rentals/categories')
            .then((res) => setCategories(res.categories || []))
            .catch(() => setCategories([]))
    }, [])

    const query = useMemo(() => {
        const params = new URLSearchParams()
        params.set('page', String(page))
        params.set('limit', String(limit))
        if (category) params.set('category', category)
        return params.toString()
    }, [category, page, limit])

    useEffect(() => {
        setLoading(true)
        setError(null)
        apiRequest<any>(`/rentals/products?${query}`)
            .then((res) => {
                setData(res.data || [])
                setTotalPages(res.totalPages || 1)
            })
            .catch((e) => setError(e.message))
            .finally(() => setLoading(false))
    }, [query])

    return (
        <div className="card">
            <h2>Products</h2>
            <div className="row">
                <div className="input">
                    <label>Category</label>
                    <select
                        value={category}
                        onChange={(e) => {
                            setCategory(e.target.value)
                            setPage(1)
                        }}
                    >
                        <option value="">All</option>
                        {categories.map((c) => (
                            <option key={c} value={c}>
                                {c}
                            </option>
                        ))}
                    </select>
                </div>
                <div className="input">
                    <label>Page</label>
                    <div className="row">
                        <button disabled={page <= 1 || loading} onClick={() => setPage((p) => p - 1)}>
                            Prev
                        </button>
                        <div className="muted">{page} / {totalPages}</div>
                        <button disabled={page >= totalPages || loading} onClick={() => setPage((p) => p + 1)}>
                            Next
                        </button>
                    </div>
                </div>
            </div>
            {loading && <div className="muted">Loading…</div>}
            {error && <div className="card">{error}</div>}
            <div className="gridCards">
                {data.map((p) => (
                    <div key={p.id} className="card">
                        <div><strong>{p.name}</strong></div>
                        <div className="muted">{p.category}</div>
                        <div className="muted">${p.pricePerDay} / day</div>
                        <div style={{ marginTop: 8 }}>
                            <Link to={`/products/${p.id}`}>Details</Link>
                        </div>
                    </div>
                ))}
            </div>
        </div>
    )
}
