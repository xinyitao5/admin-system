<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { ElDialog, ElMessage, ElMessageBox } from "element-plus";
import { Plus, SlidersHorizontal, RefreshCw } from "lucide-vue-next";
import { api, ApiError, messageOf } from "../api";
import { useAuth } from "../stores/auth";
import {
  actionLabels,
  amount,
  localMonth,
  number,
  timestamp,
  tone,
  type Audit,
  type Day,
  type Entry,
  type Monthly,
  type Operator,
  type Policy,
  type Project,
  type ReportingSettings,
  type Summary,
} from "../reporting/types";
import "../reporting/reporting.css";

const auth = useAuth(),
  route = useRoute();
const isAdmin = computed(() => auth.user?.role === "admin");
const tab = ref(route.path.endsWith("/admin") ? "projects" : "daily");
const month = ref(localMonth()),
  projectId = ref(0),
  operatorId = ref(0),
  ready = ref(false),
  loading = ref(false),
  busy = ref(false),
  error = ref("");
const projects = ref<Project[]>([]),
  operators = ref<Operator[]>([]),
  policies = ref<Policy[]>([]),
  data = ref<Monthly | null>(null);
const expanded = ref(false),
  showAov = ref(false);
let revision = 0;
const summary = computed(() => data.value?.summary);
const projectName = (id: number | null) =>
  id
    ? projects.value.find((p) => p.id === id)?.name || `项目 #${id}`
    : "全部项目";
const operatorName = (id: number | null) =>
  id
    ? operators.value.find((p) => p.id === id)?.nickname || `运营 #${id}`
    : "全部运营";
const roi = (v: string | number | null | undefined) =>
  v == null
    ? "未设置"
    : Number(v).toLocaleString("en-US", {
        minimumFractionDigits: 2,
        maximumFractionDigits: 6,
      });
const visibleDays = computed(
  () =>
    data.value?.days.filter(
      (d) =>
        expanded.value ||
        !d.future ||
        d.date === data.value?.days.find((x) => x.future)?.date,
    ) || [],
);
const operatorOptions = computed(() => {
  const project = projects.value.find((p) => p.id === projectId.value);
  return operators.value.filter(
    (o) =>
      o.registered &&
      (!project || project.members.some((m) => m.operator_id === o.id)),
  );
});
function status(day: Day) {
  const s = day.summary,
    done = s.saved_count + s.skipped_count;
  if (day.future) return "未到日期";
  if (day.missing_targets.length)
    return done
      ? `${done} 已填 / ${day.missing_targets.length} 待填`
      : "未填报";
  if (s.saved_count) return "已保存";
  if (s.skipped_count) return "无需填报";
  return "不在填报范围";
}
function dayRoi(day: Day) {
  const values = [
    ...new Set(
      day.items.filter((i) => i.status === "saved").map((i) => i.breakeven_roi),
    ),
  ];
  return values.length === 1
    ? roi(values[0])
    : values.length
      ? "各人快照"
      : "—";
}
function profitText(s: Summary | undefined) {
  if (!s?.saved_count) return "—";
  return s.profit_missing_count
    ? s.estimated_profit_known_usd == null
      ? "暂无法估算"
      : number(s.estimated_profit_known_usd) + "（部分）"
    : number(s.estimated_profit_usd);
}
function profitCnyText(s: Summary | undefined) {
  const value = s?.profit_missing_count
    ? s.estimated_profit_known_cny
    : s?.estimated_profit_cny;
  if (value == null) return "—";
  return number(value) + (s?.profit_missing_count ? "（部分）" : "");
}

const rateOpen = ref(false);
const rateForm = ref({ usd_to_cny: "", version: 0 });
const exchangeRate = computed(() => data.value?.settings?.usd_to_cny ?? null);
function openRate() {
  rateForm.value = {
    usd_to_cny: exchangeRate.value ?? "",
    version: data.value?.settings?.version ?? 0,
  };
  rateOpen.value = true;
}
async function saveRate() {
  busy.value = true;
  try {
    await api<ReportingSettings>("/reporting/settings", "PUT", rateForm.value);
    rateOpen.value = false;
    ElMessage.success("人民币换算汇率已保存");
    await loadMonth();
  } catch (e) {
    ElMessage.error(messageOf(e));
    if (e instanceof ApiError && e.status === 409) {
      rateOpen.value = false;
      await loadMonth();
    }
  } finally {
    busy.value = false;
  }
}
async function config() {
  const [ps, os, rules] = await Promise.all([
    api<Project[]>("/reporting/projects"),
    api<Operator[]>("/reporting/operators"),
    isAdmin.value ? api<Policy[]>("/reporting/policies") : Promise.resolve([]),
  ]);
  projects.value = ps;
  operators.value = os;
  policies.value = rules;
}
async function loadMonth() {
  const current = ++revision;
  loading.value = true;
  if (!/^20\d{2}-(0[1-9]|1[0-2])$/.test(month.value)) {
    data.value = null;
    error.value = "请选择有效月份（2000—2099年）";
    loading.value = false;
    return;
  }
  const query = new URLSearchParams({ month: month.value });
  if (projectId.value) query.set("project_id", String(projectId.value));
  if (isAdmin.value && operatorId.value)
    query.set("operator_id", String(operatorId.value));
  try {
    const response = await api<Monthly>("/reporting/month?" + query);
    if (current === revision) {
      data.value = response;
      error.value = "";
    }
  } catch (e) {
    if (current === revision) {
      error.value = messageOf(e);
      data.value = null;
    }
  } finally {
    if (current === revision) loading.value = false;
  }
}
async function refresh() {
  try {
    await config();
    await loadMonth();
    if (tab.value === "audit") await loadAudit();
  } catch (e) {
    error.value = messageOf(e);
  }
}
onMounted(async () => {
  await refresh();
  ready.value = true;
});
watch([month, projectId, operatorId], () => {
  if (ready.value) void loadMonth();
});
watch(projectId, () => {
  operatorId.value = 0;
});
watch(
  () => route.path,
  (p) => {
    tab.value = p.endsWith("/admin") ? "projects" : "daily";
  },
);

