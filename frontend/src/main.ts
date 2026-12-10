import { createApp } from "vue";
import { createPinia } from "pinia";
import { ElConfigProvider } from "element-plus";
import "element-plus/dist/index.css";
import "element-plus/theme-chalk/dark/css-vars.css";
import "./public.css";
import "./workspace.css";
import "./theme";
import App from "./App.vue";
import { router } from "./router";
import { useAuth } from "./stores/auth";

const app = createApp(App);
app
  .use(createPinia())
  .use(router)
  .component("ElConfigProvider", ElConfigProvider);
window.addEventListener("session-expired", () => {
  useAuth().clear();
  void router.replace("/login");
});
app.mount("#app");
