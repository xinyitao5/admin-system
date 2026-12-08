<script setup lang="ts">
import { ref, watch } from "vue";
import { useRoute } from "vue-router";
import {
  ElMessage,
  ElMessageBox,
  ElButton,
  ElInput,
  ElSelect,
  ElOption,
  ElDialog,
  ElCheckbox,
  ElSwitch,
} from "element-plus";
import { api, messageOf } from "../api";
import { labels, bytes } from "../drive/shared";
interface Named {
  id: number;
  name: string;
}
interface Group extends Named {
  description: string;
  members: number[];
}
interface Grant {
  subject: "user" | "group";
  subject_id: number;
  rights: string[];
}
interface Directory {
  users: Named[];
  groups: Group[];
  folders: Named[];
  rights: string[];
}
interface Stats {
  total: number;
  trash: number;
  files: number;
  folders: number;
  types: Record<string, number>;
  directories: Record<string, number>;
  provider: string;
  healthy: boolean;
  tasks: { name: string; size: number; parts: number }[];
}
interface Log {
  id: number;
  user: string;
  action: string;
  target: string;
  time: string;
  ip: string;
  result: string;
}
const route = useRoute(),
  dir = ref<Directory>({ users: [], groups: [], folders: [], rights: [] }),
  stats = ref<Stats>(),
  logs = ref<Log[]>([]),
  page = ref(1),
  folder = ref<number>(),
  rules = ref<{ inherit: boolean; grants: Grant[] }>(),
  edit = ref<Group>(),
  show = ref(false),
  error = ref("");
