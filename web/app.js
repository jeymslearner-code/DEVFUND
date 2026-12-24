
const currencies = [
  { code: "PHP", name: "GCash (PHP)", symbol: "₱", precision: 2 },
  { code: "ROBUX", name: "Robux", symbol: "$", precision: 0 },
];

let password = sessionStorage.getItem("devfund-password") || "";

sessionStorage.removeItem("devfund-token");

let snapshot = null;
let selectedCurrency = null;
let pendingGcashTransaction = null;
let pendingRobuxTransaction = null;
let noticeTimer = null;

const byId = (id) => document.getElementById(id);

const escapeHtml = (value) =>
  String(value).replace(/[&<>"']/g, (char) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  }[char]));

const developerInitials = (name) => {
  const words = String(name).trim().split(/\s+/).filter(Boolean);

  const letters = words.length > 1
    ? words.slice(0, 2).map((word) => Array.from(word)[0])
    : Array.from(words[0] || "").slice(0, 2);

  return letters.join("").toUpperCase();
};

const money = (currency, amount) => {
  const config = currencies.find((item) => item.code === currency);

  if (!config) return String(amount);

  return `${config.symbol}${Number(amount).toLocaleString(undefined, {
    minimumFractionDigits: config.precision,
    maximumFractionDigits: config.precision,
  })}`;
};

const currencyLabel = (currency) =>
  currency === "PHP" ? "PHP · GCASH" : "ROBUX";


async function request(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: {
      Authorization: `Bearer ${password}`,
      ...(options.body ? { "Content-Type": "application/json" } : {}),
      ...options.headers,
    },
  });

  const result = await response.json();

  if (!response.ok) {
    if (response.status === 401) lock();
    throw new Error(result.error || "Request failed.");
  }

  return result;
}


function showNotice(message, isError = false) {
  const notice = byId("notice");

  notice.textContent = message;
  notice.classList.toggle("error", isError);
  notice.classList.add("visible");

  clearTimeout(noticeTimer);

  noticeTimer = setTimeout(() => {
    notice.classList.remove("visible");
  }, 5000);
}


function closeAdminMenu(returnFocus = false) {
  byId("admin-dropdown").classList.add("hidden");
  byId("admin-menu-toggle").setAttribute("aria-expanded", "false");

  if (returnFocus) {
    byId("admin-menu-toggle").focus();
  }
}


function setAuthenticatedHeader(isAuthenticated) {
  byId("admin-profile").classList.toggle("hidden", !isAuthenticated);
  byId("header-subnav").classList.toggle("hidden", !isAuthenticated);

  closeAdminMenu();
}


function lock() {
  password = "";
  snapshot = null;
  selectedCurrency = null;

  sessionStorage.removeItem("devfund-token");
  sessionStorage.removeItem("devfund-password");

  byId("login").classList.remove("hidden");
  byId("wallet-picker").classList.add("hidden");
  byId("dashboard").classList.add("hidden");

  setAuthenticatedHeader(false);

  byId("admin-password").value = "";
}


// ============================================================
// CURRENCY DASHBOARD
// ============================================================

