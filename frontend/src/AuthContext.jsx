import React, { createContext, useContext, useState, useEffect } from 'react';
import { loginSession, logoutSession, restoreSession, onSessionChange } from './api/client';

const AuthContext = createContext();

export function AuthProvider({ children }) {
  const [isLoggedIn, setLoggedIn] = useState(null);
  const [notice, setNotice] = useState('');

  const logout = async () => {
    try {
      await logoutSession();
    } catch {
      setNotice('Logout failed. Please try again.');
    }
  };

  const login = async (username, password) => {
    await loginSession(username, password);
    setLoggedIn(true);
  };

  useEffect(() => {
    let active = true;
    restoreSession().then(
      token => { if (active) setLoggedIn(Boolean(token)); },
      error => {
        if (!active) return;
        setLoggedIn(false);
        if (error.response?.status !== 401) setNotice('Could not restore session. Reload to retry.');
      }
    );
    const signedOut = () => setLoggedIn(false);
    const limited = ({ detail }) => setNotice(detail
      ? `Too many requests. Try again in ${detail} seconds.`
      : 'Too many requests. Try again later.');
    window.addEventListener('auth:logout', signedOut);
    window.addEventListener('storage', onSessionChange);
    window.addEventListener('api:limited', limited);
    return () => {
      active = false;
      window.removeEventListener('auth:logout', signedOut);
      window.removeEventListener('storage', onSessionChange);
      window.removeEventListener('api:limited', limited);
    };
  }, []);

  if (isLoggedIn === null) return null;
  return (
    <AuthContext.Provider value={{ isLoggedIn, login, logout }}>
      {notice && <div role="alert">{notice} <button onClick={() => setNotice('')}>Dismiss</button></div>}
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  return useContext(AuthContext);
}
