/* TorqueDesk — PRESENTATION TIER JavaScript
 *
 * 1. Mobile menu toggle
 * 2. New-estimate form: client-side validation, live price preview, VIN decode
 * 3. Ticket page: recall check, AI explanation, copy, print
 *
 * Every fetch() goes to our own Flask server (/api/...). The browser never
 * calls NHTSA or the AI service directly. The Content-Security-Policy header
 * (connect-src 'self') would block it even if it tried.
 */
"use strict";

const csrfToken = document.querySelector('meta[name="csrf-token"]').content;

/* Small helper: call one of our Flask JSON endpoints. */
async function callApi(url, options = {}) {
  const resp = await fetch(url, {
    ...options,
    headers: { "X-CSRF-Token": csrfToken, Accept: "application/json", ...(options.headers || {}) },
  });
  let data;
  try {
    data = await resp.json();
  } catch {
    data = { ok: false, error: "Unexpected response from the server." };
  }
  if (!resp.ok || !data.ok) throw new Error(data.error || "Request failed.");
  return data;
}

const money = (n) => "$" + n.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

/* ------------------------------------------------------------ 1. mobile nav */
const navToggle = document.querySelector(".nav-toggle");
if (navToggle) {
  navToggle.addEventListener("click", () => {
    const nav = document.getElementById("main-nav");
    const open = nav.classList.toggle("open");
    navToggle.setAttribute("aria-expanded", String(open));
  });
}

/* ------------------------------------------------- VIN check (same rule as logic.py) */
const VIN_VALUES = {
  A: 1, B: 2, C: 3, D: 4, E: 5, F: 6, G: 7, H: 8, J: 1, K: 2, L: 3, M: 4, N: 5,
  P: 7, R: 9, S: 2, T: 3, U: 4, V: 5, W: 6, X: 7, Y: 8, Z: 9,
};
const VIN_WEIGHTS = [8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2];

function vinError(raw) {
  const vin = raw.trim().toUpperCase();
  if (vin.length !== 17) return "A VIN must be exactly 17 characters.";
  if (!/^[A-HJ-NPR-Z0-9]{17}$/.test(vin)) return "Letters and numbers only, never I, O, or Q.";
  let total = 0;
  for (let i = 0; i < 17; i++) {
    const ch = vin[i];
    const value = /\d/.test(ch) ? Number(ch) : VIN_VALUES[ch];
    total += value * VIN_WEIGHTS[i];
  }
  const check = total % 11 === 10 ? "X" : String(total % 11);
  if (vin[8] !== check) return "Check digit doesn't match. Look for a typo.";
  return null;
}

