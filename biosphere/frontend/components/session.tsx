"use client";

import { usePathname, useRouter } from "next/navigation";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import { ApiError, api, useResource, type Resource } from "@/lib/api";
import type { GreenhouseOut, Identity, Snapshot } from "@/lib/types";

const SNAPSHOT_MS = 5000;
const STORED_GREENHOUSE = "biosphere.greenhouse";

interface SessionValue {
  identity: Identity | null;
  greenhouses: GreenhouseOut[];
  greenhouseId: number | null;
  selectGreenhouse: (id: number) => void;
  snapshot: Resource<Snapshot>;
  canOperate: boolean;
  isAdmin: boolean;
  signOut: () => Promise<void>;
}

const Context = createContext<SessionValue | null>(null);

export function useSession(): SessionValue {
  const value = useContext(Context);
  if (value === null) throw new Error("useSession fuera de SessionProvider");
  return value;
}

/** Estado compartido: identidad, invernadero elegido y la instantánea que refresca la interfaz. */
export function SessionProvider({ children }: { children: ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const [identity, setIdentity] = useState<Identity | null>(null);
  const [checked, setChecked] = useState(false);
  const [greenhouseId, setGreenhouseId] = useState<number | null>(null);

  useEffect(() => {
    let cancelled = false;
    if (pathname === "/entrar") {
      setChecked(true);
      return;
    }
    api
      .get<Identity>("/auth/me")
      .then((me) => !cancelled && setIdentity(me))
      .catch((error) => {
        if (error instanceof ApiError && error.status === 401 && pathname !== "/entrar") {
          router.replace("/entrar");
        }
      })
      .finally(() => !cancelled && setChecked(true));
    return () => {
      cancelled = true;
    };
  }, [pathname, router]);

  const { data: greenhouses } = useResource<GreenhouseOut[]>(identity ? "/greenhouses" : null);

  useEffect(() => {
    if (!greenhouses?.length) return;
    const stored = Number(window.localStorage.getItem(STORED_GREENHOUSE));
    setGreenhouseId((current) => {
      if (current && greenhouses.some((g) => g.id === current)) return current;
      return greenhouses.some((g) => g.id === stored) ? stored : greenhouses[0].id;
    });
  }, [greenhouses]);

  const selectGreenhouse = useCallback((id: number) => {
    window.localStorage.setItem(STORED_GREENHOUSE, String(id));
    setGreenhouseId(id);
  }, []);

  const snapshot = useResource<Snapshot>(
    identity && greenhouseId ? `/greenhouses/${greenhouseId}/snapshot` : null,
    SNAPSHOT_MS,
  );

  const signOut = useCallback(async () => {
    await api.post("/auth/logout");
    setIdentity(null);
    router.replace("/entrar");
  }, [router]);

  const value = useMemo<SessionValue>(
    () => ({
      identity,
      greenhouses: greenhouses ?? [],
      greenhouseId,
      selectGreenhouse,
      snapshot,
      canOperate: identity?.role === "operator" || identity?.role === "admin",
      isAdmin: identity?.role === "admin",
      signOut,
    }),
    [identity, greenhouses, greenhouseId, selectGreenhouse, snapshot, signOut],
  );

  if (!checked) return null;
  return <Context.Provider value={value}>{children}</Context.Provider>;
}

/** Ruta del invernadero activo; `null` mientras no hay ninguno, para no pedir datos en vano. */
export function useGreenhousePath(suffix: string): string | null {
  const { greenhouseId } = useSession();
  return greenhouseId ? `/greenhouses/${greenhouseId}${suffix}` : null;
}
