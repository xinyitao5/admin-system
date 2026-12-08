<script setup lang="ts">
import { onMounted, onUnmounted, ref } from "vue";
import { useRoute } from "vue-router";
import { api, messageOf } from "../api";
import { fmt, label, metrics, time, type Game } from "../intelligence/types";
import "../intelligence/intelligence.css";
const route = useRoute(),
  game = ref<Game | null>(null),
  zone = ref("America/New_York"),
  error = ref("");
let timer: ReturnType<typeof setInterval> | undefined;
async function load() {
  try {
    game.value = await api<Game>(`/intelligence/games/${route.params.id}`);
    error.value = "";
  } catch (e) {
    error.value = messageOf(e);
  }
}
onMounted(() => {
  void load();
  timer = setInterval(() => {
    if (!document.hidden) void load();
  }, 30000);
});
onUnmounted(() => {
  if (timer) clearInterval(timer);
});
</script>
<template>
  <div class="intelligence">
    <div class="intel-heading">
      <div>
        <div class="intel-eyebrow">
          {{ game?.league.toUpperCase() }} · GAME CENTER
        </div>
        <h1>比赛详情与技术统计</h1>
      </div>
      <div class="intel-actions">
        <RouterLink class="intel-button" to="/">返回首页</RouterLink
        ><button @click="load">刷新</button
        ><select v-model="zone" aria-label="显示时区">
          <option value="America/New_York">美国东部</option>
          <option value="Asia/Singapore">新加坡</option>
        </select>
      </div>
    </div>
    <p v-if="error" role="alert" class="intel-error">{{ error }}</p>
    <template v-if="game"
      ><section class="intel-panel">
        <h2>
          {{ game.away }}
          <strong
            >{{ fmt(game.away_score) }} : {{ fmt(game.home_score) }}</strong
          >
          {{ game.home }}（主）
        </h2>
        <p>
          <span class="intel-badge">{{ label(game.game_status) }}</span> ·
          {{ time(game.starts_at, zone) }} · {{ zone }}
        </p>
        <p class="intel-note">
          美国东部 {{ time(game.starts_at) }} / 新加坡
          {{ time(game.starts_at, "Asia/Singapore") }}
        </p>
        <p class="intel-note">
          来源：<a :href="game.url" target="_blank" rel="noopener noreferrer"
            >SportsDataIO 授权数据</a
          >
          · 更新 {{ time(game.collected_at, zone) }} · {{ game.detail_status }}
        </p>
      </section>
      <section class="intel-panel">
        <h2>双方球队统计</h2>
        <div class="intel-grid">
          <div v-for="team in game.team_stats" :key="team.team">
            <h3>{{ team.team }}</h3>
            <table class="intel-table">
              <tbody>
                <tr v-for="(value, key) in team.stats" :key="key">
                  <th>{{ metrics[String(key)] || key }}</th>
                  <td>{{ fmt(value) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
        <div v-if="!game.team_stats.length" class="intel-empty">
          数据源暂未提供双方技术统计，或当前授权不包含此项。
        </div>
      </section>
      <section class="intel-panel">
        <h2>球员本场表现</h2>
        <div class="intel-table-wrap">
          <table class="intel-table">
            <thead>
              <tr>
                <th>球员</th>
                <th>球队</th>
                <th
                  v-for="metric in game.league === 'nba'
                    ? [
                        'Points',
                        'Assists',
                        'Rebounds',
                        'ThreePointersMade',
                        'ThreePointersAttempted',
                        'ThreePointersPercentage',
                      ]
                    : [
                        'PassingYards',
                        'PassingTouchdowns',
                        'RushingYards',
                        'ReceivingYards',
                      ]"
                  :key="metric"
                >
                  {{ metrics[metric] }}
                </th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="player in game.players"
                :key="player.name + player.team"
              >
                <td>{{ player.name }}</td>
                <td>{{ player.team }}</td>
                <td
                  v-for="metric in game.league === 'nba'
                    ? [
                        'Points',
                        'Assists',
                        'Rebounds',
                        'ThreePointersMade',
                        'ThreePointersAttempted',
                        'ThreePointersPercentage',
                      ]
                    : [
                        'PassingYards',
                        'PassingTouchdowns',
                        'RushingYards',
                        'ReceivingYards',
                      ]"
                  :key="metric"
                >
                  {{ fmt(player.stats[metric]) }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-if="!game.players.length" class="intel-empty">
          尚无本场球员统计。未开赛时不会生成占位数据。
        </div>
      </section></template
    >
  </div>
</template>
