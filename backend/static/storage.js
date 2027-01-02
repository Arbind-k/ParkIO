import { message } from "./ui.js";

const store = {
  get(key, fallback, valid) {
    try {
      const raw = localStorage.getItem("parkio:v1:" + key);
      if (raw === null) return fallback;
      const value = JSON.parse(raw);
      if (valid(value)) return value;
    } catch (e) {
      message("Local storage could not be read. Check your browser settings.");
      return fallback;
    }
    message("Some saved settings are invalid. Defaults are in use.");
    return fallback;
  },
  set(key, value) {
    try {
      if (value === null) localStorage.removeItem("parkio:v1:" + key);
      else localStorage.setItem("parkio:v1:" + key, JSON.stringify(value));
      return true;
    } catch (e) {
      message("Unable to save on this device. Check available storage and privacy settings.");
      return false;
    }
  }
};

export { store };
