<script setup lang="ts">
import { ref } from "vue";
import { useRouter } from "vue-router";
import { ElButton, ElDialog, ElInput, ElMessage } from "element-plus";
import { KeyRound, LogOut, ShieldCheck, UserRound } from "lucide-vue-next";
import { api, messageOf } from "../api";
import { useAuth } from "../stores/auth";
import { roleLabel, statusLabel, formatTime } from "../types";
const auth = useAuth(),
  router = useRouter();
const open = ref(false),
  old = ref(""),
  password = ref(""),
  confirm = ref(""),
  error = ref(""),
  busy = ref(false);
function change() {
  old.value = password.value = confirm.value = error.value = "";
  open.value = true;
}
async function save() {
  if (busy.value) return;
  error.value = "";
  if (password.value !== confirm.value) {
    error.value = "两次密码不一致";
    return;
  }
  busy.value = true;
  try {
    await api("/auth/password", "POST", {
      current_password: old.value,
      password: password.value,
    });
    auth.clear();
    ElMessage.success("密码已修改，请重新登录");
    await router.replace("/login");
  } catch (e) {
    error.value = messageOf(e);
  } finally {
    busy.value = false;
  }
}
async function logout() {
  try {
    await auth.logout();
    await router.replace("/login");
  } catch (e) {
    ElMessage.error(messageOf(e));
  }
}
</script>
<template>
  <div v-if="auth.user">
    <div class="page-title">
      <div>
        <h1>个人中心</h1>
        <p>查看账号信息，管理您的登录安全。</p>
      </div>
    </div>
    <section class="surface profile-card">
      <div class="section-title">
        <UserRound :size="18" />
        <h2>个人信息</h2>
      </div>
      <div class="identity-line">
        <span class="avatar large">{{ auth.user.nickname.slice(0, 1) }}</span>
        <div>
          <h2>{{ auth.user.nickname }}</h2>
          <small>@{{ auth.user.username }}</small>
        </div>
      </div>
      <dl class="details">
        <div>
          <dt>账号角色</dt>
          <dd>{{ roleLabel(auth.user.role) }}</dd>
        </div>
        <div>
          <dt>账号状态</dt>
          <dd>{{ statusLabel(auth.user.status) }}</dd>
        </div>
        <div>
          <dt>邮箱地址</dt>
          <dd>{{ auth.user.email || "未设置" }}</dd>
        </div>
        <div>
          <dt>最后登录</dt>
          <dd>{{ formatTime(auth.user.last_login_at) }}</dd>
        </div>
        <div>
          <dt>创建时间</dt>
          <dd>{{ formatTime(auth.user.created_at) }}</dd>
        </div>
      </dl>
    </section>
    <section class="surface profile-card">
      <div class="section-title">
        <ShieldCheck :size="18" />
        <h2>账号安全</h2>
      </div>
      <div class="actions">
        <ElButton @click="change"><KeyRound :size="15" />修改密码</ElButton
        ><ElButton @click="logout"><LogOut :size="15" />退出登录</ElButton>
      </div>
    </section>
    <ElDialog v-model="open" title="修改密码" width="420" destroy-on-close
      ><form @submit.prevent="save">
        <label class="field"
          >当前密码<ElInput
            v-model="old"
            type="password"
            show-password
            autocomplete="current-password"
            required
            maxlength="128"
        /></label>
        <label class="field"
          >新密码<ElInput
            v-model="password"
            type="password"
            show-password
            autocomplete="new-password"
            required
            minlength="12"
            maxlength="128"
            placeholder="12–128 位"
        /></label>
        <label class="field"
          >确认新密码<ElInput
            v-model="confirm"
            type="password"
            show-password
            autocomplete="new-password"
            required
        /></label>
        <p class="helper">修改后，所有设备均需重新登录。</p>
        <p v-if="error" role="alert" class="form-error">{{ error }}</p>
        <div class="dialog-footer">
          <ElButton @click="open = false">取消</ElButton
          ><ElButton type="primary" native-type="submit" :loading="busy"
            >保存密码</ElButton
          >
        </div>
      </form></ElDialog
    >
  </div>
</template>
