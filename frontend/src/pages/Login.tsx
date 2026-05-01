import React, { useState } from 'react'
import { apiRequest, setToken } from '../api'
import { useNavigate } from 'react-router-dom'

export default function Login() {
    const nav = useNavigate()
    const [email, setEmail] = useState('')
    const [password, setPassword] = useState('')
    const [loading, setLoading] = useState(false)
    const [error, setError] = useState<string | null>(null)

    return (
        <div className="card">
            <h2>Login</h2>
            <div className="input">
                <label>Email</label>
                <input value={email} onChange={(e) => setEmail(e.target.value)} />
            </div>
            <div className="input">
                <label>Password</label>
                <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} />
            </div>
            {error && <div className="card">{error}</div>}
            <button
                disabled={loading}
                onClick={async () => {
                    setLoading(true)
                    setError(null)
                    try {
                        const res = await apiRequest<any>('/users/login', {
                            method: 'POST',
                            body: JSON.stringify({ email, password })
                        }, false)
                        setToken(res.token)
                        nav('/products')
                    } catch (e: any) {
                        setError(e.message)
                    } finally {
                        setLoading(false)
                    }
                }}
            >
                {loading ? 'Logging in…' : 'Login'}
            </button>
        </div>
    )
}
