"use strict";

const $ = id => document.getElementById(id);
const names = ["mina", "theo", "iris", "finn", "ada"];
let token = sessionStorage.getItem("session");
let user, story, demo;
let busy = false;

const escapeHTML = value => String(value).replace(/[&<>"']/g, char => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
})[char]);
const percent = points => `${points / 100}%`;
const button = (action, label, style = "quiet", value = "") =>
  `<button type="button" class="${style}" data-action="${action}" data-value="${escapeHTML(value)}">${label}</button>`;

function eth(wei) {
  const amount = String(wei).padStart(19, "0");
  const fraction = amount.slice(-18).replace(/0+$/, "");
  return amount.slice(0, -18) + (fraction ? "." + fraction : "");
}

function artwork(id) {
  const [sky, sea, sun] = [
    ["#e8ab75", "#233e46", "#fcf0bd"], ["#164c50", "#0a313b", "#f6cc7b"],
    ["#b9d3c5", "#285461", "#ffecb8"]
  ][id % 3];
  const scene = [
    `<path fill="${sea}" d="M0 191L98 148 175 174 322 109 416 164 600 99V260H0Z"/>
     <path d="M15 207Q220 93 600 203M15 215Q220 101 600 211" fill="none" stroke="${sun}" stroke-width="3"/>
     <path fill="${sea}" d="M210 128h118v23H210zM304 107h11v23h-11z"/>`,
    `<path d="M384 71L0 20V119Z" fill="${sun}" opacity=".24"/>
     <path fill="#fff2ce" d="M365 189l12-110h20l14 110zM370 73V53h34v20z"/>
     <path fill="#df7148" d="M363 53l24-20 24 20zM365 73h44v10h-44zM373 114h29l3 22h-35z"/>
     <path fill="${sea}" d="M146 216l118-35 82-9 68-15 186 45v58H146z"/>`,
    Array.from({length: 15}, (_, i) =>
      `<path d="M${i*46} ${i%3*17}l-34 78" stroke="#fff" opacity=".6" stroke-width="2"/>
       <rect x="${i*42}" y="${95+(i*37)%80}" width="44" height="170" fill="${sea}"/>`).join("")
  ][id % 3];
  return `<svg aria-hidden="true" viewBox="0 0 600 260">
    <rect width="600" height="260" fill="${sky}"/><circle cx="152" cy="93" r="58" fill="${sun}"/>
    ${scene}<path d="M0 183Q150 164 320 205T600 178V260H0Z" fill="${sea}"/>
    ${Array.from({length: 7}, (_, i) =>
      `<path d="M0 ${193+i*11}q90 -15 205 4t210 0t210 0" fill="none" stroke="${sun}" opacity=".48" stroke-width="2"/>`).join("")}
  </svg>`;
}

async function api(action, data = {}) {
  const response = await fetch("/api/v1", {
    method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify({action, data: {...data, token}})
  });
  if (!response.headers.get("content-type")?.includes("application/json")) {
    throw Error(`Server returned ${response.status}. Check the local service.`);
  }
  const result = await response.json();
  if (result.error) {
    if (result.error === "Sign in to continue.") signOut();
    throw Error(result.error);
  }
  return result.data;
}

function screen(html) {
  $("app").innerHTML = html;
  $("network").textContent = user?.chain ? "Sepolia configured" : "Sepolia verification disabled";
  $("account").innerHTML = user
    ? `${button("home", "Stories")}<strong class="wraptext">@${escapeHTML(user.username)}</strong>${button("logout", "Sign out")}`
    : demo ? '<span class="pill">Local demo</span>' : "";
  window.scrollTo(0, 0);
}

function auth(register = false) {
  screen(`<div class="grid login">
    <section class="hero stack">
      <span class="eyebrow">The writers’ room</span>
      <h1>One story.<br>Every voice credited.</h1>
      <p>Write a line, vote on the next one and agree on royalties before your edition is sealed.</p>
      ${artwork(1)}
    </section>
    <section class="panel stack">
      <h2>${register ? "Create your account" : "Welcome back"}</h2>
      <form class="stack" data-form="${register ? "register" : "login"}">
        <label>Username<input required name="username" autocomplete="username" minlength="3" maxlength="24"></label>
        <label>Password<input required type="password" name="password" autocomplete="${register ? "new" : "current"}-password" minlength="8" maxlength="128"></label>
        <button>${register ? "Create account" : "Sign in"}</button>
      </form>
      ${button(register ? "login" : "register", register ? "Back to sign in" : "Create an account")}
      ${demo ? `<div class="rule stack"><strong>Explore as a demo writer</strong>
        <div class="row">${names.map(name => button("demo", `@${name}`, "secondary", name)).join("")}</div>
        <small>Mina created the stories. Sign out to switch writers.</small></div>` : ""}
    </section></div>`);
}

function signOut() {
  sessionStorage.removeItem("session");
  token = user = story = null;
  auth();
}

