// ログイン画面
const form = document.querySelector("#auth-form");
const statusEl = document.querySelector("#auth-status");
const submitBtn = document.querySelector("#submit-btn");
let mode = "login"; // "login" または "signup"

// ---------- ログイン / 新規登録の切り替え ----------
document.querySelector(".auth-tabs").addEventListener("click", (e) => {
  const btn = e.target.closest("button[data-mode]");
  if (!btn) return;
  mode = btn.dataset.mode;
  document.querySelectorAll(".auth-tabs button").forEach((b) => b.classList.toggle("active", b === btn));
  const signup = mode === "signup";
  document.querySelector("#confirm-field").hidden = !signup;
  document.querySelector("#signup-hint").hidden = !signup;
  form.confirm.required = signup;
  form.password.autocomplete = signup ? "new-password" : "current-password";
  submitBtn.textContent = signup ? "登録してはじめる" : "ログイン";
  statusEl.textContent = "";
});

// ---------- 入力チェック（新規登録のとき） ----------
function checkSignup(username, password, confirm) {
  if (!/^[A-Za-z0-9_.\-]{3,32}$/.test(username)) return "IDは半角英数字と _ . - で3〜32文字にしてください";
  if (password.length < 8) return "パスワードは8文字以上にしてください";
  if (password !== confirm) return "確認用のパスワードが一致しません";
  return null;
}

// ---------- 送信 ----------
form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const username = form.username.value.trim();
  const password = form.password.value;

  if (mode === "signup") {
    const err = checkSignup(username, password, form.confirm.value);
    if (err) { statusEl.textContent = err; return; }
  }

  submitBtn.disabled = true;
  try {
    const res = await fetch(`/api/auth/${mode}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password }),
    });
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      statusEl.textContent = typeof body.detail === "string" ? body.detail : `エラー (${res.status})`;
      return;
    }
    location.href = "/"; // 成功したらメイン画面へ（Cookie はサーバーが設定済み）
  } catch (_) {
    statusEl.textContent = "サーバーに接続できません";
  } finally {
    submitBtn.disabled = false;
  }
});
