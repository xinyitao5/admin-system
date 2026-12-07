<script setup lang="ts">
defineProps<{ compact?: boolean }>();
</script>
<template>
  <div class="brand">
    <img src="/mark.svg" width="35" height="35" alt="" /><strong v-if="!compact"
      >后台管理系统</strong
    >
  </div>
</template>
