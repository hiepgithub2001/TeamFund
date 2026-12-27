// Team Fund pay page: pick whose fee to pay, get a VietQR, wait for SePay to confirm.
// No framework and no build step. Every name goes in through textContent, never innerHTML.
"use strict";

const T = {
  vi: {
    title: "Đóng quỹ đội", month: "Tháng {p}", owing: "Chưa đóng", people: "{n} người", total: "Tổng còn nợ",
    search: "Tìm tên…", pick: "Chọn người bạn đóng cho (thường là chính bạn).", selected: "Đã chọn {n}",
    pay: "Tạo mã QR", allPaid: "Cả đội đã đóng đủ 🎉", allPaidSub: "Không còn ai nợ quỹ.",
    noBank: "Đội chưa cài tài khoản ngân hàng. Nhờ quản lý đội gửi /setbank trong bot Telegram.",
    donate: "💝 Ủng hộ quỹ", donateTitle: "Ủng hộ quỹ đội",
    donateSub: "Đá giao lưu, đi xem, hay chỉ muốn góp cho đội? Số tiền tuỳ bạn, bội số của 1.000đ.",
    donateAmount: "Số tiền (đ)", donateName: "Tên bạn (không bắt buộc)", donateReason: "Lý do (không bắt buộc)", reason: "Lý do", donateReasonHint: "Ví dụ: đá giao lưu 20/11", donateBad: "Số tiền phải là bội số của 1.000đ, từ 1.000đ đến 50.000.000đ.",
    donateFrom: "Ủng hộ: {n}", donor: "Người ủng hộ", donatedSub: "Cảm ơn {m} đã ủng hộ quỹ đội!",
    for: "Đóng cho", amount: "Số tiền", bank: "Ngân hàng", account: "Số tài khoản", holder: "Chủ tài khoản",
    content: "Nội dung chuyển khoản", copy: "Chép", copied: "Đã chép",
    scan: "Quét mã QR bằng app ngân hàng. Giữ nguyên số tiền và nội dung chuyển khoản.",
    waiting: "Đang chờ xác nhận… thường trong vòng 5 phút", validUntil: "Mã hiệu lực đến {t}",
    back: "Quay lại", other: "Đóng cho người khác", paidTitle: "Đã nhận {a}", paidSub: "Cảm ơn! Đã ghi nhận cho {m}.",
    expired: "Mã QR này đã hết hạn. Tạo mã mới để đóng.", notFound: "Link không đúng hoặc đã được đổi. Hỏi quản lý đội link mới.",
    error: "Có lỗi xảy ra. Vui lòng thử lại.", offline: "Không có mạng. Kiểm tra kết nối rồi thử lại.",
    slow: "Thao tác quá nhanh. Đợi một chút rồi thử lại.", nothing: "Những người này không còn khoản nào phải đóng.",
    install: "Cài vào màn hình chính", iosInstall: "iPhone: bấm Chia sẻ → Thêm vào MH chính để cài.",
    guide: "Hướng dẫn", guideTitle: "Cách dùng trang này", close: "Đóng lại",
    g1: "Đóng quỹ: chọn tên (của mình hoặc đóng hộ) → Tạo mã QR.",
    g2: "Quét QR bằng app ngân hàng, giữ nguyên số tiền và nội dung. Tự xác nhận trong vài phút.",
    g3: "Quỹ: thu chi, số dư · Thành viên: ai còn nợ · Lịch đá · Danh bạ (bấm số để gọi) · Nội quy.",
    g4: "Thêm trang vào màn hình chính để mở như app.", gBot: "Dùng Telegram: mở bot {b}, bấm Start.",
    monthly: "Quỹ tháng {p}", retry: "Thử lại", telegram: "Dùng Telegram? Mở bot",
    tabPay: "Đóng quỹ", tabFund: "Quỹ", tabMembers: "Thành viên", owingPeople: "Còn nợ",
    tapMonth: "Bấm vào một tháng để xem mọi giao dịch của tháng đó.",
    noTx: "Tháng này không có giao dịch.",
    paidOf: "Đã đóng {a}/{b}", due: "hạn {d}", lateRule: "phạt trễ {f}/ngày", late: "Phạt trễ {n} ngày (quỹ {p})", feeIs: "Mức quỹ: {f}", feeN: "{f} × {n} người", feeCycle: "Quỹ {c} {p}",
    c1: "tháng", c3: "quý", c6: "6 tháng", c12: "năm", otherFrom: "{n}",
    paidList: "Đã đóng", unpaidList: "Chưa đóng", nobodyPaid: "Chưa ai đóng tháng này.", nobodyOwes: "Không ai còn nợ.",
    income: "Tổng thu", expense: "Tổng chi", balance: "Số dư", byMonth: "Theo tháng", in: "Thu", out: "Chi",
    history: "Giao dịch gần đây", noHistory: "Chưa có giao dịch.", feeFrom: "Đóng quỹ: {n}", cashFrom: "Tiền mặt: {n}",
    unassigned: "Chuyển khoản chưa gán", owes: "Còn nợ {a}", allClear: "Đã đóng đủ", paused: "Tạm nghỉ",
    shirt: "Áo số {n}", noMembers: "Đội chưa có thành viên.", readOnly: "Chỉ xem. Quản lý đội trong bot Telegram.",
    tabMatches: "Lịch đá", upcoming: "Trận sắp tới", noMatches: "Chưa có trận nào.", noOpp: "Chưa có đối",
    cancelled: "Huỷ", wd: ["T2", "T3", "T4", "T5", "T6", "T7", "CN"],
    tabContacts: "Danh bạ", contacts: "Đội bạn", noContacts: "Chưa có đội nào trong danh bạ.",
    history: "Đã đá {p} · huỷ {c}", lastMatch: "gần nhất {d}", nextMatch: "sắp tới {d}", call: "Gọi",
    lateCharge: "Phạt trễ {n} ngày ({x})",
    tabRules: "Nội quy", rules: "Nội quy của đội", rulesUpdated: "Cập nhật {d}",
    tabDuties: "Phân công", dutyTable: "Lịch phân công", dDay: "Ngày", dJob: "Việc", dWho: "Người làm",
    dOrder: "Thứ tự", dSwapped: "đổi lượt", dNow: "đang làm", dOff: "nghỉ", noDuties: "Chưa có phân công.",
    wdl: ["Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6", "Thứ 7", "Chủ nhật"],
    eWeekly: "{wd} hằng tuần", eBiweekly: "{wd}, 2 tuần một lần", eMonth: "{wd} {nth} hằng tháng", eMday: "Ngày {d} hằng tháng",
    nth: "tuần {n}", nthLast: "tuần cuối", eOngoing: "Lâu dài", dSince: "từ {d}", dNobody: "Chưa ai giữ",
  },
  en: {
    title: "Team fund", month: "Month {p}", owing: "Still to pay", people: "{n} people", total: "Total owed",
    search: "Search names…", pick: "Choose who you're paying for (usually yourself).", selected: "{n} selected",
    pay: "Get QR code", allPaid: "Everyone has paid 🎉", allPaidSub: "Nobody owes the fund.",
    noBank: "The team's bank account isn't set yet. Ask a manager to send /setbank in the Telegram bot.",
    donate: "💝 Donate", donateTitle: "Give to the team fund",
    donateSub: "Joined a game, came to watch, or just want to chip in? Any amount, in multiples of 1,000đ.",
    donateAmount: "Amount (đ)", donateName: "Your name (optional)", donateReason: "Reason (optional)", reason: "Reason", donateReasonHint: "e.g. friendly match 20/11", donateBad: "The amount must be a multiple of 1,000đ, from 1,000đ to 50,000,000đ.",
    donateFrom: "Donation: {n}", donor: "From", donatedSub: "Thank you {m} for supporting the team!",
    for: "Paying for", amount: "Amount", bank: "Bank", account: "Account number", holder: "Account holder",
    content: "Transfer content", copy: "Copy", copied: "Copied",
    scan: "Scan the QR code in your banking app. Keep the amount and transfer content exactly as shown.",
    waiting: "Waiting for confirmation… usually within 5 minutes", validUntil: "Code valid until {t}",
    back: "Back", other: "Pay for someone else", paidTitle: "Received {a}", paidSub: "Thank you! Recorded for {m}.",
    expired: "This QR code has expired. Make a new one to pay.", notFound: "This link is wrong or was changed. Ask a team manager for the new link.",
    error: "Something went wrong. Please try again.", offline: "You're offline. Check your connection and try again.",
    slow: "Too many tries. Wait a moment and try again.", nothing: "Those people have nothing left to pay.",
    install: "Add to home screen", iosInstall: "iPhone: tap Share → Add to Home Screen to install.",
    guide: "Guide", guideTitle: "How to use this page", close: "Close",
    g1: "Pay: pick names (yours, or pay for others) → Get QR code.",
    g2: "Scan the QR in your bank app, keep the amount and message as they are. Confirmed in a few minutes.",
    g3: "Fund: income, expenses, balance · Members: who owes · Matches · Contacts (tap a number to call) · Rules.",
    g4: "Add this page to your home screen to open it like an app.", gBot: "On Telegram: open the bot {b}, tap Start.",
    monthly: "Monthly fee {p}", retry: "Try again", telegram: "Use Telegram? Open the bot",
    tabPay: "Pay", tabFund: "Fund", tabMembers: "Members", owingPeople: "Owing",
    tapMonth: "Tap a month to see all its transactions.",
    noTx: "No transactions this month.",
    paidOf: "{a} of {b} paid", due: "due {d}", lateRule: "late fee {f}/day", late: "Late fee, {n} days (fee {p})", feeIs: "Fee: {f}", feeN: "{f} for {n}", feeCycle: "Fee per {c} {p}",
    c1: "month", c3: "quarter", c6: "6 months", c12: "year", otherFrom: "{n}",
    paidList: "Paid", unpaidList: "Not paid yet", nobodyPaid: "Nobody has paid this month yet.", nobodyOwes: "Nobody owes anything.",
    income: "Money in", expense: "Money out", balance: "Balance", byMonth: "By month", in: "In", out: "Out",
    history: "Recent transactions", noHistory: "No transactions yet.", feeFrom: "Fee: {n}", cashFrom: "Cash: {n}",
    unassigned: "Transfer not assigned yet", owes: "Owes {a}", allClear: "All paid", paused: "On break",
    shirt: "Shirt {n}", noMembers: "The team has no members yet.", readOnly: "Read-only. The team is managed in the Telegram bot.",
    tabMatches: "Matches", upcoming: "Upcoming matches", noMatches: "No matches yet.", noOpp: "No opponent yet",
    cancelled: "Cancelled", wd: ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
    tabContacts: "Contacts", contacts: "Opposing teams", noContacts: "No teams in the contacts yet.",
    history: "Played {p} · cancelled {c}", lastMatch: "last {d}", nextMatch: "next {d}", call: "Call",
    lateCharge: "Late fee, {n} days ({x})",
    tabRules: "Rules", rules: "Team rules", rulesUpdated: "Updated {d}",
    tabDuties: "Duties", dutyTable: "Duty roster", dDay: "Date", dJob: "Duty", dWho: "Who",
    dOrder: "Order", dSwapped: "swapped", dNow: "in progress", dOff: "off", noDuties: "No duties yet.",
    wdl: ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
    eWeekly: "Every {wd}", eBiweekly: "{wd}, every 2 weeks", eMonth: "{wd} of {nth}, every month", eMday: "Day {d} of every month",
    nth: "week {n}", nthLast: "the last week", eOngoing: "Long-term", dSince: "since {d}", dNobody: "Nobody holds it",
  },
};

