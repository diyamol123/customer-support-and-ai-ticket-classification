"use client";

import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
} from "react";
import {
  ApiRequestError,
  SERVICE_RECOVERED_EVENT,
  SERVICE_STATUS_EVENT,
  type ServiceHealthStatus,
  addCartItem,
  addCartItemPrimary,
  checkBackendHealth,
  createHelpdeskTicketPrimary,
  fetchCart,
  loginCustomer,
  registerCustomer,
  sendHelpdeskFollowupPrimary,
  submitSimulatedEmailPrimary,
} from "@/lib/api";
import { flushFallbackSyncQueue } from "@/lib/fallbackEngine";
import type { CartResponse, CustomerUser } from "@/lib/types";

const TOKEN_STORAGE_KEY = "zendora_customer_token";
const USER_STORAGE_KEY = "zendora_customer_user";

interface ZendoraContextValue {
  token: string | null;
  user: CustomerUser | null;
  cart: CartResponse | null;
  isHydrated: boolean;
  serverStatus: ServiceHealthStatus;
  serverMessage: string | null;
  recentlyRecovered: boolean;
  recheckServer: () => Promise<boolean>;
  login: (email: string, password: string) => Promise<void>;
  register: (payload: {
    full_name: string;
    email: string;
    phone?: string;
    password: string;
  }) => Promise<void>;
  logout: () => void;
  refreshCart: () => Promise<void>;
  addToCart: (productId: string, quantity?: number) => Promise<CartResponse>;
  setCartState: (nextCart: CartResponse | null) => void;
}

const ZendoraContext = createContext<ZendoraContextValue | undefined>(undefined);

