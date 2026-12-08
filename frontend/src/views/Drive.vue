<script setup lang="ts">
import { computed, ref, watch, onUnmounted } from "vue";
import { useRouter, useRoute } from "vue-router";
import {
  ElButton,
  ElDialog,
  ElInput,
  ElMessage,
  ElMessageBox,
} from "element-plus";
import {
  Folder,
  FileText,
  FolderOpen,
  LayoutGrid,
  List,
  ChevronRight,
} from "lucide-vue-next";
import { api, ApiError, messageOf } from "../api";
import { type Entry, type Listing, bytes } from "../drive/shared";
import UploadPanel from "../drive/UploadPanel.vue";
import { useAuth } from "../stores/auth";
const opLabels: Record<string, string> = {
  rename: "重命名",
  copy: "复制",
  move: "移动",
  delete: "删除",
};
const route = useRoute(),
  router = useRouter(),
  auth = useAuth();
const folder = computed(() => Number(route.query.folder) || 0),
  view = computed(() => route.path.slice(1));
const data = ref<Listing>({ items: [], path: [], rights: [] }),
  q = ref(""),
  sort = ref(view.value==="recent"?"recent":"name"),
  desc = ref(false),
  type = ref(""),
  grid = ref(localStorage.getItem("drive-grid") === "true"),
  picked = ref<Entry[]>([]),
  error = ref(""),
  detail = ref<Entry | null>(null);
const target = ref<number>(),
  destinations = ref<{ id: number; name: string }[]>([]),
  transfer = ref<{ r: Entry; action: string } | null>(null);
