// What a page shows: a code to type, the way to it, what can be clicked. It reads, and marks the
// elements so that they can be found again. It fills nothing and clicks nothing.
() => {
  if (!document.body || document.readyState === "loading") return null;
  const seen = (el) => {
    const box = el.getBoundingClientRect();
    if (box.width < 2 || box.height < 2) return false;
    const style = getComputedStyle(el);
    return style.visibility !== "hidden" && style.opacity !== "0";
  };
  const words = (el) =>
    [el.innerText, el.value, el.getAttribute("aria-label"), el.title]
      .concat([...(el.querySelectorAll?.("img[alt]") ?? [])].map((i) => i.alt))
      .find((t) => t && t.trim()) ?? "";
  for (const old of document.querySelectorAll("[data-pilao]")) old.removeAttribute("data-pilao");

  // the code: a drawn one (a field named after it), or a frame of reCAPTCHA / hCaptcha
  const field = [...document.querySelectorAll("input")].find(
    (i) =>
      ["text", "search", ""].includes(i.type) &&
      /captcha/i.test(`${i.name} ${i.id} ${i.placeholder}`) &&
      seen(i),
  );
  field?.setAttribute("data-pilao", "code");
  const frame = [
    ...document.querySelectorAll('iframe[src*="recaptcha"], iframe[src*="hcaptcha"], .g-recaptcha, .h-captcha'),
  ].find((f) => seen(f) && !/size=invisible/.test(f.src ?? "") && !f.closest(".grecaptcha-badge"));

  // the way to it: the link « retirer le DCE en mode anonyme », sometimes in a closed tab
  let way = null;
  for (const link of document.querySelectorAll("a")) {
    if (!/anonym/i.test(link.textContent)) continue;
    const panel = seen(link) ? null : link.closest('[role="tabpanel"][id]');
    const tab = panel && document.querySelector(`a[href="#${CSS.escape(panel.id)}"]`);
    if (!seen(link) && !(tab && seen(tab))) continue;
    link.setAttribute("data-pilao", "way");
    tab?.setAttribute("data-pilao", "tab");
    // « here »: the code appears on this page; « away »: on the next one
    const target = link.getAttribute("href") ?? "";
    way = { tab: Boolean(tab), away: !/^(#|javascript:|$)/i.test(target.trim()) };
    break;
  }

  // the boxes to tick (the lots, or the files themselves) and the button that goes with them
  for (const mark of ["box", "go"])
    for (const old of document.querySelectorAll(`[data-pilao-${mark}]`)) old.removeAttribute(`data-pilao-${mark}`);
  const FILES = "pdf|docx?|docm|odt|rtf|xlsx?|xlsm|ods|csv|pptx?|zip|7z|rar|dwg|dxf|ifc";
  const beside = (box) => {
    const said = [...(box.labels ?? [])].map((l) => l.innerText).join(" ").trim();
    return (said || box.closest("tr, li, p, div")?.innerText || "").slice(0, 400);
  };
  const toTick = [...document.querySelectorAll('input[type="checkbox"]')].filter((box) => {
    if (box.disabled || !seen(box)) return false;
    const text = beside(box);
    if (/accept|atteste|certifie|condition|newsletter|alerte|recevoir|souhait|m.inform/i.test(text)) return false;
    return /\blots?\b/i.test(text) || /lot/i.test(box.name) || new RegExp(`\\.(${FILES})\\b`, "i").test(text);
  });
  const boxes = toTick.map((box, n) => {
    box.setAttribute("data-pilao-box", String(n));
    return box.checked;
  });
  let go = null;
  const form = toTick[0]?.form;
  if (form) {
    const sends = [...form.querySelectorAll('button, input[type="submit"], input[type="button"], a')].filter(
      (el) =>
        seen(el) &&
        /valid|t[ée]l[ée]charg|continu|suivant|retir|confirm|^\s*ok\s*$/i.test(words(el)) &&
        !/identifi|annul|retour|d[ée]pos|tout|aucun/i.test(words(el)),
    );
    if (sends.length === 1) {
      sends[0].setAttribute("data-pilao-go", "");
      go = form.getAttribute("action") ?? "";
    }
  }

  // every file the page names, a link or not: to compare with what came
  const names = new Set();
  const FILE = new RegExp(`[^\\n\\r\\t<>|;:]{0,200}?[^\\s.,(]\\.(?:${FILES})\\b`, "gi");
  const text = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let node; (node = text.nextNode()) && names.size < 1000; ) {
    const at = node.parentElement;
    if (!at || /^(SCRIPT|STYLE|NOSCRIPT|TEXTAREA)$/.test(at.tagName)) continue;
    const found = node.data.match(FILE);
    if (found && seen(at)) for (const name of found) names.add(name.trim());
  }

  const row = (el) => {  // the line it is on, when this line is about one file
    const line = el.closest("tr, li");
    if (!line || line.querySelectorAll(clickable).length > 3) return "";
    const said = [...line.childNodes].map((n) => (n.contains(el) ? "" : n.textContent)).join(" ");
    const near = said.trim() ? said : line.innerText.replace(words(el), " ");
    return near.length > 200 ? "" : near.replace(/\s+/g, " ").trim();
  };
  const elements = [];
  const clickable = 'a[href], a[onclick], button, input[type="button"], input[type="submit"], input[type="image"]';
  for (const el of document.querySelectorAll(clickable)) {
    if (el.hasAttribute("data-pilao") || !seen(el)) continue;
    const n = elements.length;
    el.setAttribute("data-pilao", String(n));
    elements.push({
      n,
      tag: el.tagName.toLowerCase(),
      text: words(el).trim().slice(0, 300),
      href: el.getAttribute("href") ?? "",
      title: (el.title ?? "").slice(0, 300),
      onclick: (el.getAttribute("onclick") ?? "").slice(0, 300),
      download: el.hasAttribute("download"),
      row: row(el),
    });
    if (n > 2000) break;
  }
  window.__pilaoDoc ??= Math.random().toString(36).slice(2);
  return {
    doc: window.__pilaoDoc,
    url: location.href,
    code: Boolean(field || frame),
    field: Boolean(field),
    way,
    boxes,
    go,
    names: [...names],
    elements,
  };
}
