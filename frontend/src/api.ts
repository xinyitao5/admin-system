let csrf = "";
export function chunkHeaders() {
  return { "X-Requested-With": "admin-system", "X-CSRF-Token": csrf };
}
export function setCsrf(value: string) {
  csrf = value;
}
export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
  }
}
export async function api<T>(
  path: string,
  method = "GET",
  body?: unknown,
): Promise<T> {
  let response: Response;
  try {
    response = await fetch("/api" + path, {
      method,
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        "X-Requested-With": "admin-system",
        "X-CSRF-Token": csrf,
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError("无法连接服务器，请检查网络后重试", 0);
  }
  const result = await response.json().catch(() => null);
  if (!response.ok || !result || result.code !== 0) {
    if (
      response.status === 401 &&
      !["/auth/login", "/auth/me"].includes(path)
    ) {
      window.dispatchEvent(new Event("session-expired"));
    }
    throw new ApiError(
      result?.message || "服务暂时不可用，请稍后再试",
      response.status,
    );
  }
  return result.data as T;
}
export const messageOf = (e: unknown) =>
  e instanceof Error ? e.message : "操作失败，请重试";