const rows = computed(() =>
  data.value.items
    .filter(
      (r) =>
        r.name.toLowerCase().includes(q.value.toLowerCase()) &&
        (!type.value || category(r) === type.value),
    )
    .sort(
      (a, b) =>
        (sort.value === "recent" ? 0 : sort.value === "size"
          ? a.size - b.size
          : sort.value === "created"
            ? a.created.localeCompare(b.created)
            : a.name.localeCompare(b.name, "zh-CN", { numeric: true })) *
        (desc.value ? -1 : 1),
    ),
);
function category(r: Entry) {
  return r.kind === "folder"
    ? "目录"
    : r.name.includes(".")
      ? r.name.split(".").pop()!.toUpperCase()
      : "其他";
}
let seq = 0;
async function load() {
  const n = ++seq;
  try {
    const result = await api<Listing>(
      "/drive/list?view=" +
        (view.value === "files" ? "all" : view.value) +
        (folder.value ? "&folder=" + folder.value : "") +
        "&q=" +
        encodeURIComponent(q.value),
    );
    if (n === seq) {
      data.value = result;
      error.value = "";
      picked.value = [];
    }
  } catch (e) {
    if (n === seq) {
      data.value = { items: [], rights: [], path: [] };
      error.value = messageOf(e);
    }
  }
}
watch(() => route.fullPath, load, { immediate: true });
let searchTimer: ReturnType<typeof setTimeout>;
watch(q, () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(load, 180);
});
onUnmounted(() => clearTimeout(searchTimer));
function enter(id: number) {
  q.value = "";
  router.push({ path: "/files", query: id ? { folder: id } : {} });
}
async function promptName(title: string, value = "") {
  return (
    await ElMessageBox.prompt("名称", title, {
      inputValue: value,
      confirmButtonText: "确定",
      cancelButtonText: "取消",
    })
  ).value;
}
async function guard(fn: () => Promise<void>) {
  try {
    await fn();
  } catch (e) {
    if (e !== "cancel" && e !== "close") ElMessage.error(messageOf(e));
  }
}
function mkdir() {
  guard(async () => {
    await api("/drive/folders", "POST", {
      name: await promptName("新建文件夹"),
      parent_id: folder.value || null,
    });
    await load();
  });
}
async function action(
  r: Entry,
  op: string,
  options: Record<string, unknown> = {},
) {
  return api("/drive/action", "POST", {
    kind: r.kind,
    id: r.id,
    action: op,
    ...options,
  });
}
function command(r: Entry, op: string) {
  guard(async () => {
    if (op === "rename")
      await action(r, op, { name: await promptName("重命名", r.name) });
    if (op === "move" || op === "copy") {
      destinations.value = await api("/drive/destinations");
      target.value = undefined;
      transfer.value = { r, action: op };
      return;
    }
    if (op === "delete" || op === "purge") {
      await ElMessageBox.confirm(
        (op === "purge" ? "永久删除后无法恢复：" : "移入回收站：") + r.name,
        "请确认",
        { confirmButtonText: "确认删除", cancelButtonText: "取消" },
      );
      await action(r, op, { confirmed: true });
    }
    if (op === "restore") await restore(r);
    await load();
  });
}
async function restore(r: Entry) {
  try {
    await action(r, "restore");
  } catch (e) {
    if (!(e instanceof ApiError) || e.status !== 409) throw e;
    await ElMessageBox.confirm(
      r.name + "：原位置有同名项目，要保留两个吗？",
      "恢复冲突",
    );
    await action(r, "restore", { keep: true });
  }
}
function restoreMany() {
  guard(async () => {
    try {
      for (const r of picked.value) await restore(r);
    } finally {
      await load();
    }
  });
}
function send() {
  guard(async () => {
    if (!target.value || !transfer.value) return;
    await action(transfer.value.r, transfer.value.action, {
      destination: target.value,
    });
    transfer.value = null;
    await load();
  });
}
function url(r: Entry, mode: string) {
  return "/api/drive/files/" + r.id + "/" + mode;
}
function open(r: Entry) {
  if (view.value === "trash") return;
  if (r.kind === "folder") enter(r.id);
  else detail.value = r;
}
function archive() {
  window.location.assign(
    "/api/drive/archive?items=" +
      encodeURIComponent(
        JSON.stringify(picked.value.map(({ kind, id }) => ({ kind, id }))),
      ),
  );
}
</script>
<template>
  <div class="drive">
    <header class="page-title">
      <div>
        <h1>{{ route.meta.title }}</h1>
        <p>
          {{
            view === "trash"
              ? "删除的项目保留 30 天。"
              : view === "recent"
                ? "最近预览和下载的共享文件。"
                : "浏览团队共享的文件与文件夹。"
          }}
        </p>
      </div>
      <ElButton
        v-if="view === 'files' && data.rights.includes('mkdir')"
        @click="mkdir"
        >新建文件夹</ElButton
      >
    </header>
    <UploadPanel
      v-if="view === 'files' && folder && data.rights.includes('upload')"
      :key="folder"
      :folder="folder"
      :mkdir="data.rights.includes('mkdir')"
      @done="load"
    />
    <section class="surface drive-panel">
      <div v-if="view === 'files'" class="breadcrumbs">
        <button @click="enter(0)"><FolderOpen :size="16" />共享目录</button
        ><template v-for="p in data.path" :key="p.id"
          ><ChevronRight :size="14" /><button @click="enter(p.id)">
            {{ p.name }}
          </button></template
        >
      </div>
      <div class="drive-tools">
        <ElInput v-model="q" placeholder="搜索文件或文件夹" clearable /><select
          v-model="type"
          aria-label="文件类型"
        >
          <option value="">全部类型</option>
          <option v-for="t in [...new Set(data.items.map(category))]" :key="t">
            {{ t }}
          </option></select
        ><select v-model="sort" aria-label="排序">
          <option v-if="view==='recent'" value="recent">最近访问时间</option><option value="name">名称</option>
          <option value="size">大小</option>
          <option value="created">创建时间</option></select
        ><button @click="desc = !desc">{{ desc ? "降序" : "升序" }}</button
        ><button
          title="切换视图"
          @click="
            grid = !grid;
            localStorageView(grid);
          "
        >
          <component :is="grid ? List : LayoutGrid" :size="16" /></button
        ><ElButton
          v-if="picked.length"
          @click="view === 'trash' ? restoreMany() : archive()"
          >{{ view === "trash" ? "批量恢复" : "打包下载" }} ({{
            picked.length
          }})</ElButton
        >
      </div>
      <p v-if="error" role="alert">{{ error }}</p>
      <div v-if="!rows.length" class="empty">
        <FolderOpen :size="32" />
        <p>{{ q ? "没有匹配的项目" : "暂无可见项目" }}</p>
      </div>
      <div :class="grid ? 'drive-grid' : 'drive-list'">
        <article v-for="r in rows" :key="r.kind + r.id" class="drive-item">
          <input
            type="checkbox"
            :aria-label="'选择 ' + r.name"
            v-model="picked"
            :value="r"
          /><button class="entry-name" @click="open(r)">
            <img
              v-if="
                grid && r.size <= 16*1024*1024 &&
                view !== 'trash' &&
                r.mime?.startsWith('image/') &&
                r.rights.includes('preview')
              "
              loading="lazy"
              :src="'/api/drive/thumb/' + r.id"
              alt=""
            /><component
              v-else
              :is="r.kind === 'folder' ? Folder : FileText"
              :size="24"
            /><b>{{ r.name }}</b></button
          ><small
            >{{ category(r) }} ·
            {{ r.kind === "folder" ? "文件夹" : bytes(r.size) }} · {{ r.owner
            }}<br />创建 {{ new Date(r.created).toLocaleString() }}<br />修改
            {{ new Date(r.updated).toLocaleString() }}</small
          >
          <div class="entry-actions">
            <template v-if="view === 'trash'"
              ><button @click="command(r, 'restore')">恢复</button
              ><button
                v-if="auth.user?.role === 'admin'"
                @click="command(r, 'purge')"
              >
                永久删除
              </button></template
            ><template v-else
              ><a
                v-if="r.kind === 'file' && r.rights.includes('download')"
                :href="url(r, 'download')"
                >下载</a
              ><button
                v-for="op in ['rename', 'copy', 'move', 'delete'].filter((x) =>
                  r.rights.includes(x === 'rename' ? 'edit' : x),
                )"
                :key="op"
                @click="command(r, op)"
              >
                {{ opLabels[op] }}
              </button></template
            >
          </div>
        </article>
      </div>
    </section>
    <ElDialog
      :model-value="!!detail"
      @close="detail = null"
      :title="detail?.name"
      ><template v-if="detail"
        ><p>
          {{ detail.mime || "此格式暂不支持在线预览" }} ·
          {{ bytes(detail.size) }} · {{ detail.owner }}
        </p>
        <p>创建于 {{ new Date(detail.created).toLocaleString() }}</p>
        <img
          class="preview"
          v-if="
            detail.mime?.startsWith('image/') &&
            detail.rights.includes('preview')
          "
          :src="url(detail, 'preview')"
        /><video
          class="preview"
          v-else-if="
            detail.mime?.startsWith('video/') &&
            detail.rights.includes('preview')
          "
          controls
          preload="metadata"
          :src="url(detail, 'preview')"
        /><audio
          v-else-if="
            detail.mime?.startsWith('audio/') &&
            detail.rights.includes('preview')
          "
          controls
          :src="url(detail, 'preview')"
        /><a
          v-else-if="detail.mime && detail.rights.includes('preview')"
          :href="url(detail, 'preview')"
          target="_blank"
          rel="noopener"
          >打开在线预览</a
        >
        <p>
          <a
            v-if="detail.rights.includes('download')"
            :href="url(detail, 'download')"
            >下载原文件</a
          >
        </p></template
      ></ElDialog
    >
    <ElDialog
      :model-value="!!transfer"
      @close="transfer = null"
      title="选择目标文件夹"
      ><select v-model="target">
        <option v-for="d in destinations" :value="d.id" :key="d.id">
          {{ d.name }}
        </option></select
      ><template #footer
        ><ElButton type="primary" :disabled="!target" @click="send"
          >确认</ElButton
        ></template
      ></ElDialog
    >
  </div>
</template>
<script lang="ts">
function localStorageView(grid: boolean) {
  localStorage.setItem("drive-grid", String(grid));
}
</script>