export function ZendoraProvider({ children }: { children: React.ReactNode }) {
  const [token, setToken] = useState<string | null>(null);
  const [user, setUser] = useState<CustomerUser | null>(null);
  const [cart, setCart] = useState<CartResponse | null>(null);
  const [isHydrated, setIsHydrated] = useState(false);

  const [serverStatus, setServerStatus] = useState<ServiceHealthStatus>("ok");
  const [serverMessage, setServerMessage] = useState<string | null>(null);
  const [recentlyRecovered, setRecentlyRecovered] = useState(false);

  const prevStatusRef = useRef<ServiceHealthStatus>("ok");
  const recoveryTimerRef = useRef<number | null>(null);
  const syncingRef = useRef(false);
  const tokenRef = useRef<string | null>(null);
  tokenRef.current = token;

  const refreshCartWithToken = useCallback(async (activeToken: string | null) => {
    if (!activeToken) {
      setCart(null);
      return;
    }
    try {
      const nextCart = await fetchCart(activeToken);
      setCart(nextCart);
    } catch (err) {
      // Clear auth ONLY on real 401/403 expiry; preserve session during server/network downtime!
      if (
        err instanceof ApiRequestError &&
        (err.status === 401 || err.status === 403)
      ) {
        localStorage.removeItem(TOKEN_STORAGE_KEY);
        localStorage.removeItem(USER_STORAGE_KEY);
        setToken(null);
        setUser(null);
        setCart(null);
      }
    }
  }, []);

  const syncPendingFallbackWork = useCallback(
    async (activeToken: string | null, emitRecovered: boolean) => {
      if (!activeToken) {
        if (emitRecovered) {
          window.dispatchEvent(new CustomEvent(SERVICE_RECOVERED_EVENT));
        }
        return;
      }
      if (syncingRef.current) return;
      syncingRef.current = true;
      try {
        const result = await flushFallbackSyncQueue(activeToken, {
          addCartPrimary: (productId, quantity) =>
            addCartItemPrimary(activeToken, productId, quantity),
          createTicketPrimary: (payload) =>
            createHelpdeskTicketPrimary(activeToken, payload),
          submitEmailPrimary: (payload) =>
            submitSimulatedEmailPrimary(activeToken, payload),
          sendFollowupPrimary: (ticketId, message, opts) =>
            sendHelpdeskFollowupPrimary(activeToken, ticketId, message, opts),
        });
        await refreshCartWithToken(activeToken);
        if (emitRecovered || result.syncedCount > 0) {
          window.dispatchEvent(
            new CustomEvent(SERVICE_RECOVERED_EVENT, {
              detail: result,
            })
          );
        }
      } catch {
        // Keep queued fallback items intact for the next health-check retry.
        if (emitRecovered) {
          window.dispatchEvent(new CustomEvent(SERVICE_RECOVERED_EVENT));
        }
      } finally {
        syncingRef.current = false;
      }
    },
    [refreshCartWithToken]
  );

  const applyServerStatus = useCallback(
    (nextStatus: ServiceHealthStatus, nextMsg: string | null) => {
      const previous = prevStatusRef.current;
      prevStatusRef.current = nextStatus;
      setServerStatus(nextStatus);
      setServerMessage(nextMsg);

      if (previous !== "ok" && nextStatus === "ok") {
        setRecentlyRecovered(true);
        if (recoveryTimerRef.current) {
          window.clearTimeout(recoveryTimerRef.current);
        }
        recoveryTimerRef.current = window.setTimeout(() => {
          setRecentlyRecovered(false);
        }, 4500);

        void syncPendingFallbackWork(tokenRef.current, true);
      } else if (nextStatus !== "ok") {
        setRecentlyRecovered(false);
      }
    },
    [syncPendingFallbackWork]
  );

  const recheckServer = useCallback(async (): Promise<boolean> => {
    const res = await checkBackendHealth();
    applyServerStatus(res.status, res.message);
    return res.online;
  }, [applyServerStatus]);

  useEffect(() => {
    const savedToken = localStorage.getItem(TOKEN_STORAGE_KEY);
    const savedUserRaw = localStorage.getItem(USER_STORAGE_KEY);
    if (savedToken && savedUserRaw) {
      try {
        const parsedUser = JSON.parse(savedUserRaw) as CustomerUser;
        setToken(savedToken);
        setUser(parsedUser);
        void refreshCartWithToken(savedToken);
      } catch {
        localStorage.removeItem(TOKEN_STORAGE_KEY);
        localStorage.removeItem(USER_STORAGE_KEY);
      }
    }
    setIsHydrated(true);
    void recheckServer().then((online) => {
      if (online && savedToken) {
        void syncPendingFallbackWork(savedToken, false);
      }
    });
  }, [refreshCartWithToken, recheckServer, syncPendingFallbackWork]);

  useEffect(() => {
    function onServiceStatus(evt: Event) {
      const custom = evt as CustomEvent<{
        status?: ServiceHealthStatus;
        message?: string | null;
      }>;
      if (!custom.detail?.status) return;
      applyServerStatus(custom.detail.status, custom.detail.message ?? null);
    }

    function onBrowserOffline() {
      applyServerStatus(
        "down",
        "Your device appears offline or our server is unreachable. Reconnecting automatically when online."
      );
    }

    function onBrowserOnline() {
      void recheckServer();
    }

    window.addEventListener(SERVICE_STATUS_EVENT, onServiceStatus);
    window.addEventListener("offline", onBrowserOffline);
    window.addEventListener("online", onBrowserOnline);
    return () => {
      window.removeEventListener(SERVICE_STATUS_EVENT, onServiceStatus);
      window.removeEventListener("offline", onBrowserOffline);
      window.removeEventListener("online", onBrowserOnline);
    };
  }, [applyServerStatus, recheckServer]);

  // Automatic background recovery polling (fast 5s while down, 20s heartbeat when healthy)
  useEffect(() => {
    const intervalMs = serverStatus === "ok" ? 20000 : 5000;
    const timer = window.setInterval(() => {
      void recheckServer();
    }, intervalMs);
    return () => window.clearInterval(timer);
  }, [serverStatus, recheckServer]);

  const login = useCallback(
    async (email: string, password: string) => {
      const auth = await loginCustomer(email, password);
      localStorage.setItem(TOKEN_STORAGE_KEY, auth.access_token);
      localStorage.setItem(USER_STORAGE_KEY, JSON.stringify(auth.user));
      setToken(auth.access_token);
      setUser(auth.user);
      await refreshCartWithToken(auth.access_token);
    },
    [refreshCartWithToken]
  );

  const register = useCallback(
    async (payload: {
      full_name: string;
      email: string;
      phone?: string;
      password: string;
    }) => {
      const auth = await registerCustomer(payload);
      localStorage.setItem(TOKEN_STORAGE_KEY, auth.access_token);
      localStorage.setItem(USER_STORAGE_KEY, JSON.stringify(auth.user));
      setToken(auth.access_token);
      setUser(auth.user);
      await refreshCartWithToken(auth.access_token);
    },
    [refreshCartWithToken]
  );

  const logout = useCallback(() => {
    localStorage.removeItem(TOKEN_STORAGE_KEY);
    localStorage.removeItem(USER_STORAGE_KEY);
    setToken(null);
    setUser(null);
    setCart(null);
  }, []);

  const refreshCart = useCallback(async () => {
    await refreshCartWithToken(token);
  }, [refreshCartWithToken, token]);

  const addToCart = useCallback(
    async (productId: string, quantity = 1) => {
      if (!token) {
        throw new Error("Please sign in first to add items to your cart.");
      }
      const nextCart = await addCartItem(token, productId, quantity);
      setCart(nextCart);
      return nextCart;
    },
    [token]
  );

  return (
    <ZendoraContext.Provider
      value={{
        token,
        user,
        cart,
        isHydrated,
        serverStatus,
        serverMessage,
        recentlyRecovered,
        recheckServer,
        login,
        register,
        logout,
        refreshCart,
        addToCart,
        setCartState: setCart,
      }}
    >
      {children}
    </ZendoraContext.Provider>
  );
}

export function useZendora(): ZendoraContextValue {
  const ctx = useContext(ZendoraContext);
  if (!ctx) {
    throw new Error("useZendora must be used inside ZendoraProvider");
  }
  return ctx;
}