const editorOpen = ref(false),
  editDay = ref(""),
  editProject = ref(0),
  editOperator = ref(0),
  loadedEntry = ref<Entry | null>(null);
const entry = ref({ revenue_usd: "", ad_spend_usd: "", orders: "", note: "" });
const editorProjects = computed(() => data.value?.projects || []);
const editorOperators = computed(() => {
  const p = projects.value.find((x) => x.id === editProject.value);
  return operators.value.filter(
    (o) =>
      p?.members.some((m) => m.operator_id === o.id) &&
      (isAdmin.value || o.id === auth.user?.id),
  );
});
const editorRow = () =>
  data.value?.days
    .find((d) => d.date === editDay.value)
    ?.items.find(
      (i) =>
        i.project_id === editProject.value &&
        i.operator_id === editOperator.value,
    ) || null;
function readEntry() {
  loadedEntry.value = editorRow();
  const row = loadedEntry.value;
  entry.value = {
    revenue_usd: row?.status === "saved" ? row.revenue_usd || "" : "",
    ad_spend_usd: row?.status === "saved" ? row.ad_spend_usd || "" : "",
    orders: row?.status === "saved" ? String(row.orders) : "",
    note: row?.note || "",
  };
}
function changeEditorProject() {
  if (!editorOperators.value.some((o) => o.id === editOperator.value))
    editOperator.value = editorOperators.value[0]?.id || 0;
  readEntry();
}
function openEntry(day?: Day) {
  if (!projects.value.length) {
    ElMessage.info(
      isAdmin.value
        ? "请先创建项目并分配参与运营"
        : "暂未分配项目，请联系管理员",
    );
    return;
  }
  editDay.value =
    day?.date ||
    (month.value === data.value?.today.slice(0, 7)
      ? data.value.today
      : data.value?.days.filter((d) => !d.future).at(-1)?.date || "");
  if (!editDay.value || editDay.value > (data.value?.today || "")) {
    ElMessage.info("尚未到所选月份，不能提前填报");
    return;
  }
  editProject.value =
    projectId.value ||
    day?.missing_targets[0]?.project_id ||
    day?.items[0]?.project_id ||
    editorProjects.value.find((p) => p.enabled)?.id ||
    editorProjects.value[0]?.id ||
    0;
  editOperator.value = isAdmin.value
    ? operatorId.value ||
      day?.missing_targets.find((t) => t.project_id === editProject.value)
        ?.operator_id ||
      editorOperators.value[0]?.id ||
      0
    : auth.user!.id;
  readEntry();
  editorOpen.value = true;
}
const editRoi = computed(() =>
  loadedEntry.value?.status === "saved" && loadedEntry.value.breakeven_roi
    ? loadedEntry.value.breakeven_roi
    : data.value?.days.find((d) => d.date === editDay.value)?.effective_roi[
        `${editProject.value}:${editOperator.value}`
      ] || null,
);
const rateScale = 1_000_000n;
function roundCents(value: bigint) {
  const halfCent = rateScale / 2n;
  return (value < 0n ? value - halfCent : value + halfCent) / rateScale;
}
const previewProfitCents = computed(() => {
  const { revenue_usd: revenue, ad_spend_usd: spend } = entry.value;
  if (revenue === "" || spend === "") return null;

  const revenueCents = Math.round(Number(revenue) * 100);
  const spendCents = Math.round(Number(spend) * 100);
  if (![revenueCents, spendCents].every(Number.isSafeInteger)) return null;
  if (revenueCents === 0) return -BigInt(spendCents);
  if (!editRoi.value) return null;

  const roiMillionths = Math.round(Number(editRoi.value) * 1_000_000);
  // 保留 ROI 的六位小数，并与后端保持相同的美分舍入规则。
  return roundCents(
    BigInt(revenueCents) * rateScale - BigInt(spendCents) * BigInt(roiMillionths),
  );
});
const previewProfit = computed(() =>
  previewProfitCents.value == null ? null : Number(previewProfitCents.value) / 100,
);
const previewProfitCny = computed(() => {
  if (previewProfitCents.value == null || exchangeRate.value == null) return null;
  const rate = BigInt(Math.round(Number(exchangeRate.value) * 1_000_000));
  return Number(roundCents(previewProfitCents.value * rate)) / 100;
});
const canWrite = computed(() => {
  const p = projects.value.find((p) => p.id === editProject.value),
    o = operators.value.find((o) => o.id === editOperator.value),
    m = p?.members.find((m) => m.operator_id === editOperator.value);
  return !!(
    p &&
    o &&
    m &&
    editDay.value &&
    editDay.value >= p.start_date &&
    editDay.value >= (o.start_date || "") &&
    editDay.value <= (data.value?.today || "") &&
    (isAdmin.value || (p.enabled && o.enabled && m.enabled))
  );
});
async function action(kind: "save" | "skip" | "delete" | "recalculate") {
  if (busy.value || !canWrite.value) return;
  if (kind === "skip" && !entry.value.note.trim()) {
    ElMessage.warning("请在备注中填写无需填报原因");
    return;
  }
  try {
    if (kind === "delete" || kind === "recalculate")
      await ElMessageBox.confirm(
        kind === "delete"
          ? "删除后该日恢复为未填报，修改日志仍会保留。"
          : "将按该填报日期的现行生效规则重算ROI快照，原值保留在日志。",
        kind === "delete" ? "删除填报" : "重算毛利预估",
        {
          type: "warning",
          confirmButtonText: "确认",
          cancelButtonText: "取消",
        },
      );
  } catch {
    return;
  }
  busy.value = true;
  const base = `/reporting/entries/${editProject.value}/${editOperator.value}/${editDay.value}`;
  try {
    const version = loadedEntry.value?.version || 0;
    if (kind === "save")
      await api(base, "PUT", {
        ...entry.value,
        orders: Number(entry.value.orders),
        checkout_count: loadedEntry.value?.checkout_count ?? null,
        version,
      });
    else
      await api(base + "/" + kind, "POST", {
        version,
        reason:
          entry.value.note.trim() ||
          (kind === "recalculate" ? "管理员按生效规则重算" : ""),
      });
    ElMessage.success(
      kind === "save"
        ? "填报已保存"
        : kind === "skip"
          ? "已标记无需填报"
          : kind === "delete"
            ? "已删除填报"
            : "ROI快照与毛利预估已重算",
    );
    editorOpen.value = false;
    await loadMonth();
  } catch (e) {
    ElMessage.error(messageOf(e));
    if (e instanceof ApiError && e.status === 409) await loadMonth();
  } finally {
    busy.value = false;
  }
}

