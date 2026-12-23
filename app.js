"use strict";

const byId = id => document.getElementById(id);
const state = {user: null, mode: "login", hosted: false, fixedAccounts: true, enquiries: [], selected: null, filter: "All", detail: null, detailRequest: 0};
const timestamp = new Intl.DateTimeFormat("en-IN", {
  weekday: "short", day: "numeric", month: "short", year: "numeric",
  hour: "numeric", minute: "2-digit", timeZoneName: "short"
});
let toastTimer;

function element(tag, value, className) {
  const node = document.createElement(tag);
  if (value !== undefined) node.textContent = value;
  if (className) node.className = className;
  return node;
}

function initials(name) {
  return name.trim().split(/\s+/).slice(0, 2).map(part => Array.from(part)[0]).join("").toUpperCase();
}

function notify(message) {
  const toast = byId("toast");
  toast.textContent = message;
  toast.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { toast.hidden = true; }, 4200);
}

function showError(id, message = "") {
  const node = byId(id);
  node.textContent = message;
  node.hidden = !message;
}

async function api(path, data) {
  const response = await fetch("/api" + path, data === undefined ? {} : {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(data)
  });
  const result = await response.json();
  if (!response.ok) {
    if (response.status === 403 && state.hosted) {
      showAccessNotice(result.error);
    } else if (response.status === 401 && state.user) {
      document.querySelectorAll("dialog[open]").forEach(dialog => dialog.close());
      openAuth("login");
    }
    const error = new Error(result.error || "Something went wrong.");
    error.status = response.status;
    throw error;
  }
  return result;
}

function showAccessNotice(message) {
  document.querySelectorAll("dialog[open]").forEach(dialog => dialog.close());
  openAuth("login");
  byId("authTitle").textContent = "Team access required";
  byId("authIntro").textContent = message;
  byId("authForm").hidden = true;
  byId("authToggle").hidden = true;
}

function openAuth(mode) {
  state.user = null;
  state.mode = mode;
  state.selected = null;
  state.detail = null;
  state.enquiries = [];
  state.detailRequest++;
  byId("board").classList.remove("show-thread");
  byId("noteForm").reset();
  byId("search").value = "";
  setFilter("All");
  byId("workspace").hidden = true;
  byId("profileButton").hidden = true;
  byId("auth").hidden = false;
  const setup = mode === "setup";
  const join = mode === "join";
  const form = byId("authForm");
  form.hidden = false;
  byId("authTitle").textContent = setup ? "Set up your workspace" : join ? "Join your team" : "Sign in";
  byId("authIntro").textContent = setup ? "Create the first administrator account for your enquiry workspace." :
    join ? "Use the invitation code from your workspace administrator." : "Access the UniGen Exports enquiry workspace.";
  byId("authNameRow").hidden = !(setup || join);
  form.elements.name.required = setup || join;
  byId("authIdentifierLabel").textContent = mode === "login" ? "Username or work email" : "Work email";
  form.elements.email.type = mode === "login" ? "text" : "email";
  form.elements.email.placeholder = mode === "login" ? "Username or work email" : "you@company.com";
  byId("inviteRow").hidden = !join;
  form.elements.invite.required = join;
  byId("sampleRow").hidden = !setup;
  form.elements.password.autocomplete = setup || join ? "new-password" : "current-password";
  form.elements.password.minLength = setup || join ? 12 : 0;
  form.elements.password.value = "";
  byId("authSubmit").textContent = setup ? "Create workspace" : join ? "Create account" : "Sign in";
  byId("authToggle").hidden = setup || state.fixedAccounts;
  byId("authToggle").textContent = join ? "Already have an account? Sign in" : "Have an invitation code? Join the workspace";
  showError("authError");
}

function displayProfile(user) {
  state.user = user;
  byId("profileName").textContent = user.name;
  byId("profileInitials").textContent = initials(user.name);
  byId("profileButton").setAttribute("aria-label", "Open profile for " + user.name);
  byId("postingAs").textContent = "Posting as " + user.name;
}

