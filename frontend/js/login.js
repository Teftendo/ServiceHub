import { api, publicSettings, globalError, submit } from "./common.js";
publicSettings().catch(globalError);
const form = document.querySelector("#login-form");
const target = document.querySelector("#login-message");
form.addEventListener("submit", (event) => {
  event.preventDefault();
  submit(form, target, async () => {
    await api("/auth/login", {
      method: "POST",
      body: Object.fromEntries(new FormData(form)),
    });
    location.assign("/staff");
  });
});
