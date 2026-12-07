<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import {
  ElButton,
  ElInput,
  ElMessage,
  ElMessageBox,
  ElOption,
  ElPagination,
  ElSelect,
} from "element-plus";
import {
  Ban,
  CheckCircle2,
  CircleSlash,
  KeyRound,
  List,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  ShieldCheck,
  UserCheck,
  UsersRound,
} from "lucide-vue-next";
import { api, messageOf } from "../api";
import UserDialog from "../components/UserDialog.vue";
import { useAuth } from "../stores/auth";
import {
  formatTime,
  roleLabel,
  statusLabel,
  type Role,
  type Status,
  type User,
} from "../types";
const auth = useAuth();
const stats = ref<{
  total: number;
  active: number;
  disabled: number;
  admins: number;
} | null>(null);
const cards = computed(() => [
  {
    label: "用户总数",
    value: stats.value?.total,
    icon: UsersRound,
    color: "blue",
  },
  {
    label: "已启用用户",
    value: stats.value?.active,
    icon: UserCheck,
    color: "green",
  },
  {
    label: "已禁用用户",
    value: stats.value?.disabled,
    icon: CircleSlash,
    color: "amber",
  },
  {
    label: "管理员",
    value: stats.value?.admins,
    icon: ShieldCheck,
    color: "purple",
  },
]);
const items = ref<User[]>([]),
  total = ref(0),
  page = ref(1),
  size = ref(10);
const q = ref(""),
  role = ref<Role | "">(""),
  status = ref<Status | "">("");
const loading = ref(true),
  error = ref(""),
  open = ref(false),
  selected = ref<User | null>(null);
const mode = ref<"create" | "edit" | "password">("create");
let sequence = 0,
  timer: ReturnType<typeof setTimeout> | undefined;
