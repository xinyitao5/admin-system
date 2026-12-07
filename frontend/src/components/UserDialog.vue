<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import {
  ElButton,
  ElDialog,
  ElInput,
  ElMessage,
  ElOption,
  ElSelect,
} from "element-plus";
import { api, messageOf } from "../api";
import type { Role, Status, User } from "../types";
const open = defineModel<boolean>({ required: true });
const props = defineProps<{
  mode: "create" | "edit" | "password";
  user: User | null;
}>();
const emit = defineEmits<{ saved: [] }>();
const title = computed(
  () =>
    ({ create: "新增用户", edit: "编辑用户", password: "重置密码" })[
      props.mode
    ],
);
const form = reactive({
  username: "",
  nickname: "",
  email: "",
  password: "",
  role: "user" as Role,
  status: "active" as Status,
});
const busy = ref(false),
  error = ref("");
watch(open, (value) => {
  if (!value) {
    form.password = "";
    return;
  }
  error.value = "";
  const u = props.user;
  Object.assign(form, {
    username: u?.username || "",
    nickname: u?.nickname || "",
    email: u?.email || "",
    password: "",
    role: u?.role || "user",
    status: u?.status || "active",
  });
});
async function save() {
  if (busy.value) return;
  busy.value = true;
  error.value = "";
  const fields = {
    nickname: form.nickname.trim(),
    email: form.email.trim() || null,
    role: form.role,
    status: form.status,
  };
  try {
    if (props.mode === "create")
      await api("/users", "POST", {
        ...fields,
        username: form.username.trim(),
        password: form.password,
      });
    else if (props.mode === "edit")
      await api("/users/" + props.user!.id, "PUT", fields);
    else
      await api("/users/" + props.user!.id + "/password", "POST", {
        password: form.password,
      });
    ElMessage.success(title.value + "成功");
    open.value = false;
    emit("saved");
  } catch (e) {
    error.value = messageOf(e);
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <ElDialog
    v-model="open"
    :title="title"
    width="450"
    destroy-on-close
    :close-on-click-modal="false"
  >
    <form @submit.prevent="save">
      <label class="field"
        >登录账号<ElInput
          v-model="form.username"
          :disabled="mode !== 'create'"
          required
          minlength="3"
          maxlength="48"
          pattern="[a-zA-Z0-9_.\-]+"
          placeholder="3–48 位字母、数字、点、下划线或横线"
          autocomplete="off"
      /></label>
      <template v-if="mode !== 'password'">
        <label class="field"
          >用户昵称<ElInput
            v-model="form.nickname"
            required
            maxlength="64"
            placeholder="请输入用户昵称"
        /></label>
        <label class="field"
          >邮箱（选填）<ElInput
            v-model="form.email"
            type="email"
            maxlength="254"
            placeholder="请输入邮箱地址"
        /></label>
        <div class="form-pair">
          <label class="field"
            >角色<ElSelect v-model="form.role" aria-label="用户角色"
              ><ElOption value="user" label="普通用户" /><ElOption
                value="admin"
                label="管理员" /></ElSelect
          ></label>
          <label class="field"
            >状态<ElSelect v-model="form.status" aria-label="用户状态"
              ><ElOption value="active" label="已启用" /><ElOption
                value="disabled"
                label="已禁用" /></ElSelect
          ></label>
        </div>
      </template>
      <label v-if="mode !== 'edit'" class="field"
        >{{ mode === "create" ? "初始密码" : "新密码"
        }}<ElInput
          v-model="form.password"
          type="password"
          required
          minlength="12"
          maxlength="128"
          show-password
          autocomplete="new-password"
          placeholder="请输入 12–128 位密码"
      /></label>
      <p v-if="mode === 'password'" class="helper">
        重置后，此用户所有设备均需重新登录。
      </p>
      <p v-if="error" class="form-error" role="alert">{{ error }}</p>
      <div class="dialog-footer">
        <ElButton @click="open = false">取消</ElButton
        ><ElButton native-type="submit" type="primary" :loading="busy">{{
          mode === "password" ? "确认重置" : "保存"
        }}</ElButton>
      </div>
    </form>
  </ElDialog>
</template>