const app = document.getElementById("app");
const store = {  // per-device conveniences only; the page works without them
  get(k) { try { return JSON.parse(localStorage.getItem("tf." + k)); } catch { return null; } },
  set(k, v) { try { v == null ? localStorage.removeItem("tf." + k) : localStorage.setItem("tf." + k, JSON.stringify(v)); } catch { /* private mode */ } },
};
const S = { donating: false, donateAmount: null, data: null, lang: store.get("lang"), tab: ["pay", "fund", "members", "matches", "contacts", "rules", "duties"].includes(store.get("tab")) ? store.get("tab") : "pay", open: null, months: {}, selected: new Set(), query: "", intent: null, timer: null, install: null };

const t = (k, p = {}) => (T[S.lang] || T.vi)[k].replace(/\{(\w+)\}/g, (_, x) => p[x] ?? "");
const money = (n) => Number(n).toLocaleString(S.lang === "en" ? "en-US" : "vi-VN") + "đ";
function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of kids.flat()) if (c != null && c !== false) el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  return el;
}
function show(...nodes) { app.replaceChildren(...nodes.flat().filter((n) => n != null && n !== false)); }
function toTop() { try { window.scrollTo(0, 0); } catch { /* not in every browser engine */ } }

async function api(path, opts = {}) {
  let res;
  try {
    res = await fetch("api/" + path, { headers: { "Content-Type": "application/json" }, cache: "no-store", ...opts });
  } catch { throw new Error("offline"); }
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(res.status === 404 ? "notFound" : res.status === 429 ? "slow" :
                               body.error === "nothing_to_pay" ? "nothing" : body.error === "donation_amount" ? "donateBad" : body.error === "bank_not_set" ? "noBank" : "error");
  return body;
}

