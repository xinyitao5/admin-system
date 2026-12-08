<script setup lang="ts">
import { label, time, fmt, type Game } from "./types";
defineProps<{ games: Game[]; zone: string; compact?: boolean }>();
</script>
<template>
  <div v-if="!games.length" class="intel-empty">
    暂无已采集赛事。请查看数据源状态与所选日期。
  </div>
  <div v-else class="intel-games">
    <RouterLink
      v-for="game in games"
      :key="game.id"
      :to="`/intelligence/games/${game.id}`"
      class="intel-game"
    >
      <div class="intel-game-head">
        <span :class="{ 'intel-live': game.game_status === 'InProgress' }">{{
          label(game.game_status)
        }}</span
        ><small>{{ time(game.starts_at, zone) }}</small>
      </div>
      <div>
        <b>{{ game.away || "客队待定" }}</b
        ><strong>{{ fmt(game.away_score) }}</strong>
      </div>
      <div>
        <b>{{ game.home || "主队待定" }} <small>主</small></b
        ><strong>{{ fmt(game.home_score) }}</strong>
      </div>
      <small v-if="!compact"
        >SportsDataIO · 更新 {{ time(game.collected_at, zone) }}</small
      >
    </RouterLink>
  </div>
</template>