function renderCurrency(currency) {
  const data = snapshot[currency.code];

  const developerOptions = data.developers
    .filter((developer) => developer.active)
    .map((developer) => `
      <option value="${developer.id}">
        ${escapeHtml(developer.name)}
      </option>
    `)
    .join("");

  // ----------------------------------------------------------
  // ROBUX DEVELOPER PAYOUT ROWS
  // ----------------------------------------------------------

  const robuxPayoutRows = data.developers.map((developer) => `
    <tr>
      <td>
        <div class="developer-name">
          ${escapeHtml(developer.name)}
        </div>
        ${developer.active ? "" : '<span class="status-tag">Archived</span>'}
      </td>

      <td class="numeric">
        ${money("ROBUX", developer.received)}
      </td>

      <td class="numeric">
        ${Number(developer.payout_transactions || 0).toLocaleString()}
      </td>
    </tr>
  `).join("");

  // ----------------------------------------------------------
  // GCASH DEVELOPER PAYOUT ROWS
  // ----------------------------------------------------------

  const gcashPayoutRows = data.developers.map((developer) => `
    <tr>
      <td>
        <div class="developer-name">
          ${escapeHtml(developer.name)}
        </div>
        ${developer.active ? "" : '<span class="status-tag">Archived</span>'}
      </td>

      <td class="numeric">
        ${money("PHP", developer.received)}
      </td>

      <td class="numeric">
        ${Number(developer.payout_transactions || 0).toLocaleString()}
      </td>
    </tr>
  `).join("");


  return `
    <article class="currency-card" data-currency="${currency.code}">

      <div class="currency-title">
        <div>
          <div class="eyebrow">
            ${currency.name.toUpperCase()}
          </div>
          <h2>${currency.symbol} ${currency.name}</h2>
        </div>

        <span class="currency-chip">
          ${currencyLabel(currency.code)}
        </span>
      </div>


      ${currency.code === "PHP" ? `

        <div class="gcash-dashboard-summary">

          <section class="gcash-balance">
            <span>Current GCash balance</span>
            <strong>${money("PHP", data.current_balance)}</strong>
          </section>


          <section class="gcash-cashflow">

            <div class="gcash-cashflow-item">
              <span>Cash in</span>
              <strong>${money("PHP", data.cash_in)}</strong>
            </div>

            <div class="gcash-cashflow-item">
              <span>Cash out</span>
              <strong>${money("PHP", data.cash_out)}</strong>
            </div>

          </section>


          <section class="gcash-developer-payouts">

            <div class="gcash-developer-heading">
              <h3>Developer Payout Received</h3>

              <div>
                <span>
                  Total Received · ${Number(data.payout_transactions || 0).toLocaleString()} Transactions
                </span>
                <strong>${money("PHP", data.amount_received)}</strong>
              </div>
            </div>


            <div class="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Developer</th>
                    <th class="numeric">Total Received</th>
                    <th class="numeric">Transactions</th>
                  </tr>
                </thead>

                <tbody>
                  ${gcashPayoutRows || `
                    <tr>
                      <td class="empty-state" colspan="3">
                        No developers added yet.
                      </td>
                    </tr>
                  `}
                </tbody>
              </table>
            </div>

          </section>


          <form
            id="gcash-transaction-form"
            class="cash-transaction-form gcash-transaction-form"
            data-currency="PHP"
          >

            <div class="transaction-form-heading">
              <div class="eyebrow">MANUAL GCash TRANSACTION</div>
              <h3>Record cash in or cash out</h3>
            </div>


            <div class="transaction-form-fields">

              <div>
                <label for="gcash-type">Transaction type</label>

                <select id="gcash-type" name="type">
                  <option value="cash_in">Cash in</option>
                  <option value="developer_cash_out">Cash out</option>
                </select>
              </div>


              <div>
                <label for="gcash-amount">Amount</label>

                <input
                  id="gcash-amount"
                  name="amount"
                  type="number"
                  min="0.01"
                  step="0.01"
                  placeholder="₱0.00"
                  required
                >
              </div>


              <div id="gcash-developer-field">
                <label for="gcash-developer">Developer</label>

                <select id="gcash-developer" name="developer_id" required>
                  <option value="" disabled selected hidden></option>
                  ${developerOptions}
                </select>
              </div>


              <div id="gcash-cash-in-source-field">
                <label for="gcash-cash-in-source">Cash-in source</label>

                <select id="gcash-cash-in-source" name="source" required>
                  <option value="" disabled selected hidden></option>
                  <option value="ROBUX SALE">ROBUX SALE</option>
                  <option value="SPONSOR">SPONSOR</option>
                  <option value="OTHER SOURCE">OTHER SOURCE</option>
                </select>
              </div>


              <div id="gcash-purpose-field" class="developer-field hidden">
                <label for="gcash-purpose">Purpose / reason</label>

                <select id="gcash-purpose" name="purpose">
                  <option value="" disabled selected hidden></option>
                  <option value="Dev Payout">DEV PAYOUT</option>
                  <option value="Event">EVENT</option>
                  <option value="Giveaway">GIVEAWAY</option>
                  <option value="Other">OTHER</option>
                </select>
              </div>


              <div id="gcash-reason-detail-field" class="developer-field hidden">
                <label
                  id="gcash-reason-detail-label"
                  for="gcash-reason-detail"
                >
                  Details (max 220 characters)
                </label>

                <input
                  id="gcash-reason-detail"
                  name="detail"
                  maxlength="220"
                  placeholder="Enter the details"
                >
              </div>


              <button
                class="button button-dark review-gcash"
                type="submit"
              >
                Review transaction
              </button>

            </div>

          </form>


          <section
            id="gcash-review"
            class="transaction-review hidden"
            aria-live="polite"
          >

            <div class="eyebrow">REVIEW BEFORE SUBMITTING</div>
            <h3>Confirm transaction details</h3>

            <div id="gcash-review-summary"></div>

            <div class="review-actions">
              <button
                id="gcash-review-edit"
                class="button button-outline"
                type="button"
              >
                Edit details
              </button>

              <button
                id="gcash-review-submit"
                class="button button-primary"
                type="button"
              >
                Confirm &amp; record
              </button>
            </div>

          </section>

        </div>

      ` : `

        <div class="robux-dashboard-summary">

          <section class="robux-balance">
            <span>Current Robux balance</span>
            <strong>${money("ROBUX", data.current_balance)}</strong>
          </section>


          <section class="robux-cashflow">

            <div class="robux-cashflow-item">
              <span>Cash in</span>
              <strong>${money("ROBUX", data.cash_in)}</strong>
            </div>

            <div class="robux-cashflow-item">
              <span>Cash out</span>
              <strong>${money("ROBUX", data.cash_out)}</strong>
            </div>

          </section>


          <section class="robux-developer-summary">

            <div class="robux-developer-heading">
              <h3>Developer payout</h3>

              <div>
                <span>
                  Total Taken · ${Number(data.payout_transactions || 0).toLocaleString()} Transactions
                </span>
                <strong>${money("ROBUX", data.amount_received)}</strong>
              </div>
            </div>


            <div class="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Developer</th>
                    <th class="numeric">Total Robux payout taken</th>
                    <th class="numeric">Transactions</th>
                  </tr>
                </thead>

                <tbody>
                  ${robuxPayoutRows || `
                    <tr>
                      <td class="empty-state" colspan="3">
                        No developers added yet.
                      </td>
                    </tr>
                  `}
                </tbody>
              </table>
            </div>

          </section>

        </div>


        <form
          id="robux-transaction-form"
          class="cash-transaction-form robux-transaction-form"
          data-currency="ROBUX"
        >

          <div class="transaction-form-heading">
            <div class="eyebrow">ROBUX TRANSACTION</div>
            <h3>Record Robux cash in or cash out</h3>
          </div>


          <div class="transaction-form-fields">

            <div>
              <label for="robux-type">Transaction type</label>

              <select id="robux-type" name="type">
                <option value="cash_in">Cash in</option>
                <option value="developer_cash_out">Cash out</option>
              </select>
            </div>


            <div>
              <label for="robux-amount">Amount</label>

              <input
                id="robux-amount"
                name="amount"
                type="number"
                min="1"
                step="1"
                placeholder="Whole Robux amount"
                required
              >
            </div>


            <div id="robux-developer-field">
              <label for="robux-developer">Developer</label>

              <select id="robux-developer" name="developer_id" required>
                <option value="" disabled selected hidden></option>
                ${developerOptions}
              </select>
            </div>


            <div id="robux-cash-in-source-field">
              <label for="robux-cash-in-source">Cash-in source</label>

              <select id="robux-cash-in-source" name="source" required>
                <option value="" disabled selected hidden></option>
                <option value="ROBUX SALE">ROBUX SALE</option>
                <option value="SPONSOR">SPONSOR</option>
                <option value="OTHER SOURCE">OTHER SOURCE</option>
              </select>
            </div>


            <div id="robux-reason-field" class="developer-field hidden">
              <label for="robux-reason">Purpose / reason</label>

              <select id="robux-reason" name="purpose">
                <option value="" disabled selected hidden></option>
                <option value="Dev Payout">Dev Payout</option>
                <option value="Event">Event</option>
                <option value="Giveaway">Giveaway</option>
                <option value="Other">Other</option>
              </select>
            </div>


            <div id="robux-reason-detail-field" class="developer-field hidden">
              <label
                id="robux-reason-detail-label"
                for="robux-reason-detail"
              >
                Details (max 220 characters)
              </label>

              <input
                id="robux-reason-detail"
                name="note"
                maxlength="220"
                placeholder="Enter the details"
              >
            </div>


            <button
              class="button button-dark review-robux"
              type="submit"
            >
              Review transaction
            </button>

          </div>

        </form>


        <section
          id="robux-review"
          class="transaction-review hidden"
          aria-live="polite"
        >

          <div class="eyebrow">REVIEW BEFORE SUBMITTING</div>
          <h3>Confirm transaction details</h3>

          <div id="robux-review-summary"></div>

          <div class="review-actions">
            <button
              id="robux-review-edit"
              class="button button-outline"
              type="button"
            >
              Edit details
            </button>

            <button
              id="robux-review-submit"
              class="button button-primary"
              type="button"
            >
              Confirm &amp; record
            </button>
          </div>

        </section>


        <p class="helper-text">
          Cash-outs are limited by the current Robux balance.
          This app records the transaction; it does not transfer Robux.
        </p>

      `}

    </article>
  `;
}


