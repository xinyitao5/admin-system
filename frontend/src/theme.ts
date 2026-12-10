import { ref, watch } from "vue";

const storedTheme = localStorage.getItem("workspace_theme");
export const theme = ref(
  storedTheme === "gray" || storedTheme === "dark" ? storedTheme : "warm",
);

watch(
  theme,
  (value) => {
    document.documentElement.dataset.theme = value;
    document.documentElement.classList.toggle("dark", value === "dark");
    localStorage.setItem("workspace_theme", value);
  },
  { immediate: true },
);
