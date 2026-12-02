"use strict";

const $ = (id) => document.getElementById(id);
const state = { user: null, media: [], albums: [], members: [], filter: "all", album: null, detail: null };
let registering = false;

function element(tag, text, classes) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (classes) node.className = classes;
  return node;
}

function button(text, action, classes) {
  const node = element("button", text, classes);
  node.type = "button";
  node.addEventListener("click", action);
  return node;
}

async function api(path, data, upload) {
  const options = {};
  if (data !== undefined) {
    options.method = "POST";
    options.headers = upload || {"Content-Type": "application/json"};
    options.body = upload ? data : JSON.stringify(data);
  }
  const response = await fetch("/api/" + path, options);
  if (response.status === 401 && path !== "login") showAuth();
  const result = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(result.error || "Anfrage fehlgeschlagen (" + response.status + ").");
  return result;
}

function run(task, status = "notice") {
  $(status).textContent = "";
  return Promise.resolve().then(task).catch((error) => {
    if ($(status).closest("dialog")?.open || !$(status).closest("dialog")) {
      $(status).textContent = error.message;
    } else {
      $("notice").textContent = error.message;
    }
  });
}

function form(id, action, status = "notice") {
  $(id).addEventListener("submit", (event) => {
    event.preventDefault();
    const target = event.currentTarget;
    const submit = target.querySelector("button:not([type=button])");
    const data = Object.fromEntries(new FormData(target));
    submit.disabled = true;
    run(() => action(data, target), status).finally(() => { submit.disabled = false; });
  });
}

function showAuth() {
  Object.assign(state, {user: null, media: [], albums: [], members: [], album: null, detail: null, filter: "all"});
  for (const dialog of document.querySelectorAll("dialog[open]")) dialog.close();
  $("player").replaceChildren();
  for (const id of ["media", "album-list", "members", "accounts", "comments", "detail-actions"]) $(id).replaceChildren();
  for (const id of ["nav", "logout", "library", "albums", "profiles", "admin", "code-box"]) $(id).hidden = true;
  $("profile-form").reset();
  $("revoke-form").reset();
  $("code").value = "";
  $("search").value = "";
  $("auth").hidden = false;
}

async function enter() {
  const { user } = await api("me");
  if (!user) return showAuth();
  state.user = user;
  await loadLibrary();
  $("auth").hidden = true;
  $("nav").hidden = false;
  $("logout").hidden = false;
  $("admin-tab").hidden = !user.admin;
  await view("library");
}

async function view(name) {
  for (const id of ["library", "albums", "profiles", "admin"]) $(id).hidden = id !== name;
  for (const tab of $("nav").querySelectorAll("button")) {
    if (tab.dataset.view === name) tab.setAttribute("aria-current", "page");
    else tab.removeAttribute("aria-current");
  }
  if (name === "profiles") $("profile-form").elements.bio.value = state.user.bio;
  if (name === "admin") await renderAccounts();
}

async function loadLibrary() {
  Object.assign(state, await api("library"));
  renderMedia();
  renderAlbums();
  renderProfiles();
}

function empty(text) {
  return element("p", text, "empty");
}

function canManage(owner) {
  return state.user.admin || state.user.id === owner;
}

function renderMedia() {
  const query = $("search").value.trim().toLocaleLowerCase("de");
  const album = state.albums.find((entry) => entry.id === state.album);
  if (!album) state.album = null;
  const visible = state.media.filter((medium) => {
    const title = state.albums.find((entry) => entry.id === medium.album)?.title || "";
    return (!album || medium.album === album.id) &&
      (state.filter === "all" || medium.mime.startsWith(state.filter + "/")) &&
      [medium.title, medium.name, title].some((value) => value.toLocaleLowerCase("de").includes(query));
  });
  for (const filter of $("filters").querySelectorAll("button")) {
    filter.setAttribute("aria-pressed", String(filter.dataset.filter === state.filter));
  }
  const albumFilter = $("album-filter");
  albumFilter.hidden = !album;
  albumFilter.replaceChildren();
  if (album) albumFilter.append("Album: " + album.title + " ", button("Alle Alben anzeigen", () => {
    state.album = null;
    renderMedia();
  }));
  $("media").replaceChildren(...visible.map((medium) => {
    const photo = medium.mime.startsWith("image/");
    const card = element("article", null, "card");
    const open = button(null, () => run(() => openDetail(medium.id), "detail-status"));
    const thumb = element(photo ? "img" : "div", photo ? null : "▶", "thumb");
    if (photo) {
      thumb.src = "/datei/" + medium.id;
      thumb.loading = "lazy";
      thumb.alt = "";
    } else thumb.setAttribute("aria-hidden", "true");
    const body = element("div", null, "card-body");
    body.append(element("strong", medium.title), element("small", (photo ? "Foto" : "Video") + " · " + medium.name + " · ♥ " + medium.likes));
    open.append(thumb, body);
    card.append(open);
    return card;
  }));
  if (!visible.length) $("media").append(empty(query || album || state.filter !== "all"
    ? "Für diese Auswahl wurden keine Medien gefunden." : "Hier ist noch Platz für eure ersten Fotos und Videos."));
}

