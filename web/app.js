const $ = (selector) => document.querySelector(selector);
const all = (selector) => [...document.querySelectorAll(selector)];
const dialog = $("dialog");
const body = $("#body");
const concepts = [
  {
    name: "Aero",
    category: "Audio",
    title: "Liquid sound",
    shots: [
      "A bead of water hangs above a silver ear cup.",
      "A wave circles the headphones as the camera moves from the cushion to the brushed finish.",
      "The wave falls away. Hold on the headphones and invite the viewer to explore Aero.",
    ],
  },
  {
    name: "Zest",
    category: "Beverage",
    title: "Citrus burst",
    shots: [
      "An orange slice breaks the surface of sparkling water.",
      "Follow the rising bubbles as a cold can turns into view, droplets rolling down its side.",
      "Frame the label between two orange slices and introduce the sparkling orange flavor.",
    ],
  },
  {
    name: "Sola",
    category: "Beauty",
    title: "Morning dew",
    shots: [
      "Morning light catches a drop on a leaf.",
      "The camera tracks the drop down the leaf, revealing a frosted serum bottle behind it.",
      "Shift focus to the label and invite the viewer to discover the serum.",
    ],
  },
];
let current = 0;
function slide(i) {
  current = (i + concepts.length) % concepts.length;
  const c = concepts[current];
  $(".hero").dataset.slide = current;
  $("#count").textContent = "0" + (current + 1);
  $("#feature").innerHTML =
    "<span>" +
    c.name +
    "</span><b></b>" +
    c.category +
    '<svg><use href="#up"/></svg>';
  all(".art img").forEach((el, i) =>
    el.setAttribute("aria-hidden", i !== current),
  );
}
slide(0);
$("#prev").onclick = () => slide(current - 1);
$("#next").onclick = () => slide(current + 1);
let touch;
$(".art").ontouchstart = (e) => (touch = e.touches[0].clientX);
$(".art").ontouchend = (e) => {
  const delta = touch - e.changedTouches[0].clientX;
  if (Math.abs(delta) > 60) slide(current + Math.sign(delta));
};
all(".filters button").forEach(
  (btn) =>
    (btn.onclick = () => {
      all(".filters button").forEach((b) =>
        b.setAttribute("aria-pressed", btn === b),
      );
      all("[data-work]").forEach(
        (card) =>
          (card.hidden =
            btn.textContent !== "All" &&
            concepts[card.dataset.work].category !== btn.textContent),
      );
    }),
);
function menu(open) {
  $("#nav").classList.toggle("open", open);
  $("#menu").setAttribute("aria-expanded", open);
}
$("#menu").onclick = () => menu(!$("#nav").classList.contains("open"));
$("nav").onclick = () => menu(false);
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") menu(false);
});
let mediaURL,
  token,
  screen = 0;
function clearMedia() {
  if (mediaURL) URL.revokeObjectURL(mediaURL);
  mediaURL = null;
}
dialog.onclose = () => {
  clearMedia();
  body.replaceChildren();
  screen++;
};
$(".close").onclick = () => dialog.close();
dialog.onclick = (e) => {
  if (e.target === dialog) dialog.close();
};
function show(title, content) {
  menu(false);
  clearMedia();
  screen++;
  body.innerHTML =
    '<h2 id="title" tabindex="-1">' +
    title +
    "</h2>" +
    content +
    '<p role="alert"></p>';
  if (!dialog.open) dialog.showModal();
  $("#title").focus({ preventScroll: true });
  dialog.scrollTop = 0;
}
function concept(i) {
  const c = concepts[i];
  show(
    c.title,
    `<p>${c.name} · ${c.category} · Concept still</p>
    <img src="/assets/${c.name.toLowerCase()}.webp" alt="${c.title}">
    ${c.shots.map((line, j) => "<h3>" + ["0–3s · Hook", "3–10s · Reveal", "10–15s · Close"][j] + "</h3><p>" + line + "</p>").join("")}
    <button class="btn blue">Discuss a similar project</button>`,
  );
  $("#body button").onclick = () => inquire("quote", "Single ad", c.title);
}
$("#feature").onclick = () => concept(current);
all("[data-work]").forEach((b) => (b.onclick = () => concept(b.dataset.work)));

