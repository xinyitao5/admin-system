export interface Operator {
  id: number;
  username: string;
  nickname: string;
  account_status: string;
  registered: boolean;
  enabled: boolean;
  start_date: string | null;
  version: number;
}
export interface Project {
  id: number;
  code: string;
  name: string;
  enabled: boolean;
  start_date: string;
  version: number;
  members: { operator_id: number; enabled: boolean }[];
}
export interface Entry {
  id: number;
  project_id: number;
  operator_id: number;
  data_date: string;
  status: "saved" | "skipped" | "deleted";
  version: number;
  note: string;
  breakeven_roi: string | null;
  policy_id: number | null;
  revenue_usd?: string;
  ad_spend_usd?: string;
  orders?: number;
  checkout_count?: number | null;
  roas?: string | null;
  aov_usd?: string | null;
  estimated_profit_usd?: string | null;
  estimated_margin_percent?: string | null;
  success_percent?: string | null;
  updated_at: string;
  updated_by: number;
}
export interface Summary {
  revenue_usd: string;
  ad_spend_usd: string;
  orders: number;
  roas: string | null;
  aov_usd: string | null;
  estimated_profit_usd: string | null;
  estimated_profit_known_usd: string | null;
  estimated_profit_cny: string | null;
  estimated_profit_known_cny: string | null;
  estimated_margin_percent: string | null;
  saved_count: number;
  skipped_count: number;
  profit_covered_count: number;
  profit_missing_count: number;
  missing_count?: number;
}
export interface Day {
  date: string;
  future: boolean;
  expected_count: number;
  missing_targets: { project_id: number; operator_id: number }[];
  items: Entry[];
  summary: Summary;
  effective_roi: Record<string, string | null>;
}
export interface ReportingSettings {
  usd_to_cny: string | null;
  version: number;
}

export interface Monthly {
  month: string;
  today: string;
  timezone: string;
  currency: string;
  settings: ReportingSettings;
  projects: Project[];
  operators: Operator[];
  days: Day[];
  summary: Summary;
  by_operator: { operator: Operator; summary: Summary }[];
  formula: string;
}
export interface Policy {
  id: number;
  project_id: number | null;
  operator_id: number | null;
  effective_date: string;
  breakeven_roi: string;
  note: string;
  created_at: string;
}
export interface Audit {
  id: number;
  actor_id: number;
  project_id: number | null;
  operator_id: number | null;
  action: string;
  data_date: string | null;
  before: unknown;
  after: unknown;
  created_at: string;
}
export const number = (v: string | number | null | undefined, places = 2) =>
  v == null || v === ""
    ? "—"
    : Number(v).toLocaleString("en-US", {
        minimumFractionDigits: places,
        maximumFractionDigits: places,
      });
export const amount = (
  s: Summary | undefined,
  key:
    | "revenue_usd"
    | "ad_spend_usd"
    | "estimated_profit_usd"
    | "roas"
    | "aov_usd",
) => (!s?.saved_count ? "—" : number(s[key]));
export const tone = (value: string | number | null | undefined) =>
  value == null ? "" : Number(value) < 0 ? "rp-loss" : "rp-gain";
export const actionLabels: Record<string, string> = {
  save: "保存填报",
  skip: "无需填报",
  delete: "删除填报",
  recalculate: "重算ROI快照",
  project_settings: "项目设置",
  operator_settings: "运营设置",
  roi_policy: "新增ROI规则",
  exchange_rate: "更新美元兑人民币汇率",
};
export function localMonth() {
  return new Intl.DateTimeFormat("sv-SE", {
    timeZone: "Asia/Shanghai",
    year: "numeric",
    month: "2-digit",
  }).format(new Date());
}
export function timestamp(value: string) {
  return new Intl.DateTimeFormat("zh-CN", {
    timeZone: "Asia/Shanghai",
    dateStyle: "short",
    timeStyle: "short",
    hour12: false,
  }).format(new Date(value));
}