async function load() {
  const current = ++sequence;
  clearTimeout(timer);
  loading.value = true;
  error.value = "";
  const p = new URLSearchParams({
    page: String(page.value),
    size: String(size.value),
    q: q.value.trim(),
  });
  if (role.value) p.set("role", role.value);
  if (status.value) p.set("status", status.value);
  try {
    const [list, counts] = await Promise.all([
      api<{ items: User[]; total: number }>("/users?" + p),
      api<NonNullable<typeof stats.value>>("/users/stats"),
    ]);
    if (current !== sequence) return;
    if (page.value > 1 && list.total <= (page.value - 1) * size.value) {
      page.value = Math.max(1, Math.ceil(list.total / size.value));
      return;
    }
    items.value = list.items;
    total.value = list.total;
    stats.value = counts;
  } catch (e) {
    if (current === sequence) error.value = messageOf(e);
  } finally {
    if (current === sequence) loading.value = false;
  }
}
watch([q, role, status, size], () => {
  clearTimeout(timer);
  sequence++;
  if (page.value !== 1) page.value = 1;
  else timer = setTimeout(load, 180);
});
watch(page, load);
onMounted(load);
onBeforeUnmount(() => {
  clearTimeout(timer);
  sequence++;
});
function dialog(kind: typeof mode.value, user: User | null = null) {
  mode.value = kind;
  selected.value = user;
  open.value = true;
}
async function saved() {
  if (selected.value?.id === auth.user?.id) {
    try {
      await auth.refresh();
    } catch (e) {
      ElMessage.error(messageOf(e));
      return;
    }
    if (!auth.user) {
      window.dispatchEvent(new Event("session-expired"));
      return;
    }
  }
  await load();
}
async function toggle(user: User) {
  const action = user.status === "active" ? "禁用" : "启用";
  try {
    await ElMessageBox.confirm(
      "确认" + action + "账号“" + user.username + "”？",
      action + "用户",
      { confirmButtonText: "确认" + action, cancelButtonText: "取消" },
    );
  } catch {
    return;
  }
  try {
    await api(
      "/users/" +
        user.id +
        "/status?status=" +
        (user.status === "active" ? "disabled" : "active"),
      "PUT",
    );
    if (user.id === auth.user?.id) {
      window.dispatchEvent(new Event("session-expired"));
      return;
    }
    ElMessage.success("账号已" + action);
    await load();
  } catch (e) {
    ElMessage.error(messageOf(e));
  }
}
</script>
<template>
  <div>
    <section class="page-title">
      <div>
        <h1>用户管理</h1>
        <p>管理系统用户、账号状态与访问权限。</p>
      </div>
      <button class="primary" @click="dialog('create')">
        <Plus :size="17" />新增用户
      </button>
    </section>
    <div class="stats">
      <article v-for="card in cards" :key="card.label" class="surface stat">
        <div>
          <p>{{ card.label }}</p>
          <strong>{{ card.value ?? "—" }}</strong>
        </div>
        <span :class="['stat-icon', card.color]"
          ><component :is="card.icon" :size="20"
        /></span>
      </article>
    </div>
    <section class="surface user-list">
      <header class="list-heading">
        <div class="section-title">
          <List :size="19" />
          <h2>用户列表</h2>
        </div>
        <button
          class="icon-btn"
          title="刷新列表"
          aria-label="刷新列表"
          @click="load"
        >
          <RefreshCw :size="16" />
        </button>
      </header>
      <div class="filters">
        <ElInput
          v-model="q"
          :prefix-icon="Search"
          clearable
          maxlength="100"
          aria-label="搜索用户"
          placeholder="搜索账号、昵称或邮箱"
        /><ElSelect
          v-model="role"
          clearable
          aria-label="筛选角色"
          placeholder="全部角色"
          ><ElOption label="管理员" value="admin" /><ElOption
            label="普通用户"
            value="user" /></ElSelect
        ><ElSelect
          v-model="status"
          clearable
          aria-label="筛选状态"
          placeholder="全部状态"
          ><ElOption label="已启用" value="active" /><ElOption
            label="已禁用"
            value="disabled"
        /></ElSelect>
      </div>
      <p v-if="error" class="list-message form-error" role="alert">
        {{ error }} <ElButton @click="load">重试</ElButton>
      </p>
      <template v-else
        ><div class="table-scroll">
          <table>
            <thead>
              <tr>
                <th>用户</th>
                <th>邮箱</th>
                <th>角色</th>
                <th>状态</th>
                <th>最后登录</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="user in items" :key="user.id">
                <td>
                  <div class="user-cell">
                    <span class="avatar">{{ user.nickname.slice(0, 1) }}</span>
                    <div>
                      <b>{{ user.nickname }}</b><small>{{
                        user.username
                      }}</small>
                    </div>
                  </div>
                </td>
                <td>{{ user.email || "—" }}</td>
                <td>
                  <span
                    class="role-pill"
                    :class="{ admin: user.role === 'admin' }"
                    >{{ roleLabel(user.role) }}</span
                  >
                </td>
                <td>
                  <span class="status-pill" :class="user.status">{{
                    statusLabel(user.status)
                  }}</span>
                </td>
                <td class="date">{{ formatTime(user.last_login_at) }}</td>
                <td>
                  <div class="row-actions">
                    <button
                      class="icon-btn"
                      title="编辑用户"
                      :aria-label="'编辑 ' + user.username"
                      @click="dialog('edit', user)"
                    >
                      <Pencil :size="15" /></button
                    ><button
                      class="icon-btn"
                      title="重置密码"
                      :aria-label="'重置密码 ' + user.username"
                      @click="dialog('password', user)"
                    >
                      <KeyRound :size="15" /></button
                    ><button
                      class="icon-btn"
                      :title="
                        user.status === 'active' ? '禁用用户' : '启用用户'
                      "
                      :aria-label="
                        (user.status === 'active' ? '禁用 ' : '启用 ') +
                        user.username
                      "
                      @click="toggle(user)"
                    >
                      <component
                        :is="user.status === 'active' ? Ban : CheckCircle2"
                        :size="15"
                      />
                    </button>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-if="!items.length" class="empty">
          <UsersRound :size="28" />
          <p>{{ loading ? "正在读取用户…" : "没有找到匹配的用户" }}</p>
        </div></template
      >
      <footer class="table-footer">
        <small>共 {{ total }} 位用户</small
        ><ElPagination
          v-model:current-page="page"
          v-model:page-size="size"
          :total="total"
          :page-sizes="[10, 20, 50]"
          :pager-count="5"
          size="small"
          layout="sizes, prev, pager, next"
        />
      </footer>
    </section>
    <UserDialog v-model="open" :mode="mode" :user="selected" @saved="saved" />
  </div>
</template>