const projectOpen = ref(false),
  editingProjectId = ref(0);
const projectForm = ref({
  code: "",
  name: "",
  enabled: true,
  start_date: localMonth() + "-01",
  version: 0,
  member_ids: [] as number[],
});
function openProject(project?: Project) {
  editingProjectId.value = project?.id || 0;
  projectForm.value = project
    ? {
        code: project.code,
        name: project.name,
        enabled: project.enabled,
        start_date: project.start_date,
        version: project.version,
        member_ids: project.members
          .filter((m) => m.enabled)
          .map((m) => m.operator_id),
      }
    : {
        code: "",
        name: "",
        enabled: true,
        start_date: localMonth() + "-01",
        version: 0,
        member_ids: [],
      };
  projectOpen.value = true;
}
async function saveProject() {
  busy.value = true;
  try {
    await api(
      editingProjectId.value
        ? `/reporting/projects/${editingProjectId.value}`
        : "/reporting/projects",
      editingProjectId.value ? "PUT" : "POST",
      projectForm.value,
    );
    projectOpen.value = false;
    ElMessage.success("项目和参与运营已保存");
    await refresh();
  } catch (e) {
    ElMessage.error(messageOf(e));
  } finally {
    busy.value = false;
  }
}
const policy = ref({
  project_id: 0,
  operator_id: 0,
  effective_date: localMonth() + "-01",
  breakeven_roi: "",
  note: "",
});
const policyOperators = computed(() =>
  operators.value.filter(
    (o) =>
      o.registered &&
      (!policy.value.project_id ||
        projects.value
          .find((p) => p.id === policy.value.project_id)
          ?.members.some((m) => m.operator_id === o.id)),
  ),
);
watch(
  () => policy.value.project_id,
  () => {
    policy.value.operator_id = 0;
  },
);
async function savePolicy() {
  busy.value = true;
  try {
    await api("/reporting/policies", "POST", {
      ...policy.value,
      project_id: policy.value.project_id || null,
      operator_id: policy.value.operator_id || null,
    });
    ElMessage.success("ROI规则已保存，已有记录保留原快照");
    await config();
    await loadMonth();
  } catch (e) {
    ElMessage.error(messageOf(e));
  } finally {
    busy.value = false;
  }
}
const auditRows = ref<Audit[]>([]),
  auditTotal = ref(0),
  auditPage = ref(1),
  auditDetail = ref<Audit | null>(null);
