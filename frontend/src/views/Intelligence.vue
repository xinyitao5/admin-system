<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import { ElMessage } from "element-plus";
import { useAuth } from "../stores/auth";
import { useRoute } from "vue-router";
import { api, messageOf } from "../api";
import GamesPanel from "../intelligence/GamesPanel.vue";
import ReportPanel from "../intelligence/ReportPanel.vue";
import {
  fmt,
  label,
  logo,
  metrics,
  time,
  type Dashboard,
  type Game,
  type Report,
  type Topic,
} from "../intelligence/types";
import "../intelligence/intelligence.css";
const auth = useAuth();
const route = useRoute();
const data = ref<Dashboard | null>(null),
  loading = ref(false),
  error = ref("");
const day = ref(""),
  q = ref(""),
  category = ref(""),
  zone = ref("America/New_York");
const tab = ref("search"),
  league = ref("nba"),
  gameFilter = ref("all"),
  conference = ref(""),
  socialCategory = ref("");
if (
  typeof route.query.day === "string" &&
  /^\d{4}-\d{2}-\d{2}$/.test(route.query.day)
)
  day.value = route.query.day;
if (route.query.tab === "report") tab.value = "report";
const history = ref<{ data_date: string; status: string }[]>([]),
  report = computed<Report | null>(() => data.value?.report || null);
let timer: ReturnType<typeof setInterval> | undefined,
  revision = 0;
