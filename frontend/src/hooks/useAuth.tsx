import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { api } from "@/services/api";
import type { LoginResponse, User } from "@/types";

interface AuthContextValue {
  user: User | null;
  isLoading: boolean;
  login: (username: string, password: string, otp?: string) => Promise<void>;
  applySession: (session: LoginResponse) => void;
  updateUser: (user: User) => void;
  logout: () => void;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(() => {
    const saved = localStorage.getItem("bankflow_user");
    return saved ? (JSON.parse(saved) as User) : null;
  });
  const [isLoading, setIsLoading] = useState<boolean>(true);

  useEffect(() => {
    const token = localStorage.getItem("bankflow_token");
    if (!token) {
      setIsLoading(false);
      return;
    }
    api
      .get<User>("/auth/me")
      .then((res) => {
        setUser(res.data);
        localStorage.setItem("bankflow_user", JSON.stringify(res.data));
      })
      .catch(() => {
        localStorage.removeItem("bankflow_token");
        localStorage.removeItem("bankflow_user");
        setUser(null);
      })
      .finally(() => setIsLoading(false));
  }, []);

  const updateUser = (next: User) => {
    localStorage.setItem("bankflow_user", JSON.stringify(next));
    setUser(next);
  };

  const applySession = (session: LoginResponse) => {
    localStorage.setItem("bankflow_token", session.access_token);
    updateUser(session.user);
  };

  const login = async (username: string, password: string, otp?: string) => {
    const res = await api.post<LoginResponse>("/auth/login", { username, password, otp: otp || null });
    applySession(res.data);
  };

  const logout = () => {
    // Revoke server-side; the interceptor has already read the token before it is removed.
    const token = localStorage.getItem("bankflow_token");
    if (token) {
      api.post("/auth/logout", null, { headers: { Authorization: `Bearer ${token}` } }).catch(() => undefined);
    }
    localStorage.removeItem("bankflow_token");
    localStorage.removeItem("bankflow_user");
    setUser(null);
  };

  return <AuthContext.Provider value={{ user, isLoading, login, logout, applySession, updateUser }}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