function toast(text) {
  let el = document.querySelector(".toast");
  if (!el) { el = h("div", { class: "toast", role: "status" }); document.body.append(el); }
  el.textContent = text; el.classList.add("show");
  clearTimeout(el._t); el._t = setTimeout(() => el.classList.remove("show"), 1400);
}
async function copy(text) {
  try { await navigator.clipboard.writeText(text); }
  catch {
    const ta = h("textarea", { readonly: true, class: "offscreen" }); ta.value = text;
    document.body.append(ta); ta.select(); try { document.execCommand("copy"); } catch { /* ignore */ } ta.remove();
  }
  toast(t("copied"));
}

if (!store.get("guideSeen")) S.guide = true;  // open once on a device's first visit
function guidePanel() {
  const d = S.data;
  const bot = d && d.bot_username
    ? h("a", { href: `https://t.me/${encodeURIComponent(d.bot_username)}`, rel: "noreferrer" }, "@" + d.bot_username) : null;
  const [pre, post] = t("gBot").split("{b}");
  return h("section", { class: "guide", "aria-label": t("guideTitle") },
    h("strong", {}, "📘 " + t("guideTitle")),
    h("ol", {}, ["g1", "g2", "g3", "g4"].map((k) => h("li", {}, t(k)))),
    bot ? h("p", { class: "small" }, pre, bot, post) : null,
    h("button", { class: "btn ghost small", onclick: () => { S.guide = false; store.set("guideSeen", 1); render(); } },
      t("close")));
}
function header() {
  return h("div", {}, topBar(), S.guide ? guidePanel() : null);
}
function topBar() {
  const d = S.data;
  return h("header", { class: "top" },
    h("div", { class: "brand" }, h("img", { class: "avatar", src: "bot.jpg", alt: "", width: 44, height: 44 }),
      h("div", {}, h("h1", {}, d ? d.team : "Team Fund"),
        h("div", { class: "muted small" }, d ? `${t("title")} · ${t("month", { p: d.period_label })}` : t("title")))),
    h("div", { class: "actions" },
      h("button", { class: "pill", "aria-expanded": S.guide ? "true" : "false", onclick: () => {
        S.guide = !S.guide; if (!S.guide) store.set("guideSeen", 1); render();
      } }, "❓ " + t("guide")),
      h("button", { class: "lang", "aria-label": "Language", onclick: () => {
        S.lang = S.lang === "en" ? "vi" : "en"; store.set("lang", S.lang); document.documentElement.lang = S.lang; render();
      } }, S.lang === "en" ? "Tiếng Việt" : "English")));
}
function footer() {
  const d = S.data, ios = /iphone|ipad|ipod/i.test(navigator.userAgent) && !navigator.standalone;
  return h("footer", {},
    S.install ? h("p", {}, h("button", { class: "btn ghost", onclick: async () => {
      S.install.prompt(); await S.install.userChoice.catch(() => null); S.install = null; render();
    } }, t("install"))) : ios ? h("p", {}, t("iosInstall")) : null,
    d && d.bot_username ? h("p", {}, h("a", { href: `https://t.me/${encodeURIComponent(d.bot_username)}`, rel: "noreferrer" }, t("telegram"))) : null,
    h("p", {}, t("readOnly")), h("p", {}, "Team Fund · SePay"));
}