// ============================================================
// TRANSACTION HISTORY
// ============================================================

function historyAmount(entry) {
  const amount = money(entry.currency, entry.amount);

  if (entry.type === "balance_added") {
    return `+${amount}`;
  }

  if (
    entry.type === "balance_removed" ||
    entry.type === "payment_recorded"
  ) {
    return `−${amount}`;
  }

  return amount;
}


function balanceAdjustmentNote(details) {
  const match = String(details || "").match(
    /^Balance\s+\S+\s+->\s+\S+(?:\.\s*)?(.*)$/
  );

  return match
    ? match[1].trim()
    : String(details || "").trim();
}


function walletCashInDetails(entry) {
  const note = balanceAdjustmentNote(entry.details);

  const match = note.match(
    /^(ROBUX SALE|SPONSOR|OTHER SOURCE)(?:\s*:\s*([\s\S]*))?$/i
  );

  return match
    ? {
        source: match[1].toUpperCase(),
        details: match[2] || "N/A",
      }
    : {
        source: "OTHER SOURCE",
        details: note || "N/A",
      };
}


function walletCashOutDetails(entry) {
  const note = entry.type === "balance_removed"
    ? balanceAdjustmentNote(entry.details)
    : String(entry.details || "").trim();

  const separator = note.indexOf(":");

  let purpose = separator < 0
    ? note
    : note.slice(0, separator).trim();

  const details = separator < 0
    ? ""
    : note.slice(separator + 1).trim();

  if (purpose.toLowerCase() === "payout") {
    purpose = "DEV PAYOUT";
  }

  if (!["DEV PAYOUT", "EVENT", "GIVEAWAY", "OTHER"].includes(purpose.toUpperCase())) {
    return {
      purpose: "OTHER",
      details: note || "N/A",
    };
  }

  return {
    purpose: purpose.toUpperCase(),
    details: details || "N/A",
  };
}


function renderHistory() {
  const financialEvents = new Set([
    "balance_added",
    "balance_removed",
    "payment_recorded",
  ]);

  const entries = snapshot.history.filter((entry) => (
    entry.currency === selectedCurrency &&
    financialEvents.has(entry.type)
  ));


  const cashInRows = entries
    .filter((entry) => entry.type === "balance_added")
    .map((entry) => {
      const { source, details } = walletCashInDetails(entry);

      return `
        <tr>
          <td class="date-cell">
            ${escapeHtml(new Date(entry.created_at).toLocaleString())}
          </td>
          <td>Cash In</td>
          <td class="numeric">${historyAmount(entry)}</td>
          <td>${escapeHtml(entry.developer || "N/A")}</td>
          <td>${escapeHtml(source)}</td>
          <td>${escapeHtml(details)}</td>
        </tr>
      `;
    })
    .join("");


  const cashOutRows = entries
    .filter((entry) => (
      entry.type === "payment_recorded" ||
      entry.type === "balance_removed"
    ))
    .map((entry) => {
      const { purpose, details } = walletCashOutDetails(entry);

      return `
        <tr>
          <td class="date-cell">
            ${escapeHtml(new Date(entry.created_at).toLocaleString())}
          </td>
          <td>Cash Out</td>
          <td class="numeric">${historyAmount(entry)}</td>
          <td>${escapeHtml(entry.developer || "N/A")}</td>
          <td>${escapeHtml(purpose)}</td>
          <td>${escapeHtml(details)}</td>
        </tr>
      `;
    })
    .join("");


  byId("cash-in-history-body").innerHTML = cashInRows || `
    <tr>
      <td class="empty-state" colspan="6">
        No ${selectedCurrency} cash-ins recorded yet.
      </td>
    </tr>
  `;

  byId("cash-out-history-body").innerHTML = cashOutRows || `
    <tr>
      <td class="empty-state" colspan="6">
        No ${selectedCurrency} cash-outs recorded yet.
      </td>
    </tr>
  `;

  byId("wallet-history-tables").classList.remove("hidden");
}


