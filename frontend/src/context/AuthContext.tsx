import React, { createContext, useCallback, useContext, useEffect, useState } from "react";

import { api, getStoredToken, setStoredToken } from "@/api/client";
import { STAFF_ROLES, type TokenResponse, type UserRead } from "@/types/api";

interface AuthContextValue {
  user: UserRead | null;
  loading: boolean;
  isStaff: boolean;
  loginPatient: (email: string, password: string) => Promise<UserRead>;
  registerPatient: (payload: {
    email: string;
    password: string;
    full_name: string;
  }) => Promise<UserRead>;
  loginStaff: (email: string, password: string) => Promise<UserRead>;
  logout: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<UserRead | null>(null);
  const [loading, setLoading] = useState(true);

  const applyAuth = (res: TokenResponse): UserRead => {
    setStoredToken(res.access_token);
    setUser(res.user);
    return res.user;
  };

  useEffect(() => {
    const token = getStoredToken();
    if (!token) {
      setLoading(false);
      return;
    }
    api.auth
      .me()
      .then(setUser)
      .catch(() => {
        setStoredToken(null);
        setUser(null);
      })
      .finally(() => setLoading(false));
  }, []);

  const loginPatient = useCallback(async (email: string, password: string) => {
    const res = await api.auth.login(email, password);
    return applyAuth(res);
  }, []);

  const registerPatient = useCallback(
    async (payload: { email: string; password: string; full_name: string }) => {
      const res = await api.auth.register(payload);
      return applyAuth(res);
    },
    []
  );

  const loginStaff = useCallback(async (email: string, password: string) => {
    const res = await api.auth.staffLogin(email, password);
    return applyAuth(res);
  }, []);

  const logout = useCallback(() => {
    setStoredToken(null);
    setUser(null);
  }, []);

  const isStaff = Boolean(user && STAFF_ROLES.includes(user.role));

  return (
    <AuthContext.Provider
      value={{ user, loading, isStaff, loginPatient, registerPatient, loginStaff, logout }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}