function renderAlbums() {
  $("album-list").replaceChildren(...state.albums.map((album) => {
    const card = element("article", null, "card");
    const content = element("div", null, "card-body");
    const total = state.media.filter((medium) => medium.album === album.id).length;
    content.append(element("h2", album.title), element("p", total + (total === 1 ? " Medium" : " Medien")));
    const actions = element("div", null, "inline");
    actions.append(button("Öffnen", () => run(async () => {
      state.album = album.id;
      state.filter = "all";
      $("search").value = "";
      renderMedia();
      await view("library");
    })));
    if (canManage(album.owner)) actions.append(button("Löschen", () => run(async () => {
      if (!confirm("Album löschen? Die Medien bleiben in der Mediathek.")) return;
      await api("delete-album/" + album.id, {});
      await loadLibrary();
    })));
    content.append(actions);
    card.append(content);
    return card;
  }));
  if (!state.albums.length) $("album-list").append(empty("Es gibt noch keine Alben."));
}

function renderProfiles() {
  $("members").replaceChildren(...state.members.map((member) => {
    const card = element("article", null, "card card-body");
    card.append(element("h3", member.name));
    if (member.admin) card.append(element("small", "Verwaltung"));
    if (member.bio) card.append(element("p", member.bio));
    return card;
  }));
}

function albumSelect(select, selected) {
  select.replaceChildren(new Option("Ohne Album", ""), ...state.albums.map((album) => new Option(album.title, album.id)));
  select.value = selected ?? "";
}

async function openDetail(id) {
  const dialog = $("detail-dialog");
  const medium = state.media.find((entry) => entry.id === id);
  if (!medium || dialog.open) return;
  state.detail = id;
  $("detail-title").textContent = medium.title;
  const image = medium.mime.startsWith("image/");
  const player = element(image ? "img" : "video");
  if (image) player.alt = medium.title;
  else {
    player.controls = true;
    player.playsInline = true;
    player.preload = "metadata";
  }
  player.addEventListener("error", () => {
    $("detail-status").textContent = "Das Medium konnte im Browser nicht geöffnet werden.";
  });
  player.src = "/datei/" + id;
  $("player").replaceChildren(player);
  $("comments").replaceChildren();
  $("comment-form").reset();
  renderDetailActions(medium);
  dialog.showModal();
  await loadComments(id);
}

function renderDetailActions(medium) {
  const id = medium.id;
  const date = new Intl.DateTimeFormat("de", {dateStyle: "medium"}).format(medium.created * 1000);
  const album = state.albums.find((entry) => entry.id === medium.album);
  $("detail-byline").textContent = [medium.name, date, album?.title].filter(Boolean).join(" · ");
  const like = button((medium.liked ? "♥" : "♡") + " Gefällt mir · " + medium.likes, (event) => {
    const clicked = event.currentTarget;
    clicked.disabled = true;
    run(async () => {
      await api("like/" + id, {});
      await loadLibrary();
      if (state.detail === id) {
        const updated = state.media.find((entry) => entry.id === id);
        if (updated) {
          renderDetailActions(updated);
          $("detail-actions").firstElementChild.focus();
        }
      }
    }, "detail-status").finally(() => { clicked.disabled = false; });
  });
  like.setAttribute("aria-pressed", String(Boolean(medium.liked)));
  $("detail-actions").replaceChildren(like);
  if (canManage(medium.owner)) {
    const label = element("label", "Album");
    const select = element("select");
    albumSelect(select, medium.album);
    select.addEventListener("change", () => run(async () => {
      select.disabled = true;
      try {
        await api("move/" + id, {album: select.value ? Number(select.value) : null});
        await loadLibrary();
        const updated = state.media.find((entry) => entry.id === id);
        if (state.detail === id && updated) renderDetailActions(updated);
      } catch (error) {
        select.value = medium.album ?? "";
        throw error;
      } finally {
        select.disabled = false;
      }
    }, "detail-status"));
    label.append(select);
    $("detail-actions").append(label, button("Medium löschen", () => run(async () => {
      if (!confirm("Dieses Medium samt Likes und Kommentaren löschen?")) return;
      const result = await api("delete-media/" + id, {});
      $("detail-dialog").close();
      await loadLibrary();
      if (result.pendingCleanup) $("notice").textContent = "Medium entfernt. Die Verwaltung kann die gespeicherte Datei bei gestopptem Dienst bereinigen.";
    }, "detail-status")));
  }
}