async function openWorkspace(user) {
  displayProfile(user);
  byId("auth").hidden = true;
  byId("workspace").hidden = false;
  byId("profileButton").hidden = false;
  byId("authForm").reset();
  renderList();
  await refreshList();
  if (state.enquiries.length && !matchMedia("(max-width:720px)").matches) {
    await openEnquiry(state.enquiries[0].id);
  }
}

async function submit(form, callback, error = notify) {
  const button = form.querySelector('button[type="submit"]');
  button.disabled = true;
  try {
    await callback(Object.fromEntries(new FormData(form)));
  } catch (problem) {
    error(problem.message);
  } finally {
    button.disabled = false;
  }
}

byId("authToggle").onclick = () => openAuth(state.mode === "join" ? "login" : "join");
byId("authForm").onsubmit = event => {
  event.preventDefault();
  showError("authError");
  submit(event.currentTarget, async values => {
    values.sample = values.sample === "on";
    const result = await api("/" + state.mode, values);
    try {
      await openWorkspace(result.user);
    } catch (error) {
      notify(error.message);
    }
  }, message => showError("authError", message));
};

function badge(node, status) {
  node.textContent = status;
  node.classList.toggle("closed", status === "Closed");
}

const overviewFields = [
  ["Buyer", "buyer"], ["Email", "email"], ["Phone", "phone"], ["Product", "product"],
  ["Quantity", "quantity"], ["City", "city"]
];

function enquiryTitle(enquiry) {
  return enquiry.company || enquiry.buyer || enquiry.product || "Enquiry #" + enquiry.id;
}

function renderList() {
  const query = byId("search").value.trim().toLowerCase();
  const filtered = state.enquiries.filter(item =>
    (state.filter === "All" || state.filter === item.status) &&
    [item.company, ...overviewFields.map(([, key]) => item[key])].some(value => value.toLowerCase().includes(query))
  );
  byId("total").textContent = state.enquiries.length;
  const cards = filtered.map(item => {
    const card = element("button", undefined, "card");
    card.type = "button";
    card.dataset.id = item.id;
    card.setAttribute("aria-current", String(item.id === state.selected));
    const heading = element("span", undefined, "card-title");
    const status = element("span", undefined, "status");
    badge(status, item.status);
    heading.append(element("strong", enquiryTitle(item)), status);
    const details = element("dl", undefined, "card-data");
    for (const [label, key] of overviewFields) {
      if (key === "phone" && !item.phone) continue;
      const row = element("div");
      row.append(element("dt", label), element("dd", item[key] || "—"));
      details.append(row);
    }
    card.append(heading, details);
    card.onclick = () => openEnquiry(item.id).catch(error => notify(error.message));
    return card;
  });
  const list = byId("list");
  const focused = document.activeElement?.dataset.id;
  const scroll = list.scrollTop;
  list.replaceChildren(...cards);
  if (!cards.length) {
    list.append(element("p", state.enquiries.length ? "No enquiries match your search or filter." : "No enquiries yet. Add your first buyer request.", "list-empty"));
  }
  if (focused) list.querySelector('[data-id="' + focused + '"]')?.focus({preventScroll: true});
  list.scrollTop = scroll;
}

function setFilter(filter) {
  state.filter = filter;
  document.querySelectorAll("[data-filter]").forEach(button => {
    const selected = button.dataset.filter === filter;
    button.classList.toggle("selected", selected);
    button.setAttribute("aria-pressed", String(selected));
  });
  renderList();
}

document.querySelectorAll("[data-filter]").forEach(button => {
  button.onclick = () => setFilter(button.dataset.filter);
});
byId("search").oninput = renderList;

