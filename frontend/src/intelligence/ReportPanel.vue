<script setup lang="ts">
import { computed } from "vue";
import { label, logo, time, type Evidence, type Report } from "./types";
import ReportClaims from "./ReportClaims.vue";

const props = defineProps<{ report: Report | null; loading: boolean }>();
const east = "America/New_York";
const singapore = "Asia/Singapore";
const sports = {
  "NFL赛事热点分析": { name: "NFL", id: "nfl" },
  "NBA赛事热点分析": { name: "NBA", id: "nba" },
} as const;

const evidence = computed(() => props.report?.evidence ?? []);
const byRef = computed(() => new Map(evidence.value.map((item) => [item.ref, item])));
const teams = computed(() => new Map(
  evidence.value
    .filter((item) => item.kind === "teams")
    .map((item) => [`${item.league}:${item.season}:${item.key}`, item]),
));

function team(game: Evidence, code: string | null | undefined) {
  return teams.value.get(`${game.league}:${game.season}:${code}`);
}

function matchup(game: Evidence) {
  return `${team(game, game.away)?.name || game.away || "客队待定"} vs ${team(game, game.home)?.name || game.home || "主队待定"}`;
}

function sourceTitle(item: Evidence) {
  return item.kind === "games" ? matchup(item) : item.keyword || item.title || item.name || item.ref;
}

function record(item: Evidence) {
  const stats = item.standing;
  if (stats?.Wins == null || stats.Losses == null) return null;
  return `${stats.Wins} 胜 ${stats.Losses} 负${stats.Ties ? ` ${stats.Ties} 平` : ""}`;
}

const sections = computed(() => {
  const report = props.report;
  if (!report) return [];
  const days = new Date(report.data_date + "T12:00:00Z");
  days.setUTCDate(days.getUTCDate() + 6);
  const lastDay = days.toISOString().slice(0, 10);
  const [overview, ...details] = report.sections;
  if (!overview) return [];
  const featuredSections = details.filter((section) => section.title in sports);
  return [overview, ...featuredSections, ...details.filter((section) => !(section.title in sports))].map((section) => {
    const league = sports[section.title as keyof typeof sports];
    const games = league ? evidence.value.filter(
      (item) => item.kind === "games" && item.league === league.id,
    ) : [];
    const cited = new Set(
      section.claims.filter((claim) => !claim.insufficient).flatMap((claim) => claim.sources),
    );
    const featured = [...cited].map((ref) => byRef.value.get(ref)).find(
      (item) => item?.kind === "games" && item.league === league?.id,
    );
    const schedule = games
      .filter((item) =>
        item.ref !== featured?.ref &&
        item.data_date >= report.data_date && item.data_date <= lastDay &&
        !["Final", "F/OT", "Canceled"].includes(item.game_status ?? ""),
      )
      .sort((a, b) => (a.starts_at ?? a.data_date).localeCompare(b.starts_at ?? b.data_date))
      .slice(0, 6);
    const matchupTeams = featured
      ? [team(featured, featured.away), team(featured, featured.home)].filter(
        (item): item is Evidence => !!item,
      )
      : [];
    return {
      ...section,
      claims: section === overview ? section.claims.slice(0, 3) : section.claims,
      more: section === overview ? section.claims.slice(3) : [],
      league,
      featured,
      schedule,
      logos: matchupTeams.map((item) => logo(item.logo ?? null)).filter(Boolean),
      standings: matchupTeams.flatMap((item) => {
        const result = record(item);
        return result && item.name ? [{ name: item.name, result, ref: item.ref }] : [];
      }),
      hasScore: featured?.home_score != null && featured.away_score != null &&
        ["Final", "F/OT", "InProgress", "Suspended"].includes(featured.game_status ?? ""),
    };
  });
});
</script>

