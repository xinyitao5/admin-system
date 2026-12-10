<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ElMessage } from "element-plus";
import {
  ChevronRight,
  CircleUserRound,
  Layers3,
  LogOut,
  Menu,
  PanelLeftClose,
  PanelLeftOpen,
  X,
} from "lucide-vue-next";
import { driveMenus, adminMenus } from "../drive/shared";
import Brand from "./Brand.vue";
import ServiceState from "./ServiceState.vue";
import { messageOf } from "../api";
import { useAuth } from "../stores/auth";
import { roleLabel } from "../types";
import { theme } from "../theme";
const auth = useAuth(),
  router = useRouter(),
  route = useRoute();
const narrow = window.matchMedia("(max-width: 760px)");
const mobile = ref(narrow.matches),
  drawer = ref(false),
  collapsed = ref(localStorage.getItem("sidebar-collapsed") === "yes");
const compact = computed(() => !mobile.value && collapsed.value);
function resize() {
  mobile.value = narrow.matches;
  drawer.value = false;
}
function escape(e: KeyboardEvent) {
  if (e.key === "Escape") drawer.value = false;
}
onMounted(() => {
  narrow.addEventListener("change", resize);
  window.addEventListener("keydown", escape);
});
onUnmounted(() => {
  narrow.removeEventListener("change", resize);
  window.removeEventListener("keydown", escape);
});
function toggle() {
  if (mobile.value) drawer.value = !drawer.value;
  else {
    collapsed.value = !collapsed.value;
    localStorage.setItem("sidebar-collapsed", collapsed.value ? "yes" : "no");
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
  <div v-if="auth.user" class="shell" :class="{ compact }">
    <button
      v-if="mobile && drawer"
      aria-label="关闭导航"
      class="scrim"
      @click="drawer = false"
    ></button>
    <aside :class="{ opened: drawer }">
      <div class="side-head">
        <Brand :compact="compact" /><button
          v-if="mobile"
          class="icon-btn"
          aria-label="关闭导航栏"
          @click="drawer = false"
        >
          <X :size="18" />
        </button>
      </div>
      <div class="side-body">
        <nav style="margin-bottom: 20px">
          <RouterLink
            to="/reporting"
            title="运营数据填报"
            @click="drawer = false"
            ><Layers3 :size="18" /><span v-if="!compact"
              >运营数据填报</span
            ></RouterLink
          >
          <RouterLink to="/" title="美国市场每日热点" @click="drawer = false"
            ><Layers3 :size="18" /><span v-if="!compact"
              >美国市场每日热点</span
            ></RouterLink
          >
          <RouterLink
            v-if="auth.user.role === 'admin'"
            to="/intelligence/admin"
            title="美国市场热点管理"
            @click="drawer = false"
            ><Layers3 :size="18" /><span v-if="!compact"
              >美国市场热点管理</span
            ></RouterLink
          >
        </nav>
        <template
          v-for="section in [
            { name: '云端文件', menus: driveMenus },
            ...(auth.user.role === 'admin'
              ? [{ name: '系统管理', menus: adminMenus }]
              : []),
          ]"
          :key="section.name"
        >
          <p v-if="!compact" class="nav-heading">{{ section.name }}</p>
          <nav>
            <RouterLink
              v-for="item in section.menus"
              :key="item.path"
              :to="'/' + item.path"
              :title="item.title"
              @click="drawer = false"
              ><component :is="item.icon" :size="18" /><span v-if="!compact">{{
                item.title
              }}</span></RouterLink
            >
          </nav>
        </template>
        <nav>
          <RouterLink to="/profile" title="个人中心" @click="drawer = false"
            ><CircleUserRound :size="18" /><span v-if="!compact"
              >个人中心</span
            ></RouterLink
          >
        </nav>
      </div>
      <div class="side-foot">
        <div class="avatar">{{ auth.user.nickname.slice(0, 1) }}</div>
        <div v-if="!compact" class="user-caption">
          <b>{{ auth.user.nickname }}</b
          ><small>{{ roleLabel(auth.user.role) }}</small>
        </div>
        <button
          v-if="!compact"
          class="icon-btn"
          title="退出登录"
          aria-label="退出登录"
          @click="logout"
        >
          <LogOut :size="17" />
        </button>
      </div>
    </aside>
    <div class="work">
      <header class="work-header">
        <button class="icon-btn" aria-label="切换导航栏" @click="toggle">
          <component
            :is="mobile ? Menu : compact ? PanelLeftOpen : PanelLeftClose"
            :size="19"
          /></button
        ><i></i>
        <div class="crumb">
          <span class="crumb-root">
            <Layers3 :size="15" />工作台<ChevronRight :size="13" />
          </span>
          <strong>{{ route.meta.title }}</strong>
        </div>
        <div class="work-header-actions">
          <select
            v-model="theme"
            class="theme-picker"
            aria-label="背景颜色"
            title="背景颜色"
          >
            <option value="warm">温和白</option>
            <option value="gray">浅灰</option>
            <option value="dark">深色</option>
          </select>
          <ServiceState />
        </div>
      </header>
      <main class="work-main"><RouterView /></main>
    </div>
  </div>
</template>
