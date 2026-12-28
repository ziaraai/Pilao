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
    elements,
  };
}
