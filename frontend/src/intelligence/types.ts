export type Stats = Record<string, number | string | null>;
export interface Source {
  id: string;
  name: string;
  url: string;
  enabled: boolean;
  status: string;
  message: string;
  last_success_at: string | null;
  last_attempt_at: string | null;
  options?: { min_interval_seconds?: number };
  env?: { name: string; configured: boolean }[];
  missing?: string[];
}
export interface Topic {
  id: number;
  external_id: string;
  source: string;
  data_date: string;
  keyword: string;
  translation: string | null;
  category: string;
  rank: number;
  heat: string | null;
  heat_unit: string;
  change: number | null;
  url: string;
  collected_at: string;
}
export interface Player {
  id?: number;
  name: string;
  team: string;
  stats: Stats;
  collected_at?: string;
  data_date?: string;
}
export interface Game {
  id: number;
  league: string;
  source: string;
  data_date: string;
  home: string;
  away: string;
  home_score: number | null;
  away_score: number | null;
  game_status: string;
  starts_at: string | null;
  url: string;
  collected_at: string;
  detail_status: string;
  players: Player[];
  team_stats: { team: string; stats: Stats }[];
}
export interface Team {
  id: number;
  key: string;
  name: string;
  logo: string | null;
  conference: string | null;
  division: string | null;
  standing: Stats | null;
  season: number;
  data_date: string;
  collected_at: string;
}
export interface News {
  id: number;
  title: string;
  url: string | null;
  team: string | null;
  published_at: string | null;
  collected_at: string;
}
export interface Social {
  id: number;
  source: string;
  title: string;
  url: string;
  views: number | null;
  likes: number | null;
  published_at: string | null;
  category: string;
  rank: number;
  change: number | null;
  change_since?: string;
  collected_at: string;
}
export interface Claim {
  text: string;
  keywords: string[];
  sources: string[];
  insufficient: boolean;
}
export interface Evidence {
  ref: string;
  url?: string;
  keyword?: string;
  title?: string;
  name?: string;
  kind: string;
  data_date: string;
  collected_at: string;
  id?: number;
  league?: string;
  key?: string;
  logo?: string | null;
  season?: number | string | null;
  standing?: Stats | null;
  home?: string | null;
  away?: string | null;
  home_score?: number | null;
  away_score?: number | null;
  game_status?: string;
  starts_at?: string | null;
  week?: number | null;
}
export interface Report {
  id: number;
  data_date: string;
  status: string;
  model: string | null;
  generated_at: string;
  notice: string;
  sections: { title: string; claims: Claim[] }[];
  evidence: Evidence[];
}
export interface League {
  teams: Team[];
  standings_date: string | null;
  leaderboards: Record<string, Player[]>;
  news: News[];
  hot_teams: [string, number][];
  hot_players: { name: string; mentions: number }[];
  popularity_basis: string;
}
export interface Dashboard {
  data_date: string;
  today: string;
  categories: string[];
  sources: Source[];
  topics: Topic[];
  games: Game[];
  social: Social[];
  leagues: Record<string, League>;
  report: Report | null;
  topic_history: Topic[];
  snapshot_notice: string;
}
export interface Settings {
  enabled: boolean;
  daily_time: string;
  timezone: string;
  refresh_enabled: boolean;
  live_enabled: boolean;
  live_seconds: number;
  categories: string[];
  ai_max_output_tokens: number;
}
export interface Job {
  id: number;
  kind: string;
  data_date: string;
  status: string;
  attempts: number;
  created_at: string;
  updated_at: string;
}
export interface CollectionLog {
  id: number;
  job_id: number;
  source: string;
  status: string;
  message: string;
  count: number;
  created_at: string;
}
export const labels: Record<string, string> = {
  ready: "已接入",
  observed: "原始观测",
  unconfigured: "未配置",
  disabled: "未启用",
  error: "采集失败",
  partial: "部分数据缺失",
  no_data: "来源无记录",
  insufficient: "数据不足",
  queued: "排队中",
  running: "执行中",
  retry: "等待重试",
  skipped: "已跳过",
  success: "已完成",
  failed: "失败",
  cached: "使用缓存",
  Unclassified: "待分类",
  Scheduled: "未开赛",
  InProgress: "进行中",
  Final: "已结束",
  "F/OT": "加时结束",
  Postponed: "延期",
  Canceled: "取消",
  Suspended: "暂停",
  Delayed: "延迟",
  Unknown: "待确认",
};
export const metrics: Record<string, string> = {
  Points: "得分",
  Assists: "助攻",
  Rebounds: "篮板",
  ThreePointersMade: "三分命中",
  ThreePointersAttempted: "三分出手",
  ThreePointersPercentage: "三分命中率",
  Games: "出场",
  PassingYards: "传球码数",
  PassingTouchdowns: "传球达阵",
  RushingYards: "冲球码数",
  ReceivingYards: "接球码数",
  Touchdowns: "达阵",
  Minutes: "时间",
  Steals: "抢断",
  BlockedShots: "盖帽",
  Turnovers: "失误",
  FieldGoalsPercentage: "投篮命中率",
  TotalYards: "总码数",
  FirstDowns: "首攻",
  TimeOfPossession: "控球时间",
};
export const label = (value: string) =>
  value === "pending"
    ? "待采集"
    : value === "stale"
      ? "数据已过期"
      : labels[value] || value;
export const fmt = (value: number | string | null | undefined) =>
  value == null
    ? "—"
    : typeof value === "number"
      ? value.toLocaleString("zh-CN", { maximumFractionDigits: 2 })
      : value;
export function time(
  value: string | null | undefined,
  zone = "America/New_York",
) {
  if (!value) return "时间待定";
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "时间待确认"
    : new Intl.DateTimeFormat("zh-CN", {
        timeZone: zone,
        month: "2-digit",
        day: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
        timeZoneName: "short",
        hour12: false,
      }).format(date);
}
export function logo(value: string | null) {
  try {
    return value &&
      [
        "upload.wikimedia.org",
        "s3-us-west-2.amazonaws.com",
        "static.sportsdata.io",
      ].includes(new URL(value).hostname)
      ? value
      : undefined;
  } catch {
    return undefined;
  }
}
