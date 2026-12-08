import {
  FolderOpen,
  History,
  Trash2,
  UsersRound,
  Network,
  ShieldCheck,
  HardDrive,
  ScrollText,
} from "lucide-vue-next";
export const driveMenus = [
  { path: "files", title: "全部文件", icon: FolderOpen },
  { path: "recent", title: "最近访问", icon: History },
  { path: "trash", title: "回收站", icon: Trash2 },
];
export const adminMenus = [
  { path: "users", title: "用户管理", icon: UsersRound },
  { path: "groups", title: "用户组管理", icon: Network },
  { path: "permissions", title: "文件夹权限", icon: ShieldCheck },
  { path: "storage", title: "存储管理", icon: HardDrive },
  { path: "logs", title: "操作日志", icon: ScrollText },
];
export const labels: Record<string, string> = {
  list: "查看列表",
  preview: "预览",
  download: "下载",
  upload: "上传",
  mkdir: "创建子文件夹",
  edit: "编辑",
  copy: "复制",
  move: "移动",
  delete: "删除",
};
export interface Entry {
  id: number;
  name: string;
  kind: "file" | "folder";
  parent_id: number | null;
  size: number;
  owner: string;
  created: string;
  updated: string;
  mime: string | null;
  rights: string[];
}
export interface Listing {
  items: Entry[];
  path: { id: number; name: string }[];
  rights: string[];
}
export function bytes(n: number) {
  let i = 0;
  while (n >= 1024 && i < 4) {
    n /= 1024;
    i++;
  }
  return n.toFixed(i ? 1 : 0) + " " + ["B", "KB", "MB", "GB", "TB"][i];
}
