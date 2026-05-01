declare global {
    interface Window {
        __RENTPI_CONFIG__?: {
            GATEWAY_URL?: string
        }
    }
}

export function getGatewayUrl(): string {
    return (
        window.__RENTPI_CONFIG__?.GATEWAY_URL ||
        (import.meta as any).env?.VITE_GATEWAY_URL ||
        'http://localhost:8000'
    )
}

export function getToken(): string | null {
    return localStorage.getItem('rentpi_token')
}

export function setToken(token: string) {
    localStorage.setItem('rentpi_token', token)
}

export function clearToken() {
    localStorage.removeItem('rentpi_token')
}

export async function apiRequest<T>(
    path: string,
    options: RequestInit = {},
    includeAuth: boolean = true
): Promise<T> {
    const url = `${getGatewayUrl()}${path}`
    const headers: Record<string, string> = {
        ...(options.headers as any)
    }

    if (includeAuth) {
        const token = getToken()
        if (token) headers['Authorization'] = `Bearer ${token}`
    }
    if (!headers['Content-Type'] && options.body) {
        headers['Content-Type'] = 'application/json'
    }

    const resp = await fetch(url, { ...options, headers })
    const text = await resp.text()
    let data: any = null
    try {
        data = text ? JSON.parse(text) : null
    } catch {
        data = text
    }
    if (!resp.ok) {
        const msg = typeof data === 'string' ? data : JSON.stringify(data)
        throw new Error(`HTTP ${resp.status}: ${msg}`)
    }
    return data as T
}
