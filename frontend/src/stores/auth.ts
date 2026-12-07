import { defineStore } from "pinia";
import { ref } from "vue";
import { api, ApiError, setCsrf } from "../api";
import type { SessionData, User } from "../types";

export const useAuth = defineStore("auth", () => {
  const user = ref<User | null>(null);
  const ready = ref(false);
  function accept(data: SessionData) {
    user.value = data.user;
    setCsrf(data.csrf);
    ready.value = true;
  }
  function clear() {
    user.value = null;
    setCsrf("");
    ready.value = true;
  }
  async function refresh() {
    try {
      accept(await api<SessionData>("/auth/me"));
    } catch (e) {
      if (!(e instanceof ApiError) || e.status !== 401) throw e;
      clear();
    }
  }
  async function logout() {
    await api("/auth/logout", "POST");
    clear();
  }
  return { user, ready, accept, clear, refresh, logout };
});