async function loadAudit() {
  if (!isAdmin.value) return;
  try {
    const query = new URLSearchParams({ page: String(auditPage.value) });
    if (projectId.value) query.set("project_id", String(projectId.value));
    if (operatorId.value) query.set("operator_id", String(operatorId.value));
    const result = await api<{ items: Audit[]; total: number }>(
      "/reporting/audit?" + query,
    );
    auditRows.value = result.items;
    auditTotal.value = result.total;
  } catch (e) {
    ElMessage.error(messageOf(e));
  }
}
watch([tab, projectId, operatorId], () => {
  if (tab.value === "audit") {
    auditPage.value = 1;
    void loadAudit();
  }
});
</script>
<template>
  <div class="reporting" :aria-busy="loading">
    <div class="rp-heading">
      <div>
        <h1>运营数据填报</h1>
        <p>每一笔投入，看得见结果。按项目记录，按运营汇总。</p>
      </div>
      <div class="rp-actions">
        <button v-if="isAdmin" class="rp-button" :disabled="!data" @click="openRate">
          汇率设置
        </button>
        <button v-if="isAdmin" class="rp-button" @click="tab = 'roi'">
          <SlidersHorizontal :size="15" />保本 ROI 设置</button
        ><button class="rp-button rp-primary" @click="openEntry()">
          <Plus :size="16" />填报数据
        </button>
      </div>
    </div>
    <div v-if="error" class="rp-error" role="alert">
      {{ error }} <button class="rp-link" @click="refresh">重试</button>
    </div>
    <section class="rp-panel">
      <div class="rp-filters">
        <label class="rp-field"
          >项目<select v-model.number="projectId" aria-label="选择项目">
            <option :value="0">全部项目</option>
            <option v-for="p in projects" :key="p.id" :value="p.id">
              {{ p.code }} · {{ p.name }}{{ p.enabled ? "" : "（已停用）" }}
            </option>
          </select></label
        ><label class="rp-field"
          >月份<input
            type="month"
            min="2000-01"
            max="2099-12"
            v-model="month"
            aria-label="选择月份" /></label
        ><label v-if="isAdmin" class="rp-field"
          >运营<select v-model.number="operatorId" aria-label="选择运营">
            <option :value="0">全部运营</option>
            <option v-for="o in operatorOptions" :key="o.id" :value="o.id">
              {{ o.nickname }} · {{ o.username }}
            </option>
          </select></label
        >
        <div class="rp-actions">
          <button class="rp-button" @click="month = localMonth()">本月</button
          ><button
            class="rp-button"
            aria-label="刷新填报数据"
            :disabled="loading"
            @click="refresh"
          >
            <RefreshCw :size="14" />
          </button>
        </div>
      </div>
      <div class="rp-scope">
        <span v-if="isAdmin" class="rp-badge">{{
          (projectId ? projectName(projectId) : "所有项目总数据") +
          " · " +
          operatorName(operatorId || null)
        }}</span>
        <span class="rp-timezone">USD · 业务日期按北京时间（UTC+8）</span>
      </div>
    </section>
    <div class="rp-stats">
      <section class="rp-card">
        <small>本月营业额 · USD</small>
        <div class="rp-stat-value">{{ amount(summary, "revenue_usd") }}</div>
        <small>{{ summary?.orders || 0 }} 笔成功订单</small>
      </section>
      <section class="rp-card">
        <small>填报广告消耗 · USD</small>
        <div class="rp-stat-value">{{ amount(summary, "ad_spend_usd") }}</div>
        <small>运营人工填报</small>
      </section>
      <section class="rp-card">
        <small>整体 ROI / ROAS</small>
        <div class="rp-stat-value">{{ amount(summary, "roas") }}</div>
        <small>总营业额 ÷ 总广告消耗</small>
      </section>
      <section class="rp-card rp-profit">
        <small>毛利预估 · 按保本线 · USD</small>
        <div :class="['rp-stat-value', tone(summary?.estimated_profit_usd)]">
          {{ profitText(summary) }}
        </div>
        <div class="rp-cny">CNY {{ profitCnyText(summary) }}</div>
        <small v-if="exchangeRate">1 USD ≈ {{ roi(exchangeRate) }} CNY</small>
        <small v-else>人民币汇率未设置</small>
        <small v-if="summary?.profit_missing_count" class="rp-partial"
          >{{
            summary.profit_missing_count
          }}
          条缺少保本ROI，未计入完整估算</small
        ><small v-else
          >预估利润率 {{ number(summary?.estimated_margin_percent)
          }}{{ summary?.estimated_margin_percent != null ? "%" : "" }}</small
        >
      </section>
    </div>
    <nav class="rp-tabs" aria-label="运营填报功能">
      <button
        v-for="t in [
          ['daily', '每日填报'],
          ['team', '运营汇总'],
          ...(isAdmin
            ? [
                ['projects', '项目管理'],
                ['roi', '保本 ROI 设置'],
                ['audit', '修改日志'],
              ]
            : []),
        ]"
        :key="t[0]"
        :class="{ active: tab === t[0] }"
        @click="tab = t[0]"
      >
        {{ t[1] }}
      </button>
    </nav>
    <section v-if="tab === 'daily'" class="rp-panel">
      <div class="rp-panel-head">
        <h2>{{ month }} 每日数据</h2>
        <div class="rp-actions">
          <small class="rp-muted"
            >{{ summary?.saved_count || 0 }} 条已保存 ·
            {{ summary?.missing_count || 0 }} 条待填报</small
          ><label class="rp-muted"
            ><input type="checkbox" v-model="showAov" /> 显示客单价</label
          >
        </div>
      </div>
      <div v-if="!data?.projects.length" class="rp-empty">
        {{
          isAdmin
            ? "还没有项目，请先在项目管理中创建并分配参与运营。"
            : "暂无已分配的项目，请联系管理员。"
        }}<button v-if="isAdmin" class="rp-link" @click="tab = 'projects'">
          创建项目
        </button>
      </div>
      <div v-else class="rp-table-scroll">
        <table class="rp-table" aria-label="每日填报表">
          <thead>
            <tr>
              <th>日期</th>
              <th>营业额 USD</th>
              <th>订单数</th>
              <th>广告消耗 USD</th>
              <th>ROI / ROAS</th>
              <th>保本 ROI</th>
              <th v-if="showAov">客单价 USD</th>
              <th>毛利预估 USD / CNY</th>
              <th>状态 / 操作</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="day in visibleDays"
              :key="day.date"
              :class="{ 'rp-today': day.date === data.today }"
            >
              <td>
                {{ day.date.slice(5).replace("-", "/")
                }}<span v-if="day.date === data.today" class="rp-today-tag"
                  >今天</span
                >
              </td>
              <td>{{ amount(day.summary, "revenue_usd") }}</td>
              <td>{{ day.summary.saved_count ? day.summary.orders : "—" }}</td>
              <td>{{ amount(day.summary, "ad_spend_usd") }}</td>
              <td>{{ amount(day.summary, "roas") }}</td>
              <td>{{ dayRoi(day) }}</td>
              <td v-if="showAov">{{ amount(day.summary, "aov_usd") }}</td>
              <td :class="tone(day.summary.estimated_profit_usd)">
                {{ profitText(day.summary) }}
                <small v-if="day.summary.saved_count" class="rp-cny"
                  >CNY {{ profitCnyText(day.summary) }}</small
                >
              </td>
              <td>
                <div class="rp-actions">
                  <span
                    :class="[
                      'rp-status',
                      day.future
                        ? 'rp-quiet'
                        : day.missing_targets.length
                          ? 'rp-pending'
                          : 'rp-gain',
                    ]"
                    >{{ status(day) }}</span
                  ><button
                    v-if="!day.future"
                    class="rp-link"
                    @click="openEntry(day)"
                  >
                    {{
                      day.items.some((i) => i.status !== "deleted")
                        ? "明细"
                        : "填报"
                    }}
                  </button>
                </div>
              </td>
            </tr>
          </tbody>
          <tfoot>
            <tr>
              <td>本月合计</td>
              <td>{{ amount(summary, "revenue_usd") }}</td>
              <td>{{ summary?.saved_count ? summary.orders : "—" }}</td>
              <td>{{ amount(summary, "ad_spend_usd") }}</td>
              <td>{{ amount(summary, "roas") }}</td>
              <td>各日快照</td>
              <td v-if="showAov">{{ amount(summary, "aov_usd") }}</td>
              <td :class="tone(summary?.estimated_profit_usd)">
                {{ profitText(summary) }}
                <small v-if="summary?.saved_count" class="rp-cny"
                  >CNY {{ profitCnyText(summary) }}</small
                >
              </td>
              <td>按当前筛选汇总</td>
            </tr>
          </tfoot>
        </table>
      </div>
      <div class="rp-scope">
        <span>未填报、无需填报与实际为零分开显示。</span
        ><button class="rp-link" @click="expanded = !expanded">
          {{ expanded ? "收起未到日期" : "展开整月" }}
        </button>
      </div>
    </section>
    <section v-if="tab === 'team'" class="rp-panel">
      <div class="rp-panel-head">
        <h2>{{ isAdmin ? "运营月度汇总" : "我的月度汇总" }}</h2>
        <small class="rp-muted"
          >{{ projectId ? projectName(projectId) : "全部项目" }} ·
          {{ month }}</small
        >
      </div>
      <div class="rp-table-scroll">
        <table class="rp-table" aria-label="运营汇总">
          <thead>
            <tr>
              <th>运营</th>
              <th>营业额 USD</th>
              <th>订单</th>
              <th>广告消耗 USD</th>
              <th>ROI / ROAS</th>
              <th>毛利预估 USD / CNY</th>
              <th>查看</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in data?.by_operator" :key="item.operator.id">
              <td>
                {{ item.operator.nickname
                }}<small class="rp-muted">
                  · {{ item.operator.username }}</small
                >
              </td>
              <td>{{ amount(item.summary, "revenue_usd") }}</td>
              <td>{{ item.summary.orders }}</td>
              <td>{{ amount(item.summary, "ad_spend_usd") }}</td>
              <td>{{ amount(item.summary, "roas") }}</td>
              <td :class="tone(item.summary.estimated_profit_usd)">
                {{ profitText(item.summary) }}
                <small v-if="item.summary.saved_count" class="rp-cny"
                  >CNY {{ profitCnyText(item.summary) }}</small
                >
              </td>
              <td>
                <button
                  class="rp-link"
                  @click="
                    operatorId = item.operator.id;
                    tab = 'daily';
                  "
                >
                  查看日报
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <p v-if="!data?.by_operator.length" class="rp-empty">
        暂无已分配的运营。
      </p>
    </section>
    <section v-if="isAdmin && tab === 'projects'" class="rp-panel">
      <div class="rp-panel-head">
        <h2>项目管理</h2>
        <div class="rp-actions">
          <RouterLink class="rp-link" to="/users">管理运营账号</RouterLink
          ><button class="rp-button rp-primary" @click="openProject()">
            <Plus :size="14" />新建项目
          </button>
        </div>
      </div>
      <div class="rp-table-scroll">
        <table class="rp-table" aria-label="项目管理表">
          <thead>
            <tr>
              <th>项目</th>
              <th>参与运营</th>
              <th>启用日期</th>
              <th>状态</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="p in projects" :key="p.id">
              <td>{{ p.code }} · {{ p.name }}</td>
              <td class="wrap">
                {{
                  p.members
                    .filter((m) => m.enabled)
                    .map((m) => operatorName(m.operator_id))
                    .join("、") || "未分配"
                }}
              </td>
              <td>{{ p.start_date }}</td>
              <td>{{ p.enabled ? "已启用" : "已停用" }}</td>
              <td>
                <button class="rp-link" @click="openProject(p)">
                  编辑项目
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <div v-if="!projects.length" class="rp-empty">
        先创建项目，再选参与运营。现有账号和权限继续沿用。
      </div>
    </section>
    <section v-if="isAdmin && tab === 'roi'" class="rp-panel">
      <div class="rp-panel-head">
        <h2>保本 ROI 设置</h2>
        <span class="rp-badge">仅管理员</span>
      </div>
      <div class="rp-mini-grid">
        <div>
          <p class="rp-help">
            规则优先级：项目内指定运营 → 项目默认 → 运营通用 →
            全局默认。已有填报保留快照，不会自动改写历史。
          </p>
          <form class="rp-form" @submit.prevent="savePolicy">
            <label class="rp-field"
              >项目范围<select
                v-model.number="policy.project_id"
                aria-label="ROI项目范围"
              >
                <option :value="0">全部项目通用</option>
                <option v-for="p in projects" :key="p.id" :value="p.id">
                  {{ p.code }} · {{ p.name }}
                </option>
              </select></label
            ><label class="rp-field"
              >运营范围<select
                v-model.number="policy.operator_id"
                aria-label="ROI运营范围"
              >
                <option :value="0">范围内全部运营</option>
                <option v-for="o in policyOperators" :key="o.id" :value="o.id">
                  {{ o.nickname }}
                </option>
              </select></label
            ><label class="rp-field"
              >保本 ROI<input
                aria-label="保本ROI"
                type="number"
                min="1"
                max="1000"
                step="0.000001"
                required
                v-model="policy.breakeven_roi"
                placeholder="例如 1.80" /></label
            ><label class="rp-field"
              >生效日期<input
                aria-label="ROI生效日期"
                type="date"
                min="2000-01-01"
                max="2099-12-31"
                required
                v-model="policy.effective_date" /></label
            ><label class="rp-field rp-full"
              >备注<input
                maxlength="500"
                v-model="policy.note"
                placeholder="记录调整原因（可选）"
            /></label>
            <div class="rp-full">
              <button
                type="submit"
                class="rp-button rp-primary"
                :disabled="busy"
              >
                保存 ROI 规则
              </button>
            </div>
          </form>
        </div>
        <div>
          <h2>规则历史</h2>
          <div class="rp-rule-list">
            <div v-for="p in policies.slice(0, 12)" :key="p.id" class="rp-rule">
              <div>
                <p>
                  {{ projectName(p.project_id) }} ·
                  {{ operatorName(p.operator_id) }}
                </p>
                <small class="rp-help"
                  >{{ p.effective_date }} 起生效 · #{{ p.id }}
                  {{ p.note }}</small
                >
              </div>
              <strong>{{ roi(p.breakeven_roi) }}</strong>
            </div>
          </div>
          <p v-if="!policies.length" class="rp-empty">
            尚未设置保本 ROI。有营业额的记录暂不估算毛利。
          </p>
          <details v-if="policies.length > 12" class="rp-help">
            <summary>查看全部已加载规则（最多200条）</summary>
            <p v-for="p in policies.slice(12)" :key="p.id">
              {{ p.effective_date }} · {{ projectName(p.project_id) }} ·
              {{ operatorName(p.operator_id) }}：{{ roi(p.breakeven_roi) }}
            </p>
          </details>
        </div>
      </div>
    </section>
    <section v-if="isAdmin && tab === 'audit'" class="rp-panel">
      <div class="rp-panel-head">
        <h2>修改日志</h2>
        <small class="rp-muted"
          >保存、删除、无需填报、ROI重算及项目设置均记录</small
        >
      </div>
      <div class="rp-table-scroll">
        <table class="rp-table">
          <thead>
            <tr>
              <th>时间（北京时间）</th>
              <th>操作人</th>
              <th>项目 / 运营</th>
              <th>日期</th>
              <th>操作</th>
              <th>详情</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="r in auditRows" :key="r.id">
              <td>{{ timestamp(r.created_at) }}</td>
              <td>{{ operatorName(r.actor_id) }}</td>
              <td>
                {{ projectName(r.project_id) }} /
                {{ r.operator_id ? operatorName(r.operator_id) : "—" }}
              </td>
              <td>{{ r.data_date || "—" }}</td>
              <td>{{ actionLabels[r.action] || r.action }}</td>
              <td>
                <button class="rp-link" @click="auditDetail = r">
                  查看变更
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="rp-actions" style="margin-top: 16px">
        <button
          class="rp-button"
          :disabled="auditPage === 1"
          @click="
            auditPage--;
            loadAudit();
          "
        >
          上一页</button
        ><span class="rp-muted"
          >第 {{ auditPage }} 页 · {{ auditTotal }} 条</span
        ><button
          class="rp-button"
          :disabled="auditPage * 30 >= auditTotal"
          @click="
            auditPage++;
            loadAudit();
          "
        >
          下一页
        </button>
      </div>
    </section>
    <ElDialog
      v-model="editorOpen"
      title="填报每日数据"
      width="min(640px, calc(100vw - 24px))"
      class="rp-dialog"
      :close-on-click-modal="false"
      ><form class="rp-form" @submit.prevent="action('save')">
        <label class="rp-field"
          >项目<select
            v-model.number="editProject"
            aria-label="填报项目"
            @change="changeEditorProject"
          >
            <option v-for="p in editorProjects" :key="p.id" :value="p.id">
              {{ p.code }} · {{ p.name }}
            </option>
          </select></label
        ><label class="rp-field"
          >运营<select
            v-model.number="editOperator"
            :disabled="!isAdmin"
            aria-label="填报运营"
            @change="readEntry"
          >
            <option v-for="o in editorOperators" :key="o.id" :value="o.id">
              {{ o.nickname }} · {{ o.username }}
            </option>
          </select></label
        ><label class="rp-field"
          >日期<input
            type="date"
            required
            :min="month + '-01'"
            :max="
              data?.today && data?.days.at(-1)?.date
                ? [data.today, data.days.at(-1)!.date].sort()[0]
                : ''
            "
            v-model="editDay"
            @change="readEntry"
            aria-label="填报日期" /></label
        ><label class="rp-field"
          >营业额 USD<input
            type="number"
            min="0"
            max="9999999999.99"
            step="0.01"
            required
            v-model="entry.revenue_usd"
            aria-label="营业额USD"
            placeholder="请输入营业额" /></label
        ><label class="rp-field"
          >成功订单数<input
            type="number"
            min="0"
            max="100000000"
            step="1"
            required
            v-model="entry.orders"
            aria-label="成功订单数"
            placeholder="请输入订单数" /></label
        ><label class="rp-field"
          >广告消耗 USD<input
            type="number"
            min="0"
            max="9999999999.99"
            step="0.01"
            required
            v-model="entry.ad_spend_usd"
            aria-label="广告消耗USD"
            placeholder="请输入广告消耗"
        /></label>
        <div class="rp-preview rp-full">
          <div>
            <small class="rp-help"
              >保本 ROI {{ roi(editRoi) }} ·
              {{
                loadedEntry?.breakeven_roi ? "已保存的快照" : "按填报日规则"
              }}</small
            >
            <div>毛利预估 · 按保本线 · USD</div>
          </div>
          <div>
            <strong :class="tone(previewProfit)">{{ number(previewProfit) }}</strong>
            <small class="rp-cny">CNY {{ number(previewProfitCny) }}</small>
          </div>
        </div>
        <p v-if="!editRoi" class="rp-help rp-full">
          该日期尚无生效的保本 ROI。营业额为零时仍按实际广告消耗计算亏损。
        </p>
        <label class="rp-field rp-full"
          >备注 / 无需填报原因<textarea
            rows="2"
            maxlength="500"
            v-model="entry.note"
            aria-label="填报备注"
            placeholder="无需填报时必填；其他情况可选"
          />
        </label>
        <div v-if="loadedEntry" class="rp-help rp-full">
          当前状态：{{
            loadedEntry.status === "saved"
              ? "已保存"
              : loadedEntry.status === "skipped"
                ? "无需填报"
                : "已删除"
          }}
          · 更新 {{ timestamp(loadedEntry.updated_at)
          }}<button
            type="button"
            class="rp-link"
            @click="loadMonth().then(readEntry)"
          >
            重新读取此条
          </button>
        </div>
        <p v-if="!canWrite" class="rp-help rp-full">
          当前项目、运营或日期不允许填报。已停用项目的历史数据可查看，管理员可修正历史。
        </p>
        <div class="rp-actions rp-full">
          <button
            v-if="loadedEntry && loadedEntry.status !== 'deleted'"
            type="button"
            class="rp-link"
            :disabled="busy || !canWrite"
            @click="action('delete')"
          >
            删除记录</button
          ><button
            v-if="isAdmin && loadedEntry?.status === 'saved'"
            type="button"
            class="rp-link"
            :disabled="busy || !canWrite"
            @click="action('recalculate')"
          >
            按规则重算 ROI</button
          ><span style="flex: 1"></span
          ><button
            type="button"
            class="rp-button"
            :disabled="busy || !canWrite"
            @click="action('skip')"
          >
            无需填报</button
          ><button
            type="submit"
            class="rp-button rp-primary"
            :disabled="busy || !canWrite"
          >
            保存填报
          </button>
        </div>
      </form></ElDialog
    >
    <ElDialog
      v-if="isAdmin"
      v-model="rateOpen"
      title="美元兑人民币汇率"
      width="min(420px, calc(100vw - 24px))"
      class="rp-dialog"
    >
      <form class="rp-form" @submit.prevent="saveRate">
        <label class="rp-field rp-full">
          1 USD 可兑换的人民币
          <input
            v-model="rateForm.usd_to_cny"
            type="number"
            min="0.000001"
            max="1000"
            step="0.000001"
            required
            aria-label="美元兑人民币汇率"
          />
        </label>
        <p class="rp-help rp-full">保存后，所有月份的人民币毛利按这个汇率显示。</p>
        <div class="rp-actions rp-full">
          <button class="rp-button rp-primary" type="submit" :disabled="busy">保存汇率</button>
        </div>
      </form>
    </ElDialog>
    <ElDialog
      v-model="projectOpen"
      :title="editingProjectId ? '编辑项目' : '新建项目'"
      width="min(600px, calc(100vw - 24px))"
      class="rp-dialog"
      :close-on-click-modal="false"
      ><form class="rp-form" @submit.prevent="saveProject">
        <label class="rp-field"
          >项目编号<input
            v-model="projectForm.code"
            required
            maxlength="32"
            pattern="[A-Za-z0-9][A-Za-z0-9_-]*"
            aria-label="项目编号"
            placeholder="例如 POD" /></label
        ><label class="rp-field"
          >项目名称<input
            v-model="projectForm.name"
            required
            maxlength="100"
            aria-label="项目名称"
            placeholder="例如 POD" /></label
        ><label class="rp-field"
          >启用日期<input
            type="date"
            required
            min="2000-01-01"
            max="2099-12-31"
            v-model="projectForm.start_date"
            aria-label="项目启用日期" /></label
        ><label class="rp-field"
          ><span>状态</span
          ><span
            ><input type="checkbox" v-model="projectForm.enabled" />
            启用项目</span
          ></label
        >
        <div class="rp-full">
          <span class="rp-help"
            >参与运营（使用现有账号；取消分配后停止填报，历史保留）</span
          >
          <div class="rp-member-list">
            <label v-for="o in operators" :key="o.id"
              ><input
                type="checkbox"
                v-model="projectForm.member_ids"
                :value="o.id"
                :aria-label="'分配 ' + o.nickname"
              />{{ o.nickname }} · {{ o.username
              }}{{
                o.account_status === "disabled" ? "（账号已禁用）" : ""
              }}</label
            >
          </div>
        </div>
        <div class="rp-actions rp-full">
          <span style="flex: 1"></span
          ><button class="rp-button rp-primary" type="submit" :disabled="busy">
            保存项目
          </button>
        </div>
      </form></ElDialog
    >
    <ElDialog
      :model-value="!!auditDetail"
      @update:model-value="
        (v) => {
          if (!v) auditDetail = null;
        }
      "
      title="修改前后记录"
      width="min(720px, calc(100vw - 24px))"
      ><p class="rp-help">记录包含操作人、时间、规则快照及数据版本。</p>
      <pre class="rp-audit">{{
        JSON.stringify(
          { 修改前: auditDetail?.before, 修改后: auditDetail?.after },
          null,
          2,
        )
      }}</pre>
    </ElDialog>
  </div>
</template>