// ============================================================
// DEVELOPER MANAGEMENT
// ============================================================

function renderDevelopers() {
  const developers = snapshot.PHP.developers;

  const rows = developers.map((developer) => `
    <div class="developer-row">

      <div class="developer-person">

        <span
          class="developer-avatar ${developer.active ? "is-active" : "is-archived"}"
          aria-hidden="true"
        >
          ${escapeHtml(developerInitials(developer.name))}
        </span>

        <div class="developer-details">

          <strong>${escapeHtml(developer.name)}</strong>

          <span class="developer-status ${developer.active ? "is-active" : "is-archived"}">
            <span class="developer-status-dot" aria-hidden="true"></span>
            ${developer.active ? "Active developer" : "Archived"}
          </span>

        </div>

      </div>

      ${developer.active ? `
        <button
          class="button button-quiet developer-remove deactivate-developer"
          type="button"
          data-developer="${developer.id}"
          aria-label="Remove ${escapeHtml(developer.name)} from team"
        >
          Remove from team
        </button>
      ` : ""}

    </div>
  `).join("");

  byId("developer-list").innerHTML = rows ||
    '<p class="muted developer-empty-state">No developers added yet.</p>';
}


// ============================================================
// DATA REFRESH
// ============================================================

async function refresh() {
  snapshot = await request("/api/summary");

  renderWalletPicker();
  renderDevelopers();

  if (selectedCurrency) {
    renderSelectedDashboard();
  }
}


function renderWalletPicker() {
  const wallets = [
    {
      code: "ROBUX",
      label: "Robux Management",
      description: "Group funds and withdrawals",
      symbol: "$",
    },
    {
      code: "PHP",
      label: "GCash Management",
      description: "PHP balance and transactions",
      symbol: "₱",
    },
  ];

  byId("wallet-options").innerHTML = wallets.map((wallet) => `
    <button
      class="header-wallet-link open-wallet${selectedCurrency === wallet.code ? " is-current" : ""}"
      type="button"
      data-currency="${wallet.code}"
      aria-label="Open ${escapeHtml(wallet.label)} dashboard"
      ${selectedCurrency === wallet.code ? 'aria-current="page"' : ""}
    >

      <span class="header-wallet-symbol" aria-hidden="true">
        ${wallet.symbol}
      </span>

      <span class="header-wallet-copy">
        <strong>${escapeHtml(wallet.label)}</strong>
        <small>${escapeHtml(wallet.description)}</small>
      </span>

    </button>
  `).join("");
}


function renderSelectedDashboard() {
  const currency = currencies.find(
    (item) => item.code === selectedCurrency
  );

  if (!currency) return;

  pendingGcashTransaction = null;
  pendingRobuxTransaction = null;

  byId("dashboard").classList.toggle(
    "gcash-dashboard",
    currency.code === "PHP"
  );

  byId("dashboard").classList.toggle(
    "robux-dashboard",
    currency.code === "ROBUX"
  );

  byId("currencies").classList.remove("hidden");
  byId("history-panel").classList.add("hidden");
  byId("history-content").classList.add("hidden");

  byId("toggle-history").textContent = "View history";

  byId("toggle-history").setAttribute(
    "aria-expanded",
    "false"
  );

  byId("dashboard-total-value").textContent = money(
    "ROBUX",
    snapshot.ROBUX.current_balance
  );

  byId("dashboard-total-balance").classList.add("hidden");

  byId("wallet-title").textContent =
    currency.code === "PHP"
      ? "GCash dashboard"
      : "Robux dashboard";

  byId("wallet-eyebrow").textContent =
    currency.code === "PHP"
      ? "PHP WALLET"
      : "ROBLOX CURRENCY";

  byId("history-title").textContent =
    currency.code === "PHP"
      ? "GCash transaction history"
      : "Robux transaction history";

  byId("wallet-note").textContent = "";
  byId("wallet-note").classList.add("hidden");

  byId("currencies").classList.add("single-wallet");

  byId("currencies").innerHTML = renderCurrency(currency);

  renderHistory();
}


function showWalletPicker() {
  selectedCurrency = null;

  pendingGcashTransaction = null;
  pendingRobuxTransaction = null;

  byId("dashboard").classList.add("hidden");
  byId("wallet-picker").classList.remove("hidden");

  renderWalletPicker();
  renderDevelopers();
}


function openWallet(currency) {
  if (!currencies.some((item) => item.code === currency)) {
    return;
  }

  selectedCurrency = currency;

  renderWalletPicker();

  byId("wallet-picker").classList.add("hidden");
  byId("dashboard").classList.remove("hidden");

  renderSelectedDashboard();
}


