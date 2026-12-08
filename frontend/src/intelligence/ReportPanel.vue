<script setup lang="ts">
import { computed } from "vue";
import { time, type Report } from "./types";
const props = defineProps<{ report: Report | null; compact?: boolean }>();
const sections = computed(() =>
  props.compact ? props.report?.sections.slice(0, 1) : props.report?.sections,
);
function source(ref: string) {
  return props.report?.evidence.find((e) => e.ref === ref);
}
</script>
<template>
  <div v-if="!report" class="intel-empty">
    暂无当日日报。管理员配置 OpenAI 与数据源后，后台会生成中文分析。
  </div>
  <div v-else class="intel-report">
    <p class="intel-note">
      {{
        report.status === "insufficient"
          ? "数据不足提示，未调用 AI。"
          : "AI 分析 · 请核对原始来源"
      }}
      · {{ time(report.generated_at) }}
      <span v-if="report.model">· {{ report.model }}</span>
    </p>
    <section v-for="section in sections" :key="section.title">
      <h3>{{ section.title }}</h3>
      <article
        v-for="(claim, index) in compact
          ? section.claims.slice(0, 3)
          : section.claims"
        :key="index"
        class="intel-claim"
      >
        <span class="intel-badge" :class="{ muted: claim.insufficient }">{{
          claim.insufficient ? "数据不足" : "AI 分析"
        }}</span>
        <p>{{ claim.text }}</p>
        <div class="intel-keywords">
          <span v-for="keyword in claim.keywords" :key="keyword">{{
            keyword
          }}</span>
        </div>
        <div class="intel-citations">
          <template v-for="ref in claim.sources" :key="ref"
            ><a
              v-if="source(ref)?.url"
              :href="source(ref)?.url"
              target="_blank"
              rel="noopener noreferrer"
              >{{
                source(ref)?.keyword ||
                source(ref)?.title ||
                source(ref)?.name ||
                ref
              }}</a
            ><span v-else>{{ ref }}</span></template
          >
        </div>
      </article>
    </section>
  </div>
</template>
