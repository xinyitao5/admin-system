<script setup lang="ts">
import { onMounted, onUnmounted, ref } from "vue";
import { ElMessage } from "element-plus";
import { api, messageOf } from "../api";
import {
  label,
  time,
  type CollectionLog,
  type Job,
  type Settings,
  type Source,
  type Topic,
} from "../intelligence/types";
import "../intelligence/intelligence.css";
const config = ref<Settings | null>(null),
  sources = ref<Source[]>([]),
  jobs = ref<Job[]>([]),
  logs = ref<CollectionLog[]>([]);
const reports = ref<
  { data_date: string; status: string; model: string | null }[]
>([]);
const error = ref(""),
  busy = ref(false),
  extraCategories = ref("");
const page = ref(1),
  logTotal = ref(0),
  reportPage = ref(1),
  reportTotal = ref(0),
  topics = ref<Topic[]>([]),
  topicDate = ref("");
let timer: ReturnType<typeof setInterval> | undefined;
async function refresh(initial = false) {
  try {
    const [management, logData, reportData] = await Promise.all([
      api<{ settings: Settings; sources: Source[]; jobs: Job[] }>(
        "/intelligence/admin",
      ),
      api<{ items: CollectionLog[]; total: number }>(
        `/intelligence/logs?page=${page.value}`,
      ),
      api<{ items: typeof reports.value; total: number }>(
        `/intelligence/reports?page=${reportPage.value}`,
      ),
    ]);
    if (initial || !config.value) {
      config.value = management.settings;
      extraCategories.value = management.settings.categories.join("\n");
      sources.value = management.sources;
    } else {
      for (const source of sources.value) {
        const updated = management.sources.find((s) => s.id === source.id);
        if (updated)
          Object.assign(source, {
            status: updated.status,
            message: updated.message,
            last_success_at: updated.last_success_at,
            last_attempt_at: updated.last_attempt_at,
            env: updated.env,
            missing: updated.missing,
          });
      }
    }
    jobs.value = management.jobs;
    logs.value = logData.items;
    logTotal.value = logData.total;
    reports.value = reportData.items;
    reportTotal.value = reportData.total;
    error.value = "";
  } catch (e) {
    error.value = messageOf(e);
  }
}
async function saveSettings() {
  if (!config.value) return;
  busy.value = true;
  try {
    await api("/intelligence/settings", "PUT", {
      ...config.value,
      categories: extraCategories.value
        .split(/\n/)
        .map((s) => s.trim())
        .filter(Boolean),
    });
    ElMessage.success("任务与 AI 参数已保存");
    await refresh(true);
  } catch (e) {
    ElMessage.error(messageOf(e));
  } finally {
    busy.value = false;
  }
}
async function saveSource(source: Source) {
  busy.value = true;
  try {
    const updated = await api<Source>(
      `/intelligence/sources/${source.id}`,
      "PUT",
      {
        enabled: source.enabled,
        min_interval_seconds: Number(
          source.options?.min_interval_seconds || 3600,
        ),
      },
    );
    Object.assign(source, updated);
    ElMessage.success("数据源设置已保存");
  } catch (e) {
    ElMessage.error(messageOf(e));
  } finally {
    busy.value = false;
  }
}
async function update() {
  try {
    const result = await api<{ message: string }>(
      "/intelligence/update",
      "POST",
    );
    ElMessage.success(result.message);
    await refresh();
  } catch (e) {
    ElMessage.error(messageOf(e));
  }
}
async function loadTopics() {
  try {
    const query = topicDate.value ? `?day=${topicDate.value}` : "";
    const data = await api<{ topics: Topic[]; data_date: string }>(
      "/intelligence/dashboard" + query,
    );
    topics.value = data.topics;
    topicDate.value = data.data_date;
  } catch (e) {
    ElMessage.error(messageOf(e));
  }
}
async function classify(topic: Topic) {
  try {
    await api(`/intelligence/topics/${topic.id}`, "PUT", {
      category: topic.category,
    });
    ElMessage.success("分类已保存");
  } catch (e) {
    ElMessage.error(messageOf(e));
    await loadTopics();
  }
}
function openReport(day: string) {
  return `/?day=${encodeURIComponent(day)}&tab=report`;
}
onMounted(() => {
  void refresh(true);
  void loadTopics();
  timer = setInterval(() => {
    if (!document.hidden) void refresh();
  }, 15000);
});
onUnmounted(() => {
  if (timer) clearInterval(timer);
});
</script>
<template>
  <div class="intelligence">
    <div class="intel-heading">
      <div>
        <div class="intel-eyebrow">INTELLIGENCE OPERATIONS</div>
        <h1>美国市场热点管理</h1>
        <p class="intel-note">
          仅管理员可修改数据源、分类与自动任务。所有记录使用现有系统数据库。
        </p>
      </div>
      <div class="intel-actions">
        <RouterLink class="intel-button" to="/">返回首页</RouterLink
        ><button @click="refresh(true)">重新读取配置</button
        ><button class="primary" @click="update">立即更新</button>
      </div>
    </div>
    <p v-if="error" class="intel-error" role="alert">{{ error }}</p>
    <section class="intel-panel">
      <h2>服务器密钥配置</h2>
      <p>
        API Key
        仅存放在服务器环境变量中。此页面只显示配置状态，不接收或回显密钥。
      </p>
      <p class="intel-note">
        在服务器环境文件（当前部署为
        <code>/etc/admin-system/app.env</code
        >）填写下方对应变量，限制文件权限，再重启服务。不要将密钥填入
        Git、前端代码、网址或采集日志。模型名称通过
        <code>OPENAI_MODEL</code> 配置。
      </p>
      <p class="intel-note">
        Google Trends 使用美国地区公开 RSS，无需密钥；官方 Trends API
        仍需申请访问，未假设可用。体育接口必须具有相应联赛的正式、未扰动数据授权，设置
        <code>SPORTSDATAIO_PRODUCTION=true</code> 后才可采集。TikTok
        普通账号授权不等于美国热门榜授权。
      </p>
    </section>
    <div class="intel-grid">
      <section
        v-for="source in sources"
        :key="source.id"
        class="intel-panel intel-source-config"
      >
        <h2>
          {{ source.name }}
          <span class="intel-badge">{{ label(source.status) }}</span>
        </h2>
        <label
          ><input type="checkbox" v-model="source.enabled" />
          启用此数据源</label
        >
        <div v-for="entry in source.env" :key="entry.name" class="intel-env">
          <code>{{ entry.name }}</code
          ><small>{{ entry.configured ? "环境中已设置" : "尚未设置" }}</small>
        </div>
        <p v-if="source.missing?.length" class="intel-note">
          仍需配置：{{ source.missing.join("、") }}
        </p>
        <label class="intel-field"
          >普通采集最小间隔（秒；不会低于来源限制）<input
            type="number"
            min="1800"
            max="86400"
            :value="source.options?.min_interval_seconds || 3600"
            @input="
              source.options = {
                min_interval_seconds: Number(
                  ($event.target as HTMLInputElement).value,
                ),
              }
            "
        /></label>
        <div class="intel-status-line">
          {{ source.message }}<br />最后成功：{{
            source.last_success_at
              ? time(source.last_success_at, "Asia/Singapore")
              : "尚无成功记录"
          }}
        </div>
        <div class="intel-actions">
          <button :disabled="busy" @click="saveSource(source)">
            保存数据源</button
          ><a :href="source.url" target="_blank" rel="noopener noreferrer"
            >接口与授权说明 ↗</a
          >
        </div>
      </section>
    </div>
    <section v-if="config" class="intel-panel">
      <h2>自动任务与 AI 报告</h2>
      <form class="intel-form" @submit.prevent="saveSettings">
        <label class="intel-field"
          ><span
            ><input type="checkbox" v-model="config.enabled" />
            开启每日自动采集</span
          ><small
            >应用启动时运行持久化任务队列，无需额外
            cron。手动更新独立可用。</small
          ></label
        ><label class="intel-field"
          >每日执行时间 · Asia/Singapore<input
            type="time"
            required
            v-model="config.daily_time" /></label
        ><label class="intel-field"
          ><span
            ><input type="checkbox" v-model="config.refresh_enabled" />
            自动刷新搜索、新闻与普通数据</span
          ><small
            >每30分钟检查，按各数据源设置的最小间隔采集，不重复生成 AI
            日报。</small
          ></label
        ><label class="intel-field"
          ><span
            ><input type="checkbox" v-model="config.live_enabled" />
            比赛窗口内自动刷新比分</span
          ><small
            >有开赛前15分钟至开赛后8小时内的待赛或进行中比赛时刷新。</small
          ></label
        ><label class="intel-field"
          >比分刷新间隔（秒）<input
            type="number"
            min="300"
            max="3600"
            required
            v-model.number="config.live_seconds" /></label
        ><label class="intel-field"
          >AI 最大输出 Token<input
            type="number"
            min="2000"
            max="16000"
            required
            v-model.number="config.ai_max_output_tokens" /></label
        ><label class="intel-field"
          >报告生成规则<small
            >固定中文十章、英文关键词、证据编号、数字与来源校验；模型由服务器
            OPENAI_MODEL 指定。输入未变化时复用日报。</small
          ></label
        ><label class="intel-field full"
          >热点分类（每行一项，保留九个内置分类；新增名称使用英文）<textarea
            rows="6"
            v-model="extraCategories"
          ></textarea>
        </label>
        <div class="intel-field full">
          <button class="primary" type="submit" :disabled="busy">
            保存任务与分析参数
          </button>
        </div>
      </form>
    </section>
    <section class="intel-panel">
      <h2>热点分类管理</h2>
      <div class="intel-filters">
        <input
          type="date"
          aria-label="分类管理数据日期"
          v-model="topicDate"
          @change="loadTopics"
        /><button @click="loadTopics">读取当日关键词</button>
      </div>
      <div class="intel-table-wrap">
        <table class="intel-table">
          <thead>
            <tr>
              <th>关键词</th>
              <th>中文翻译</th>
              <th>分类</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="topic in topics" :key="topic.id">
              <td>{{ topic.keyword }}</td>
              <td>{{ topic.translation || "尚未翻译" }}</td>
              <td>
                <select
                  v-model="topic.category"
                  :aria-label="topic.keyword + ' 分类'"
                  @change="classify(topic)"
                >
                  <option value="Unclassified">待分类</option>
                  <option
                    v-for="category in config?.categories"
                    :key="category"
                  >
                    {{ category }}
                  </option>
                </select>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <div v-if="!topics.length" class="intel-empty">
        所选日期暂无已采集关键词。
      </div>
    </section>
    <section class="intel-panel">
      <h2>任务执行记录 <small>最近30次</small></h2>
      <div class="intel-table-wrap">
        <table class="intel-table">
          <thead>
            <tr>
              <th>任务</th>
              <th>类型</th>
              <th>美国数据日</th>
              <th>状态</th>
              <th>尝试次数</th>
              <th>更新时间 · 新加坡</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="job in jobs" :key="job.id">
              <td>#{{ job.id }}</td>
              <td>
                {{
                  job.kind === "daily"
                    ? "每日采集"
                    : job.kind === "live"
                      ? "比分刷新"
                      : job.kind === "refresh"
                        ? "普通数据刷新"
                        : "手动采集"
                }}
              </td>
              <td>{{ job.data_date }}</td>
              <td>{{ label(job.status) }}</td>
              <td>{{ job.attempts }} / 3</td>
              <td>{{ time(job.updated_at, "Asia/Singapore") }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <div v-if="!jobs.length" class="intel-empty">尚未执行任务。</div>
    </section>
    <section class="intel-panel">
      <h2>采集日志</h2>
      <div class="intel-table-wrap">
        <table class="intel-table">
          <thead>
            <tr>
              <th>任务</th>
              <th>来源</th>
              <th>状态</th>
              <th>记录数</th>
              <th>说明</th>
              <th>时间 · 新加坡</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="log in logs" :key="log.id">
              <td>#{{ log.job_id }}</td>
              <td>{{ log.source }}</td>
              <td>{{ label(log.status) }}</td>
              <td>{{ log.count }}</td>
              <td class="wrap">{{ log.message }}</td>
              <td>{{ time(log.created_at, "Asia/Singapore") }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="intel-actions">
        <button
          :disabled="page === 1"
          @click="
            page--;
            refresh();
          "
        >
          上一页</button
        ><span>{{ page }} 页 · {{ logTotal }} 条</span
        ><button
          :disabled="page * 30 >= logTotal"
          @click="
            page++;
            refresh();
          "
        >
          下一页
        </button>
      </div>
    </section>
    <section class="intel-panel">
      <h2>历史日报</h2>
      <div class="intel-history">
        <RouterLink
          v-for="report in reports"
          :key="report.data_date"
          class="intel-button"
          :to="openReport(report.data_date)"
          >{{ report.data_date }} · {{ label(report.status) }} ·
          {{ report.model || "未调用 AI" }}</RouterLink
        >
      </div>
      <div v-if="!reports.length" class="intel-empty">尚无已保存日报。</div>
      <div class="intel-actions" style="margin-top: 16px">
        <button
          :disabled="reportPage === 1"
          @click="
            reportPage--;
            refresh();
          "
        >
          上一页</button
        ><span>{{ reportPage }} 页 · {{ reportTotal }} 篇</span
        ><button
          :disabled="reportPage * 20 >= reportTotal"
          @click="
            reportPage++;
            refresh();
          "
        >
          下一页
        </button>
      </div>
    </section>
  </div>
</template>