// ============================================================
// LOGIN AND HEADER EVENTS
// ============================================================

byId("login-form").addEventListener("submit", async (event) => {
  event.preventDefault();

  password = byId("admin-password").value;

  byId("login-error").textContent = "";

  try {
    await refresh();

    sessionStorage.setItem("devfund-password", password);

    byId("login").classList.add("hidden");

    showWalletPicker();
    setAuthenticatedHeader(true);

  } catch (error) {
    password = "";
    byId("login-error").textContent = error.message;
  }
});


byId("logout").addEventListener("click", lock);


byId("admin-menu-toggle").addEventListener("click", () => {
  const isOpen = !byId("admin-dropdown").classList.contains("hidden");

  byId("admin-dropdown").classList.toggle("hidden", isOpen);

  byId("admin-menu-toggle").setAttribute(
    "aria-expanded",
    String(!isOpen)
  );
});


document.addEventListener("click", (event) => {
  if (!event.target.closest(".admin-menu")) {
    closeAdminMenu();
  }
});


document.addEventListener("keydown", (event) => {
  if (
    event.key === "Escape" &&
    !byId("admin-dropdown").classList.contains("hidden")
  ) {
    closeAdminMenu(true);
  }
});


byId("wallet-options").addEventListener("click", (event) => {
  const button = event.target.closest(".open-wallet");

  if (button) {
    openWallet(button.dataset.currency);
  }
});


byId("back-to-wallets").addEventListener("click", showWalletPicker);


// ============================================================
// ADD DEVELOPER
// ============================================================

byId("developer-form").addEventListener("submit", async (event) => {
  event.preventDefault();

  try {
    await request("/api/developers", {
      method: "POST",
      body: JSON.stringify({
        name: byId("developer-name").value,
      }),
    });

    byId("developer-name").value = "";

    await refresh();

    showNotice("Developer added.");

  } catch (error) {
    showNotice(error.message, true);
  }
});


// ============================================================
// TRANSACTION FORM REVIEW
// ============================================================

