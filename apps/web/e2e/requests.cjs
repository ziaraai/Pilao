// The clients' requests (marketplace, ADR-095): a client writes a need on a phone, two companies
// near by answer with a quote prepared at their prices, the client compares, signs one, erases.
// Played by journey.cjs; alone, on the local services: node e2e/requests.cjs <folder>
const { execFileSync } = require("child_process");
const fs = require("fs");

const PY = `${__dirname}/../../api/.venv/bin/python`;
const WEB = "http://localhost:3000";
const PHONE = {
  viewport: { width: 390, height: 844 },
  hasTouch: true,
  isMobile: true,
  locale: "fr-FR",
  timezoneId: "Europe/Paris",
};
const NEED =
  "Bonjour, je cherche une entreprise pour le nettoyage de notre école à Saint-Étienne." +
  " 12 classes, les couloirs et 3 blocs sanitaires, environ 1 200 m². Tous les soirs après 18 h," +
  " du lundi au vendredi. Et les vitres deux fois par an. Appelez-moi au 06 12 34 56 78.";

async function notTooWide(page, name) {
  const wide = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  );
  if (wide > 0) throw new Error(`${name} is ${wide} px too wide on a phone`);
}

async function clientRequests({ browser, S, step, admin, photo, watch }) {
  const seeded = JSON.parse(
    execFileSync(
      PY,
      [`${__dirname}/companies.py`, ...(admin ? [] : ["--admin"])],
      {
        cwd: `${__dirname}/../../api`,
      },
    )
      .toString()
      .trim()
      .split("\n")
      .at(-1),
  );
  const mails = () =>
    ["api.log", "worker.log"]
      .map((f) => fs.readFileSync(`${S}/${f}`, "utf8"))
      .join("\n");

  // 1. The client, on a phone, without account. Closed to the public: only the trial address.
  const client = await browser.newContext(PHONE);
  const page = await client.newPage();
  watch(page);
  await page.goto(`${WEB}/demande`);
  await page.getByRole("heading", { name: "Bientôt ici" }).waitFor();
  await page.goto(seeded.url);
  await page.getByLabel("Votre demande").fill(NEED);
  await page.getByLabel("Photos et documents").setInputFiles(photo);
  await notTooWide(page, "« Décrivez votre besoin »");
  await page.screenshot({ path: `${S}/demande-1.png`, fullPage: true });
  await page.getByRole("button", { name: "Continuer" }).click();
  await page.waitForURL(/\/demande\/[\w-]{20,}$/);
  const address = page.url();
  await page
    .getByRole("heading", { name: "Relisez votre demande" })
    .waitFor({ timeout: 30000 });
  // the town's name is not enough: many share one
  await page.getByRole("button", { name: "Recevoir mon code" }).click();
  await page
    .getByText("Complétez les lignes en jaune", { exact: false })
    .waitFor();
  await page.getByLabel("Ville ou code postal du lieu").fill("42000");
  await page
    .getByRole("button", { name: /^Saint-Étienne/ })
    .first()
    .click();
  await page.getByRole("button", { name: "L'entreprise", exact: true }).click();
  await page.getByRole("button", { name: "Des travaux similaires" }).click();
  await page.getByRole("button", { name: "Le prix" }).click();
  await page
    .getByRole("button", { name: "Une administration, une école" })
    .click();
  await page
    .getByLabel("Nom de l'entreprise ou de l'établissement")
    .fill("École Jules-Ferry");
  await page.getByLabel("Votre e-mail").fill("direction@ecole-exemple.fr");
  await page.getByLabel("Votre téléphone (facultatif)").fill("04 77 11 22 33");
  await notTooWide(page, "« Relisez votre demande »");
  await page.screenshot({ path: `${S}/demande-2.png`, fullPage: true });
  await page.getByRole("button", { name: "Recevoir mon code" }).click();
  await page.getByRole("heading", { name: "Votre code" }).waitFor();
  await page.screenshot({ path: `${S}/demande-3.png` });
  const code = [...mails().matchAll(/envoyer votre demande : (\d{6})/g)].at(
    -1,
  )?.[1];
  if (!code) throw new Error("the code did not leave by e-mail");
  await page.getByLabel("Code reçu par e-mail").fill(code);
  await page.getByRole("button", { name: "Envoyer ma demande" }).click();
  await page.getByText(/entreprises? prépare|Pilao cherche/).waitFor();
  await page.screenshot({ path: `${S}/demande-4.png`, fullPage: true });

  // 2. The two companies: the quote is ready, at their own prices, one price left to give
  const company = async (email) => {
    const context = await browser.newContext({
      viewport: { width: 1280, height: 900 },
      locale: "fr-FR",
      timezoneId: "Europe/Paris",
    });
    const screen = await context.newPage();
    watch(screen);
    await screen.goto(`${WEB}/connexion`);
    await screen.getByLabel("E-mail").fill(email);
    await screen.getByLabel("Mot de passe").fill("correct-horse-battery");
    await screen.getByRole("button", { name: "Se connecter" }).click();
    await screen.waitForURL(`${WEB}/tableau-de-bord`);
    return screen;
  };
  // the page left stays in the document, hidden: only what is seen is clicked
  const seen = (locator) => locator.filter({ visible: true }).first();
  const open = async (screen) => {
    await screen.goto(`${WEB}/crm`);
    await screen.getByText("Demande d'un client", { exact: true }).waitFor();
    await seen(
      screen.getByRole("link", { name: "Demandes", exact: true }),
    ).click();
    await screen.waitForURL(`${WEB}/crm/demandes`);
    await seen(
      screen.getByRole("link", { name: "Nettoyage d'une école" }),
    ).click();
    await screen
      .getByText("Votre devis, déjà préparé")
      .waitFor({ timeout: 30000 });
    if (
      (await screen.content()).match(
        /06 12 34 56 78|direction@ecole-exemple\.fr|04 77 11 22 33/,
      )
    )
      throw new Error("the client's contacts are shown before the choice");
  };
  const school = await company(seeded.school);
  await school.goto(`${WEB}/crm/demandes`);
  await school.getByRole("link", { name: "Nettoyage d'une école" }).waitFor();
  await school.screenshot({ path: `${S}/demandes-liste.png`, fullPage: true });
  await open(school);
  await school.getByText("Dites quand vous pouvez commencer.").waitFor();
  await school.getByLabel("Vous pouvez commencer le").fill("2027-03-01");
  await school.getByText("Prêt à partir.").waitFor();
  await school
    .getByLabel("Un mot au client (facultatif)")
    .fill("Nous entretenons déjà une école à Firminy.");
  await school.screenshot({
    path: `${S}/demande-entreprise.png`,
    fullPage: true,
  });
  await school.setViewportSize({ width: 390, height: 844 });
  await notTooWide(school, "a client's request, for the company,");
  await school.screenshot({
    path: `${S}/demande-entreprise-telephone.png`,
    fullPage: true,
  });
  await school.setViewportSize({ width: 1280, height: 900 });
  await school.getByRole("button", { name: "Valider et envoyer" }).click();
  await school.getByRole("button", { name: "Envoyer le devis" }).click();
  await school.getByText(/est chez le client/).waitFor({ timeout: 25000 });

  const cheap = await company(seeded.cheap);
  await open(cheap);
  await cheap.getByText(/^Donnez le prix : Nettoyage des vitres/).waitFor();
  await cheap.getByRole("button", { name: "Valider et envoyer" }).click();
  await cheap.getByText("Corrigez les lignes signalées en rouge.").waitFor();
  await cheap.screenshot({
    path: `${S}/demande-entreprise-prix.png`,
    fullPage: true,
  });
  await cheap.getByLabel("Prix unitaire HT de la ligne 2").fill("15");
  await cheap.getByLabel("Vous pouvez commencer le").fill("2027-04-01");
  await cheap.getByRole("button", { name: "Valider et envoyer" }).click();
  await cheap.getByRole("button", { name: "Envoyer le devis" }).click();
  await cheap.getByText(/est chez le client/).waitFor({ timeout: 25000 });

  // 3. The client compares: another order as soon as the choices change, then signs
  await page.reload();
  const names = page.locator("ol > li h3");
  await page.getByText(/^2 devis reçus\./).waitFor();
  if ((await names.allTextContents()).join() !== "Net Loire,Éclat Forez")
    throw new Error(`ranking: ${await names.allTextContents()}`);
  await page.screenshot({ path: `${S}/demande-5.png`, fullPage: true });
  await notTooWide(page, "the quotes received");
  const work = page.getByRole("button", { name: "Des travaux similaires" });
  await work.click();
  await page
    .locator("ol > li h3", { hasText: "Éclat Forez" })
    .first()
    .waitFor();
  await page.waitForFunction(
    () => document.querySelector("ol > li h3")?.textContent === "Éclat Forez",
  );
  await page.screenshot({ path: `${S}/demande-6.png`, fullPage: true });
  await page
    .locator("ol > li", { hasText: "Net Loire" })
    .getByRole("link")
    .click();
  await page.waitForURL(/\/d\/[\w-]+\?retour=/);
  await page.getByRole("button", { name: "Accepter et signer" }).click();
  await page.getByLabel("Votre nom et prénom").fill("Claude Martin");
  const frame = page.locator("[data-signature]");
  await frame.scrollIntoViewIfNeeded();
  const at = await frame.boundingBox();
  await page.mouse.move(at.x + 40, at.y + 100);
  await page.mouse.down();
  for (let i = 1; i <= 20; i++)
    await page.mouse.move(
      at.x + 40 + i * 10,
      at.y + 100 - 30 * Math.sin(i / 3),
    );
  await page.mouse.up();
  await page.getByLabel(/^Bon pour accord/).check();
  await page
    .getByRole("button", { name: "Signer et accepter le devis" })
    .click();
  await page.getByRole("heading", { name: "Devis accepté et signé" }).waitFor();
  await page.getByRole("link", { name: "← Mes devis" }).click();
  await page.getByText("Vous avez accepté le devis de Net Loire.").waitFor();
  await page.screenshot({ path: `${S}/demande-7.png`, fullPage: true });

  // 4. The one chosen has the client's phone, the other its places and nothing else
  await school.reload();
  await school.getByText("Le client a accepté votre devis.").waitFor();
  await school.getByRole("link", { name: "04 77 11 22 33" }).waitFor();
  await school.screenshot({
    path: `${S}/demande-entreprise-gagnee.png`,
    fullPage: true,
  });
  await cheap.reload();
  await cheap.getByText("Votre place parmi les devis reçus").waitFor();
  if ((await cheap.content()).match(/Net Loire|04 77 11 22 33/))
    throw new Error("the other company sees who was chosen");
  await cheap.screenshot({
    path: `${S}/demande-entreprise-perdue.png`,
    fullPage: true,
  });

  // 5. The administration: where the request went, never whose it is
  let office = admin;
  if (!office) {
    const context = await browser.newContext({
      viewport: { width: 1280, height: 900 },
      locale: "fr-FR",
    });
    await context.addCookies([
      {
        name: seeded.cookie,
        value: seeded.admin,
        url: "http://localhost:8000",
      },
    ]);
    office = await context.newPage();
    watch(office);
  }
  await office.goto(`${WEB}/admin/demandes`);
  const row = office
    .getByRole("row", { name: /Nettoyage d'une école/ })
    .first();
  await row.getByText("Devis accepté").waitFor();
  if ((await office.content()).includes("Jules-Ferry"))
    throw new Error("the administration shows the client's name");
  await office.screenshot({ path: `${S}/admin-demandes.png`, fullPage: true });

  // 6. Erased by the client: the page is gone
  await page.getByRole("button", { name: "Effacer ma demande" }).click();
  await page.getByRole("button", { name: "Oui, tout effacer" }).click();
  await page
    .getByRole("heading", { name: "Votre demande est effacée" })
    .waitFor();
  await page.goto(address);
  await page
    .getByRole("link", { name: "Écrire une nouvelle demande" })
    .waitFor();
  await school.context().close();
  await cheap.context().close();
  await client.close();
  step(
    "a client's request on a phone: read, corrected, confirmed by a code; two companies answer with a quote prepared at their prices, without the client's contacts; ranked, ranked again, signed; the contacts to the one chosen; erased",
  );
}

module.exports = { clientRequests };

if (require.main === module) {
  const { chromium } = require("playwright");
  const S = process.argv[2];
  (async () => {
    const browser = await chromium.launch();
    let last;
    const watch = (page) => {
      last = page;
      page.setDefaultTimeout(12000);
      page.on(
        "console",
        (m) =>
          m.type() === "error" &&
          console.log("console:", m.text().slice(0, 300)),
      );
      page.on("pageerror", (e) => console.log("page:", e.message));
      page.on("load", () => (last = page));
    };
    try {
      await clientRequests({
        browser,
        S,
        watch,
        photo: `${S}/devis_papier_1.jpg`,
        step: (t) => console.log("✓", t),
      });
    } catch (err) {
      console.error("✗", err.message);
      await last
        ?.screenshot({ path: `${S}/failure.png`, fullPage: true })
        .catch(() => {});
      process.exitCode = 1;
    }
    await browser.close();
  })();
}