async function api(path, data, media = false) {
  const headers = {};
  if (token && path !== "requests") headers.Authorization = "Bearer " + token;
  if (data) headers["Content-Type"] = "application/json";
  const res = await fetch("/api/" + path, {
    headers,
    method: data ? "POST" : "GET",
    body: JSON.stringify(data),
  });
  if (!res.ok) {
    let message = "Something went wrong. Please try again.";
    try {
      message = (await res.json()).detail || message;
    } catch {}
    throw new Error(message);
  }
  return media ? res.blob() : res.json();
}
async function busy(button, fn) {
  const id = screen;
  const alert = $("[role=alert]");
  alert.textContent = "";
  button.disabled = true;
  try {
    await fn();
  } catch (error) {
    if (id === screen) {
      alert.textContent = error.message;
      alert.scrollIntoView({ block: "nearest" });
    }
  } finally {
    button.disabled = false;
  }
}
function handle(fn) {
  $("#body form").onsubmit = (e) => {
    e.preventDefault();
    const form = e.currentTarget;
    busy(form.querySelector("button"), () =>
      fn(Object.fromEntries(new FormData(form))),
    );
  };
}
const services = [
  "Undecided",
  "Single ad",
  "Creative bundle",
  "Monthly package",
];
function inquire(kind = "quote", service = "Undecided", conceptName = "") {
  const contact = kind === "contact";
  const help = kind === "support";
  const call = kind === "call";
  const id = crypto.randomUUID();
  show(
    contact
      ? "Send a message"
      : help
        ? "Contact support"
        : call
          ? "Request a call"
          : "Start a project",
    `
  <p>${contact ? "Ask us about a project, partnership or anything else. We’ll reply to the email you provide." : help ? "Tell us what happened and include your reference if available." : call ? "Suggest a time and time zone. We’ll confirm availability by email." : "Tell us about your product. We’ll review your brief and reply by email with next steps."}</p>
  <form>
  <label>${contact ? "Name or brand" : "Brand name"}<input name="brand" autocomplete="${contact ? "name" : "organization"}" required maxlength="120"></label>
  <label>${contact ? "Email" : "Work email"}<input type="email" name="email" autocomplete="email" maxlength="254" required></label>
  ${
    contact
      ? ""
      : help
        ? `<label>Topic<select name="kind"><option value="support">General support</option><option value="refund">Refund</option><option value="legal">Usage rights or legal</option><option value="complaint">Complaint</option></select></label>`
        : `
  <label>Product link (optional)<input type="url" placeholder="https://" name="url" maxlength="2000" pattern="https?://.+"></label>
  ${call ? "" : '<label>Service<select name="service">' + services.map((s) => "<option " + (s === service ? "selected" : "") + ">" + s + "</option>").join("") + "</select></label>"}`
  }
  <label>${contact ? "Message" : help ? "How can we help?" : call ? "Preferred time and project details" : "What do you have in mind?"}<textarea name="message" required minlength="3" maxlength="2000">${conceptName ? "I’m interested in a concept like " + conceptName + ". " : ""}</textarea></label>
  <input hidden type="hidden" name="company_fax">
  <label class="check"><input type="checkbox" name="consent" required>I agree that Frameform can store these details and contact me about this request.</label>
  <button class="btn blue">${contact ? "Send message" : help ? "Submit ticket" : call ? "Send call request" : "Request a quote"}</button></form>`,
  );
  handle(async (fields) => {
    const key = screen;
    const result = await api("requests", {
      kind,
      ...fields,
      url: fields.url || null,
      request_id: id,
      consent: !!fields.consent,
    });
    if (key !== screen) return;
    show(
      contact
        ? "Message received"
        : help
          ? "Ticket received"
          : call
            ? "Call requested"
            : "Brief received",
      `<p>Save your reference for follow-up. ${call ? "Your time is pending confirmation." : "We’ll review your request and respond by email."}</p><p class="ref"></p><button class="btn blue">Done</button>`,
    );
    $(".ref").textContent = result.id;
    $("#body button").onclick = () => dialog.close();
  });
}
all("[data-request]").forEach(
  (b) =>
    (b.onclick = () =>
      inquire(
        b.dataset.request,
        b.closest("article")?.querySelector("h3").textContent,
      )),
);
$("#privacy").onclick = () =>
  show(
    "Privacy",
    '<p>We store your contact details, project information and consent to manage your request. Your details are not added to a marketing list. We use a short-lived identifier to limit spam.</p><p>Private project links are for the intended recipient only. We record approvals, payment references and file access. Checkout takes place on Razorpay. We do not collect card details.</p><p>Use support to request access, correction, deletion or a replacement link. Please keep sensitive information out of public forms.</p><button class="btn">Contact support</button>',
  );
body.addEventListener("click", (e) => {
  if (e.target.matches("button") && e.target.textContent === "Contact support")
    inquire("support");
});