byId("currencies").addEventListener("submit", async (event) => {

  // ----------------------------------------------------------
  // ROBUX TRANSACTION REVIEW
  // ----------------------------------------------------------

  const robuxForm = event.target.closest(".robux-transaction-form");

  if (robuxForm) {
    event.preventDefault();

    const values = new FormData(robuxForm);

    const type = values.get("type");
    const developerId = values.get("developer_id");

    if (!developerId) {
      showNotice(
        "Select a developer for this Robux transaction.",
        true
      );
      return;
    }

    const source = String(values.get("source") || "").trim();
    const purpose = String(values.get("purpose") || "").trim();
    const detail = String(values.get("note") || "").trim();

    const needsCashInDetail = [
      "ROBUX SALE",
      "SPONSOR",
      "OTHER SOURCE",
    ].includes(source);

    const needsCashOutDetail = [
      "Event",
      "Other",
    ].includes(purpose);


    if (type === "cash_in" && !source) {
      showNotice("Select a Robux cash-in source.", true);
      return;
    }

    if (type === "developer_cash_out" && !purpose) {
      showNotice(
        "Select a purpose for this Robux cash out.",
        true
      );
      return;
    }

    if (
      (
        type === "cash_in" && needsCashInDetail
      ) ||
      (
        type === "developer_cash_out" && needsCashOutDetail
      )
    ) {
      if (!detail) {
        showNotice(
          type === "cash_in"
            ? "Enter the source details."
            : `Enter details for ${purpose}.`,
          true
        );
        return;
      }
    }


    const developer = snapshot.ROBUX.developers.find(
      (item) => item.id === Number(developerId)
    );

    if (!developer || !developer.active) {
      showNotice(
        "Choose an active developer for this Robux transaction.",
        true
      );
      return;
    }


    const amount = Number(values.get("amount"));

    if (!Number.isFinite(amount) || amount <= 0 || !Number.isInteger(amount)) {
      showNotice("Enter a valid whole Robux amount.", true);
      return;
    }

    if (
      type === "developer_cash_out" &&
      amount > Number(snapshot.ROBUX.current_balance)
    ) {
      showNotice(
        "Cash out exceeds the current Robux balance.",
        true
      );
      return;
    }


    const transactionNote = type === "cash_in"
      ? `${source}: ${detail}`.trim()
      : (detail ? `${purpose}: ${detail}` : purpose).trim();

    if (type === "cash_in" && !transactionNote) {
      showNotice(
        "Enter the source for this Robux cash in.",
        true
      );
      return;
    }

    pendingRobuxTransaction = {
      type,
      developerId: developer.id,
      developerName: developer.name,
      amount: values.get("amount"),
      note: transactionNote,
      purpose: type === "developer_cash_out" ? purpose : null,
    };


    const isCashIn = type === "cash_in";

    const newBalance = Number(snapshot.ROBUX.current_balance) +
      (
        isCashIn
          ? amount
          : -amount
      );


    const summary = [
      `
        <div class="review-line">
          <span>Transaction</span>
          <strong>${isCashIn ? "Cash in" : "Cash out"}</strong>
        </div>
      `,

      `
        <div class="review-line">
          <span>Amount</span>
          <strong>${money("ROBUX", amount)}</strong>
        </div>
      `,

      `
        <div class="review-line">
          <span>Developer</span>
          <strong>${escapeHtml(pendingRobuxTransaction.developerName)}</strong>
        </div>
      `,

      `
        <div class="review-line">
          <span>${isCashIn ? "Cash-in source" : "Purpose / reason"}</span>
          <strong>${escapeHtml(pendingRobuxTransaction.note)}</strong>
        </div>
      `,

      `
        <div class="review-line">
          <span>Balance after recording</span>
          <strong>${money("ROBUX", newBalance)}</strong>
        </div>
      `,
    ].join("");


    byId("robux-review-summary").innerHTML = summary;

    byId("robux-review").classList.remove("hidden");

    robuxForm.classList.add("hidden");

    return;
  }


  // ----------------------------------------------------------
  // GCASH TRANSACTION REVIEW
  // ----------------------------------------------------------

  const transactionForm = event.target.closest(".gcash-transaction-form");

  if (transactionForm) {
    event.preventDefault();

    const values = new FormData(transactionForm);

    const type = values.get("type");
    const developerId = values.get("developer_id");

    const source = String(values.get("source") || "").trim();

    if (!developerId) {
      showNotice("Select a developer.", true);
      return;
    }

    if (type === "cash_in" && !source) {
      showNotice("Select a cash-in source.", true);
      return;
    }


    const purpose = String(values.get("purpose") || "").trim();
    const detail = String(values.get("detail") || "").trim();


    if (type === "developer_cash_out" && !purpose) {
      showNotice(
        "Select a purpose for this cash out.",
        true
      );
      return;
    }


    const needsCashInDetail =
      type === "cash_in" &&
      [
        "ROBUX SALE",
        "SPONSOR",
        "OTHER SOURCE",
      ].includes(source);

    const needsCashOutDetail =
      type === "developer_cash_out" &&
      [
        "Event",
        "Other",
      ].includes(purpose);


    if (needsCashInDetail || needsCashOutDetail) {
      if (!detail) {
        showNotice(
          type === "cash_in"
            ? "Enter the source details."
            : `Enter details for ${purpose}.`,
          true
        );
        return;
      }
    }


    const developer = snapshot.PHP.developers.find(
      (item) => item.id === Number(developerId)
    );

    if (!developer || !developer.active) {
      showNotice(
        "Choose an active developer for this cash transaction.",
        true
      );
      return;
    }


    const amount = Number(values.get("amount"));

    if (!Number.isFinite(amount) || amount <= 0) {
      showNotice("Enter a valid GCash amount.", true);
      return;
    }


    const note = type === "cash_in"
      ? `${source}${needsCashInDetail ? `: ${detail}` : ""}`
      : (detail ? `${purpose}: ${detail}` : purpose);


    pendingGcashTransaction = {
      type,
      developerId: developer.id,
      developerName: developer.name,
      amount: values.get("amount"),
      note,
      purpose,
    };


    const isCashIn = type === "cash_in";

    const signedAmount = isCashIn
      ? amount
      : -amount;

    const newBalance = Number(snapshot.PHP.current_balance) + signedAmount;


    const summary = [
      `
        <div class="review-line">
          <span>Transaction</span>
          <strong>${isCashIn ? "Cash in" : "Cash out"}</strong>
        </div>
      `,

      `
        <div class="review-line">
          <span>Amount</span>
          <strong>${money("PHP", amount)}</strong>
        </div>
      `,

      `
        <div class="review-line">
          <span>Developer</span>
          <strong>${escapeHtml(pendingGcashTransaction.developerName)}</strong>
        </div>
      `,

      `
        <div class="review-line">
          <span>${isCashIn ? "Cash-in source" : "Purpose / reason"}</span>
          <strong>${escapeHtml(pendingGcashTransaction.note)}</strong>
        </div>
      `,

      `
        <div class="review-line">
          <span>Balance after recording</span>
          <strong>${money("PHP", newBalance)}</strong>
        </div>
      `,
    ].join("");


    byId("gcash-review-summary").innerHTML = summary;

    byId("gcash-review").classList.remove("hidden");

    transactionForm.classList.add("hidden");

    return;
  }

});


// ============================================================
// CONFIRM TRANSACTIONS AND OTHER DASHBOARD ACTIONS
// ============================================================