async function load() {
  try {
    error.value = "";
    if (route.path === "/storage")
      stats.value = await api("/drive/admin/storage");
    else if (route.path === "/logs")
      logs.value = await api("/drive/admin/logs?page=" + page.value);
    else dir.value = await api("/drive/admin/directory");
  } catch (e) {
    error.value = messageOf(e);
  }
}
watch(() => route.path, load, { immediate: true });
watch(page, load);
watch(folder, async (id) => {
  rules.value = undefined;
  try {
    const result = await api<{ inherit: boolean; grants: Grant[] }>(
      "/drive/admin/permissions/" + id,
    );
    if (id === folder.value) rules.value = result;
  } catch (e) {
    ElMessage.error(messageOf(e));
  }
});
function group(g?: Group) {
  edit.value = g
    ? { ...g, members: [...g.members] }
    : { id: 0, name: "", description: "", members: [] };
  show.value = true;
}
async function saveGroup() {
  try {
    const g = edit.value!;
    await api("/drive/admin/groups" + (g.id ? "?id=" + g.id : ""), "POST", g);
    show.value = false;
    await load();
  } catch (e) {
    ElMessage.error(messageOf(e));
  }
}
async function remove(g: Group) {
  try {
    await ElMessageBox.confirm("删除用户组及其授权：" + g.name, "确认删除");
    await api("/drive/admin/groups/" + g.id, "DELETE");
    await load();
  } catch (e) {
    if (e !== "cancel" && e !== "close") ElMessage.error(messageOf(e));
  }
}
async function save() {
  try {
    await api("/drive/admin/permissions/" + folder.value, "PUT", rules.value);
    ElMessage.success("权限已保存");
  } catch (e) {
    ElMessage.error(messageOf(e));
  }
}
</script>
<template>
  <div class="drive">
    <header class="page-title">
      <h1>{{ route.meta.title }}</h1>
      <ElButton v-if="route.path === '/groups'" type="primary" @click="group()"
        >新建用户组</ElButton
      ><ElButton v-else @click="load">刷新</ElButton>
    </header>
    <p v-if="error" role="alert">{{ error }}</p>
    <section class="surface drive-panel" v-if="route.path === '/groups'">
      <h2>团队用户组</h2>
      <p v-if="!dir.groups.length" class="empty">暂无用户组</p>
      <article v-for="g in dir.groups" class="drive-item" :key="g.id">
        <b>{{ g.name }}</b
        ><span>{{ g.description }}</span
        ><small>{{ g.members.length }} 位成员</small
        ><ElButton @click="group(g)">编辑成员</ElButton
        ><ElButton @click="remove(g)">删除</ElButton>
      </article>
    </section>
    <ElDialog v-model="show" title="用户组设置"
      ><form v-if="edit" @submit.prevent="saveGroup">
        <label class="field"
          >组名<ElInput v-model="edit.name" required maxlength="100" /></label
        ><label class="field"
          >描述<ElInput v-model="edit.description" maxlength="500" /></label
        ><label class="field"
          >成员<ElSelect v-model="edit.members" multiple filterable
            ><ElOption
              v-for="u in dir.users"
              :key="u.id"
              :value="u.id"
              :label="u.name" /></ElSelect></label
        ><ElButton native-type="submit" type="primary">保存用户组</ElButton>
      </form></ElDialog
    >
    <section v-if="route.path === '/permissions'" class="surface drive-panel">
      <label class="field"
        >共享文件夹<ElSelect
          v-model="folder"
          filterable
          placeholder="选择文件夹"
          ><ElOption
            v-for="f in dir.folders"
            :key="f.id"
            :label="f.name"
            :value="f.id" /></ElSelect></label
      ><template v-if="rules"
        ><p>继承父目录权限 <ElSwitch v-model="rules.inherit" /></p>
        <p class="helper">
          指定用户的权限优先于用户组；保留空的用户授权可拒绝访问。
        </p>
        <div v-for="(g, i) in rules.grants" :key="i" class="grant">
          <select v-model="g.subject" @change="g.subject_id = 0">
            <option value="user">指定用户</option>
            <option value="group">用户组</option></select
          ><select v-model="g.subject_id">
            <option :value="0" disabled>选择授权对象</option>
            <option
              v-for="s in g.subject === 'user' ? dir.users : dir.groups"
              :key="s.id"
              :value="s.id"
            >
              {{ s.name }}
            </option></select
          ><button @click="rules.grants.splice(i, 1)">移除</button>
          <div>
            <label v-for="key in dir.rights" :key="key"
              ><input type="checkbox" v-model="g.rights" :value="key" />{{
                labels[key]
              }}</label
            >
          </div>
        </div>
        <ElButton
          @click="
            rules.grants.push({
              subject: 'group',
              subject_id: 0,
              rights: ['list'],
            })
          "
          >添加授权</ElButton
        ><ElButton type="primary" @click="save">保存权限</ElButton></template
      >
    </section>
    <template v-if="route.path === '/storage' && stats"
      ><div class="stats">
        <div
          v-for="(val, label) in {
            文件占用: bytes(stats.total),
            文件数量: stats.files,
            文件夹数量: stats.folders,
            回收站占用: bytes(stats.trash),
          }"
          :key="label"
          class="surface stat"
        >
          <div>
            <p>{{ label }}</p>
            <strong>{{ val }}</strong>
          </div>
        </div>
      </div>
      <section class="surface drive-panel">
        <h2>
          {{ stats.provider }} · {{ stats.healthy ? "服务正常" : "连接异常" }}
        </h2>
        <div
          v-for="(data, title) in {
            各目录占用: stats.directories,
            文件类型占用: stats.types,
          }"
          :key="title"
        >
          <h3>{{ title }}</h3>
          <p v-for="(size, k) in data" :key="k">{{ k }} · {{ bytes(size) }}</p>
        </div>
        <h3>未完成上传（{{ stats.tasks.length }}）</h3>
        <p v-for="t in stats.tasks">
          {{ t.name }} · {{ bytes(t.size) }} · 已提交 {{ t.parts }} 片
        </p>
      </section></template
    >
    <section v-if="route.path === '/logs'" class="surface drive-panel">
      <div class="table-scroll">
        <table>
          <thead>
            <tr>
              <th
                v-for="s in [
                  '时间',
                  '操作用户',
                  '操作',
                  '对象',
                  'IP 地址',
                  '结果',
                ]"
              >
                {{ s }}
              </th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="l in logs" :key="l.id">
              <td>{{ new Date(l.time).toLocaleString() }}</td>
              <td>{{ l.user }}</td>
              <td>{{ l.action }}</td>
              <td>{{ l.target }}</td>
              <td>{{ l.ip }}</td>
              <td>{{ l.result }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <ElButton :disabled="page === 1" @click="page--">上一页</ElButton>{{ page
      }}<ElButton :disabled="logs.length !== 100" @click="page++"
        >下一页</ElButton
      >
    </section>
  </div>
</template>