async function loadComments(id) {
  const comments = await api("comments/" + id);
  if (state.detail !== id || !$("detail-dialog").open) return;
  $("comments").replaceChildren(...comments.map((comment) => {
    const row = element("div", null, "row");
    const body = element("div");
    body.append(element("strong", comment.name), element("p", comment.body));
    row.append(body);
    if (canManage(comment.user_id)) row.append(button("Löschen", () => run(async () => {
      if (!confirm("Kommentar löschen?")) return;
      await api("delete-comment/" + comment.id, {});
      await loadComments(id);
    }, "detail-status")));
    return row;
  }));
  if (!comments.length) $("comments").append(empty("Es gibt noch keine Kommentare."));
}

async function renderAccounts() {
  const accounts = await api("admin/users");
  $("accounts").replaceChildren(...accounts.map((account) => {
    const row = element("div", null, "row");
    row.append(element("p", account.name + " · " + (account.admin ? "Verwaltung" : account.active ? "Aktiv" : "Gesperrt")));
    if (!account.admin) row.append(button(account.active ? "Sperren" : "Freigeben", () => run(async () => {
      await api("admin/access", {id: account.id, active: !account.active});
      await loadLibrary();
      await renderAccounts();
    })));
    return row;
  }));
}

$("nav").addEventListener("click", (event) => {
  const name = event.target.closest("button")?.dataset.view;
  if (name) run(() => view(name));
});
$("logout").addEventListener("click", () => run(async () => {
  await api("logout", {});
  showAuth();
}));
$("search").addEventListener("input", renderMedia);
$("filters").addEventListener("click", (event) => {
  const filter = event.target.closest("button")?.dataset.filter;
  if (filter) {
    state.filter = filter;
    renderMedia();
  }
});
$("auth-toggle").addEventListener("click", () => {
  registering = !registering;
  $("auth-heading").textContent = registering ? "Registrieren" : "Anmelden";
  $("auth-submit").textContent = registering ? "Konto erstellen" : "Anmelden";
  $("auth-toggle").textContent = registering ? "Zur Anmeldung" : "Mit Einladung registrieren";
  $("invite-field").hidden = !registering;
  $("auth-form").elements.einladung.required = registering;
  $("auth-form").elements.passwort.autocomplete = registering ? "new-password" : "current-password";
  $("auth-form").elements.passwort.minLength = registering ? 12 : 0;
  $("notice").textContent = "";
});
$("open-upload").addEventListener("click", () => {
  $("upload-form").reset();
  $("upload-status").textContent = "";
  albumSelect($("upload-form").elements.album, state.album);
  $("upload-dialog").showModal();
});
for (const close of document.querySelectorAll("[data-close]")) {
  close.addEventListener("click", () => close.closest("dialog").close());
}
$("detail-dialog").addEventListener("close", () => {
  $("player").replaceChildren();
  state.detail = null;
});
$("upload-dialog").addEventListener("cancel", (event) => {
  if ($("upload-form").querySelector("button").disabled) event.preventDefault();
});
$("create-invite").addEventListener("click", () => run(async () => {
  const {code} = await api("admin/invite", {});
  $("code-box").hidden = false;
  $("code").value = code;
  $("code").focus();
  $("code").select();
}));
form("auth-form", async (data, target) => {
  await api(registering ? "register" : "login", data);
  target.reset();
  if (registering) $("auth-toggle").click();
  await enter();
});
form("album-form", async (data, target) => {
  await api("album", data);
  target.reset();
  await loadLibrary();
});
form("profile-form", async (data) => {
  await api("profile", data);
  state.user.bio = data.bio.trim();
  await loadLibrary();
  $("notice").textContent = "Profil gespeichert.";
});
form("revoke-form", async (data, target) => {
  await api("admin/revoke", data);
  if ($("code").value === data.code.trim()) {
    $("code").value = "";
    $("code-box").hidden = true;
  }
  target.reset();
  $("notice").textContent = "Der Code ist nicht mehr gültig.";
});
form("upload-form", async (data) => {
  if (data.file.size > 100 * 1024 * 1024) throw new Error("Die Datei überschreitet 100 MB.");
  if (!data.file.size) throw new Error("Die Datei ist leer.");
  const close = $("upload-dialog").querySelector("[data-close]");
  close.disabled = true;
  $("upload-status").textContent = "Upload läuft …";
  try {
    await api("upload", data.file, {
      "Content-Type": data.file.type || "application/octet-stream",
      "X-Title": encodeURIComponent(data.title),
      "X-Album": data.album
    });
    $("upload-dialog").close();
    await loadLibrary();
    $("notice").textContent = "Medium hochgeladen.";
  } finally {
    close.disabled = false;
  }
}, "upload-status");
form("comment-form", async (data, target) => {
  const id = state.detail;
  await api("comments/" + id, data);
  target.reset();
  await loadComments(id);
}, "detail-status");
run(enter);
