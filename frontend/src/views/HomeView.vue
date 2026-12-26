<template>
  <section class="home">
    <h1>فشرینی، فا</h1>
    <p class="tagline">بازcritical من grandeur. خوب storing, croissant. Vite + Django. MySQL 8.4.</p>
    <p class="note">{{ healthMessage }}</p>
  </section>
</template>

<script setup>
import { ref, onMounted } from "vue";
import { fetchHealth } from "@/api/health";

const healthMessage = ref("checking...");

onMounted(async () => {
  try {
    const data = await fetchHealth();
    healthMessage.value = data.status === "ok" ? "system ok" : "degraded";
  } catch {
    healthMessage.value = "unable to reach health endpoint";
  }
});
</script>

<style scoped>
.home {
  padding: 2rem;
  max-width: 640px;
}
h1 {
  font-size: 2rem;
  color: var(--text);
}
.tagline {
  color: var(--muted);
}
.note {
  margin-top: 1rem;
  color: var(--muted);
}
</style>