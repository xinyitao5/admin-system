<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  ArrowRight,
  Check,
  Eye,
  EyeOff,
  Fingerprint,
  KeyRound,
  LockKeyhole,
  ShieldCheck,
  UserRound,
} from "lucide-vue-next";
import Brand from "../components/Brand.vue";
import ServiceState from "../components/ServiceState.vue";
import { api, messageOf } from "../api";
import { useAuth } from "../stores/auth";
import type { SessionData } from "../types";

const router = useRouter(),
  route = useRoute(),
  auth = useAuth();
const activating = computed(() => route.path === "/activate");
const token = ref("");
const inviteInput = ref("");
function readInvite(value: string) {
  const candidate = value.trim().split("#").pop() ?? "";
  return /^[A-Za-z0-9_-]{43}$/.test(candidate) ? candidate : "";
}
watch(
  () => route.hash,
  (hash) => {
    if (!activating.value || !hash) return;
    token.value = readInvite(hash);
    history.replaceState(history.state, "", location.pathname);
  },
  { immediate: true },
);
const username = ref(""),
  password = ref(""),
  confirm = ref(""),
  remember = ref(false);
const show = ref(false),
  error = ref(""),
  busy = ref(false);
async function submit() {
  if (busy.value) return;
  error.value = "";
  const invite = token.value || readInvite(inviteInput.value);
  if (activating.value && !invite) {
    error.value = "请粘贴完整的初始化链接，保留 # 后面的邀请码。";
    return;
  }
  if (activating.value && password.value !== confirm.value) {
    error.value = "两次密码不一致";
    return;
  }
  busy.value = true;
  try {
    const data = activating.value
      ? await api<SessionData>("/auth/activate", "POST", {
          token: invite,
          password: password.value,
        })
      : await api<SessionData>("/auth/login", "POST", {
          username: username.value.trim(),
          password: password.value,
          remember: remember.value,
        });
    auth.accept(data);
    await router.replace(data.user.role === "admin" ? "/users" : "/profile");
  } catch (e) {
    error.value = messageOf(e);
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <div class="login-page">
    <header class="public-header"><Brand /><ServiceState /></header>
    <main class="login-main">
      <div class="login-panel">
        <div class="security-art">
          <div class="art-grid"></div>
          <img class="shield-image" src="/security.webp" alt="" />
          <span class="art-tag"><span></span>安全访问</span>
          <div class="art-caption">
            <span class="caption-line"></span>
            <h2>身份验证中心</h2>
            <p>统一验证身份，安全访问管理工作台。</p>
          </div>
          <div class="corner corner-t"></div>
          <div class="corner corner-b"></div>
        </div>
        <section class="login-fields">
          <div class="login-icon">
            <Fingerprint :size="26" :stroke-width="1.6" />
          </div>
          <h1>{{ activating ? "初始化管理员" : "登录后台" }}</h1>
          <p class="intro">
            {{
              activating
                ? "为管理员账号 admin 设置首次登录密码。"
                : "请输入您的账号和密码，访问管理工作台。"
            }}
          </p>
          <form @submit.prevent="submit">
            <label v-if="activating && !token" class="field">
              初始化链接或邀请码
              <span class="input-wrap">
                <KeyRound :size="17" /><input v-model="inviteInput" type="password"
                  required autocomplete="off" placeholder="请粘贴完整链接或邀请码" />
              </span>
              <small class="invite-help">当前页面缺少邀请码，请从原消息复制完整的初始化链接。</small>
            </label>
            <label v-if="!activating" class="field"
              >登录账号
              <span class="input-wrap"
                ><UserRound :size="17" /><input
                  v-model="username"
                  autocomplete="username"
                  required
                  maxlength="48"
                  placeholder="请输入登录账号"
              /></span>
            </label>
            <label class="field"
              >{{ activating ? "设置密码" : "登录密码" }}
              <span class="input-wrap"
                ><LockKeyhole :size="17" /><input
                  v-model="password"
                  :type="show ? 'text' : 'password'"
                  :autocomplete="
                    activating ? 'new-password' : 'current-password'
                  "
                  required
                  :minlength="activating ? 12 : 1"
                  maxlength="128"
                  :placeholder="
                    activating ? '请输入 12–128 位密码' : '请输入登录密码'
                  " />
                <button
                  class="eye"
                  type="button"
                  :aria-label="show ? '隐藏密码' : '显示密码'"
                  @click="show = !show"
                >
                  <component :is="show ? EyeOff : Eye" :size="17" /></button
              ></span>
            </label>
            <label v-if="activating" class="field"
              >确认密码<span class="input-wrap"
                ><KeyRound :size="17" /><input
                  v-model="confirm"
                  type="password"
                  autocomplete="new-password"
                  required
                  placeholder="请再次输入密码" /></span
            ></label>
            <label v-else class="remember"
              ><input type="checkbox" v-model="remember" /><span
                ><Check :size="12" /></span
              >记住登录状态</label
            >
            <p v-if="error" class="form-error" role="alert">{{ error }}</p>
            <button class="primary login-submit" :disabled="busy">
              {{
                busy ? "正在验证…" : activating ? "设置密码并进入后台" : "登录"
              }}<ArrowRight :size="17" />
            </button>
          </form>
          <div class="login-note">
            <ShieldCheck :size="15" /><span>仅限已授权用户访问</span>
          </div>
        </section>
      </div>
    </main>
    <footer class="public-footer">
      <span>后台管理系统</span><span class="version">v1.0.0</span>
    </footer>
  </div>
</template>