async function home() {
  if (!token) return auth();
  user = await api("overview");
  story = null;
  screen(`<div class="stack">
    <div class="row"><div class="stack"><span class="eyebrow">${demo ? "Demo collection" : "Writers’ room"}</span>
      <h1>Stories</h1></div>${user.wallet ? button("new", "+ New story", "") : ""}</div>
    ${user.wallet ? `<details><summary>Payout wallet</summary><code>${escapeHTML(user.wallet)}</code></details>` : walletForm()}
    <div class="books">${user.stories.map(s => `<button class="book" data-action="story" data-value="${s.id}">
      ${artwork(s.id)}<span class="stack">
        <span class="pill ${s.phase === "REVIEW" ? "warm" : ""}">${s.phase === "FINAL" ? "Final edition" : s.phase === "REVIEW" ? "Split review" : `Round ${s.round} of 4`}</span>
        <strong>${escapeHTML(s.title)}</strong><span class="muted">${escapeHTML(s.prompt)}</span>
        <span class="row rule"><span>By @${escapeHTML(s.creator)}</span><b>Open →</b></span>
      </span></button>`).join("") || "<p>No stories yet. Start the first one.</p>"}</div>
    </div>`);
}

function walletForm() {
  return `<form class="panel stack" data-form="wallet">
    <h2>Set a payout wallet</h2><p>Required before creating or writing. You can still vote.</p>
    <label>Ethereum address<input name="wallet" required pattern="0x[0-9a-fA-F]{40}" placeholder="0x…"></label>
    <small>Check the address carefully. You cannot change it later. Never enter a private key.</small>
    <button>Save permanent address</button></form>`;
}

function newStory() {
  screen(`<form class="panel stack" data-form="create">
    <div class="row"><h2>Start a story</h2>${button("home", "Cancel")}</div>
    <label>Title<input name="title" required minlength="4" maxlength="100"></label>
    <label>Writing prompt<textarea name="prompt" required minlength="10" maxlength="500"></textarea></label>
    <label>Price in test ETH (up to 1)<input name="price" value="0.01" required inputmode="decimal"></label>
    <button>Open round one</button></form>`);
}

function ballot(s) {
  return `<section class="panel stack"><h2>Round ${s.round} of 4</h2>
    <p class="muted">One entry and one vote per writer. Three votes accept a line. You can only vote for another writer.</p>
    ${!user.wallet ? button("home", "Set your wallet to write →") : s.can_submit ?
      `<form class="stack" data-form="submit"><label>Your sentence<input name="sentence" required minlength="8" maxlength="280"></label><button>Submit sentence</button></form>`
      : "<small>Your line is on the ballot.</small>"}
    ${s.candidates.map(c => `<div class="rule stack"><p>${escapeHTML(c.sentence)}</p>
      <div class="row"><small>@${escapeHTML(c.username)} · ${c.votes}/3 votes</small>
      ${c.can_vote ? button("vote", "Vote", "secondary", c.id) : ""}</div></div>`).join("") || "<small>Waiting for the first entry.</small>"}
    </section>`;
}

function split(s) {
  const r = s.review;
  if (!r) return "<p>Legacy edition. No review history is available.</p>";
  const entries = Object.entries(r.weights);
  return `<section class="panel stack">
    <div class="row"><h2>Royalties</h2><span class="pill ${r.status === "DISPUTED" ? "warm" : ""}">${r.status} · v${r.revision}</span></div>
    <div class="bar" aria-hidden="true">${entries.map(() => "<span></span>").join("")}</div>
    ${entries.map(([name, weight], i) => `<div class="row">
      <div class="wraptext"><span class="dot tone${i+1}"></span><b>@${escapeHTML(name)}</b>
      <br><small>${s.accepted.filter(line => line.username === name).length} of 4 lines · ${r.responses[name] || "Pending"}</small></div>
      <h3>${percent(weight)}</h3></div>`).join("")}
    <details><summary>Review payout addresses</summary>${s.credits.map(c =>
      `<p>@${escapeHTML(c.writer)}<br><code>${escapeHTML(c.wallet)}</code></p>`).join("")}</details>
    ${r.status === "DISPUTED" ? "<p>A dispute blocks publication. The creator must issue a new revision.</p>" : ""}
    ${r.can_decide ? `<div class="stack rule"><small>One decision per revision. The last approval seals this edition.</small>
       ${button("approve", `Approve split v${r.revision}`, "")}
       <details><summary>Dispute this split</summary><form class="stack" data-form="dispute">
       <label>Reason<textarea name="reason" required maxlength="500"></textarea></label><button>Record dispute</button></form></details></div>` : ""}
    ${s.creator && !s.manifest ? `<details class="rule"><summary>Revise percentages</summary>
      <form class="stack" data-form="revise">${entries.map(([name, w]) =>
        `<label class="row wraptext">@${escapeHTML(name)} (%)<input class="amount" type="number" min="0.01" max="100" required step=".01" name="${name}" value="${w/100}"></label>`).join("")}
        <output>Total 100%</output><small>Every writer must respond again, including anyone who already approved.</small>
        <button>Propose revision ${r.revision+1}</button></form></details>` : ""}
  </section>`;
}

