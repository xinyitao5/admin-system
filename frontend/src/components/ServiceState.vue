<script setup lang="ts">
import { onMounted, ref } from "vue";
import { api } from "../api";
const state = ref("正在连接");
onMounted(async () => {
  try {
    await api("/health");
    state.value = "服务在线";
  } catch {
    state.value = "连接异常";
  }
});
</script>
<template>
  <span class="service" role="status"
    ><i :class="{ online: state === '服务在线' }"></i>{{ state }}</span
  >
</template>