async function load(quiet = false) {
  const current = ++revision;
  if (!quiet) loading.value = true;
  try {
    const query = new URLSearchParams({ q: q.value, category: category.value });
    if (day.value) query.set("day", day.value);
    const response = await api<Dashboard>("/intelligence/dashboard?" + query);
    if (current !== revision) return;
    data.value = response;
    day.value ||= response.data_date;
    error.value = "";
  } catch (e) {
    if (current === revision) error.value = messageOf(e);
  } finally {
    if (current === revision) loading.value = false;
  }
}
async function update() {
  try {
    const result = await api<{ message: string }>(
      "/intelligence/update",
      "POST",
    );
    ElMessage.success(result.message);
  } catch (e) {
    ElMessage.error(messageOf(e));
  }
}
onMounted(() => {
  void load();
  void api<{ items: typeof history.value }>("/intelligence/reports")
    .then((r) => (history.value = r.items))
    .catch(() => {});
  timer = setInterval(() => {
    if (!document.hidden) void load(true);
  }, 30000);
});
onUnmounted(() => {
  if (timer) clearInterval(timer);
  revision++;
});
const nbaToday = computed(
  () =>
    data.value?.games
      .filter((g) => g.league === "nba" && g.data_date === day.value)
      .slice(0, 4) || [],
);
const nflLatest = computed(() =>
  [...(data.value?.games || [])]
    .filter((g) => g.league === "nfl" && g.data_date <= day.value)
    .sort((a, b) => (b.starts_at || "").localeCompare(a.starts_at || ""))
    .slice(0, 3),
);
const activeLeague = computed(() => data.value?.leagues[league.value]);
const games = computed(() =>
  (data.value?.games || []).filter(
    (g) =>
      g.league === league.value &&
      (gameFilter.value === "all" ||
        (gameFilter.value === "today" && g.data_date === day.value) ||
        (gameFilter.value === "live" && g.game_status === "InProgress") ||
        (gameFilter.value === "results" &&
          ["Final", "F/OT"].includes(g.game_status)) ||
        (gameFilter.value === "upcoming" &&
          g.data_date >= day.value &&
          !["Final", "F/OT"].includes(g.game_status))),
  ),
);
const teams = computed(() =>
  [...(activeLeague.value?.teams || [])]
    .filter((t) => !conference.value || t.conference === conference.value)
    .sort(
      (a, b) => Number(b.standing?.Wins || 0) - Number(a.standing?.Wins || 0),
    ),
);
const conferences = computed(() => [
  ...new Set(
    activeLeague.value?.teams
      .map((t) => t.conference)
      .filter((x): x is string => !!x),
  ),
]);
const calendar = computed(() =>
  Array.from({ length: 7 }, (_, i) => {
    const date = new Date(day.value + "T12:00:00Z");
    date.setUTCDate(date.getUTCDate() + i);
    const key = Number.isNaN(date.getTime())
      ? ""
      : date.toISOString().slice(0, 10);
    return {
      date: key,
      games:
        data.value?.games.filter(
          (g) => g.league === league.value && g.data_date === key,
        ) || [],
    };
  }),
);
const social = computed(
  () =>
    data.value?.social.filter(
      (s) => !socialCategory.value || s.category === socialCategory.value,
    ) || [],
);
function points(topic: Topic) {
  const rows =
    data.value?.topic_history.filter(
      (t) => t.external_id === topic.external_id,
    ) || [];
  return rows
    .map(
      (t, i) =>
        `${rows.length > 1 ? (i / (rows.length - 1)) * 116 + 2 : 60},${2 + ((t.rank - 1) / 19) * 30}`,
    )
    .join(" ");
}
function historyCount(topic: Topic) {
  return (
    data.value?.topic_history.filter((t) => t.external_id === topic.external_id)
      .length || 0
  );
}
function today(g: Game) {
  return time(g.starts_at, zone.value);
}
async function showReport(date: string) {
  day.value = date;
  tab.value = "report";
  await load();
}
</script>
<template>
  <div class="intelligence" :aria-busy="loading">
    <div class="intel-heading">
      <div>
        <div class="intel-eyebrow">US MARKET DAILY INTELLIGENCE</div>
        <h1>美国市场每日热点监控中心</h1>
        <p class="intel-note">
          聚合搜索、体育与社交内容 · 原始数据可追溯 · 中文 AI 分析
        </p>
      </div>
      <div class="intel-actions">
        <button @click="load()" :disabled="loading">
          {{ loading ? "正在刷新…" : "刷新页面" }}</button
        ><template v-if="auth.user?.role === 'admin'"
          ><button class="primary" @click="update">立即更新</button
          ><RouterLink class="intel-button" to="/intelligence/admin"
            >热点管理</RouterLink
          ></template
        >
      </div>
    </div>
    <p v-if="error" role="alert" class="intel-error">
      {{ error }} <button @click="load()">重试</button>
    </p>
    <form class="intel-filters" @submit.prevent="load()">
      <label
        >美国数据日期
        <input
          type="date"
          aria-label="美国数据日期"
          v-model="day"
          @change="load()" /></label
      ><select aria-label="赛事显示时区" v-model="zone">
        <option value="America/New_York">美国东部 · America/New_York</option>
        <option value="Asia/Singapore">新加坡 · Asia/Singapore</option></select
      ><span class="intel-note"
        >日期按美国东部划分，比分不会随时区切换改变。</span
      >
    </form>
    <div class="intel-sources">
      <div
        v-for="source in data?.sources"
        :key="source.id"
        :class="['intel-source', source.status]"
        :title="`${source.message}；最后成功：${source.last_success_at ? time(source.last_success_at, zone) : '尚无成功采集'}`"
      >
        <i></i><span>{{ source.name }} · {{ label(source.status) }}</span>
      </div>
    </div>
    <div class="intel-overview">
      <section class="intel-panel">
        <div class="intel-subtitle">US SEARCH PULSE</div>
        <h2>今日美国热点 TOP 10 <span class="intel-badge">搜索</span></h2>
        <div v-if="!data?.topics.length" class="intel-empty">
          暂无搜索榜数据。Google Trends RSS 连接成功后展示真实关键词。
        </div>
        <ol v-else class="intel-ranking">
          <li
            v-for="(topic, index) in data.topics.slice(0, 10)"
            :key="topic.id"
          >
            <span class="rank">{{ String(index + 1).padStart(2, "0") }}</span>
            <div class="keyword">
              <a :href="topic.url" target="_blank" rel="noopener noreferrer">{{
                topic.keyword
              }}</a
              ><small>{{ topic.translation || "中文待翻译" }}</small>
            </div>
            <small>{{ topic.heat || "—" }}</small>
          </li>
        </ol>
      </section>
      <section class="intel-panel">
        <div class="intel-subtitle">BASKETBALL</div>
        <h2>
          NBA 今日赛事
          <small>{{ nbaToday.length ? "已采集" : "暂无记录" }}</small>
        </h2>
        <GamesPanel :games="nbaToday" :zone="zone" compact /><button
          style="margin-top: 12px"
          @click="
            tab = 'sports';
            league = 'nba';
            gameFilter = 'today';
          "
        >
          查看全部 NBA
        </button>
      </section>
      <section class="intel-panel">
        <div class="intel-subtitle">FOOTBALL</div>
        <h2>NFL 最新赛况</h2>
        <GamesPanel :games="nflLatest" :zone="zone" compact /><button
          style="margin-top: 12px"
          @click="
            tab = 'sports';
            league = 'nfl';
            gameFilter = 'all';
          "
        >
          查看全部 NFL
        </button>
      </section>
      <section class="intel-panel">
        <div class="intel-subtitle">AI DAILY BRIEF</div>
        <h2>今日 AI 热点摘要 <span class="intel-badge">分析</span></h2>
        <ReportPanel :report="report" compact /><button
          v-if="report"
          @click="tab = 'report'"
        >
          阅读完整报告
        </button>
      </section>
    </div>
    <nav class="intel-tabs" aria-label="热点详情">
      <button
        v-for="item in [
          ['search', '搜索趋势'],
          ['sports', 'NBA / NFL 赛事'],
          ['social', '社交媒体'],
          ['report', 'AI 日报与历史'],
        ]"
        :key="item[0]"
        :class="{ active: tab === item[0] }"
        @click="tab = item[0]"
      >
        {{ item[1] }}
      </button>
    </nav>
    <section v-if="tab === 'search'" class="intel-panel">
      <h2>美国搜索 TOP 20</h2>
      <form class="intel-filters" @submit.prevent="load()">
        <input
          v-model="q"
          aria-label="搜索英文关键词"
          placeholder="搜索英文关键词…"
        /><select v-model="category" aria-label="热点分类">
          <option value="">全部分类</option>
          <option value="Unclassified">待分类</option>
          <option v-for="c in data?.categories" :key="c">
            {{ c }}
          </option></select
        ><button type="submit">筛选</button
        ><button
          type="button"
          @click="
            q = '';
            category = '';
            load();
          "
        >
          重置
        </button>
      </form>
      <p class="intel-note">
        {{ data?.snapshot_notice }} 中文翻译及自动分类属于 AI
        加工，待分类不代表数据源提供了分类。
      </p>
      <div class="intel-table-wrap">
        <table class="intel-table">
          <thead>
            <tr>
              <th>榜单排名</th>
              <th>英文关键词 / 中文</th>
              <th>分类</th>
              <th>近似热度</th>
              <th>变化</th>
              <th>14天排名轨迹</th>
              <th>采集时间</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="topic in data?.topics" :key="topic.id">
              <td>{{ topic.rank }}</td>
              <td class="wrap">
                <a :href="topic.url" target="_blank" rel="noopener noreferrer"
                  >{{ topic.keyword }} ↗</a
                ><small>{{
                  topic.translation
                    ? topic.translation + " · AI 翻译"
                    : "未配置 AI 翻译 / 尚未生成日报"
                }}</small>
              </td>
              <td>{{ label(topic.category) }}</td>
              <td>{{ topic.heat || "来源未提供" }}</td>
              <td>
                {{
                  topic.change == null ? "来源未提供" : fmt(topic.change) + "%"
                }}
              </td>
              <td>
                <svg
                  v-if="historyCount(topic) > 1"
                  class="intel-spark"
                  viewBox="0 0 120 36"
                  role="img"
                  :aria-label="topic.keyword + ' 历史排名，越高越热门'"
                >
                  <polyline
                    :points="points(topic)"
                    fill="none"
                    stroke="#76a3ff"
                    stroke-width="2"
                  /></svg
                ><small v-else>积累两个采集日后显示</small>
              </td>
              <td>{{ time(topic.collected_at, zone) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <div v-if="!data?.topics.length" class="intel-empty">
        所选日期或筛选条件下没有已采集记录。
      </div>
    </section>
    <template v-if="tab === 'sports'"
      ><div class="intel-filters">
        <select
          v-model="league"
          aria-label="选择联赛"
          @change="conference = ''"
        >
          <option value="nba">NBA</option>
          <option value="nfl">NFL</option></select
        ><select v-model="gameFilter" aria-label="赛事状态">
          <option value="all">最近与未来7天</option>
          <option value="today">所选日期</option>
          <option value="live">进行中</option>
          <option value="results">最近赛果</option>
          <option value="upcoming">即将开始</option></select
        ><span class="intel-note">{{ zone }} · 具体开赛时间以卡片为准</span>
      </div>
      <div class="intel-grid">
        <section class="intel-panel">
          <h2>
            {{ league.toUpperCase() }} 比赛 <small>点击查看技术统计</small>
          </h2>
          <GamesPanel :games="games" :zone="zone" />
        </section>
        <section class="intel-panel">
          <h2>
            球队与分区排名
            <small>{{ activeLeague?.standings_date || "暂无排名快照" }}</small>
          </h2>
          <select v-model="conference" aria-label="按分区筛选">
            <option value="">全部联盟 / 分区</option>
            <option v-for="c in conferences" :key="c">{{ c }}</option>
          </select>
          <div class="intel-table-wrap">
            <table class="intel-table">
              <thead>
                <tr>
                  <th>球队</th>
                  <th>联盟 / 分区</th>
                  <th>胜 / 负</th>
                  <th>联盟排名</th>
                  <th>分区排名</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="team in teams" :key="team.id">
                  <td>
                    <div class="intel-team">
                      <img
                        v-if="logo(team.logo)"
                        :src="logo(team.logo)"
                        alt=""
                        loading="lazy"
                        referrerpolicy="no-referrer"
                      /><span v-else class="initial">{{ team.key }}</span
                      >{{ team.name }}
                    </div>
                  </td>
                  <td>
                    {{ team.conference || "—" }} / {{ team.division || "—" }}
                  </td>
                  <td>
                    {{ fmt(team.standing?.Wins) }} /
                    {{ fmt(team.standing?.Losses) }}
                  </td>
                  <td>{{ fmt(team.standing?.ConferenceRank) }}</td>
                  <td>{{ fmt(team.standing?.DivisionRank) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <div v-if="!teams.length" class="intel-empty">
            暂无已授权的球队排名。
          </div>
          <p class="intel-note">
            排名为标注日期的真实快照；赛季累计统计由 SportsDataIO 提供。
          </p>
        </section>
      </div>
      <section class="intel-panel">
        <h2>未来7天赛事日历</h2>
        <div class="intel-calendar">
          <div v-for="entry in calendar" :key="entry.date">
            <h3>{{ entry.date }}</h3>
            <GamesPanel
              v-if="entry.games.length"
              :games="entry.games"
              :zone="zone"
              compact
            /><small v-else>没有已采集赛程</small>
          </div>
        </div>
      </section>
      <div class="intel-grid">
        <section
          v-for="(players, metric) in activeLeague?.leaderboards"
          :key="metric"
          class="intel-panel"
        >
          <h2>
            {{ metrics[String(metric)] || metric }}榜 <small>赛季累计</small>
          </h2>
          <div class="intel-table-wrap">
            <table class="intel-table">
              <thead>
                <tr>
                  <th>排名</th>
                  <th>球员</th>
                  <th>球队</th>
                  <th>数值</th>
                  <th>数据日期</th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="(player, index) in players"
                  :key="player.name + player.team"
                >
                  <td>{{ index + 1 }}</td>
                  <td>{{ player.name }}</td>
                  <td>{{ player.team }}</td>
                  <td>{{ fmt(player.stats[String(metric)]) }}</td>
                  <td>{{ player.data_date }}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <div v-if="!players.length" class="intel-empty">
            该统计未接入或当前没有记录。
          </div>
        </section>
      </div>
      <div class="intel-grid">
        <section class="intel-panel">
          <h2>球队与球员新闻</h2>
          <ul class="intel-news">
            <li v-for="news in activeLeague?.news" :key="news.id">
              <a
                v-if="news.url"
                :href="news.url"
                target="_blank"
                rel="noopener noreferrer"
                >{{ news.title }} ↗</a
              ><span v-else>{{ news.title }}</span
              ><small
                >{{ news.team || league.toUpperCase() }} · 采集
                {{ time(news.collected_at, zone) }}</small
              >
            </li>
          </ul>
          <div v-if="!activeLeague?.news.length" class="intel-empty">
            暂无已采集的授权新闻。
          </div>
        </section>
        <section class="intel-panel">
          <h2>近期热门球队 / 球员</h2>
          <p class="intel-note">{{ activeLeague?.popularity_basis }}</p>
          <ol class="intel-ranking">
            <li v-for="team in activeLeague?.hot_teams" :key="team[0]">
              <b>{{ team[0] }}</b
              ><small>{{ team[1] }} 次提及</small>
            </li>
            <li v-for="player in activeLeague?.hot_players" :key="player.name">
              <b>{{ player.name }}</b
              ><small>{{ player.mentions }} 次提及</small>
            </li>
          </ol>
          <div
            v-if="
              !activeLeague?.hot_teams.length &&
              !activeLeague?.hot_players.length
            "
            class="intel-empty"
          >
            新闻样本不足，暂不生成热度排名。
          </div>
        </section>
      </div>
    </template>
    <section v-if="tab === 'social'" class="intel-panel">
      <h2>美国社交媒体热门内容</h2>
      <div class="intel-filters">
        <select v-model="socialCategory" aria-label="社交内容分类">
          <option value="">全部内容</option>
          <option>Sports</option>
          <option>Entertainment</option>
          <option>Technology</option>
        </select>
      </div>
      <p class="intel-note">
        YouTube 为美国 mostPopular 榜及体育、娱乐分类榜。YouTube
        只展示平台原始播放量和点赞量，不生成派生热度或变化指标。TikTok
        需要单独的合法榜单授权。
      </p>
      <div class="intel-table-wrap">
        <table class="intel-table">
          <thead>
            <tr>
              <th>来源</th>
              <th>标题</th>
              <th>分类</th>
              <th>播放量</th>
              <th>点赞量</th>
              <th>平台热度变化</th>
              <th>发布时间</th>
              <th>更新时间</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="content in social" :key="content.id">
              <td>{{ content.source === "youtube" ? "YouTube" : "TikTok" }}</td>
              <td class="wrap">
                <a :href="content.url" target="_blank" rel="noopener noreferrer"
                  >{{ content.title }} ↗</a
                >
              </td>
              <td>{{ label(content.category) }}</td>
              <td>{{ fmt(content.views) }}</td>
              <td>{{ fmt(content.likes) }}</td>
              <td>
                {{
                  content.change == null
                    ? "数据源未提供"
                    : fmt(content.change) + "%"
                }}
              </td>
              <td>{{ time(content.published_at, zone) }}</td>
              <td>{{ time(content.collected_at, zone) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <div v-if="!social.length" class="intel-empty">
        暂无真实社交榜单。请在热点管理中配置并启用数据源。
      </div>
    </section>
    <section v-if="tab === 'report'" class="intel-panel">
      <h2>
        AI 每日热点分析 <small>{{ day }}</small>
      </h2>
      <div class="intel-history">
        <button
          v-for="item in history"
          :key="item.data_date"
          @click="showReport(item.data_date)"
        >
          {{ item.data_date }} · {{ label(item.status) }}
        </button>
      </div>
      <ReportPanel :report="report" />
      <h3 v-if="report?.evidence.length">原始观测索引 · 与 AI 分析分开</h3>
      <div v-if="report" class="intel-table-wrap">
        <table class="intel-table">
          <thead>
            <tr>
              <th>证据</th>
              <th>原始主题</th>
              <th>数据日期</th>
              <th>采集时间</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="e in report.evidence" :key="e.ref">
              <td>{{ e.ref }}</td>
              <td class="wrap">
                <a
                  v-if="e.url"
                  :href="e.url"
                  target="_blank"
                  rel="noopener noreferrer"
                  >{{ e.keyword || e.title || e.name || e.kind }}</a
                ><span v-else>{{
                  e.keyword || e.title || e.name || e.kind
                }}</span>
              </td>
              <td>{{ e.data_date }}</td>
              <td>{{ time(e.collected_at, zone) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
    <section class="intel-panel">
      <h2>数据新鲜度与来源</h2>
      <div class="intel-table-wrap">
        <table class="intel-table">
          <thead>
            <tr>
              <th>数据源</th>
              <th>当前状态</th>
              <th>最后成功采集</th>
              <th>最近尝试</th>
              <th>说明</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="source in data?.sources" :key="source.id">
              <td>
                <a
                  :href="source.url"
                  target="_blank"
                  rel="noopener noreferrer"
                  >{{ source.name }}</a
                >
              </td>
              <td>{{ label(source.status) }}</td>
              <td>
                {{
                  source.last_success_at
                    ? time(source.last_success_at, zone)
                    : "从未成功"
                }}
              </td>
              <td>
                {{
                  source.last_attempt_at
                    ? time(source.last_attempt_at, zone)
                    : "尚未执行"
                }}
              </td>
              <td class="wrap">{{ source.message }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </div>
</template>