byId("currencies").addEventListener("click", async (event) => {
  const button = event.target.closest("button");

  if (!button) return;

  try {

    // --------------------------------------------------------
    // EDIT ROBUX TRANSACTION
    // --------------------------------------------------------

    if (button.id === "robux-review-edit") {
      pendingRobuxTransaction = null;

      byId("robux-review").classList.add("hidden");
      byId("robux-transaction-form").classList.remove("hidden");

    }


    // --------------------------------------------------------
    // CONFIRM ROBUX TRANSACTION
    // --------------------------------------------------------

    else if (
      button.id === "robux-review-submit" &&
      pendingRobuxTransaction
    ) {
      button.disabled = true;

      const transaction = pendingRobuxTransaction;

      if (transaction.type === "cash_in") {
        const note = String(transaction.note || "").trim();

        if (!note) {
          button.disabled = false;
          showNotice(
            "Enter the source for this Robux cash in.",
            true
          );
          return;
        }

        await request("/api/funds/adjust", {
          method: "POST",

          body: JSON.stringify({
            currency: "ROBUX",
            direction: "add",
            amount: transaction.amount,
            developer_id: transaction.developerId,
            note,
          }),
        });

      } else {

        await request("/api/payments", {
          method: "POST",

          body: JSON.stringify({
            currency: "ROBUX",
            developer_id: transaction.developerId,
            amount: transaction.amount,
            note: transaction.note,
            category: transaction.purpose,
          }),
        });

      }


      pendingRobuxTransaction = null;

      await refresh();

      showNotice(
        transaction.type === "cash_in"
          ? "Robux cash in recorded."
          : transaction.purpose === "Dev Payout"
            ? "Developer Robux payout recorded."
            : `Robux ${transaction.purpose} cash out recorded.`
      );

    }


    // --------------------------------------------------------
    // EDIT GCASH TRANSACTION
    // --------------------------------------------------------

    else if (button.id === "gcash-review-edit") {
      pendingGcashTransaction = null;

      byId("gcash-review").classList.add("hidden");
      byId("gcash-transaction-form").classList.remove("hidden");

    }


    // --------------------------------------------------------
    // CONFIRM GCASH TRANSACTION
    // --------------------------------------------------------

    else if (
      button.id === "gcash-review-submit" &&
      pendingGcashTransaction
    ) {
      button.disabled = true;

      const transaction = pendingGcashTransaction;


      // GCash cash-in
      if (transaction.type === "cash_in") {

        await request("/api/funds/adjust", {
          method: "POST",

          body: JSON.stringify({
            currency: "PHP",
            direction: "add",
            amount: transaction.amount,
            note: transaction.note,
            developer_id: transaction.developerId,
          }),
        });

      }


      // GCash cash-out
      else {

        await request("/api/payments", {
          method: "POST",

          body: JSON.stringify({
            currency: "PHP",
            developer_id: transaction.developerId,
            amount: transaction.amount,
            note: transaction.note,

            // Only Dev Payout contributes to developer received totals.
            // Every category still reduces the global GCash balance.
            category: transaction.purpose,
          }),
        });

      }


      const notice = transaction.type === "cash_in"
        ? "Cash in recorded."
        : transaction.purpose === "Dev Payout"
          ? "Developer payout recorded."
          : `${transaction.purpose} cash out recorded.`;


      pendingGcashTransaction = null;

      await refresh();

      showNotice(notice);

    }


    // --------------------------------------------------------
    // EQUAL DISTRIBUTION
    // --------------------------------------------------------

    else if (button.classList.contains("equal-distribution")) {

      await request("/api/distributions/equal", {
        method: "POST",

        body: JSON.stringify({
          currency: button.dataset.currency,
        }),
      });

      await refresh();

      showNotice("Equal value distribution saved.");

    }


    // --------------------------------------------------------
    // CUSTOM DISTRIBUTION
    // --------------------------------------------------------

    else if (button.classList.contains("custom-distribution")) {

      const inputs = [
        ...byId("currencies").querySelectorAll(
          `.custom-allocation[data-currency="${button.dataset.currency}"]`
        ),
      ];

      await request("/api/distributions/custom", {
        method: "POST",

        body: JSON.stringify({
          currency: button.dataset.currency,

          allocations: inputs.map((input) => ({
            developer_id: Number(input.dataset.developer),
            amount: input.value,
          })),
        }),
      });

      await refresh();

      showNotice("Custom allocations saved.");

    }

  } catch (error) {

    showNotice(error.message, true);

    if (
      button.id === "gcash-review-submit" ||
      button.id === "robux-review-submit"
    ) {
      button.disabled = false;
    }

  }
});


// ============================================================
// GCASH FORM FIELD CONTROLS
// ============================================================

function updateGcashDetailField() {
  const isCashIn = byId("gcash-type").value === "cash_in";

  const source = byId("gcash-cash-in-source").value;
  const purpose = byId("gcash-purpose").value;

  const showDetail = isCashIn
    ? [
        "ROBUX SALE",
        "SPONSOR",
        "OTHER SOURCE",
      ].includes(source)
    : Boolean(purpose);

  const needsDetail = isCashIn || [
    "Event",
    "Other",
  ].includes(purpose);


  const detailField = byId("gcash-reason-detail-field");
  const detailInput = byId("gcash-reason-detail");
  const detailLabel = byId("gcash-reason-detail-label");


  if (isCashIn && source === "ROBUX SALE") {

    detailLabel.textContent = "Buyer username (max 220 characters)";
    detailInput.placeholder = "Enter the buyer's username";

  } else if (isCashIn && source === "SPONSOR") {

    detailLabel.textContent = "Sponsor name (max 220 characters)";
    detailInput.placeholder = "Enter the sponsor's name";

  } else if (isCashIn && source === "OTHER SOURCE") {

    detailLabel.textContent = "Source details (max 220 characters)";
    detailInput.placeholder = "Describe the source or deposit";

  } else if (!isCashIn && purpose === "Dev Payout") {

    detailLabel.textContent = "Dev Payout details (optional, max 220 characters)";
    detailInput.placeholder = "Enter an optional payout reference or note";

  } else if (!isCashIn && purpose === "Giveaway") {

    detailLabel.textContent = "Giveaway details (optional, max 220 characters)";
    detailInput.placeholder = "Enter recipient username and giveaway name or reason";

  } else if (!isCashIn) {

    detailLabel.textContent = `${purpose || "Purpose"} details (max 220 characters)`;
    detailInput.placeholder = "Enter the purpose details";

  }


  detailField.classList.toggle("hidden", !showDetail);

  detailInput.required = needsDetail;

  if (!needsDetail) {
    detailInput.value = "";
  }
}


// ============================================================
// ROBUX FORM FIELD CONTROLS
// ============================================================

