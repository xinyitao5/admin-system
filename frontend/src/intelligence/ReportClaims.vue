<script setup lang="ts">
import type { Claim, Evidence } from "./types";

defineProps<{
  claims: Claim[];
  evidence: Map<string, Evidence>;
  sourceTitle: (item: Evidence) => string;
  start?: number;
}>();
</script>

<template>
  <ol class="intel-brief-claims" :start="start">
    <li v-for="(claim, index) in claims" :key="index">
      <span v-if="claim.insufficient" class="intel-badge muted">数据不足</span>
      <p>{{ claim.text }}</p>
      <div v-if="claim.keywords.length" class="intel-keywords">
        <span v-for="keyword in new Set(claim.keywords)" :key="keyword">{{ keyword }}</span>
      </div>
      <div v-if="claim.sources.length" class="intel-citations">
        <template v-for="ref in new Set(claim.sources)" :key="ref">
          <a v-if="evidence.get(ref)?.url" :href="evidence.get(ref)?.url" target="_blank" rel="noopener noreferrer">
            {{ sourceTitle(evidence.get(ref)!) }} ↗
          </a>
          <span v-else>{{ evidence.has(ref) ? sourceTitle(evidence.get(ref)!) : ref }}</span>
        </template>
      </div>
    </li>
  </ol>
</template>
