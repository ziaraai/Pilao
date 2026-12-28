// The bar at the top of the site's page. Drawn apart from the page (closed shadow root), without
// inline style: some sites forbid it.
(said) => {
  if (!document.body) return;
  let bar = window.__pilaoBar;
  if (!bar || !bar.host.isConnected) {
    const host = document.createElement("div");
    host.id = "pilao-dce-bar";
    const root = host.attachShadow({ mode: "closed" });
    const sheet = new CSSStyleSheet();
    sheet.replaceSync(`
      :host { all: initial; position: fixed; inset: 0 0 auto 0; z-index: 2147483647; }
      .bar { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 14px; min-height: 56px;
        padding: 6px 14px;
        box-sizing: border-box; background: #011844; color: #fff;
        font: 15px/1.35 "Segoe UI", system-ui, sans-serif; }
      .bar.code { background: #0bdea5; color: #011844; }
      .bar.asks { background: #ffd66b; color: #3a2600; }
      .where { flex: 0 1 auto; max-width: 30%; font-size: 13px; opacity: .85; }
      .text { flex: 1 1 280px; font-weight: 600; }
      .buttons { flex: 0 1 auto; display: flex; flex-wrap: wrap; gap: 6px 8px; margin-left: auto; }
      button { font: 600 14px "Segoe UI", system-ui, sans-serif; border: 0; border-radius: 8px;
        padding: 9px 14px; cursor: pointer; background: rgba(255,255,255,.92); color: #011844; }
      button.main { background: #011844; color: #fff; }
      .bar:not(.code):not(.asks) button.main { background: #0bdea5; color: #011844; }
      button:focus-visible { outline: 3px solid #fff; outline-offset: 2px; }`);
    root.adoptedStyleSheets = [sheet];
    const make = (name) => {
      const el = document.createElement("div");
      el.className = name;
      return el;
    };
    const box = make("bar");
    const [where, text, buttons] = ["where", "text", "buttons"].map(make);
    text.setAttribute("role", "status");
    box.append(where, text, buttons);
    root.append(box);
    document.documentElement.append(host);
    // the page starts under the bar, whatever its height: nothing of the site is hidden
    new ResizeObserver(() => {
      document.documentElement.style.setProperty("margin-top", `${box.offsetHeight}px`, "important");
    }).observe(box);
    bar = { host, box, where, text, buttons, send: window.pilaoDce, drawn: "" };
    Object.defineProperty(window, "__pilaoBar", { value: bar, configurable: true });
  }
  const now = JSON.stringify(said);
  if (bar.drawn === now) return;
  bar.drawn = now;
  bar.box.className = `bar ${said.tone}`;
  bar.where.textContent = said.where;
  bar.text.textContent = said.text;
  bar.buttons.replaceChildren(
    ...said.labels.map(([action, label], i) => {
      const button = document.createElement("button");
      button.textContent = label;
      if (i === 0 && said.main) button.className = "main";
      button.addEventListener("click", (e) => e.isTrusted && bar.send(said.token, action));
      return button;
    }),
  );
}
