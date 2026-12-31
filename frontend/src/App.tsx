import { useCallback, useEffect, useState } from "react";
import { fetchMe, logout } from "./lib/api";
import Live from "./pages/Live";
import Login from "./pages/Login";

export default function App() {
  const [user, setUser] = useState<string | null>(null);
  const [checking, setChecking] = useState(true);

  useEffect(() => {
    let stopped = false;
    fetchMe()
      .then((name) => {
        if (!stopped) setUser(name);
      })
      .catch(() => {
        if (!stopped) setUser(null);
      })
      .finally(() => {
        if (!stopped) setChecking(false);
      });
    return () => {
      stopped = true;
    };
  }, []);

  const handleLogout = useCallback(async () => {
    try {
      await logout();
    } catch {
      // The page goes back to the sign-in form even if the call fails.
    }
    setUser(null);
  }, []);

  const handleUnauthorized = useCallback(() => setUser(null), []);

  if (checking) {
    return (
      <div className="app">
        <p className="empty">Checking your session…</p>
      </div>
    );
  }

  if (!user) {
    return <Login onLoggedIn={setUser} />;
  }

  return <Live user={user} onLogout={handleLogout} onUnauthorized={handleUnauthorized} />;
}
