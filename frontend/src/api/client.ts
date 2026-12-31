import createClient, { type Middleware } from "openapi-fetch";
import type { components, paths } from "./schema";

export type Schemas = components["schemas"];

const TOKEN_KEY = "faceattend.token";

export const tokenStore = {
  get: () => sessionStorage.getItem(TOKEN_KEY),
  set: (token: string) => sessionStorage.setItem(TOKEN_KEY, token),
  clear: () => sessionStorage.removeItem(TOKEN_KEY),
};

/** Oturum düşünce (401) kimlik doğrulama katmanı bu fonksiyonla haberdar edilir. */
let onUnauthorized: () => void = () => {};
export function setUnauthorizedHandler(handler: () => void) {
  onUnauthorized = handler;
}

const auth: Middleware = {
  onRequest({ request }) {
    const token = tokenStore.get();
    if (token) request.headers.set("Authorization", `Bearer ${token}`);
    return request;
  },
  onResponse({ response, request }) {
    if (response.status === 401 && !request.url.endsWith("/auth/login")) onUnauthorized();
    return response;
  },
};

/**
 * WebSocket adresi. Varsayılan olarak sayfanın kendi adresi kullanılır; geliştirmede Vite /api isteklerini
 * (WebSocket dahil) API'ye yönlendirir. Gerekirse VITE_WS_BASE_URL ile değiştirilebilir (ör. ws://127.0.0.1:8001).
 * VITE_WS_BASE_URL geçerli bir ws:// veya wss:// adresi değilse null döner.
 */
export function wsUrl(path: string, configured = import.meta.env.VITE_WS_BASE_URL as string | undefined): string | null {
  const base = configured?.trim().replace(/\/$/, "");
  if (base) {
    if (!/^wss?:\/\//i.test(base) || !URL.canParse(base)) return null;
    return base + path;
  }
  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${protocol}//${window.location.host}${path}`;
}

/** OpenAPI şemasından üretilmiş tiplerle çalışan istemci. Şema: `npm run api:types`. */
export const api = createClient<paths>({ baseUrl: "" });
api.use(auth);

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

function messageFrom(error: unknown, status: number): string {
  const detail = (error as { detail?: unknown } | undefined)?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail.length) {
    return detail
      .map((d: { msg?: string; loc?: unknown[] }) => {
        const field = Array.isArray(d.loc) ? d.loc[d.loc.length - 1] : "";
        return field ? `${field}: ${d.msg}` : d.msg;
      })
      .join(" · ");
  }
  if (status >= 500) return "Sunucuda bir hata oluştu. Biraz sonra tekrar deneyin.";
  return "İstek tamamlanamadı.";
}

/** openapi-fetch sonucunu açar: hata varsa ApiError fırlatır, yoksa veriyi döndürür. */
export async function unwrap<T>(
  promise: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  let result;
  try {
    result = await promise;
  } catch {
    throw new ApiError(0, "Sunucuya ulaşılamadı. API'nin çalıştığından emin olun.");
  }
  const { data, error, response } = result;
  if (!response.ok) throw new ApiError(response.status, messageFrom(error, response.status));
  return data as T;
}

/** Sayfalı liste uçları toplam kayıt sayısını X-Total-Count başlığında döndürür. */
export async function unwrapPage<T>(
  promise: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<{ items: T; total: number }> {
  const result = await promise.catch(() => {
    throw new ApiError(0, "Sunucuya ulaşılamadı. API'nin çalıştığından emin olun.");
  });
  const items = await unwrap(Promise.resolve(result));
  const total = Number(result.response.headers.get("X-Total-Count") ?? (Array.isArray(items) ? items.length : 0));
  return { items, total };
}

/** CSV gibi JSON olmayan cevapları yetkili istekle indirir. */
export async function downloadFile(path: string, filename: string) {
  const token = tokenStore.get();
  const response = await fetch(path, { headers: token ? { Authorization: `Bearer ${token}` } : {} });
  if (!response.ok) {
    const body = await response.json().catch(() => undefined);
    throw new ApiError(response.status, messageFrom(body, response.status));
  }
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}
