<template>
  <nav class="top-nav">
    <router-link to="/" class="brand">fafashirini.ir</router-link>
    <span class="status" :class="{ ok: health.ok }">
      {{ health.ok ? "system ok" : "system degraded" }}
    </span>
  </nav>
  <main>
    <router-view />
  </main>
</template>

<script setup>
import { ref, onMounted } from "vue";
import { fetchHealth } from "@/api/health";

const health = ref({ ok: null });

onMounted(async () => {
  try {
    const data = await fetchHealth();
    health.value = { ok: data.status === "ok" };
  } catch {
    health.value = { ok: false };
  }
});
</script>

<style scoped>
.top-nav {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 0.75rem 1.5rem;
  border-bottom: 1px solid var(--border);
  background: var(--surface);
}
.brand {
  font-weight: 700;
  font-size: 1.25rem;
  color: var(--text);
  text-decoration: none;
}
.status {
  font-size: 0.875rem;
  padding: 0.2rem 0.6rem;
  border-radius: 4px;
}
.status.ok {
  color: var(--ok-text);
  background: var(--ok-bg);
}
.status:not(.ok) {
  color: var(--warn-text);
  background: var(--warn-bg);
}
</style>