/* ----------------------------------------------------- 2. new-estimate form */
const orderForm = document.getElementById("order-form");
if (orderForm) {
  const rates = {
    labor: Number(orderForm.dataset.laborRate),
    tax: Number(orderForm.dataset.taxRate),
    supplies: Number(orderForm.dataset.suppliesRate),
    cap: Number(orderForm.dataset.suppliesCap),
  };
  const boxes = orderForm.querySelectorAll('input[name="services"]');
  const discountInput = document.getElementById("discount");

  /* Live preview: mirrors calculate_estimate() in logic.py. The server
     recalculates the official total, so nobody can tamper with the price. */
  function updatePreview() {
    let hours = 0, parts = 0;
    boxes.forEach((b) => {
      if (b.checked) { hours += Number(b.dataset.hours); parts += Number(b.dataset.parts); }
    });
    const pct = Math.min(Math.max(Number(discountInput.value) || 0, 0), 20);
    const labor = hours * rates.labor;
    const supplies = Math.min(labor * rates.supplies, rates.cap);
    const tax = parts * rates.tax;
    const discount = labor * pct / 100;
    document.getElementById("p-hours").textContent = hours.toFixed(1);
    document.getElementById("p-labor").textContent = money(labor);
    document.getElementById("p-parts").textContent = money(parts);
    document.getElementById("p-supplies").textContent = money(supplies);
    document.getElementById("p-tax").textContent = money(tax);
    document.getElementById("p-discount").textContent = "−" + money(discount);
    document.getElementById("p-total").textContent = money(labor + parts + supplies + tax - discount);
  }
  boxes.forEach((b) => b.addEventListener("change", updatePreview));
  discountInput.addEventListener("input", updatePreview);
  updatePreview();

  /* VIN decode: browser -> Flask /api/vin/<vin> -> NHTSA -> back here */
  const vinInput = document.getElementById("vin");
  const vinStatus = document.getElementById("vin-status");
  const decodeBtn = document.getElementById("decode-vin");

  decodeBtn.addEventListener("click", async () => {
    const problem = vinError(vinInput.value);
    if (problem) {
      vinStatus.textContent = problem;
      vinStatus.className = "hint bad";
      vinInput.classList.add("invalid");
      return;
    }
    vinInput.classList.remove("invalid");
    vinInput.value = vinInput.value.trim().toUpperCase();
    decodeBtn.disabled = true;
    vinStatus.textContent = "Looking up VIN with NHTSA…";
    vinStatus.className = "hint loading";
    try {
      const { vehicle } = await callApi(`/api/vin/${encodeURIComponent(vinInput.value)}`);
      document.getElementById("year").value = vehicle.year;
      document.getElementById("make").value = vehicle.make;
      document.getElementById("model").value = vehicle.model;
      document.getElementById("trim").value = vehicle.trim;
      const extra = [vehicle.engine, vehicle.body, vehicle.fuel].filter(Boolean).join(" · ");
      vinStatus.textContent = `✓ ${vehicle.year} ${vehicle.make} ${vehicle.model}${extra ? " — " + extra : ""}`;
      vinStatus.className = "hint ok";
    } catch (err) {
      vinStatus.textContent = err.message;
      vinStatus.className = "hint bad";
    } finally {
      decodeBtn.disabled = false;
    }
  });

  /* Client-side validation before the form is sent. */
  function showError(input, message) {
    input.classList.add("invalid");
    let note = input.parentElement.querySelector(".field-error");
    if (!note) {
      note = document.createElement("p");
      note.className = "field-error";
      input.closest(".field").appendChild(note);
    }
    note.textContent = message;
  }

  orderForm.addEventListener("submit", (event) => {
    orderForm.querySelectorAll(".invalid").forEach((el) => el.classList.remove("invalid"));
    orderForm.querySelectorAll(".field .field-error").forEach((el) => el.remove());
    const f = orderForm.elements;
    const problems = [];
    const check = (input, bad, msg) => { if (bad) { showError(input, msg); problems.push(input); } };

    check(f.customer_name, f.customer_name.value.trim().length < 2, "Enter the customer's name.");
    check(f.phone, f.phone.value.replace(/\D/g, "").length < 10, "Phone needs at least 10 digits.");
    check(f.email, f.email.value && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(f.email.value), "Check the email address.");
    const vinProblem = vinError(f.vin.value);
    check(f.vin, vinProblem, vinProblem);
    const year = Number(f.year.value);
    check(f.year, !Number.isInteger(year) || year < 1981 || year > new Date().getFullYear() + 1, "Enter a valid model year.");
    check(f.make, !f.make.value.trim(), "Required.");
    check(f.model, !f.model.value.trim(), "Required.");
    const miles = Number(f.mileage.value.replace(/,/g, ""));
    check(f.mileage, !f.mileage.value.trim() || !Number.isInteger(miles) || miles < 0 || miles > 999999, "Enter mileage as a whole number.");
    const pct = f.discount_pct.value.trim();
    check(f.discount_pct, pct && (isNaN(pct) || pct < 0 || pct > 20), "Discount must be 0 to 20%.");

    const svcError = document.getElementById("services-error");
    const anyService = [...boxes].some((b) => b.checked);
    svcError.hidden = anyService;
    svcError.textContent = anyService ? "" : "Choose at least one service.";

    if (problems.length || !anyService) {
      event.preventDefault();
      (problems[0] || boxes[0]).focus();
    }
  });
}