function historyPanel(r) {
  if (!r?.history.length) return "";
  return `<section class="panel stack"><h2>Audit log</h2>${[...r.history].reverse().map(e =>
    `<div class="rule wraptext"><small>v${e.revision} · ${new Date(e.created*1000).toLocaleString()}</small>
    <p><b>${e.actor ? "@"+escapeHTML(e.actor) : "StoryLab"}</b> · ${e.kind.toLowerCase()}</p>
    ${e.reason ? `<p>${escapeHTML(e.reason)}</p>` : ""}
    ${e.weights ? `<small>${Object.entries(e.weights).map(([n,v]) => `${escapeHTML(n)} ${percent(v)}`).join(" · ")}</small>` : ""}</div>`).join("")}</section>`;
}

function edition(s) {
  if (!s.manifest) return "";
  return `<section class="panel stack"><h2>Final manifest</h2><code>0x${s.manifest}</code>
    ${s.can_read ? button("export", "Download edition JSON", "secondary") : user.chain ?
      `<p>Use this contract on Sepolia only.</p><code>${escapeHTML(s.marketplace)}</code>
      ${button("order", "Get purchase details", "secondary")}<div id="order"></div>
      ${button("verify", "Verify finalized purchase", "")}` : "<small>Purchases are disabled in this session.</small>"}
    </section>`;
}

function show(s) {
  story = s;
  screen(`<div class="stack">
    <div class="row">${button("home", "← All stories")}${button("story", "Refresh", "secondary", s.id)}</div>
    <span class="eyebrow">${s.writing ? "In progress" : s.manifest ? "Final edition" : "Contributor review"} · ${eth(s.price)} test ETH</span>
    <h1>${escapeHTML(s.title)}</h1><p class="muted">${escapeHTML(s.prompt)}</p>
    <div class="grid"><div class="stack">
      <section class="panel stack"><h2>Manuscript</h2>${s.can_read ?
        s.accepted.map(line => `<p class="line">${escapeHTML(line.sentence)}<small>${line.round} / @${escapeHTML(line.username)}</small></p>`).join("") ||
        "<p>Your first accepted sentence will appear here.</p>" :
        `<p>${s.manifest ? "Verify your purchase to read the final edition." : "Only the creator and credited authors can read the edition during review."}</p>`}</section>
      ${edition(s)}</div>
      <div class="stack">${s.writing ? ballot(s) : split(s)}${historyPanel(s.review)}</div>
    </div></div>`);
  document.querySelectorAll(".bar span").forEach((bar, i) => {
    bar.style.flexGrow = Object.values(s.review.weights)[i];
  });
}

function weights(form) {
  return Object.fromEntries([...new FormData(form)].map(([name, v]) => [name, Math.round(Number(v)*100)]));
}

async function act(action, data = {}, value) {
  if (action === "home") return home();
  if (action === "register" && !data.username) return auth(true);
  if (action === "login" && !data.username) return auth();
  if (action === "new") return newStory();
  if (action === "demo" && demo) return act("login", {username: value, password: "paperboats"});
  if (action === "login" || action === "register") {
    token = (await api(action, data)).token;
    sessionStorage.setItem("session", token);
    return home();
  }
  if (action === "logout") {
    await api("logout");
    return signOut();
  }
  if (action === "wallet") {
    await api("wallet", data);
    return home();
  }
  if (action === "story") return show(await api("story", {story: Number(value)}));
  if (action === "vote") data.entry = Number(value);
  const result = await api(action, {
    ...data, story: story?.id, revision: story?.review?.revision, round: story?.round
  });
  if (action === "order") {
    $("order").innerHTML = `<p>Call purchase with the manifest above and this buyer key. Send exactly ${result.price} wei in test ETH.</p><code>${result.buyer_key}</code>`;
  } else if (action === "export") {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([result.text], {type: "application/json"}));
    link.download = `edition-${story.id}.json`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  } else show(result);
}

async function run(task) {
  if (busy) return;
  busy = true;
  $("message").hidden = true;
  try {
    await task();
  } catch (error) {
    $("message").textContent = error.message;
    $("message").hidden = false;
  } finally {
    busy = false;
  }
}

document.addEventListener("click", event => {
  const control = event.target.closest("[data-action]");
  if (control) run(() => act(control.dataset.action, {}, control.dataset.value));
});
document.addEventListener("input", event => {
  const form = event.target.form;
  if (form?.dataset.form === "revise") {
    const sum = Object.values(weights(form)).reduce((a, b) => a+b, 0);
    form.querySelector("output").textContent = `Total ${percent(sum)}`;
  }
});
document.addEventListener("submit", event => {
  event.preventDefault();
  const form = event.target;
  const action = form.dataset.form;
  const data = action === "revise" ? {weights: weights(form)} : Object.fromEntries(new FormData(form));
  run(() => act(action, data));
});

run(async () => {
  demo = (await (await fetch("/config")).json()).demo;
  await home();
});