let listRequest = 0;
async function refreshList() {
  const request = ++listRequest;
  const result = await api("/enquiries");
  if (request !== listRequest || !state.user) return;
  if (JSON.stringify(result.enquiries) !== JSON.stringify(state.enquiries)) {
    state.enquiries = result.enquiries;
    renderList();
  }
}

function timeElement(value) {
  const time = element("time", timestamp.format(value));
  time.dateTime = new Date(value).toISOString();
  return time;
}

function renderThread({enquiry, notes}) {
  byId("emptyDetail").hidden = true;
  byId("thread").hidden = false;
  byId("company").textContent = enquiryTitle(enquiry);
  byId("companyInitials").textContent = initials(enquiryTitle(enquiry));
  byId("reference").textContent = "ENQUIRY #" + String(enquiry.id).padStart(4, "0");
  byId("contact").textContent = [enquiry.buyer, enquiry.city].filter(Boolean).join(" · ");
  byId("requirement").textContent = enquiry.description || "No buyer requirement has been added.";
  byId("enquiryStatus").value = enquiry.status;
  byId("noteCount").textContent = notes.filter(note => note.kind === "note").length;
  byId("notes").replaceChildren(...notes.map(note => {
    const time = timeElement(note.created);
    if (note.kind === "activity") {
      const item = element("div", undefined, "activity");
      const text = element("span");
      text.append(element("strong", note.author), " " + note.body);
      item.append(text, time);
      return item;
    }
    const article = element("article", undefined, "note");
    const meta = element("div", undefined, "note-meta");
    const author = element("span", undefined, "note-author");
    author.append(element("span", initials(note.author), "avatar"), element("strong", note.author));
    meta.append(author, time);
    article.append(meta, element("p", note.body, "note-content"));
    return article;
  }));
}

async function refreshDetail(id) {
  const request = ++state.detailRequest;
  const result = await api("/enquiries/" + id);
  if (request !== state.detailRequest || state.selected !== id) return;
  if (JSON.stringify(result) !== JSON.stringify(state.detail)) {
    state.detail = result;
    renderThread(result);
  }
}

async function openEnquiry(id) {
  const changed = id !== state.selected;
  state.selected = id;
  if (changed) {
    state.detail = null;
    byId("noteForm").reset();
    byId("thread").hidden = true;
    byId("emptyDetail").hidden = false;
  }
  renderList();
  byId("board").classList.add("show-thread");
  await refreshDetail(id);
  if (changed && state.selected === id) {
    document.querySelector(".thread-body").scrollTop = 0;
  }
}

byId("backButton").onclick = () => {
  byId("board").classList.remove("show-thread");
  byId("list").querySelector('[aria-current="true"]')?.focus();
};

byId("noteForm").onsubmit = event => {
  event.preventDefault();
  const selected = state.selected;
  const input = byId("noteBody");
  const draft = input.value;
  submit(event.currentTarget, async () => {
    await api("/enquiries/" + selected + "/notes", {body: draft});
    if (state.selected === selected) {
      if (input.value === draft) input.value = "";
      await refreshDetail(selected);
      if (state.selected === selected) byId("notes").scrollIntoView({block: "nearest"});
    }
    await refreshList();
    notify("Note posted.");
  });
};

byId("enquiryStatus").onchange = async event => {
  const control = event.currentTarget;
  const id = state.selected;
  const status = control.value;
  control.disabled = true;
  try {
    await api("/enquiries/" + id + "/status", {status});
    if (state.selected === id) await refreshDetail(id);
    await refreshList();
    notify("Enquiry marked " + status.toLowerCase() + ".");
  } catch (error) {
    notify(error.message);
  } finally {
    if (state.detail) control.value = state.detail.enquiry.status;
    control.disabled = false;
  }
};

document.querySelectorAll("[data-close]").forEach(button => {
  button.onclick = () => button.closest("dialog").close();
});
let enquiryEdit = null;

