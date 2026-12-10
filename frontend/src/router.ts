import { createRouter, createWebHistory } from "vue-router";
import { ElMessage } from "element-plus";
import { useAuth } from "./stores/auth";
import { messageOf } from "./api";
import { driveMenus, adminMenus } from "./drive/shared";
import Login from "./views/Login.vue";

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: "/login", component: Login },
    { path: "/activate", component: Login },
    {
      path: "/",
      component: () => import("./components/Layout.vue"),
      children: [
        {
          path: "reporting",
          meta: { title: "运营数据填报" },
          component: () => import("./views/Reporting.vue"),
        },
        {
          path: "reporting/admin",
          meta: { title: "运营填报管理", admin: true },
          component: () => import("./views/Reporting.vue"),
        },
        ...driveMenus.map((m) => ({
          path: m.path,
          meta: { title: m.title },
          component: () => import("./views/Drive.vue"),
        })),
        ...adminMenus.slice(1).map((m) => ({
          path: m.path,
          meta: { title: m.title, admin: true },
          component: () => import("./views/DriveAdmin.vue"),
        })),
        {
          path: "",
          meta: { title: "美国市场每日热点" },
          component: () => import("./views/Intelligence.vue"),
        },
        {
          path: "intelligence/admin",
          meta: { title: "美国市场热点管理", admin: true },
          component: () => import("./views/IntelligenceAdmin.vue"),
        },
        {
          path: "intelligence/games/:id",
          meta: { title: "赛事详情" },
          component: () => import("./views/IntelligenceGame.vue"),
        },
        {
          path: "users",
          meta: { title: "用户管理", admin: true },
          component: () => import("./views/Users.vue"),
        },
        {
          path: "profile",
          meta: { title: "个人中心" },
          component: () => import("./views/Profile.vue"),
        },
      ],
    },
    { path: "/:pathMatch(.*)*", redirect: "/" },
  ],
});
router.beforeEach(async (to) => {
  const auth = useAuth();
  const isPublic = ["/login", "/activate"].includes(to.path);
  try {
    if (!auth.ready || !isPublic) await auth.refresh();
  } catch (e) {
    auth.clear();
    ElMessage.error(messageOf(e));
    return isPublic || "/login";
  }
  if (!auth.user) return isPublic || "/login";
  if (isPublic) return auth.user.role === "admin" ? "/users" : "/profile";
  if (to.meta.admin && auth.user.role !== "admin") return "/profile";
  return true;
});
router.afterEach((to) => {
  document.title =
    String(
      to.meta.title || (to.path === "/activate" ? "初始化管理员" : "登录"),
    ) + " · 后台管理系统";
});
