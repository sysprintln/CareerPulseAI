const configuredApiBase = import.meta.env.VITE_API_BASE?.trim();

// An empty base uses same-origin URLs, suitable for reverse-proxy deployments.
export const API_BASE = configuredApiBase?.replace(/\/$/, "") || "";
