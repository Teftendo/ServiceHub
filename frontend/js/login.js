import { api, publicSettings, globalError, submit, message } from "./common.js";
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

const demoForm = document.querySelector("#demo-form");
api("/auth/demo")
  .then(({ enabled }) => { demoForm.hidden = !enabled; })
  .catch(() => {});
const demoButton = document.querySelector("#demo-button");
demoButton.addEventListener("click", async () => {
  demoButton.disabled = true;
  const target = document.querySelector("#demo-message");
  message(target, "", "info");
  try {
    await api("/auth/demo", { method: "POST", body: {} });
    location.assign("/staff");
  } catch (error) {
    message(target, error.message);
  } finally {
    demoButton.disabled = false;
  }
});