/* ------------------------------------------------------- 3. ticket page */
const recallPanel = document.getElementById("recall-panel");
if (recallPanel) {
  const orderId = recallPanel.dataset.order;
  const btn = document.getElementById("recall-btn");
  const status = document.getElementById("recall-status");
  const list = document.getElementById("recall-list");

  btn.addEventListener("click", async () => {
    btn.disabled = true;
    status.textContent = "Checking NHTSA recall database…";
    status.className = "hint loading";
    list.replaceChildren();
    try {
      const data = await callApi(`/api/orders/${orderId}/recalls`);
      status.className = "hint " + (data.count ? "bad" : "ok");
      status.textContent = data.count
        ? `${data.count} recall${data.count === 1 ? "" : "s"} on file for this model. Ask the customer whether the work has been done; dealers do it for free.`
        : "✓ No recalls on file for this model.";
      // Build each item with textContent (never innerHTML) so text from
      // outside the app can't inject HTML or scripts into the page.
      data.recalls.forEach((r) => {
        const li = document.createElement("li");
        const head = document.createElement("div");
        head.className = "recall-head";
        head.append(r.component || "Recall");
        const meta = document.createElement("span");
        meta.textContent = `${r.campaign} · ${r.date}`;
        head.append(meta);
        const summary = document.createElement("p");
        summary.textContent = r.summary;
        li.append(head, summary);
        if (r.park_it) {
          const tag = document.createElement("span");
          tag.className = "park-it";
          tag.textContent = "PARK IT — do not drive";
          li.append(tag);
        }
        list.append(li);
      });
    } catch (err) {
      status.textContent = err.message;
      status.className = "hint bad";
    } finally {
      btn.disabled = false;
    }
  });
}

const aiPanel = document.getElementById("ai-panel");
if (aiPanel) {
  const orderId = aiPanel.dataset.order;
  const btn = document.getElementById("ai-btn");
  const output = document.getElementById("ai-output");
  const status = document.getElementById("ai-status");
  const copyBtn = document.getElementById("copy-btn");

  btn.addEventListener("click", async () => {
    btn.disabled = true;
    status.textContent = "Writing explanation…";
    status.className = "status-line loading";
    try {
      const data = await callApi(`/api/orders/${orderId}/explain`, { method: "POST" });
      output.textContent = data.text;
      output.hidden = false;
      copyBtn.hidden = false;
      btn.textContent = "Rewrite";
      status.textContent = "Saved to this ticket. Review it before sending.";
      status.className = "status-line";
    } catch (err) {
      status.textContent = err.message;
      status.className = "status-line bad";
    } finally {
      btn.disabled = false;
    }
  });

  copyBtn.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(output.textContent);
      copyBtn.textContent = "Copied ✓";
    } catch {
      copyBtn.textContent = "Select the text to copy";
    }
    setTimeout(() => { copyBtn.textContent = "Copy text"; }, 2000);
  });
}

const printBtn = document.getElementById("print-btn");
if (printBtn) printBtn.addEventListener("click", () => window.print());

/* Completion form: hours must be a sensible number. */
document.querySelectorAll(".complete-form").forEach((form) => {
  form.addEventListener("submit", (event) => {
    const input = form.elements.actual_hours;
    form.querySelectorAll(".field-error").forEach((el) => el.remove());
    input.classList.remove("invalid");
    const hours = Number(input.value);
    if (input.value.trim() === "" || isNaN(hours) || hours < 0 || hours > 80) {
      event.preventDefault();
      showFieldError(input, "Enter hours between 0 and 80.");
    }
  });
});

/* Service-menu form: basic checks before sending. */
const serviceForm = document.getElementById("service-form");
if (serviceForm) {
  serviceForm.addEventListener("submit", (event) => {
    serviceForm.querySelectorAll(".field-error").forEach((el) => el.remove());
    serviceForm.querySelectorAll(".invalid").forEach((el) => el.classList.remove("invalid"));
    const f = serviceForm.elements;
    const bad = [];
    if (f.name.value.trim().length < 3) bad.push([f.name, "At least 3 characters."]);
    if (f.category.value.trim().length < 3) bad.push([f.category, "At least 3 characters."]);
    if (f.labor_hours.value.trim() === "" || isNaN(f.labor_hours.value) || f.labor_hours.value < 0) bad.push([f.labor_hours, "Hours ≥ 0."]);
    if (f.parts_cost.value.trim() === "" || isNaN(f.parts_cost.value) || f.parts_cost.value < 0) bad.push([f.parts_cost, "Price ≥ 0."]);
    if (f.interval_miles.value.trim() && (isNaN(f.interval_miles.value) || f.interval_miles.value < 1000)) bad.push([f.interval_miles, "At least 1,000 miles."]);
    if (bad.length) {
      event.preventDefault();
      bad.forEach(([input, msg]) => showFieldError(input, msg));
      bad[0][0].focus();
    }
  });
}

function showFieldError(input, message) {
  input.classList.add("invalid");
  const note = document.createElement("p");
  note.className = "field-error";
  note.textContent = message;
  input.closest(".field").appendChild(note);
}