<template>
  <div v-if="!report" class="intel-empty">
    {{ loading ? "正在读取日报…" : "所选日期暂无 AI 日报。报告生成后会在此显示。" }}
  </div>
  <div v-else-if="report.status === 'insufficient'" class="intel-empty">
    所选日期的采集数据不足，暂时无法形成分析。
  </div>
  <div v-else class="intel-report">
    <p class="intel-note intel-daily-meta">
      生成于 {{ time(report.generated_at, east) }}
    </p>
    <section v-for="section in sections" :key="section.title" class="intel-brief-section">
      <h3>{{ section.league ? section.league.name + " 近期焦点比赛" : section.title }}</h3>
      <article v-if="section.featured" class="intel-match-brief">
        <div v-if="section.logos.length" class="intel-match-logos" aria-hidden="true">
          <img v-for="(url, index) in section.logos" :key="index" :src="url" alt="" loading="lazy" referrerpolicy="no-referrer" />
        </div>
        <h4>
          <RouterLink v-if="section.featured.id" :to="`/intelligence/games/${section.featured.id}`">
            {{ matchup(section.featured) }}
          </RouterLink>
          <template v-else>{{ matchup(section.featured) }}</template>
        </h4>
        <div class="intel-match-status">
          <span class="intel-badge">{{ label(section.featured.game_status || "Unknown") }}</span>
          <span v-if="section.hasScore" class="intel-match-score">{{ section.featured.away_score }} : {{ section.featured.home_score }}</span>
        </div>
        <dl>
          <div v-if="section.featured.week">
            <dt>赛事周次</dt><dd>{{ section.league?.name }} 第 {{ section.featured.week }} 周</dd>
          </div>
          <div v-for="standing in section.standings" :key="standing.ref">
            <dt>{{ standing.name }}</dt><dd>{{ standing.result }}</dd>
          </div>
          <div>
            <dt>美国东部时间</dt><dd>{{ time(section.featured.starts_at, east) }}</dd>
          </div>
          <div>
            <dt>新加坡时间</dt><dd>{{ time(section.featured.starts_at, singapore) }}</dd>
          </div>
        </dl>
        <small>
          数据更新 {{ time(section.featured.collected_at, east) }}
          <a v-if="section.featured.url" :href="section.featured.url" target="_blank" rel="noopener noreferrer">赛事数据来源 ↗</a>
        </small>
      </article>
      <p v-else-if="section.league" class="intel-note intel-daily-meta">暂无可核实的焦点对阵与比分。</p>
      <ReportClaims :claims="section.claims" :evidence="byRef" :source-title="sourceTitle" />
      <details v-if="section.more.length" class="intel-report-evidence">
        <summary>展开其他热门话题</summary>
        <ReportClaims :claims="section.more" :evidence="byRef" :source-title="sourceTitle" :start="4" />
      </details>
      <template v-if="section.schedule.length">
        <h4 class="intel-schedule-heading">{{ section.featured ? "其他值得关注的赛程" : "近期已采集赛程" }}</h4>
        <div class="intel-table-wrap">
          <table class="intel-table intel-brief-schedule">
            <thead><tr><th>对阵</th><th>美东时间</th><th>新加坡时间</th><th>状态</th></tr></thead>
            <tbody>
              <tr v-for="game in section.schedule" :key="game.ref">
                <td class="wrap">
                  <RouterLink v-if="game.id" :to="`/intelligence/games/${game.id}`">{{ matchup(game) }}</RouterLink>
                  <template v-else>{{ matchup(game) }}</template>
                </td>
                <td>{{ time(game.starts_at, east) }}</td>
                <td>{{ time(game.starts_at, singapore) }}</td>
                <td>{{ label(game.game_status || "Unknown") }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </template>
    </section>
    <details v-if="evidence.length" class="intel-report-evidence">
      <summary>原始观测与来源</summary>
      <ul>
        <li v-for="item in evidence" :key="item.ref">
          <a v-if="item.url" :href="item.url" target="_blank" rel="noopener noreferrer">{{ sourceTitle(item) }} ↗</a>
          <span v-else>{{ sourceTitle(item) }}</span>
          <small>{{ item.data_date }} · 采集 {{ time(item.collected_at, east) }}</small>
        </li>
      </ul>
    </details>
  </div>
</template>
