export type Role = "admin" | "user";
export type Status = "active" | "disabled";
export interface User {
  id: number;
  username: string;
  nickname: string;
  email: string | null;
  role: Role;
  status: Status;
  last_login_at: string | null;
  created_at: string;
  updated_at: string;
}
export interface SessionData {
  user: User;
  csrf: string;
}
export const roleLabel = (role: Role) =>
  role === "admin" ? "管理员" : "普通用户";
export const statusLabel = (status: Status) =>
  status === "active" ? "已启用" : "已禁用";
export const formatTime = (value: string | null) =>
  value
    ? new Date(value).toLocaleString("zh-CN", { hour12: false })
    : "尚未登录";