function openEnquiryForm(enquiry = null) {
  const form = byId("enquiryForm");
  form.reset();
  enquiryEdit = enquiry;
  for (const key of ["company", "buyer", "email", "product", "quantity", "city"]) {
    form.elements[key].required = !enquiry || Boolean(enquiry[key]);
  }
  if (enquiry) {
    for (const {name} of form.elements) {
      if (name && Object.hasOwn(enquiry, name)) form.elements[name].value = enquiry[name];
    }
  }
  byId("enquiryDialogTitle").textContent = enquiry ? "Edit enquiry details" : "Add enquiry";
  byId("enquiryDialogIntro").textContent = enquiry ? "Update the buyer’s details and product requirement." :
    "Enter the buyer’s details and product requirement.";
  byId("enquirySubmit").textContent = enquiry ? "Save changes" : "Save enquiry";
  showError("enquiryError");
  byId("enquiryDialog").showModal();
}

byId("addButton").onclick = () => openEnquiryForm();
byId("editButton").onclick = () => openEnquiryForm(state.detail.enquiry);
byId("enquiryForm").onsubmit = event => {
  event.preventDefault();
  showError("enquiryError");
  const original = enquiryEdit;
  submit(event.currentTarget, async values => {
    const result = original ?
      await api("/enquiries/" + original.id + "/details", {...values, original}) :
      await api("/enquiries", values);
    byId("enquiryDialog").close();
    try {
      if (!original) {
        byId("search").value = "";
        setFilter("All");
      }
      await refreshList();
      if (!original) await openEnquiry(result.id);
      else if (state.selected === original.id) await refreshDetail(original.id);
      notify(original ? "Enquiry details updated." : "Enquiry added.");
    } catch (error) {
      notify(error.message);
    }
  }, message => showError("enquiryError", message));
};

byId("profileButton").onclick = () => {
  const form = byId("profileForm");
  form.elements.name.value = state.user.name;
  byId("profileIdentifierLabel").textContent = state.user.username ? "Username" : "Work email";
  form.elements.email.value = state.user.username || state.user.email;
  byId("inviteSection").hidden = state.fixedAccounts || state.hosted || !state.user.admin;
  byId("signOut").parentElement.hidden = state.hosted;
  byId("inviteOutputRow").hidden = true;
  byId("inviteOutput").value = "";
  showError("profileError");
  byId("profileDialog").showModal();
};
byId("profileForm").onsubmit = event => {
  event.preventDefault();
  showError("profileError");
  submit(event.currentTarget, async values => {
    const result = await api("/profile", {name: values.name});
    displayProfile(result.user);
    byId("profileDialog").close();
    if (state.selected !== null) await refreshDetail(state.selected);
    notify("Profile saved.");
  }, message => {
    if (byId("profileDialog").open) showError("profileError", message);
    else notify(message);
  });
};
byId("inviteButton").onclick = async event => {
  const button = event.currentTarget;
  button.disabled = true;
  showError("profileError");
  try {
    const {invite} = await api("/invite", {});
    byId("inviteOutputRow").hidden = false;
    byId("inviteOutput").value = invite;
    byId("inviteOutput").select();
  } catch (error) {
    showError("profileError", error.message);
  } finally {
    button.disabled = false;
  }
};
byId("signOut").onclick = async () => {
  try {
    await api("/logout", {});
    byId("profileDialog").close();
    openAuth("login");
  } catch (error) {
    showError("profileError", error.message);
  }
};

let refreshing = false;
setInterval(async () => {
  if (!state.user || document.hidden || refreshing) return;
  refreshing = true;
  try {
    await refreshList();
    if (state.selected !== null) await refreshDetail(state.selected);
  } catch (error) {
    notify(error.message);
  } finally {
    refreshing = false;
  }
}, 8000);

(async () => {
  try {
    const result = await api("/me");
    state.hosted = result.hosted;
    if (result.user) await openWorkspace(result.user);
    else openAuth(result.setup ? "setup" : "login");
  } catch (error) {
    showAccessNotice(error.message);
  }
})();
