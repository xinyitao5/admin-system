<script setup lang="ts">
import { ref, reactive, onUnmounted } from "vue";
import { ElMessage, ElDialog, ElButton } from "element-plus";
import { api, ApiError, chunkHeaders, messageOf } from "../api";
import { bytes, type Listing } from "./shared";
import { useAuth } from "../stores/auth";
const props = defineProps<{ folder: number; mkdir: boolean }>();
const emit = defineEmits<{ done: [] }>();
const files = ref<HTMLInputElement>(),
  folders = ref<HTMLInputElement>();
type Job = {
  file: File;
  dest: number;
  state: string;
  done: number;
  rate: number;
  task: string;
  key: string;
  pause: boolean;
  error: string;
};
const jobs = ref<Job[]>([]),
  conflict = ref(""),
  applyAll = ref(false);
let resolveChoice: (v: string) => void = () => {},
  batchChoice = "",
  running = false;
function choose(v: string) {
  if (applyAll.value) batchChoice = v;
  conflict.value = "";
  resolveChoice(v);
}
async function run(j: Job) {
  j.state = "上传中";
  j.pause = false;
  j.error = "";
  let parts: Record<string, string> = {},
    chunk = 8388608;
  if (j.task) {
    try {
      const s = await api<{ parts: Record<string, string>; chunk: number }>(
        "/drive/tasks/" + j.task,
      );
      parts = s.parts;
      chunk = s.chunk;
    } catch (e) {
      if (!(e instanceof ApiError) || e.status !== 404) throw e;
      j.task = "";
    }
  }
  if (!j.task) {
    const start = (choice: string) =>
      api<{ id: string; chunk: number } | null>("/drive/tasks", "POST", {
        folder: j.dest,
        name: j.file.name,
        size: j.file.size,
        conflict: choice,
      });
    let task;
    try {
      task = await start("ask");
    } catch (e) {
      if (!(e instanceof ApiError) || e.status !== 409) throw e;
      let choice = batchChoice;
      if (!choice) {
        conflict.value = j.file.name;
        choice = await new Promise<string>((r) => (resolveChoice = r));
      }
      task = await start(choice);
    }
    if (!task) {
      j.state = "已跳过";
      return;
    }
    j.task = task.id;
    chunk = task.chunk;
    localStorage.setItem(j.key, j.task);
  }
  j.done = 0;
  for (let i = 0; i * chunk < j.file.size; i++) {
    if (j.pause) {
      j.state = "已暂停";
      return;
    }
    const block = j.file.slice(i * chunk, (i + 1) * chunk),
      begin = performance.now();
    const hash = Array.from(
      new Uint8Array(
        await crypto.subtle.digest("SHA-256", await block.arrayBuffer()),
      ),
      (n) => n.toString(16).padStart(2, "0"),
    ).join("");
    if (parts[i] && parts[i] !== hash)
      throw Error("所选文件内容已变化，请取消任务后重新上传");
    if (!parts[i]) {
      const path = "/drive/tasks/" + j.task + "/parts/" + i;
      const direct = await api<{ url: string; checksum: string } | null>(
        path + "/direct",
        "POST",
        { sha256: hash },
      );
      const response = direct
        ? await fetch(direct.url, {
            method: "PUT",
            headers: { "x-amz-checksum-sha256": direct.checksum },
            body: block,
          })
        : await fetch("/api" + path + "?sha256=" + hash, {
            method: "PUT",
            headers: chunkHeaders(),
            body: block,
          });
      if (!response.ok) throw Error("分片上传失败，可重试");
      if (direct) await api(path + "/confirm", "POST");
      j.rate = (block.size * 1000) / Math.max(1, performance.now() - begin);
    }
    j.done += block.size;
  }
  if (j.pause) {
    j.state = "已暂停";
    return;
  }
  await api("/drive/tasks/" + j.task + "/finish", "POST");
  localStorage.removeItem(j.key);
  j.state = "已完成";
  emit("done");
}
async function drain() {
  if (running) return;
  running = true;
  try {
    for (const j of jobs.value) {
      if (j.state === "等待")
        try {
          await run(j);
        } catch (e) {
          j.state = "失败";
          j.error = messageOf(e);
        }
    }
  } finally {
    running = false;
  }
}
async function add(list: FileList | null) {
  if (!list) return;
  if (!running) {
    batchChoice = "";
    applyAll.value = false;
  }
  const cache = new Map<string, number>();
  const root = props.folder;
  try {
    for (const f of Array.from(list)) {
      let dest = root;
      for (const name of f.webkitRelativePath.split("/").slice(0, -1)) {
        const key = dest + "/" + name;
        if (!cache.has(key)) {
          const rows = await api<Listing>("/drive/list?folder=" + dest);
          const existing = rows.items.find(
            (r) => r.kind === "folder" && r.name === name,
          );
          cache.set(
            key,
            existing?.id ??
              (await api<number>("/drive/folders", "POST", {
                name,
                parent_id: dest,
              })),
          );
        }
        dest = cache.get(key)!;
      }
      const key = JSON.stringify([
        "drive",
        useAuth().user?.id,
        dest,
        f.name,
        f.size,
        f.lastModified,
      ]);
      if (
        jobs.value.some(
          (j) =>
            j.key === key && !["已完成", "已跳过", "已取消"].includes(j.state),
        )
      )
        continue;
      jobs.value.push(
        reactive({
          file: f,
          dest,
          state: "等待",
          done: 0,
          rate: 0,
          task: localStorage.getItem(key) || "",
          key,
          pause: false,
          error: "",
        }),
      );
    }
    void drain();
  } catch (e) {
    ElMessage.error(messageOf(e));
  }
  if (files.value) files.value.value = "";
  if (folders.value) folders.value.value = "";
}
async function cancel(j: Job) {
  try {
    if (j.task) await api("/drive/tasks/" + j.task, "DELETE");
    localStorage.removeItem(j.key);
    j.state = "已取消";
  } catch (e) {
    ElMessage.error(messageOf(e));
  }
}
onUnmounted(() => {
  jobs.value.forEach((j) => {
    j.pause = true;
    if (j.state === "等待") j.state = "已暂停";
  });
  if (conflict.value) choose("skip");
});
</script>
<template>
  <section
    class="upload-zone"
    @dragover.prevent
    @drop.prevent="add($event.dataTransfer?.files || null)"
  >
    <input
      hidden
      type="file"
      multiple
      ref="files"
      @change="add(files?.files || null)"
    /><input
      hidden
      type="file"
      webkitdirectory
      multiple
      ref="folders"
      @change="add(folders?.files || null)"
    />
    <ElButton type="primary" @click="files?.click()">上传文件</ElButton
    ><ElButton v-if="mkdir" @click="folders?.click()">上传文件夹</ElButton
    ><span>或拖入文件 · 中断后可重选原文件续传</span>
    <div v-for="j in jobs" :key="j.key + j.state" class="transfer">
      <b>{{ j.file.name }}</b> {{ j.state }} · {{ bytes(j.done) }} /
      {{ bytes(j.file.size) }}
      <progress :value="j.done" :max="j.file.size || 1" />
      {{ bytes(j.rate) }}/秒 · 剩余
      {{ j.rate ? Math.ceil((j.file.size - j.done) / j.rate) + " 秒" : "—" }}
      <button v-if="j.state === '上传中'" @click="j.pause = true">暂停</button
      ><template v-if="['失败', '已暂停'].includes(j.state)"
        ><button
          @click="
            j.state = '等待';
            drain();
          "
        >
          继续 / 重试</button
        ><button @click="cancel(j)">取消</button></template
      >{{ j.error }}
    </div>
    <ElDialog
      :model-value="!!conflict"
      title="发现同名项目"
      :close-on-click-modal="false"
      :show-close="false"
      :close-on-press-escape="false"
      ><p>{{ conflict }}</p>
      <p>
        <label
          ><input
            type="checkbox"
            v-model="applyAll"
          />将选择应用于本批次重复文件</label
        >
      </p>
      <template #footer
        ><ElButton @click="choose('skip')">跳过</ElButton
        ><ElButton @click="choose('keep')">保留两个</ElButton
        ><ElButton type="primary" @click="choose('overwrite')"
          >覆盖原文件</ElButton
        ></template
      ></ElDialog
    >
  </section>
</template>