function updateRobuxDetailField() {
  const isCashIn = byId("robux-type").value === "cash_in";

  const source = byId("robux-cash-in-source").value;
  const purpose = byId("robux-reason").value;

  const showDetail = isCashIn
    ? [
        "ROBUX SALE",
        "SPONSOR",
        "OTHER SOURCE",
      ].includes(source)
    : Boolean(purpose);

  const needsDetail = isCashIn || [
    "Event",
    "Other",
  ].includes(purpose);


  const detailField = byId("robux-reason-detail-field");
  const detailInput = byId("robux-reason-detail");
  const detailLabel = byId("robux-reason-detail-label");


  detailInput.maxLength = 220;


  if (isCashIn && source === "ROBUX SALE") {

    detailLabel.textContent = "Buyer username (max 220 characters)";
    detailInput.placeholder = "Enter the buyer's username";

  } else if (isCashIn && source === "SPONSOR") {

    detailLabel.textContent = "Sponsor name (max 220 characters)";
    detailInput.placeholder = "Enter the sponsor's name";

  } else if (isCashIn && source === "OTHER SOURCE") {

    detailLabel.textContent = "Source details (max 220 characters)";
    detailInput.placeholder = "Describe the source or deposit";

  } else if (!isCashIn && purpose === "Dev Payout") {

    detailLabel.textContent = "Dev Payout details (optional, max 220 characters)";
    detailInput.placeholder = "Enter an optional payout reference or note";

  } else if (!isCashIn && purpose === "Giveaway") {

    detailLabel.textContent = "Giveaway details (optional, max 220 characters)";
    detailInput.placeholder = "Enter recipient username and giveaway name or reason";

  } else {

    detailLabel.textContent =
      `${purpose || "Purpose"} details (max 220 characters)`;

    detailInput.placeholder = "Enter the purpose details";

  }


  detailField.classList.toggle("hidden", !showDetail);

  detailInput.required = needsDetail;

  if (!needsDetail) {
    detailInput.value = "";
  }
}


// ============================================================
// FORM CHANGE EVENTS
// ============================================================

byId("currencies").addEventListener("change", (event) => {

  // ROBUX transaction type
  if (event.target.id === "robux-type") {

    const isDeveloperCashOut =
      event.target.value === "developer_cash_out";

    const reasonField = byId("robux-reason-field");
    const sourceField = byId("robux-cash-in-source-field");

    reasonField.classList.toggle("hidden", !isDeveloperCashOut);
    sourceField.classList.toggle("hidden", isDeveloperCashOut);

    byId("robux-reason").required = isDeveloperCashOut;
    byId("robux-cash-in-source").required = !isDeveloperCashOut;

    byId("robux-reason-detail").value = "";

    updateRobuxDetailField();

    return;
  }


  // ROBUX purpose or source
  if (
    event.target.id === "robux-reason" ||
    event.target.id === "robux-cash-in-source"
  ) {

    byId("robux-reason-detail").value = "";

    updateRobuxDetailField();

    return;
  }


  // GCASH transaction type
  if (event.target.id === "gcash-type") {

    const isCashOut =
      event.target.value === "developer_cash_out";

    const purposeField = byId("gcash-purpose-field");
    const purposeSelect = byId("gcash-purpose");

    const sourceField = byId("gcash-cash-in-source-field");
    const sourceSelect = byId("gcash-cash-in-source");


    purposeField.classList.toggle("hidden", !isCashOut);
    sourceField.classList.toggle("hidden", isCashOut);

    byId("gcash-reason-detail").value = "";

    purposeSelect.required = isCashOut;
    sourceSelect.required = !isCashOut;

    updateGcashDetailField();

    return;
  }


  // GCASH purpose or source
  if (
    event.target.id === "gcash-purpose" ||
    event.target.id === "gcash-cash-in-source"
  ) {

    byId("gcash-reason-detail").value = "";

    updateGcashDetailField();

  }

});


// ============================================================
// TRANSACTION HISTORY TOGGLE
// ============================================================

byId("toggle-history").addEventListener("click", () => {
  const content = byId("history-content");

  const isShowing =
    content.classList.toggle("hidden") === false;

  byId("currencies").classList.toggle("hidden", isShowing);

  byId("history-panel").classList.toggle("hidden", !isShowing);

  byId("toggle-history").textContent =
    isShowing ? "Hide history" : "View history";

  byId("toggle-history").setAttribute(
    "aria-expanded",
    String(isShowing)
  );
});


// ============================================================
// DEACTIVATE DEVELOPER
// ============================================================

byId("developer-list").addEventListener("click", async (event) => {
  const button = event.target.closest(".deactivate-developer");

  if (!button) return;

  const developer = snapshot.PHP.developers.find(
    (item) => item.id === Number(button.dataset.developer)
  );

  if (!developer) {
    showNotice("Developer not found.", true);
    return;
  }

  const confirmMessage =
    `Remove ${developer.name} from the active team? ` +
    "This archives the developer and preserves their allocations and payment history.";

  if (!window.confirm(confirmMessage)) {
    return;
  }

  try {

    await request(
      `/api/developers/${button.dataset.developer}/deactivate`,
      {
        method: "POST",
        body: JSON.stringify({}),
      }
    );

    await refresh();

    showNotice(
      "Developer archived; allocations and history were retained."
    );

  } catch (error) {

    showNotice(error.message, true);

  }
});


// ============================================================
// RESTORE EXISTING SESSION
// ============================================================

if (password) {

  refresh()
    .then(() => {

      byId("login").classList.add("hidden");

      showWalletPicker();

      setAuthenticatedHeader(true);

    })
    .catch((error) => {

      byId("login-error").textContent = error.message;

      lock();

    });

}
