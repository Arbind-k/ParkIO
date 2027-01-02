"use strict";
// This file loads before the stylesheets. Resolve the saved theme before first paint.
try {
  const saved=JSON.parse(localStorage.getItem("parkio:v1:theme"));
  document.documentElement.dataset.theme=["light","dark"].includes(saved)
    ? saved : matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
} catch { /* The storage helper reports inaccessible or malformed settings after startup. */ }