function billText(b) {
  if (b.kind === "late") return b.of ? t("lateCharge", { n: b.days || 0, x: b.of }) : t("late", { n: b.days || 0, p: b.period_label });
  if (b.kind !== "monthly") return `${b.title} (${b.period_label})` + (b.due ? " · " + t("due", { d: b.due }) : "");
  return (b.months || 1) > 1 ? t("feeCycle", { c: t("c" + b.months), p: b.period_label }) : t("monthly", { p: b.period_label });
}
function feeOf(amount, months) { return `${money(amount)}/${t("c" + (months || 1))}`; }
function feeTerms(f) {  // " · hạn 20/11 · phạt trễ 1.000đ/ngày"
  return (f.due ? " · " + t("due", { d: f.due }) : "") + (f.late_fee ? " · " + t("lateRule", { f: money(f.late_fee) }) : "");
}
function teamFees(d) {  // "200.000đ/tháng · hạn 20/11", or each package with its head count and terms
  const fs = d.fees || [];
  if (!fs.length) return d.fee ? feeOf(d.fee, 1) : "";
  if (fs.length === 1) return feeOf(fs[0].amount, fs[0].months) + feeTerms(fs[0]);
  return fs.map((f) => t("feeN", { f: feeOf(f.amount, f.months), n: f.count }) + feeTerms(f)).join("\n");
}

const TABS = [["pay", "tabPay"], ["fund", "tabFund"], ["members", "tabMembers"], ["matches", "tabMatches"],
  ["duties", "tabDuties"], ["contacts", "tabContacts"], ["rules", "tabRules"]];
// the Rules and Duties tabs show only once the managers have written rules / set duties
const shownTabs = () => TABS.filter(([id]) => (id !== "rules" || (S.data && S.data.rules)) &&
  (id !== "duties" || (S.data && (S.data.duties || []).length)));
// a link can open one tab on its own: …/#contacts, …/#matches
if (TABS.some(([id]) => id === location.hash.slice(1))) S.tab = location.hash.slice(1);
function tabs() {
  const list = shownTabs();
  return h("nav", { class: "tabs", role: "tablist", style: `grid-template-columns: repeat(${list.length > 5 ? Math.ceil(list.length / 2) : list.length}, 1fr)` }, list.map(([id, key]) =>
    h("button", { role: "tab", "aria-selected": S.tab === id ? "true" : "false", class: "tab", onclick: () => {
      S.tab = id; store.set("tab", id); try { history.replaceState(null, "", "#" + id); } catch { /* old browsers */ }
      render(); toTop();
    } }, t(key))));
}
function section(title, ...kids) { return h("section", { class: "card" }, h("h2", { class: "sec" }, title), ...kids); }
function item(main, sub, right, cls = "") {
  return h("li", { class: "item " + cls }, h("div", { class: "who" }, h("div", { class: "name" }, main),
    sub ? h("div", { class: "bills" }, sub) : null), right != null ? h("div", { class: "amt" }, right) : null);
}

