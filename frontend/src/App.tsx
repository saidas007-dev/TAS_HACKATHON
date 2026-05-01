import React from 'react'
import { Link, Route, Routes, Navigate } from 'react-router-dom'
import Login from './pages/Login'
import Register from './pages/Register'
import Products from './pages/Products'
import ProductDetails from './pages/ProductDetails'
import Availability from './pages/Availability'
import Chat from './pages/Chat'
import Trending from './pages/Trending'
import Profile from './pages/Profile'
import { clearToken, getToken } from './api'

export default function App() {
    const token = getToken()

    return (
        <div className="container">
            <nav className="nav">
                <Link to="/products">Products</Link>
                <Link to="/availability">Availability</Link>
                <Link to="/chat">Chat</Link>
                <Link to="/trending">Trending</Link>
                <Link to="/profile">Profile</Link>
                {!token ? (
                    <>
                        <Link to="/login">Login</Link>
                        <Link to="/register">Register</Link>
                    </>
                ) : (
                    <button
                        onClick={() => {
                            clearToken()
                            window.location.href = '/login'
                        }}
                    >
                        Logout
                    </button>
                )}
            </nav>
            <Routes>
                <Route path="/" element={<Navigate to="/products" replace />} />
                <Route path="/login" element={<Login />} />
                <Route path="/register" element={<Register />} />
                <Route path="/products" element={<Products />} />
                <Route path="/products/:id" element={<ProductDetails />} />
                <Route path="/availability" element={<Availability />} />
                <Route path="/chat" element={<Chat />} />
                <Route path="/trending" element={<Trending />} />
                <Route path="/profile" element={<Profile />} />
            </Routes>
        </div>
    )
}
