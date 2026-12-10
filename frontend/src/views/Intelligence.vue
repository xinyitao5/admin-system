<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import { ElMessage } from "element-plus";
import { useRoute } from "vue-router";
import { api, messageOf } from "../api";
import { useAuth } from "../stores/auth";
import ReportPanel from "../intelligence/ReportPanel.vue";
import { label, time, type Dashboard } from "../intelligence/types";
import "../intelligence/intelligence.css";

const auth = useAuth();
const route = useRoute();
const zone = "America/New_York";
const day = ref(
  typeof route.query.day === "string" && /^\d{4}-\d{2}-\d{2}$/.test(route.query.day)
    ? route.query.day
    : "",
);
const data = ref<Dashboard | null>(null);
const loading = ref(false);
const error = ref("");
const history = ref<{ data_date: string; status: string }[]>([]);
const reportSection = ref<HTMLElement | null>(null);
const selected = computed(() => data.value?.data_date === day.value ? data.value : null);
const topics = computed(() => selected.value?.topics.slice(0, 10) ?? []);
const google = computed(() => data.value?.sources.find((source) => source.id === "google_trends"));
const openai = computed(() => data.value?.sources.find((source) => source.id === "openai"));
const report = computed(() => selected.value?.report ?? null);
const historyDates = computed(() => [
  ...new Set([day.value, ...history.value.map((item) => item.data_date)].filter(Boolean)),
]);

let timer: ReturnType<typeof setInterval> | undefined;
let revision = 0;

async function load(quiet = false) {
  if (quiet && loading.value) return;
  const current = ++revision;
  if (!quiet) loading.value = true;
  try {
    const query = new URLSearchParams();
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

async function loadHistory() {
  try {
    const result = await api<{ items: typeof history.value }>("/intelligence/reports");
    history.value = result.items;
  } catch {
    // 日报正文和搜索榜使用独立接口，历史列表暂时不可用时仍可通过日期查看。
  }
}

async function update() {
  try {
    const result = await api<{ message: string }>("/intelligence/update", "POST");
    ElMessage.success(result.message);
  } catch (e) {
    ElMessage.error(messageOf(e));
  }
}

function selectReport(event: Event) {
  const date = (event.target as HTMLSelectElement).value;
  if (date) {
    day.value = date;
    void load();
  }
}

onMounted(() => {
  if (route.query.tab === "report") reportSection.value?.scrollIntoView();
  void load();
  void loadHistory();
  timer = setInterval(() => {
    if (!document.hidden) {
      void load(true);
      void loadHistory();
    }
  }, 30_000);
});
onUnmounted(() => {
  if (timer) clearInterval(timer);
  revision++;
});
</script>

<template>
  <div class="intelligence intel-daily" :aria-busy="loading">
    <header class="intel-heading">
      <div>
        <div class="intel-eyebrow">US MARKET DAILY INTELLIGENCE</div>
        <h1>美国市场每日热点监控中心</h1>
      </div>
      <div class="intel-actions">
        <button :disabled="loading" @click="load()">
          {{ loading ? "正在刷新…" : "刷新" }}
        </button>
        <template v-if="auth.user?.role === 'admin'">
          <RouterLink class="intel-button" to="/intelligence/admin">热点管理</RouterLink>
          <button class="primary" @click="update">立即更新</button>
        </template>
      </div>
    </header>
    <p v-if="error" role="alert" class="intel-error">
      {{ error }} <button @click="load()">重试</button>
    </p>
    <div class="intel-filters intel-daily-filters">
      <label>
        美国数据日期
        <input type="date" v-model="day" :max="data?.today" @change="load()" />
      </label>
      <span class="intel-note">按美国东部日期</span>
    </div>
    <div class="intel-daily-grid">
      <section class="intel-panel" aria-labelledby="top-search-heading">
        <div class="intel-daily-panel-heading">
          <h2 id="top-search-heading">
            {{ day && data?.today && day !== data.today ? "美国热点 TOP 10" : "今日美国热点 TOP 10" }}
          </h2>
          <a v-if="google" :href="google.url" target="_blank" rel="noopener noreferrer">
            Google Trends ↗
          </a>
        </div>
        <p v-if="google" class="intel-note intel-daily-meta">
          {{ label(google.status) }} · 最后成功采集
          {{ google.last_success_at ? time(google.last_success_at, zone) : "暂无记录" }}
        </p>
        <ol v-if="topics.length" class="intel-ranking intel-daily-ranking">
          <li v-for="(topic, index) in topics" :key="topic.id">
            <span class="rank" aria-hidden="true">{{ String(index + 1).padStart(2, "0") }}</span>
            <div class="keyword">
              <a :href="topic.url" target="_blank" rel="noopener noreferrer">{{ topic.keyword }} ↗</a>
              <small v-if="topic.translation">{{ topic.translation }}</small>
            </div>
            <small v-if="topic.heat" :title="topic.heat_unit">{{ topic.heat }}</small>
          </li>
        </ol>
        <div v-else class="intel-empty">
          {{ loading ? "正在读取搜索热点…" : "暂无搜索榜数据。等待所选日期的 Google Trends 快照。" }}
        </div>
        <p v-if="topics.length" class="intel-note intel-daily-meta">
          流量为 Google Trends 提供的近似区间，榜单按采集快照排序。
        </p>
      </section>

      <section ref="reportSection" class="intel-panel intel-daily-report" aria-labelledby="ai-report-heading">
        <div class="intel-daily-panel-heading">
          <h2 id="ai-report-heading">AI 每日热点分析</h2>
          <select
            v-if="historyDates.length > 1"
            aria-label="历史日报日期"
            :value="day"
            @change="selectReport"
          >
            <option v-for="date in historyDates" :key="date" :value="date">{{ date }}</option>
          </select>
        </div>
        <p v-if="openai" class="intel-note intel-daily-meta">
          OpenAI · {{ label(openai.status) }}
          <template v-if="openai.last_success_at && !report">
            · 最后成功生成 {{ time(openai.last_success_at, zone) }}
          </template>
        </p>
        <ReportPanel :report="report" :loading="loading" />
      </section>
    </div>
  </div>
</template>