function txLabel(x) {
  return x.kind === "expense" ? x.title : x.kind === "unassigned" ? t("unassigned")
    : t(x.kind === "cash" ? "cashFrom" : x.kind === "other" ? "otherFrom" : x.kind === "donation" ? "donateFrom" : "feeFrom",
        { n: x.title });
}
function txList(items, empty) {
  return items.length ? h("ul", { class: "list" }, items.map((x) =>
    item(txLabel(x), x.at, (x.type === "in" ? "+" : "−") + money(x.amount), x.type === "in" ? "in" : "out")))
    : h("p", { class: "muted" }, empty);
}
async function loadMonth(period) {
  S.months[period] = { data: null, error: null };
  try { S.months[period].data = await api("month/" + period); } catch (err) { S.months[period].error = err.message; }
  if (S.tab === "fund" && S.open.has(period)) render();
}
function monthBody(m) {
  const c = S.months[m.period];
  if (!c || (!c.data && !c.error)) return h("p", { class: "muted" }, "…");
  if (c.error) return h("p", { class: "muted" }, t(c.error), " ", h("button", { class: "link", onclick: () => loadMonth(m.period) }, t("retry")));
  return txList(c.data.items, t("noTx"));
}
function monthBlock(m) {
  const open = S.open.has(m.period);
  const net = m.collected - m.spent;
  return h("details", { class: "month", open, ontoggle: (e) => {
    if (e.target.open === S.open.has(m.period)) return;
    if (e.target.open) { S.open.add(m.period); if (!S.months[m.period]) loadMonth(m.period); }
    else S.open.delete(m.period);
    render();
  } },
    // only what happened: money in, money out, and the net only when there was both
    h("summary", {}, h("b", { class: "mlabel" }, m.period_label),
      m.collected ? h("span", { class: "pos" }, "+" + money(m.collected)) : null,
      m.spent ? h("span", { class: "neg" }, "−" + money(m.spent)) : null,
      m.collected && m.spent ? h("span", { class: "muted small" }, "= " + (net >= 0 ? "+" : "−") + money(Math.abs(net)))
        : !m.collected && !m.spent ? h("span", { class: "muted small" }, money(0)) : null),
    open ? monthBody(m) : null);
}

function fundView() {
  // every month the team has records for, newest first; the current one open. A record with a date
  // (/expense 300k Sân 15/10) is stored at that date, so it shows up in its own month.
  const d = S.data, f = d.fund;
  if (!S.open) {
    S.open = new Set(d.months.length ? [d.months[0].period] : []);
    for (const p of S.open) if (!S.months[p]) loadMonth(p);
  }
  show(header(), tabs(),
    h("div", { class: "summary three" },
      h("div", { class: "stat" }, h("span", { class: "muted small" }, t("income")), h("b", { class: "pos" }, money(f.income))),
      h("div", { class: "stat" }, h("span", { class: "muted small" }, t("expense")), h("b", { class: "neg" }, money(f.expense))),
      h("div", { class: "stat" }, h("span", { class: "muted small" }, t("balance")), h("b", {}, money(f.balance)))),
    section(t("byMonth"), h("p", { class: "muted small" }, t("tapMonth")),
      h("div", { class: "months" }, d.months.map(monthBlock))),
    footer());
}

function membersView() {
  // who owes what in total, biggest debts first; each debt broken down into its bills
  const d = S.data, ms = d.members.filter((m) => m.status !== "left")
    .sort((a, b) => b.owes - a.owes || a.name.localeCompare(b.name, "vi"));
  const bills = new Map(d.unpaid.map((u) => [u.member_id, u.bills]));
  const owing = ms.filter((m) => m.owes > 0);
  show(header(), tabs(),
    h("div", { class: "summary" },
      h("div", { class: "stat" }, h("span", { class: "muted small" }, t("owingPeople")), h("b", {}, `${owing.length}/${ms.length}`)),
      h("div", { class: "stat" }, h("span", { class: "muted small" }, t("total")), h("b", {}, money(d.total_unpaid)))),
    section(`${t("tabMembers")} (${ms.length})`, ms.length ? h("ul", { class: "list" }, ms.map((m) => item(
      m.name + (m.nickname ? ` (${m.nickname})` : ""),
      [m.owes && bills.get(m.id) ? bills.get(m.id).map((b) => `${billText(b)}: ${money(b.amount)}`).join(" · ") : null,
       [m.shirt_number ? t("shirt", { n: m.shirt_number }) : null, m.status === "paused" ? t("paused") : null,
        m.fee ? t("feeIs", { f: feeOf(m.fee, m.months) }) : null].filter(Boolean).join(" · ")].filter(Boolean).join("\n"),
      m.owes ? t("owes", { a: money(m.owes) }) : t("allClear"), m.owes ? "owe" : "ok"))) : h("p", { class: "muted" }, t("noMembers"))),
    footer());
}