function brief() {
  show(
    "Creative brief",
    `<form>
  <label>Product, SKU and website<textarea name="product" maxlength="500" required></textarea></label>
  <label>Audience, channel, goal and call to action<textarea name="audience" maxlength="1000" required></textarea></label>
  <label>Restricted brand kit link and visual guidelines<textarea name="assets" maxlength="1000" required></textarea></label>
  <label>Approved claims, evidence and prohibited language<textarea name="claims" maxlength="2000" required></textarea></label>
  <label>Approver and feedback channel<input name="approver" maxlength="200" required></label>
  <label class="check"><input type="checkbox" required name="rights">I have permission to share and use the supplied material for this project.</label>
  <button class="btn blue">Submit for review</button></form>`,
  );
  handle(async (fields) => {
    await api("brief", { ...fields, rights: !!fields.rights });
    await portal();
  });
}
async function portal() {
  const id = screen;
  const p = await api("project");
  if (id !== screen) return;
  const amount = new Intl.NumberFormat("en", {
    style: "currency",
    currency: p.offer.currency,
  }).format(p.offer.amount / 100);
  show(
    "Your project",
    `
  <h3 id="clientBrand"></h3><p id="terms"></p><strong>${amount} total · ${p.offer.revisions} revision rounds</strong>
  <p class="ref">${p.id}</p>
  ${
    p.frozen
      ? "<p>Access paused for review. Please contact support.</p>"
      : `
  ${!p.accepted ? '<button class="btn blue" id="accept">Accept scope, terms and price</button>' : p.service !== "Single ad" && !p.brief ? '<button class="btn blue" id="brief">Complete creative brief</button>' : "<p>Scope accepted</p>"}
  ${
    p.version
      ? `<h3>Watermarked review · v${p.version}</h3><video controls playsinline></video>
  ${
    p.approved
      ? "<p>Version approved.</p>"
      : p.revision
        ? "<p>Revision requested.</p>"
        : p.accepted
          ? `<button class="btn" id="approve">Approve version ${p.version}</button>
  ${p.version <= p.offer.revisions ? '<form><label>Changes requested<textarea required name="notes" maxlength="2000"></textarea></label><button class="btn outline">Request revision</button></form>' : "<p>Contact support to discuss further changes.</p>"}`
          : ""
  }`
      : "<p>Your preview will appear here after studio review.</p>"
  }
  ${p.paid ? "<p>Full payment verified. Keep your order reference for invoicing.</p>" : p.accepted && !p.checkout_enabled ? "<p>Online payments are not enabled. Please contact support.</p>" : p.accepted ? `<button class="btn blue" id="pay">${p.test ? "Test checkout" : "Pay via Razorpay"} · ${amount}</button>` : ""}
  ${p.ready ? '<button class="btn blue" id="download">Download clean master</button>' : "<p>Download unlocks after final approval and verified payment.</p>"}`
  }
  <button class="btn outline" id="refresh">Refresh status</button><button class="btn outline">Contact support</button>`,
  );
  $("#clientBrand").textContent = p.brand + " · " + p.service;
  $("#terms").textContent = p.offer.terms;
  const connect = (selector, action) => {
    const btn = $(selector);
    if (btn) btn.onclick = () => busy(btn, action);
  };
  connect("#refresh", portal);
  connect("#brief", brief);
  connect("#accept", async () => {
    await api("accept", {});
    await portal();
  });
  connect("#pay", async () => {
    const win = screen;
    const res = await api("checkout", {});
    if (win !== screen) return;
    const link = document.createElement("a");
    link.href = res.url;
    link.rel = "noopener noreferrer";
    link.target = "_blank";
    link.className = "btn blue";
    link.textContent = "Open secure checkout ↗";
    const hint = document.createElement("p");
    hint.textContent =
      "Payment opens in a new tab. Return here and refresh your status after checkout.";
    $("#pay").replaceWith(link, hint);
    link.focus();
  });
  connect("#approve", async () => {
    await api("review", { approve: true, version: p.version });
    await portal();
  });
  if ($("#body form"))
    handle(async (fields) => {
      await api("review", { ...fields, approve: false, version: p.version });
      await portal();
    });
  connect("#download", async () => {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(await api("master", undefined, true));
    a.download = "approved-ad.mp4";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 60000);
  });
  const video = $("video");
  if (video) {
    try {
      const blob = await api("preview", undefined, true);
      if (video.isConnected) {
        mediaURL = URL.createObjectURL(blob);
        video.src = mediaURL;
      }
    } catch {
      if (video.isConnected)
        video.replaceWith("Preview unavailable. Please contact support.");
    }
  }
}
function access() {
  show(
    "Client access",
    '<p>Open your private link or paste the access code after #project= in your link. A request reference alone cannot open a project.</p><form><label>Private access code<input required type="password" name="code" autocomplete="off"></label><button class="btn blue">Open project</button></form><button class="btn outline">Contact support</button>',
  );
  handle(async (fields) => {
    token = fields.code.split("#project=").pop().trim();
    await portal();
  });
}
$("#client").onclick = () => (token ? portal().catch(access) : access());
if (location.hash.startsWith("#project=")) {
  token = location.hash.slice(9);
  history.replaceState(null, "", location.pathname);
  portal().catch(() => {
    access();
    $("[role=alert]").textContent =
      "Could not open this project. Check your link or contact support.";
  });
}
