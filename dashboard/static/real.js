// Real-money panel. Every check is also done on the server; this file only shows and sends.
(() => {
  let info = null, limitsDirty = false;
  const lim = [["rlLoss", "max_daily_loss"], ["rlQty", "max_contracts_per_trade"], ["rlOpen", "max_open_positions"],
               ["rlRisk", "max_risk_per_trade"], ["rlDt", "max_day_trades_5d"]];

  function acctHtml(a) {
    if (!a) return "";
    return `Account ${esc(a.id)} · ${esc(a.status)} · value ${money(a.equity)} · buying power ${money(a.buying_power)}<br>
      Options level ${a.options_level}${a.options_level < 3 ? " (credit spreads need level 3)" : ""} · day trades in 5 days: ${a.daytrade_count}${a.pattern_day_trader ? " · flagged pattern day trader" : ""}${a.trading_blocked ? " · <b class='neg'>TRADING BLOCKED</b>" : ""}`;
  }

  async function load() {
    info = await api("/api/real");
    $("realBroker").innerHTML = info.brokers.map((b) => `<option value="${b.name}" ${b.name === info.broker ? "selected" : ""}>${esc(b.label)}</option>`).join("");
    $("realPhrase").textContent = info.confirm_phrase;
    $("realCeil").textContent = `never above ${info.ceilings.max_contracts_per_trade} contracts, ${info.ceilings.max_open_positions} open trades, ${money(info.ceilings.max_daily_loss)}/day`;
    const st = await api("/api/settings");
    $("realKey").placeholder = st.real_api_key || "paste LIVE key";
    $("realSecret").placeholder = st.real_secret_key || "paste LIVE secret";
    if (!limitsDirty) {
      const L = (info.guard && info.guard.limits) || info.limits;
      for (const [id, k] of lim) $(id).value = L[k];
      $("realBots").innerHTML = info.bots.map((b) => `<label class="sw"><input type="checkbox" data-realbot="${b.id}" ${L.bots.includes(b.id) ? "checked" : ""}><span></span> ${esc(b.name)}</label>`).join("");
    }
    paint();
  }

  function paint(s) {
    if (!info) return;
    const g = (s && s.real_money) || info.guard;
    const active = !!g;
    const el = $("realState");
    el.className = "realstate" + (active ? (g.armed ? " on" : " wait") : "");
    el.textContent = !active ? "off · paper trading" : g.armed ? "ON · trading real money" : g.halted ? "stopped for today" : "waiting for today's confirm";
    $("realStart").textContent = active ? "Change limits (restarts)" : "Start real-money trading";
    $("realArm").hidden = !active || g.armed || !!g.halted;
    $("realStop").hidden = !active;
    const box = $("realLive");
    box.hidden = !active;
    if (active) {
      const L = g.limits;
      box.innerHTML = `<b>${esc(g.broker)}</b> · ${acctHtml(g.account)}
        ${g.account_error ? `<div class="neg">Can't read the account: ${esc(g.account_error)}</div>` : ""}
        ${g.halted ? `<div class="neg"><b>${esc(g.halted)}</b></div>` : ""}
        ${g.mismatch && g.mismatch.length ? `<div class="neg">Broker positions don't match the app's:<ul>${g.mismatch.map((m) => `<li>${esc(m)}</li>`).join("")}</ul></div>` : ""}
        <div class="muted">Limits now: lose at most ${money(L.max_daily_loss)} a day · ${L.max_contracts_per_trade} contract(s) a trade · ${L.max_open_positions} open trade(s) · ${money(L.max_risk_per_trade)} at risk a trade · ${L.max_day_trades_5d || "no"} day-trade limit · bots: ${esc(L.bots.join(", "))}</div>`;
    }
  }

  window.renderReal = (s) => paint(s);

  document.addEventListener("change", (e) => {
    if (lim.some(([id]) => id === e.target.id) || e.target.dataset.realbot) limitsDirty = true;
  });

  const go = async (fn) => { try { await fn(); } catch (err) { toast(err.message); } };

  $("realSaveKeys").addEventListener("click", () => go(async () => {
    await api("/api/settings", { real_broker: $("realBroker").value, real_api_key: $("realKey").value, real_secret_key: $("realSecret").value });
    $("realKey").value = ""; $("realSecret").value = "";
    toast("Live keys saved"); await load();
  }));

  $("realCheck").addEventListener("click", () => go(async () => {
    $("realAcct").textContent = "Checking…";
    try { $("realAcct").innerHTML = acctHtml(await api("/api/real/check", { broker: $("realBroker").value })); }
    catch (err) { $("realAcct").innerHTML = `<span class="neg">${esc(err.message)}</span>`; }
  }));

  const confirmBody = () => ({ confirm: $("realConfirm").value, understood: $("realUnderstood").checked });

  $("realStart").addEventListener("click", () => go(async () => {
    const limits = Object.fromEntries(lim.map(([id, k]) => [k, +$(id).value]));
    const bots = [...document.querySelectorAll("[data-realbot]")].filter((x) => x.checked).map((x) => x.dataset.realbot);
    await api("/api/real/start", { ...confirmBody(), broker: $("realBroker").value, limits, bots });
    toast("Real-money trading confirmed. Restarting…");
    setTimeout(() => location.reload(), 6000);
  }));

  $("realArm").addEventListener("click", () => go(async () => {
    await api("/api/real/arm", confirmBody());
    $("realConfirm").value = ""; toast("Confirmed for today"); await load();
  }));

  $("realStop").addEventListener("click", () => go(async () => {
    await api("/api/real/stop", {});
    toast("Back to paper. Restarting…");
    setTimeout(() => location.reload(), 6000);
  }));

  load().catch(() => {});
})();