function matchesView() {
  // the next matches still on; a cancelled one stays listed, marked, with its reason
  const ms = S.data.matches || [];
  show(header(), tabs(),
    section(t("upcoming"), ms.length ? h("ul", { class: "list" }, ms.map((m) => {
      const [, mo, dd] = m.day.split("-");
      const when = `${(T[S.lang] || T.vi).wd[m.weekday]} ${dd}/${mo}` + (m.at ? ` ${m.at}` : "");
      const off = m.status === "cancelled";
      return item(m.opponent || t("noOpp"), [when, m.place ? "@" + m.place : null, m.note ? "📝 " + m.note : null,
        off && m.reason ? m.reason : null].filter(Boolean).join(" · "), off ? t("cancelled") : null,
        off ? "owe struck" : m.opponent ? "" : "owe");
    })) : h("p", { class: "muted" }, t("noMatches"))),
    footer());
}

function contactsView() {
  // opposing teams: name, phone (tap to call), note, how often we played them
  const cs = S.data.contacts || [];
  const dm = (iso) => iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}` : null;
  const phone = (p) => p && p.length === 10 ? `${p.slice(0, 4)} ${p.slice(4, 7)} ${p.slice(7)}` : p;
  show(header(), tabs(),
    section(`${t("contacts")} (${cs.length})`, cs.length ? h("ul", { class: "list" }, cs.map((c) => item(
      c.name,
      [c.note, [t("history", { p: c.played, c: c.cancelled }), c.last ? t("lastMatch", { d: dm(c.last) }) : null,
        c.next ? t("nextMatch", { d: dm(c.next) }) : null].filter(Boolean).join(" · ")].filter(Boolean).join("\n"),
      c.phone ? h("a", { class: "tel", href: "tel:" + c.phone, "aria-label": `${t("call")} ${c.name}` }, phone(c.phone)) : null))) :
      h("p", { class: "muted" }, t("noContacts"))),
    footer());
}

function everyText(x) {
  const L = T[S.lang] || T.vi, wd = x.weekday != null ? L.wdl[x.weekday] : "";
  if (x.every === "ongoing") return t("eOngoing");
  if (x.every === "monthly" && x.mday) return t("eMday", { d: x.mday });
  if (x.every === "monthly") return t("eMonth", { wd, nth: x.nth === -1 ? t("nthLast") : t("nth", { n: x.nth }) });
  return t(x.every === "biweekly" ? "eBiweekly" : "eWeekly", { wd });
}

function dutiesView() {
  // one table of the coming dates of every duty (date, duty, who), then each duty's schedule and turn order
  const ds = S.data.duties || [];
  const L = T[S.lang] || T.vi;
  const day = (iso) => { const d = new Date(iso + "T00:00:00"); return `${L.wd[(d.getDay() + 6) % 7]} ${iso.slice(8, 10)}/${iso.slice(5, 7)}`; };
  // long-term duties (no dates, everyone on it holds it at once) are pinned on top; then the dates; then the repeating ones
  const long = ds.filter((x) => x.every === "ongoing"), rep = ds.filter((x) => x.every !== "ongoing");
  const dm = (iso) => `${iso.slice(8, 10)}/${iso.slice(5, 7)}`;
  const order = (x) => h("ol", { class: "order" }, x.members.map((m) => h("li", {}, m.name)));
  const rows = rep.flatMap((x) => [...(x.current ? [{ ...x.current, now: true }] : []), ...(x.off || []).map((o) => ({ ...o, off: true })), ...x.next].map((n) => ({ ...n, job: x.name })))
    .sort((a, b) => a.day.localeCompare(b.day));
  show(header(), tabs(),
    ...long.map((x) => section("📌 " + x.name, (x.holders || []).length
      ? h("ul", { class: "list" }, x.holders.map((p) => item(p.name, t("dSince", { d: dm(p.since) }))))
      : h("p", { class: "muted" }, t("dNobody")))),
    rows.length || !long.length ? section(t("dutyTable"), rows.length ? h("table", { class: "months duties" },
      h("thead", {}, h("tr", {}, h("th", {}, t("dDay")), h("th", {}, t("dJob")), h("th", {}, t("dWho")))),
      h("tbody", {}, rows.map((r) => h("tr", {}, h("td", {}, day(r.day)), h("td", {}, r.job),
        r.off ? h("td", { class: "muted" }, `⏸ ${t("dOff")}` + (r.note ? ` (${r.note})` : "")) : h("td", {}, h("b", {}, r.name), r.swapped ? h("span", { class: "muted small" }, ` (${t("dSwapped")})`) : null,
        r.now ? h("span", { class: "muted small" }, ` (${t("dNow")})`) : null))))) :
      h("p", { class: "muted" }, t("noDuties"))) : null,
    ...rep.map((x) => section(x.name, h("p", { class: "muted small" }, "🔁 " + everyText(x)), order(x))),
    footer());
}

function rulesView() {
  // the team's rules as the managers typed them (plain text, line breaks kept)
  const d = S.data;
  show(header(), tabs(),
    section(t("rules"), h("div", { class: "rules" }, d.rules || ""),
      d.rules_updated_at ? h("p", { class: "muted small" }, t("rulesUpdated", { d: d.rules_updated_at })) : null),
    footer());
}

function listView() {
  const d = S.data;
  if (!d.has_bank) return show(header(), tabs(), h("div", { class: "card note" }, t("noBank")), footer());
  if (S.donating) return donateView();
  if (!d.unpaid.length) return show(header(), tabs(), h("div", { class: "empty" }, h("div", { class: "big" }, "⚽"),
    h("h2", {}, t("allPaid")), h("p", { class: "muted" }, t("allPaidSub"))), donateButton(), footer());

  const q = S.query.trim().toLocaleLowerCase();
  const fold = (s) => s.normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/đ/g, "d").toLowerCase();
  const people = d.unpaid.filter((u) => !q || fold(u.name).includes(fold(q)));
  const chosen = d.unpaid.filter((u) => S.selected.has(u.member_id));
  const sum = chosen.reduce((a, u) => a + u.total, 0);

  const items = people.map((u) => {
    const on = S.selected.has(u.member_id);
    return h("li", {}, h("button", { class: "person", "aria-pressed": on ? "true" : "false", onclick: () => {
      on ? S.selected.delete(u.member_id) : S.selected.add(u.member_id); listView();
      const again = document.querySelector(`[data-id="${u.member_id}"]`); if (again) again.focus();
    }, "data-id": u.member_id },
      h("span", { class: "tick", "aria-hidden": "true" }, on ? "✓" : ""),
      h("span", { class: "who" }, h("div", { class: "name" }, u.name), h("div", { class: "bills" }, u.bills.map(billText).join(" · "))),
      h("span", { class: "amt" }, money(u.total))));
  });
  const search = d.unpaid.length > 8 ? h("input", { class: "search", type: "search", placeholder: t("search"),
    "aria-label": t("search"), value: S.query, oninput: (e) => { S.query = e.target.value; listView();
      const s = document.querySelector(".search"); s.focus(); s.setSelectionRange(s.value.length, s.value.length); } }) : null;

  show(header(), tabs(),
    h("div", { class: "summary" },
      h("div", { class: "stat" }, h("span", { class: "muted small" }, t("owing")), h("b", {}, t("people", { n: d.unpaid.length }))),
      h("div", { class: "stat" }, h("span", { class: "muted small" }, t("total")), h("b", {}, money(d.total_unpaid)))),
    teamFees(d) ? h("p", { class: "muted small fees" }, teamFees(d)) : null,
    donateButton(), h("p", { class: "muted small" }, t("pick")), search, h("ul", { class: "people" }, items), footer(),
    h("div", { class: "bar" }, h("div", { class: "wrap" },
      h("div", { class: "sel" }, t("selected", { n: chosen.length }), h("b", {}, money(sum))),
      h("button", { class: "btn", disabled: !chosen.length, onclick: pay }, t("pay")))));
}

function donateButton() {
  return h("button", { class: "btn ghost block donate", onclick: () => { S.donating = true; render(); toTop(); } }, t("donate"));
}
const DONATE_CHOICES = [20000, 50000, 100000, 200000];
function donateView() {
  const amount = h("input", { class: "search", id: "dn-amount", type: "number", inputmode: "numeric", min: 1000, step: 1000,
    placeholder: "50000", "aria-label": t("donateAmount"), value: S.donateAmount || "" });
  const name = h("input", { class: "search", id: "dn-name", type: "text", maxlength: 60, autocomplete: "name",
    placeholder: t("donateName"), "aria-label": t("donateName"), value: store.get("donor") || "" });
  const reason = h("input", { class: "search", id: "dn-reason", type: "text", maxlength: 100,
    placeholder: t("donateReasonHint"), "aria-label": t("donateReason") });
  const go = async (e) => {
    const btn = e.currentTarget, a = Number(amount.value);
    if (!Number.isInteger(a) || a < 1000 || a > 50000000 || a % 1000) return toast(t("donateBad"));
    btn.disabled = true; S.donateAmount = a; store.set("donor", name.value.trim());
    try {
      const intent = await api("donate", { method: "POST", body: JSON.stringify({ amount: a, name: name.value.trim(), reason: reason.value.trim() }) });
      S.intent = intent; store.set("intent", intent); S.donating = false; qrView(); toTop(); poll();
    } catch (err) { btn.disabled = false; toast(t(err.message)); }
  };
  show(header(), tabs(), h("div", { class: "card" },
      h("h2", {}, "💝 " + t("donateTitle")), h("p", { class: "muted small" }, t("donateSub")),
      h("div", { class: "chips" }, DONATE_CHOICES.map((v) => h("button", { class: "pill", onclick: () => { amount.value = v; } }, money(v)))),
      h("label", { class: "small muted", for: "dn-amount" }, t("donateAmount")), amount,
      h("label", { class: "small muted", for: "dn-name" }, t("donateName")), name,
      h("label", { class: "small muted", for: "dn-reason" }, t("donateReason")), reason,
      h("button", { class: "btn block", onclick: go }, t("pay"))),
    h("button", { class: "btn ghost block", onclick: () => { S.donating = false; render(); } }, t("back")), footer());
}

async function pay(e) {
  const btn = e.currentTarget; btn.disabled = true;
  try {
    const intent = await api("pay", { method: "POST", body: JSON.stringify({ member_ids: [...S.selected] }) });
    S.intent = intent; store.set("intent", intent); S.selected.clear(); qrView(); toTop(); poll();
  } catch (err) { btn.disabled = false; toast(t(err.message)); if (err.message === "nothing") load(); }
}

function row(label, value, { code = false, copyable = true } = {}) {
  return h("div", { class: "row" }, h("div", {}, h("div", { class: "k" }, label), h("div", { class: "v" + (code ? " code" : "") }, value)),
    copyable ? h("button", { class: "copy", onclick: () => copy(String(value)) }, t("copy")) : null);
}
function qrView() {
  const i = S.intent;
  show(header(), h("div", { class: "card" },
      h("img", { class: "qr", src: i.qr_url, alt: `VietQR ${money(i.amount)}`, referrerpolicy: "no-referrer" }),
      h("p", { class: "small muted center" }, t("scan")),
      h("div", { class: "wait", role: "status" }, h("span", { class: "dot" }), t("waiting"))),
    h("div", { class: "card" },
      row(t(i.donation ? "donor" : "for"), i.members.join(", "), { copyable: false }),
      i.reason ? row(t("reason"), i.reason, { copyable: false }) : null,
      row(t("amount"), money(i.amount)),
      row(t("content"), i.content, { code: true }),
      row(t("bank"), i.bank_name, { copyable: false }),
      row(t("account"), i.bank_account, { code: true }),
      row(t("holder"), i.bank_holder || "", { copyable: false })),
    h("p", { class: "small muted center" }, t("validUntil", { t: i.expires_at })),
    h("button", { class: "btn ghost block", onclick: () => { stop(); S.intent = null; store.set("intent", null); load(); } }, t("back")),
    footer());
}
function doneView(st) {
  toTop();
  show(header(), h("div", { class: "done" }, h("div", { class: "big" }, "✅"), h("h1", {}, t("paidTitle", { a: money(st.amount) })),
      h("p", { class: "muted" }, t(st.donation ? "donatedSub" : "paidSub", { m: st.members.join(", ") }))),
    h("button", { class: "btn block", onclick: () => load() }, t("other")), footer());
}
function messageView(key, retry = true) {
  toTop();
  show(header(), h("div", { class: "card note" }, t(key)),
    retry ? h("button", { class: "btn block", onclick: () => load() }, t("retry")) : null, footer());
}

function stop() { clearTimeout(S.timer); S.timer = null; }
function poll() {
  stop();
  if (!S.intent) return;
  S.timer = setTimeout(async () => {
    if (document.hidden) return poll();
    try {
      const st = await api("pay/" + encodeURIComponent(S.intent.code));
      if (st.status === "paid") { S.intent = null; store.set("intent", null); return doneView(st); }
      if (st.status === "expired") { S.intent = null; store.set("intent", null); return messageView("expired"); }
    } catch (err) { if (err.message === "notFound") { S.intent = null; store.set("intent", null); return messageView("notFound", false); } }
    poll();
  }, 4000);
}
document.addEventListener("visibilitychange", () => { if (!document.hidden && S.intent && !S.timer) poll(); });

function render() {
  if (S.intent) return qrView();
  if (!S.data) return;
  if (S.tab === "rules" && !S.data.rules) S.tab = "pay";  // a saved tab whose rules were cleared
  if (S.tab === "duties" && !(S.data.duties || []).length) S.tab = "pay";
  ({ fund: fundView, members: membersView, matches: matchesView, contacts: contactsView, rules: rulesView, duties: dutiesView }[S.tab] || listView)();
}
async function load() {
  stop();
  try {
    S.data = await api("state");
    if (!S.lang) { S.lang = S.data.lang === "en" ? "en" : "vi"; }
    document.documentElement.lang = S.lang;
    document.title = `${S.data.team} · Team Fund`;
    const ids = new Set(S.data.unpaid.map((u) => u.member_id));
    for (const id of [...S.selected]) if (!ids.has(id)) S.selected.delete(id);
    const saved = store.get("intent");
    if (saved && saved.code) { S.intent = saved; qrView(); poll(); } else render();
  } catch (err) { S.lang = S.lang || "vi"; messageView(err.message, err.message !== "notFound"); }
}

window.addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); S.install = e; render(); });
if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js", { scope: "./" }).catch(() => {});
load();
