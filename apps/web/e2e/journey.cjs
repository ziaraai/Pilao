const { chromium } = require("playwright");
const fs = require("fs");
const { execFileSync } = require("child_process");
const { clientRequests } = require("./requests.cjs");
// The API's virtualenv reads Word files and archives for the checks below.
const PY = `${__dirname}/../../api/.venv/bin/python`;
const docxText = (path) =>
  execFileSync(PY, [
    "-c",
    "import sys, docx; d = docx.Document(sys.argv[1]); print('\\n'.join([p.text for p in d.paragraphs] + [c.text for t in d.tables for r in t.rows for c in r.cells]))",
    path,
  ]).toString();
const zipNames = (path) =>
  execFileSync(PY, [
    "-c",
    "import sys, zipfile; print('\\n'.join(zipfile.ZipFile(sys.argv[1]).namelist()))",
    path,
  ])
    .toString()
    .trim()
    .split("\n");
// An e-mail as the DCE mailbox would hand it over (ADR-055), read by `app.cli receive-dce-mail`
const receiveMail = (to, subject, text, attachment) => {
  const out = `${process.argv[2]}/mail-${Date.now()}.eml`;
  execFileSync(PY, [
    "-c",
    [
      "import sys",
      "from email.message import EmailMessage",
      "m = EmailMessage()",
      "m['From'] = 'Plateforme <noreply@marches.example>'",
      "m['To'], m['Subject'] = sys.argv[1], sys.argv[2]",
      "m.set_content(sys.argv[3])",
      "if sys.argv[4]: m.add_attachment(open(sys.argv[4], 'rb').read(), maintype='application', subtype='zip', filename=sys.argv[4].rsplit('/', 1)[-1])",
      "open(sys.argv[5], 'wb').write(m.as_bytes())",
    ].join("\n"),
    to,
    subject,
    text,
    attachment ?? "",
    out,
  ]);
  return execFileSync(PY, ["-m", "app.cli", "receive-dce-mail", out], {
    cwd: `${__dirname}/../../api`,
  }).toString();
};
const S = process.argv[2];
const WEB = "http://localhost:3000";
const API = "http://localhost:8000";

function luhnSiret(prefix) {
  for (let c = 0; c < 10; c++) {
    const s = prefix + c;
    let t = 0;
    [...s].reverse().forEach((ch, i) => {
      let d = +ch;
      if (i % 2) {
        d *= 2;
        if (d > 9) d -= 9;
      }
      t += d;
    });
    if (t % 10 === 0) return s;
  }
}
const step = (n) => console.log("✓", n);

// The code an authenticator application shows (RFC 6238: SHA-1, 6 digits, 30 s).
function totp(secret, offsetSteps = 0) {
  const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  let bits = "";
  for (const ch of secret.replace(/=+$/, "").toUpperCase())
    bits += alphabet.indexOf(ch).toString(2).padStart(5, "0");
  const key = [];
  for (let i = 0; i + 8 <= bits.length; i += 8)
    key.push(parseInt(bits.slice(i, i + 8), 2));
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(
    BigInt(Math.floor(Date.now() / 30000) + offsetSteps),
  );
  const mac = require("crypto")
    .createHmac("sha1", Buffer.from(key))
    .update(counter)
    .digest();
  const at = mac[mac.length - 1] & 0xf;
  return String((mac.readUInt32BE(at) & 0x7fffffff) % 1000000).padStart(6, "0");
}

let current; // the page, for a screenshot when a step fails
const consoleErrors = [];
const LABS = "http://127.0.0.1:5588"; // tests/fake_elevenlabs.py
const MAIL_PASSWORD = "Boite-2026!"; // tests/smtp_server.py
const LABS_KEY = "sk_fake_elevenlabs";

/** In the page: a microphone that speaks when told, `say(seconds)`, over the hiss of a room. */
function fakeMicrophone() {
  navigator.mediaDevices.getUserMedia = async () => {
    const context = new AudioContext();
    const out = context.createMediaStreamDestination();
    const hiss = context.createBufferSource();
    hiss.buffer = context.createBuffer(
      1,
      context.sampleRate,
      context.sampleRate,
    );
    const noise = hiss.buffer.getChannelData(0);
    noise.forEach((_, i) => (noise[i] = (Math.random() - 0.5) * 0.004));
    hiss.loop = true;
    hiss.connect(out);
    hiss.start();
    const voice = context.createOscillator();
    const loud = context.createGain();
    voice.type = "sawtooth";
    voice.frequency.value = 150;
    loud.gain.value = 0;
    voice.connect(loud).connect(out);
    voice.start();
    window.say = (seconds) => {
      const now = context.currentTime;
      for (let at = 0; at < seconds; at += 0.25) {
        loud.gain.setValueAtTime(0.25, now + at); // a syllable
        loud.gain.setValueAtTime(0, now + at + 0.18);
      }
      loud.gain.setValueAtTime(0, now + seconds);
    };
    window.microphone = out.stream.getTracks()[0];
    return out.stream;
  };
}

(async () => {
  const browser = await chromium.launch({
    args: ["--no-proxy-server"],
  });
  const page = await browser.newPage({
    viewport: { width: 1280, height: 900 },
    deviceScaleFactor: 2, // screenshots are meant for people
  });
  current = page;
  page.on("console", (m) => {
    if (m.type() === "error") consoleErrors.push(m.text());
  });
  page.on("pageerror", (e) => consoleErrors.push(`page error: ${e.stack}`));
  const n = Date.now() % 1e6;
  const email = `e2e${n}@example.fr`;
  const siret = luhnSiret(`8${String(n).padStart(6, "0")}123456`.slice(0, 13));

  // 1. Sign-up (the registry points to a closed port, README: manual entry path)
  await page.goto(`${WEB}/inscription`);
  await page.getByLabel("SIRET de votre entreprise").fill(siret);
  await page.getByLabel("Raison sociale").click();
  await page
    .getByText("annuaire des entreprises ne répond pas", { exact: false })
    .waitFor({ timeout: 20000 });
  await page.getByLabel("Raison sociale").fill("Nettoyage E2E");
  await page.getByLabel("Votre nom").fill("Camille Test");
  await page.getByLabel("E-mail professionnel").fill(email);
  await page.getByLabel("Mot de passe").fill("court");
  const create = page.getByRole("button", { name: "Créer mon compte" });
  if (await create.isEnabled())
    throw new Error("sign-up possible without accepting the terms");
  await page
    .getByLabel("J'accepte, au nom de mon entreprise", { exact: false })
    .check();
  await create.click();
  await page.getByText("Mot de passe : 12 caractères minimum.").waitFor();
  step("terms to accept before sign-up; password rule shown in French");
  await page.getByLabel("Mot de passe").fill("correct-horse-battery");
  await page.getByRole("button", { name: "Créer mon compte" }).click();
  await page.getByText("Vérifiez votre boîte e-mail").waitFor();
  step("sign-up");

  // 2. E-mail verification link (ConsoleMailer writes it in the API log)
  await page.waitForTimeout(500);
  const log = fs.readFileSync(`${S}/api.log`, "utf8");
  const links = [
    ...log.matchAll(/(http:\/\/localhost:3000\/verifier-email\?token=\S+)/g),
  ];
  await page.goto(links[links.length - 1][1]);
  await page.getByText("Adresse e-mail confirmée").waitFor();
  step("e-mail verified");

  // 3. Guard + login with redirect back
  await page.goto(`${WEB}/profil`);
  await page.waitForURL(/\/connexion\?suite=%2Fprofil/);
  await page.getByLabel("E-mail").fill(email);
  await page.getByLabel("Mot de passe").fill("correct-horse-battery");
  await page.getByRole("button", { name: "Se connecter" }).click();
  await page.waitForURL(`${WEB}/profil`);
  await page.getByRole("heading", { name: "Profil de l'entreprise" }).waitFor();
  step("guard redirect + login back to /profil");

  // 4. Profile, one tab per part: watch settings, staff, Excel import
  const tab = (name) => page.getByRole("tab", { name, exact: false }).click();
  await tab("Métiers et veille");
  await page.waitForURL(`${WEB}/profil?onglet=veille`);
  await page
    .getByLabel("Nettoyage de locaux (bureaux, écoles, bâtiments)")
    .check();
  await page
    .getByLabel("Ajouter les codes CPV et mots-clés habituels de ces métiers")
    .check();
  await page.getByLabel("Départements").fill("69, 01");
  await page.getByLabel("Montant maximum (€ HT)").fill("500 000");
  await page.getByRole("button", { name: "Enregistrer", exact: true }).click();
  await page.getByText("Paramètres enregistrés.").waitFor();
  const cpv = await page
    .getByRole("textbox", { name: "Codes CPV" })
    .inputValue();
  if (!cpv.includes("90919200"))
    throw new Error("trade defaults not applied: " + cpv);
  await page.getByLabel("Montant minimum (€ HT)").fill("douze");
  await page.getByRole("button", { name: "Enregistrer", exact: true }).click();
  await page.getByText("Montant illisible").waitFor();
  await page.getByLabel("Montant minimum (€ HT)").fill("");
  step("watch settings saved, CPV pre-selected, bad amount refused");
  await tab("Chiffre d'affaires");
  await page.getByLabel("Exercice N-1").fill("850 000");
  await page.getByLabel("Exercice N-2").fill("790 000");
  await page.getByLabel("Exercice N-3").fill("720 000");
  await page.getByRole("button", { name: "Enregistrer", exact: true }).click();
  await page.getByText("Chiffre d'affaires enregistré.").waitFor();
  await tab("Métiers et veille"); // saving the revenue kept the watch settings
  if (
    !(
      await page.getByRole("textbox", { name: "Codes CPV" }).inputValue()
    ).includes("90919200")
  )
    throw new Error("revenue save lost the CPV codes");
  step("revenue saved in its own tab, watch settings kept");
  // the 8 pieces of information almost every tender asks (US-1.8): each leads to its place
  await page.getByRole("button", { name: /^Remplir : Délais de/ }).click();
  await page.waitForURL(`${WEB}/profil?onglet=engagements`);
  await page
    .getByLabel("Délai de reprise d'une prestation mal faite")
    .fill("24 heures");
  await page
    .getByLabel("Délai de remplacement d'un agent absent")
    .fill("4 heures");
  await page.getByRole("button", { name: "Enregistrer", exact: true }).click();
  await page.getByText("Engagements enregistrés.").waitFor();
  const promisesDone = page.locator("li", {
    hasText: "Délais de reprise et de remplacement",
  });
  await promisesDone.getByText("✓ Rempli").waitFor();
  await page.getByRole("button", { name: "Ajouter une information" }).click();
  await page.getByLabel("Sujet").fill("Véhicules");
  await page.getByLabel("Ce que vous en dites").fill("Trois fourgons");
  await page.getByRole("button", { name: "Ajouter", exact: true }).click();
  await page.getByText("Trois fourgons", { exact: true }).waitFor();
  await tab("Moyens");
  // who leads the work: a name goes to a buyer only once the person agreed
  await page.getByRole("button", { name: "Ajouter une personne" }).click();
  await page.getByLabel("Prénom et nom").fill("Ana Silva");
  await page.getByLabel("Années d'expérience").fill("12");
  await page.setInputFiles(
    "#\\/profile\\/people-cv_file_id",
    `${S}/attestation_urssaf.pdf`, // any PDF will do for a CV
  );
  await page.getByRole("link", { name: "Voir le fichier" }).waitFor();
  await page.getByRole("button", { name: "Ajouter", exact: true }).click();
  await page.getByText("Accord à demander").waitFor();
  await page.getByRole("button", { name: "Modifier Ana Silva" }).click();
  await page.getByLabel("Cette personne accepte", { exact: false }).check();
  await page
    .getByRole("list", { name: "Encadrement" })
    .getByRole("button", { name: "Enregistrer", exact: true })
    .click();
  await page.getByText("Accord à demander").waitFor({ state: "detached" });
  await page
    .getByText("Responsable de chantier · 12 ans d'expérience")
    .waitFor();
  await page.getByRole("button", { name: "Plus tard" }).click();
  await page.getByRole("button", { name: "Voir la liste" }).waitFor();
  step(
    "the 8 useful pieces of information, promises, a site manager with a CV and their agreement, « Plus tard »",
  );
  await page.getByRole("button", { name: "Ajouter une équipe" }).click();
  await page
    .locator("#\\/profile\\/human-resources-qualification")
    .fill("Agent de service");
  await page.locator("#\\/profile\\/human-resources-count").fill("12");
  await page.getByRole("button", { name: "Ajouter", exact: true }).click();
  await page.getByText("× 12").waitFor();
  // the lists imported from Excel (US-1.3): a line already there is skipped, not doubled
  const staffZone = page.locator("label[for='human-resources-import']");
  await staffZone.getByText("Importer votre liste (Excel .xlsx)").waitFor();
  await page.setInputFiles(
    "#human-resources-import",
    `${S}/moyens_humains.xlsx`,
  );
  await page.getByText("moyens_humains.xlsx prêt à être déposé").waitFor();
  await page.getByRole("button", { name: "Importer", exact: true }).click();
  await page
    .getByText(
      "1 ligne(s) de moyens humains importée(s) sur 3 ligne(s). 1 en double, non ajoutée(s).",
    )
    .waitFor();
  await page.getByText("Ligne 4 : effectif illisible : « deux »").waitFor();
  await page
    .getByText("Ligne 2 : déjà dans votre profil : « Agent de service »")
    .waitFor();
  await page.setInputFiles("#equipment-import", `${S}/materiel.xlsx`);
  await page.getByRole("button", { name: "Importer", exact: true }).click();
  await page
    .getByText("2 ligne(s) de matériel importée(s) sur 2 ligne(s).")
    .waitFor();
  await page.getByText("Aspirateur Numatic", { exact: true }).waitFor();
  await page.getByRole("button", { name: "Ajouter un matériel" }).click();
  await page.getByLabel("Type de matériel").waitFor();
  await page.getByLabel("Bruit en dB(A)").waitFor();
  await page.getByRole("button", { name: "Annuler", exact: true }).click();
  // « Modifier » a line in place: the fields are filled, only this line changes
  await page.getByRole("button", { name: "Modifier Laveur de vitres" }).click();
  const editRow = page.locator("li", {
    has: page.getByRole("button", { name: "Modifier Laveur de vitres" }),
  });
  await editRow.getByLabel("Qualification").fill("Laveur de vitres en hauteur");
  await editRow.getByLabel("Nombre").fill("4");
  await editRow.getByRole("button", { name: "Enregistrer" }).click();
  await page
    .getByText("Laveur de vitres en hauteur", { exact: true })
    .waitFor();
  await page.getByText(/^× 4\b/).waitFor();
  await page.screenshot({ path: `${S}/04-moyens-excel.png`, fullPage: true });
  // ADR-107: two lines for the same people are said, one is kept, the total is given once
  await page.getByRole("button", { name: "Ajouter une équipe" }).click();
  await page
    .locator("#\\/profile\\/human-resources-qualification")
    .fill("Agent d'entretien");
  await page.locator("#\\/profile\\/human-resources-count").fill("12");
  await page.getByRole("button", { name: "Ajouter", exact: true }).click();
  await page.getByText("Ces lignes se ressemblent :").waitFor();
  await page.screenshot({ path: `${S}/04-effectif.png`, fullPage: true });
  await page
    .getByRole("button", { name: "Ce sont les mêmes personnes" })
    .click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Garder une seule ligne" })
    .click();
  await page
    .getByText("Ces lignes se ressemblent :")
    .waitFor({ state: "detached" });
  await page.getByLabel("Nombre de personnes dans l'entreprise").fill("17");
  await page
    .locator("form", { has: page.locator("#headcount-total") })
    .getByRole("button", { name: "Enregistrer" })
    .click();
  await page.getByText("Effectif enregistré.").waitFor();
  step(
    "headcount: two lines for the same people brought back to one, the total given once",
  );
  await tab("Références");
  await page.setInputFiles("#ref-import", `${S}/references.xlsx`);
  await page.getByRole("button", { name: "Importer", exact: true }).click();
  await page.getByText("1 référence(s) importée(s) sur 2 ligne(s).").waitFor();
  await page.getByText("Ligne 3 : Client : champ obligatoire").waitFor();
  // « Modifier » a reference: its fields open in place
  await page
    .getByRole("button", { name: /^Modifier .* — Nettoyage des écoles$/ })
    .click();
  await page.getByLabel("Année").fill("2023");
  await page.getByLabel("Contact chez le client").fill("Mme Roy");
  await page.getByLabel("Le client accepte d'être cité").selectOption("yes");
  await page.getByRole("button", { name: "Enregistrer", exact: true }).click();
  await page.getByText(/ · 2023 · .* · contact : Mme Roy$/).waitFor();
  await page.getByText("Peut être cité", { exact: true }).waitFor();
  await page.getByRole("button", { name: "Ajouter une référence" }).waitFor();
  const pct = await page
    .getByRole("heading", { name: /Profil complet à/ })
    .textContent();
  step(
    `staff added, staff/equipment/references imported from Excel (duplicates skipped, errors reported), a line and a reference edited — ${pct}`,
  );

  // 4b. Company identity for DC1/DC2 and the Word layout (P2-06)
  await tab("Identité");
  await page.getByLabel("Téléphone").fill("04 78 00 00 00");
  await page.getByLabel("Signataire (nom et prénom)").fill("Abdraouf Exemple");
  await page.getByLabel("Qualité du signataire").fill("Gérant");
  await page.getByRole("button", { name: "Enregistrer l'identité" }).click();
  await page.getByRole("status").getByText("Enregistré.").waitFor();
  step("company identity saved (phone, signatory)");
  await page.screenshot({ path: `${S}/01-profil.png`, fullPage: true });

  // 5. Vault: upload, the AI cannot read it -> manual confirmation
  await page.getByRole("link", { name: "Coffre-fort", exact: true }).click();
  await page.waitForURL(`${WEB}/coffre-fort`);
  await page.reload(); // hidden routes stay in the DOM (Activity): start from a clean page
  await page.getByLabel("Type de document").selectOption("urssaf_vigilance");
  await page.setInputFiles("#vault-upload", `${S}/attestation_urssaf.pdf`);
  await page.getByRole("button", { name: "Déposer", exact: true }).click();
  await page
    .getByText("n'a pas pu être lu automatiquement", { exact: false })
    .waitFor({ timeout: 30000 });
  const until = new Date(Date.now() + 120 * 86400e3).toISOString().slice(0, 10);
  await page.getByLabel("Valable jusqu'au").fill(until);
  await page.getByRole("button", { name: "Confirmer", exact: true }).click();
  await page.getByText("Valide", { exact: true }).first().waitFor();
  // the certificate of a person: who, and which training (US-1.8)
  await page.getByLabel("Type de document").selectOption("person_certificate");
  await page.setInputFiles("#vault-upload", `${S}/attestation_urssaf.pdf`);
  await page.getByRole("button", { name: "Déposer", exact: true }).click();
  const ofAna = page.locator("section", {
    has: page.getByRole("heading", { name: /^Attestation d'une personne/ }),
  });
  await ofAna
    .getByText("n'a pas pu être lu automatiquement", { exact: false })
    .waitFor({ timeout: 30000 });
  await ofAna.getByLabel("Personne", { exact: true }).fill("Ana Silva");
  await ofAna.getByLabel("Formation", { exact: true }).fill("SST");
  await ofAna.getByLabel("Valable jusqu'au").fill(until);
  await ofAna.getByRole("button", { name: "Confirmer", exact: true }).click();
  await page.getByRole("heading", { name: "SST (Ana Silva)" }).waitFor();
  step(
    "vault: manual confirmation after unavailable AI reading; a person's certificate",
  );

  // 6. Bid + DCE deposit + processing + AI analysis (fake OpenAI-compatible model)
  await page.getByRole("link", { name: "Dossiers", exact: true }).click();
  await page.waitForURL(`${WEB}/dossiers`);
  await page.reload(); // hidden routes stay in the DOM (Activity): start from a clean page
  await page.getByLabel("Intitulé").fill("Nettoyage mairie E2E");
  await page.getByRole("button", { name: "Créer", exact: true }).click();
  await page.waitForURL(/\/dossiers\/[0-9a-f-]+$/);
  const bidUrl = page.url(); // lot 4: the paid relaunch of its analysis
  // Guided dossier (ADR-053): no step open, the next step asks for the DCE first; its button
  // opens the DCE step
  await page.getByRole("heading", { name: "Récupérer le DCE" }).waitFor();
  if (await page.getByRole("tab", { selected: true }).count())
    throw new Error("a new dossier must open with no step open");
  await page.screenshot({
    path: `${S}/02-dossier-nouveau.png`,
    fullPage: true,
  });
  await page
    .getByRole("button", { name: "Récupérer le DCE", exact: true })
    .click();
  await page.getByRole("tab", { name: "DCE", selected: true }).waitFor(); // the step is open
  // A phone greys out a file a site sent with a wrong type (AWS): the picker must show every
  // file; the zone refuses an unsupported name itself and the server checks the content.
  if ((await page.getAttribute("#dce-upload", "accept")) !== null)
    throw new Error("the DCE file picker filters files by type");
  await page.setInputFiles("#dce-upload", `${S}/DCE_mairie.zip`);
  await page
    .getByRole("button", { name: "Déposer le DCE", exact: true })
    .click();
  await page.getByText("Version 1", { exact: true }).waitFor();
  await page
    .getByRole("cell", { name: "DCE/CCTP.pdf", exact: true })
    .waitFor({ timeout: 60000 });
  step("DCE processed in the background, pieces listed");
  // 23/11: a DCE deposited by hand waits for the go; a forgotten piece completes the version
  // (here the same ZIP again: nothing doubles), then « Lancer l'analyse »
  const dceCall = page.getByRole("region", { name: "Analyse du DCE" });
  await dceCall
    .getByText("Le DCE est lu : 5 pièces.")
    .waitFor({ timeout: 60000 });
  if (!(await page.getByLabel(/Des pièces oubliées/).isChecked()))
    throw new Error("an addition must complete the current version by default");
  await page.setInputFiles("#dce-upload", `${S}/DCE_mairie.zip`);
  await page
    .getByRole("button", { name: "Ajouter au DCE", exact: true })
    .click();
  await page
    .getByText("doublon d'un fichier déjà déposé", { exact: false })
    .first()
    .waitFor({ timeout: 60000 });
  if ((await page.getByText(/^Version \d/).allTextContents()).length !== 1)
    throw new Error("forgotten pieces made a new version");
  await dceCall.getByText("Le DCE est lu : 5 pièces.").waitFor();
  await dceCall
    .getByRole("button", { name: /^Lancer l'analyse \(5 pièces\)/ })
    .click();
  step("DCE completed piece by piece, analysis launched on the go");
  // An open step takes the page (ADR-106); the overview, one arrow away, once analysed: four
  // key facts, the next step and its reminders
  const overview = page.getByRole("button", {
    name: "Revenir à la vue d'ensemble du dossier",
  });
  await overview.click();
  await page
    .getByRole("heading", { name: /^Remplir \d+ informations?$/ }) // ADR-100: before the memoir
    .waitFor({ timeout: 90000 });
  for (const tile of [
    "Avis Go / No-Go",
    "Montant",
    "Date limite",
    "Visite du site",
  ])
    await page
      .getByRole("region", { name: "Chiffres clés" })
      .getByText(tile, { exact: true })
      .waitFor();
  await page.getByText("À ne pas oublier").waitFor();
  if (
    (await page
      .getByRole("tab", { name: /Analyse/ })
      .getAttribute("aria-current")) === "step"
  )
    throw new Error("the analysed step is still the current one");
  await page.screenshot({ path: `${S}/02a-apercu.png`, fullPage: true });
  // A reminder opens its line of the analysis, in view
  await page.getByRole("button", { name: /Ajouter : Extrait Kbis/ }).click();
  const piecesBlock = page
    .getByRole("tabpanel", { name: "Analyse" })
    .getByRole("button", { name: /^Ce qu'il faut envoyer/ });
  await piecesBlock.and(page.locator('[aria-expanded="true"]')).waitFor();
  await page.waitForFunction(() => {
    const r = document
      .getElementById("bloc-documents")
      ?.getBoundingClientRect();
    return !!r && r.top >= 0 && r.top < window.innerHeight;
  });
  // The open tab is kept in the address
  await page.goto(`${bidUrl}?onglet=analyse`);
  if (
    (await page
      .getByRole("tab", { name: "Analyse" })
      .getAttribute("aria-selected")) !== "true"
  )
    throw new Error("?onglet=analyse must open the analysis tab");
  // ADR-106: the opinion, then five closed lines, one open at a time, each point with its
  // source; the full analysis is one click away
  const analysisPanel = page.getByRole("tabpanel", { name: "Analyse" });
  const line = (title) =>
    analysisPanel.getByRole("article", { name: title, exact: true });
  const openLine = async (title) => {
    const head = line(title).getByRole("button", { name: title }).first();
    if ((await head.getAttribute("aria-expanded")) !== "true")
      await head.click();
    return line(title);
  };
  // ADR-107: two lots, so no opinion before the company says which one it answers
  await analysisPanel
    .getByRole("heading", { name: "À quel lot répondez-vous ?" })
    .waitFor({ timeout: 90000 });
  if (await analysisPanel.getByText("/100").count())
    throw new Error("an opinion is given before the lot is known");
  const lotChoices = analysisPanel.getByRole("list", {
    name: "Le lot auquel vous répondez",
  });
  const firstLot = await lotChoices.getByRole("button").first().innerText();
  if (!/^Lot 2 : Nettoyage des bureaux\s+Votre métier$/.test(firstLot))
    throw new Error("the lot of the company's trade is not first: " + firstLot);
  await page.screenshot({ path: `${S}/02a-quel-lot.png`, fullPage: true });
  await lotChoices
    .getByRole("button", { name: /^Lot 2 : Nettoyage des bureaux/ })
    .click();
  await analysisPanel
    .getByRole("heading", { name: /^Ce marché / })
    .waitFor({ timeout: 30000 });
  await analysisPanel.getByText("Votre lot", { exact: true }).waitFor();
  await analysisPanel
    .getByRole("button", { name: "Relire le DCE pour ce lot · 2 crédits" })
    .waitFor();
  step("the lot asked before the opinion, the one of its trade first");
  if (await analysisPanel.locator('article [aria-expanded="true"]').count())
    throw new Error("a line of the analysis is open before anyone asked");
  await page.screenshot({ path: `${S}/02b-analyse-notes.png`, fullPage: true });
  await (
    await openLine("À surveiller")
  )
    .getByText("Pénalités de retard prévues au CCAP")
    .waitFor();
  const dates = await openLine("Les dates");
  await dates
    .getByRole("button", { name: /^\[RC\.pdf p\. 1\]/ })
    .first()
    .waitFor();
  if (
    (await analysisPanel
      .locator('article > h3 > button[aria-expanded="true"]')
      .count()) !== 1
  )
    throw new Error("two lines of the analysis are open at once");
  await analysisPanel
    .getByRole("button", { name: "Voir l'analyse complète" })
    .click();
  step(
    "guided dossier: no step open, the next step and its reminders, the key facts, the analysis in five lines, the step kept in the address",
  );
  await analysisPanel
    .getByRole("button", { name: /^Avis Go \/ No-Go/ })
    .waitFor({ timeout: 90000 });
  await analysisPanel
    .getByRole("button", { name: /^Exigences du CCTP/ })
    .click();
  await page.getByText("Nettoyage quotidien des bureaux avant 8h").waitFor();
  await analysisPanel
    .getByRole("button", { name: /^Pièces à fournir/ })
    .click();
  const pieces = page.locator("section", {
    has: page.getByRole("heading", { name: "Pièces à fournir" }),
  });
  const kbis = await pieces
    .locator("tr", { hasText: "Extrait Kbis" })
    .textContent();
  const urssaf = await pieces
    .locator("tr", { hasText: "Attestation de vigilance URSSAF" })
    .textContent();
  if (!kbis.includes("À joindre") || !urssaf.includes("Prête"))
    throw new Error(`vault check wrong: ${kbis} / ${urssaf}`);
  step(
    "analysis shown: Go/No-Go, requirements, vault cross-check (URSSAF available, Kbis missing)",
  );
  await page.screenshot({ path: `${S}/02-analyse.png`, fullPage: true });
  await page.getByRole("button", { name: "[CCTP.pdf p. 2]" }).first().click();
  await page
    .getByRole("dialog")
    .getByText("vitrerie interieure une fois par trimestre", { exact: false })
    .waitFor();
  await page.screenshot({ path: `${S}/03-source.png` });
  await page.getByRole("button", { name: "Fermer" }).click();
  step("clickable source opens the cited page");

  // ADR-068: a comment under a point, the AI reads the DCE again for it, undone in one click
  await analysisPanel
    .getByRole("button", { name: "Revenir à l'essentiel" })
    .click();
  await openLine("Les dates");
  await dates.getByText("Facultative", { exact: true }).waitFor();
  await dates.getByRole("button", { name: "Commenter : Visite" }).click();
  await dates
    .getByLabel("Votre commentaire : Visite")
    .fill("La visite est pour la toiture, pas pour nous.");
  await dates.getByRole("button", { name: "Valider · 1 crédit" }).click();
  await dates
    .getByText("Ne vous concerne pas", { exact: true })
    .waitFor({ timeout: 60000 });
  await dates.getByText("La visite concerne le lot toiture").waitFor();
  await dates.getByText("Mis de côté", { exact: true }).waitFor();
  // The DCE says otherwise: nothing moves until the company insists
  const watch = await openLine("À surveiller");
  await watch.getByRole("button", { name: "Commenter : Attention" }).click();
  await watch
    .getByLabel("Votre commentaire : Attention")
    .fill("Il n'y a pas de pénalités.");
  await watch.getByRole("button", { name: "Valider · 1 crédit" }).click();
  await watch
    .getByRole("button", { name: "Garder ma version" })
    .waitFor({ timeout: 60000 });
  await watch.getByText("Pénalités de retard prévues au CCAP").waitFor();
  await page.screenshot({
    path: `${S}/02c-analyse-commentaires.png`,
    fullPage: true,
  });
  await watch.getByRole("button", { name: "Retirer ce commentaire" }).click();
  await watch
    .getByRole("button", { name: "Garder ma version" })
    .waitFor({ state: "detached" });
  // ADR-074: noted for free, for the next analysis
  const remarks = await openLine("L'analyse se trompe ?");
  await analysisPanel
    .getByRole("button", { name: "Signaler un oubli" })
    .click();
  await analysisPanel
    .getByLabel("Votre commentaire : ce que l'analyse n'a pas vu")
    .fill("Il manque la reprise du personnel.");
  await analysisPanel
    .getByRole("button", { name: "Noter pour plus tard" })
    .click();
  await analysisPanel
    .getByText("Noté pour la prochaine analyse", { exact: true })
    .waitFor();
  await analysisPanel
    .getByRole("button", { name: "Relancer avec mes commentaires · 2 crédits" })
    .waitFor();
  await page.screenshot({
    path: `${S}/02d-analyse-note.png`,
    fullPage: true,
  });
  // On the whole analysis: it runs again with every comment; the correction stays, and each
  // comment says what became of it
  await analysisPanel
    .getByRole("button", { name: "Commenter toute l'analyse" })
    .click();
  await analysisPanel
    .getByLabel("Votre commentaire sur toute l'analyse")
    .fill("Nous répondons seulement au lot 2, le nettoyage.");
  await analysisPanel
    .getByRole("button", { name: "Refaire l'analyse · 2 crédits" })
    .click();
  await analysisPanel.getByText("Analyse en cours", { exact: false }).waitFor();
  await analysisPanel
    .getByText("Elle tient compte de vos 3 commentaires", { exact: false })
    .waitFor();
  await analysisPanel
    .getByRole("heading", { name: /^Ce marché / })
    .waitFor({ timeout: 90000 });
  if (
    await analysisPanel
      .getByRole("button", { name: /^Relire le DCE pour ce lot/ })
      .count()
  )
    throw new Error(
      "the DCE was just read for this lot, and it is asked again",
    );
  await openLine("L'analyse se trompe ?");
  await remarks.getByText("Pris en compte", { exact: true }).waitFor();
  await analysisPanel
    .getByText("Cette analyse a relu vos 3 commentaires : 1 est à vérifier.")
    .waitFor();
  await remarks.getByText("Pas trouvé dans le DCE", { exact: true }).waitFor();
  await page.screenshot({
    path: `${S}/02e-analyse-reprise.png`,
    fullPage: true,
  });
  await openLine("Les dates");
  await dates.getByText("Ne vous concerne pas", { exact: true }).waitFor();
  await dates.getByRole("button", { name: "Annuler la correction" }).click();
  await dates.getByText("Facultative", { exact: true }).waitFor();
  step(
    "analysis commented: a point corrected by the AI, one the DCE contradicts, a free note, the whole analysis run again: the correction stays, each comment is answered",
  );

  // 6a. « À remplir » (ADR-100), before the memoir: a person answered once, kept for the next
  // tenders only with their agreement; the rest may wait
  await page.getByRole("button", { name: "Remplir maintenant" }).click();
  const fillTable = page.locator("#a-remplir");
  const fillRow = (label) => fillTable.getByRole("listitem", { name: label });
  // a tab for each theme, opened on the first one with something to do, how far it is under it
  const fillTab = (name) => fillTable.getByRole("tab", { name });
  await fillTable
    .getByRole("tab", { selected: true, name: /^Équipe 2 à faire/ })
    .waitFor();
  const deputy = fillRow("Suppléant du responsable");
  await deputy
    .getByRole("textbox")
    .fill("Paul Girard, chef d'équipe, 6 ans d'expérience");
  await deputy.getByRole("button", { name: "Enregistrer" }).click();
  await deputy.getByText("Garder pour les prochains dossiers ?").waitFor();
  await deputy.getByRole("button", { name: "Oui" }).click();
  await deputy.getByRole("button", { name: "Oui, elle est d'accord" }).click();
  await deputy.getByText("Gardé : Profil, encadrement").waitFor();
  await fillTab(/^Équipe 1 à faire/).waitFor();
  await page.screenshot({ path: `${S}/03b-a-remplir.png`, fullPage: true });
  await fillTable
    .getByRole("button", { name: /^Suite : Références, \d+ à faire$/ })
    .click();
  await fillRow("Trois chantiers semblables").waitFor();
  if (await deputy.count())
    throw new Error("« À remplir »: two tabs are shown at once");
  step(
    "« À remplir »: the deputy answered once, kept in the profile with their agreement",
  );

  // 6b. Memoir outline (P2-01) and references (P2-02)
  await page
    .getByRole("button", { name: "Rédiger le mémoire sans attendre" })
    .click();
  await page
    .getByRole("button", { name: "Préparer le plan du mémoire" })
    .click();
  await page
    .getByText("Le plan demandé par l'acheteur, repris à l'identique.")
    .waitFor();
  await page.screenshot({ path: `${S}/04-plan-calme.png`, fullPage: true });
  await page.getByRole("button", { name: "Changer le plan" }).click();
  if (
    (await page.getByLabel("Titre du chapitre 2").inputValue()) !==
    "2. Méthodologie"
  )
    throw new Error("imposed outline not kept");
  await page
    .getByRole("tabpanel", { name: "Mémoire" })
    .locator("text=CCTP-1 >> visible=true") // the chip, not the hidden <option>
    .first()
    .waitFor();
  await page
    .getByRole("button", { name: /^Vos chantiers cités en exemple/ })
    .click();
  const refBox = page.getByRole("checkbox", { name: /Nettoyage des écoles/ });
  if (!(await refBox.isChecked()))
    throw new Error("closest reference not selected");
  await page
    .getByLabel("Titre du chapitre 2")
    .fill("2. Méthodologie et organisation");
  await page.getByRole("button", { name: "Enregistrer le plan" }).click();
  await page.getByText("Méthodologie et organisation").waitFor(); // read again as a plan
  await page.reload();
  await page.getByRole("button", { name: "Changer le plan" }).click();
  if (
    (await page.getByLabel("Titre du chapitre 2").inputValue()) !==
    "2. Méthodologie et organisation"
  )
    throw new Error("outline edit not saved");
  await page.screenshot({ path: `${S}/04-plan.png`, fullPage: true });
  await page.getByRole("button", { name: "Fermer", exact: true }).click();
  step(
    "memoir outline: imposed plan kept, requirements attached, reference selected, edit saved",
  );

  // 6c. Drafting chapter by chapter (P2-03): closed lines, then what is asked of the company
  // where it is written (ADR-106); the requirements of the CCTP (P2-04)
  await page.getByRole("button", { name: "Rédiger le mémoire" }).click();
  const memoirPanel = page.getByRole("tabpanel", { name: "Mémoire" });
  const chapterRow = (name) =>
    memoirPanel.getByRole("article", { name, exact: true });
  const openRow = async (name) => {
    const head = chapterRow(name).locator("h3 > button");
    if ((await head.getAttribute("aria-expanded")) !== "true")
      await head.click();
    // one at a time: the row left closes a moment later (it follows the address)
    await memoirPanel
      .locator('article > h3 > button[aria-expanded="true"]')
      .nth(1)
      .waitFor({ state: "detached" });
    return chapterRow(name);
  };
  await memoirPanel
    .getByText(/^\d+ points? à voir avec vous$/)
    .waitFor({ timeout: 90000 });
  await chapterRow("Méthodologie et organisation").waitFor();
  if (
    await memoirPanel
      .locator('article > h3 > button[aria-expanded="true"]')
      .count()
  )
    throw new Error("a chapter is open before anyone asked");
  await page.screenshot({ path: `${S}/05-redaction.png`, fullPage: true });
  await page
    .getByRole("button", { name: /^Voir (le premier|ce point)$/ })
    .click();
  const moyens = chapterRow("Moyens");
  await moyens
    .locator("mark", {
      hasText: "[À COMPLÉTER : nombre d'agents affectés au site]",
    })
    .first()
    .waitFor();
  await moyens.getByText("Il manque", { exact: false }).first().waitFor();
  await moyens
    .getByText("Vous le promettez à l'acheteur.", { exact: false })
    .first()
    .waitFor();
  await page.screenshot({ path: `${S}/05b-chapitre.png`, fullPage: true });
  const matrixCard = memoirPanel.locator("#bloc-conformite");
  await matrixCard.getByText("1 absente").waitFor({ timeout: 90000 });
  await openRow("Exigences du CCTP");
  const missing = matrixCard.locator("li").first();
  if (!(await missing.textContent()).includes("CCTP-3"))
    throw new Error("missing requirement not shown first");
  await missing.getByRole("button", { name: /Compléter ce point/ }).click();
  await matrixCard.getByText("3 couvertes").waitFor({ timeout: 90000 });
  await matrixCard.getByText("0 absente").waitFor();
  await matrixCard.screenshot({ path: `${S}/06-conformite.png` });
  step(
    "memoir drafted per chapter, closed lines, « Voir le premier » opens the question where it is written; missing requirement listed first, « compléter ce point » covers it",
  );

  // 6d. Editing a chapter, highlighted passages, history (P2-05)
  await openRow("Moyens");
  await moyens.getByRole("button", { name: "Écrire moi-même" }).click();
  await moyens
    .getByLabel("Texte du chapitre 1. Moyens")
    .fill(
      "Nous affectons 12 agents au site.\n\n[À COMPLÉTER : nom du chef d'équipe]",
    );
  await moyens
    .getByRole("button", { name: "Enregistrer", exact: true })
    .click();
  await moyens
    .locator("mark", { hasText: "[À COMPLÉTER : nom du chef d'équipe]" })
    .waitFor();
  await openRow("Exigences du CCTP");
  await matrixCard
    .getByText("Le mémoire a été modifié depuis la vérification", {
      exact: false,
    })
    .waitFor();
  await openRow("Moyens");
  await moyens.getByText("Plus sur ce chapitre").click();
  await moyens
    .getByText("Vous avez modifié ce chapitre.", { exact: false })
    .waitFor();
  await moyens.getByText("Historique (3 versions)").click();
  await moyens.getByText("Modifiée par", { exact: false }).waitFor();
  await page.screenshot({ path: `${S}/07-edition.png`, fullPage: true });
  await moyens
    .locator("li", { hasText: "Version 2" })
    .getByRole("button", { name: "Restaurer cette version" })
    .click();
  await moyens
    .getByText("Vous avez modifié ce chapitre.", { exact: false })
    .waitFor({ state: "detached" });
  await moyens
    .getByText("Exigence CCTP-3 : nous la traitons dans ce chapitre.")
    .first()
    .waitFor();
  step(
    "chapter edited (marker highlighted, matrix flagged outdated), earlier version restored",
  );

  // 6d bis. « À remplir » (ADR-100): one table, answered once, kept only when the person says so
  await overview.click(); // the steps follow the drafting
  await page
    .getByRole("heading", {
      name: /^Compléter \d+ informations? pour le mémoire$/,
    })
    .waitFor();
  await page.getByRole("tab", { name: /À remplir.*à compléter/ }).waitFor();
  await page.getByRole("button", { name: "Compléter maintenant" }).click();
  await fillTable.getByRole("button", { name: /À compléter$/ }).click();
  const agentsRow = fillRow("Agents sur ce marché");
  await agentsRow.getByText("dans 2 chapitres du mémoire").waitFor();
  await page.setViewportSize({ width: 390, height: 844 });
  if (
    await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth + 1,
    )
  )
    throw new Error("« À remplir » widens the page on a phone");
  await fillTable.screenshot({ path: `${S}/07b-a-remplir-telephone.png` });
  await page.setViewportSize({ width: 1280, height: 900 });
  // for this market only: no question about the next ones
  await agentsRow.getByRole("textbox").fill("4 agents affectés au site");
  await agentsRow.getByRole("button", { name: "Enregistrer" }).click();
  await agentsRow
    .getByText("Ce dossier seulement", { exact: true }) // not the help's words
    .waitFor({ timeout: 30000 });
  await fillTable.getByRole("button", { name: /^0\s*À compléter$/ }).waitFor();
  // the memoir's promise, accepted once for its two chapters
  await fillTable.getByRole("button", { name: /À confirmer$/ }).click();
  const promiseRow = fillTable
    .getByRole("listitem")
    .filter({ hasText: "Vous acceptez de tenir cet engagement ?" })
    .first();
  await promiseRow.getByRole("button", { name: "J'accepte" }).click();
  await fillTable
    .getByRole("button", { name: /^0\s*À confirmer$/ })
    .waitFor({ timeout: 15000 });
  await fillTable.screenshot({ path: `${S}/07c-a-remplir.png` });
  await page.getByRole("tab", { name: "Mémoire" }).click();
  await openRow("Moyens");
  for (const name of ["Moyens", "Méthodologie et organisation"]) {
    await chapterRow(name) // the second one opens by itself, once the first is read
      .locator('h3 > button[aria-expanded="true"]')
      .waitFor();
    await chapterRow(name)
      .getByText("4 agents affectés au site", { exact: false })
      .first()
      .waitFor({ timeout: 15000 })
      .catch(() => {
        throw new Error(`the marker is still in « ${name} »`);
      });
    await chapterRow(name)
      .getByRole("button", { name: /^C'est bon/ })
      .click();
    await chapterRow(name).getByText("relu", { exact: true }).waitFor();
  }
  await memoirPanel.getByText("Vous avez tout relu.").waitFor();
  await page.screenshot({ path: `${S}/07d-memoire-relu.png`, fullPage: true });
  await overview.click();
  await page.getByRole("tab", { name: /Mémoire.*rédigé/ }).waitFor();
  // the steps are read again just after the answer
  await page
    .getByRole("tab", { name: /À remplir — rempli/ })
    .waitFor({ timeout: 15000 });
  await page
    .getByRole("heading", { name: /^(Compléter|Confirmer) / })
    .waitFor({ state: "detached", timeout: 5000 })
    .catch(() => {
      throw new Error("the steps still ask for missing information");
    });
  step(
    "« À remplir »: one line for two chapters, answered for this market, the memoir's promise accepted, both chapters completed",
  );

  // 6d ter. Chiffrage (ADR-049): the buyer's DQE read, hours typed, the file filled
  await page.getByRole("tab", { name: "Prix" }).click();
  await page.getByRole("button", { name: "Modifier les taux" }).click();
  await page.fill("#rate-hourly", "25");
  await page.fill("#rate-night_pct", "25");
  await page.getByRole("button", { name: "Enregistrer les taux" }).click();
  await page.getByText("25,00 € HT/h · nuit +25 %").waitFor();
  await page.getByRole("button", { name: /^Lire le fichier/ }).click();
  await page
    .getByRole("columnheader", { name: "Prix unitaire HT" })
    .waitFor({ timeout: 60000 });
  await page.getByText("Prix en euros HT").waitFor(); // the file's instructions
  const hoursBox = page.getByLabel("Heures : Hôtel de ville");
  await hoursBox.fill("2,5");
  await hoursBox.press("Tab");
  await page.getByText("62,50 € · 2,5 h × 25,00 €").waitFor();
  await page.getByText("31,25 € · taux + majoration nuit").waitFor(); // 25 € + 25 %
  await page.getByRole("cell", { name: "13 062,50 €" }).waitFor(); // 62,50 × 208 + 31,25 × 2
  // Heures estimées (ADR-062): the surfaces of the CCTP, divided by the company's cadences
  const estimates = page.locator("#heures-estimees");
  await estimates.getByRole("button", { name: /^Lire les surfaces/ }).click();
  await estimates
    .getByText("2 zones · 540 m² à traiter · 2 zones à compléter")
    .waitFor({ timeout: 60000 });
  await estimates.getByText("1 zone proposée", { exact: false }).waitFor(); // not on its page
  await estimates.getByText("CCTP.pdf, p. 3").first().waitFor();
  await page
    .getByText(
      "Estimation : cadence « Bureaux » à saisir, cadence « Sanitaires » à saisir",
    )
    .waitFor();
  await estimates.getByLabel("Bureaux", { exact: true }).fill("250");
  await estimates.getByLabel("Sanitaires", { exact: true }).fill("80");
  await estimates
    .getByRole("button", { name: "Enregistrer ces cadences" })
    .click();
  await page.getByText("Égal à l'estimation").waitFor(); // 500 ÷ 250 + 40 ÷ 80 = the 2,5 h typed
  await estimates.getByText(/environ 650 h par an$/).waitFor();
  const sanitary = estimates.getByLabel("Surface : Sanitaires");
  await sanitary.fill("80");
  await sanitary.press("Tab");
  await page.getByText("Proposé : 3 h par jour").waitFor(); // beside the 2,5 h, never over it
  if ((await hoursBox.inputValue()) !== "2,5")
    throw new Error("a correction of the surfaces changed the hours typed");
  await page
    .getByRole("button", { name: "Voir le calcul : Hôtel de ville" })
    .click();
  await page.getByText("Sanitaires : 80 m² ÷ 80 m²/h = 1 h").waitFor();
  await estimates
    .getByRole("button", { name: "Ajouter une zone à la main" })
    .click();
  await estimates.getByLabel("Local ou zone").fill("Hall");
  await estimates
    .getByLabel("Type de local", { exact: true })
    .selectOption("Bureaux");
  await estimates.getByLabel("Surface (m²)").fill("125");
  await estimates.getByLabel("Passages par an", { exact: true }).fill("260");
  await estimates
    .getByLabel("Ligne de prix", { exact: true })
    .selectOption({ label: "Hôtel de ville (jour) · prestation quotidienne" });
  await estimates.getByRole("button", { name: "Ajouter la zone" }).click();
  await page.getByText("Proposé : 3,5 h par jour").waitFor();
  await page
    .getByRole("button", {
      name: "Reprendre les heures proposées : Hôtel de ville",
    })
    .click();
  await page.getByText("87,50 € · 3,5 h × 25,00 €").waitFor();
  await estimates.screenshot({ path: `${S}/heures-estimees.png` });
  await estimates.getByRole("button", { name: "Retirer la zone Hall" }).click();
  await sanitary.fill("40");
  await sanitary.press("Tab"); // two corrections in a row: both are kept
  await page.getByText("Proposé : 2,5 h par jour").waitFor();
  await hoursBox.fill("");
  await hoursBox.press("Tab");
  await estimates
    .getByRole("button", { name: "Reprendre toutes les heures (1 ligne)" })
    .click();
  await page.getByText("62,50 € · 2,5 h × 25,00 €").waitFor();
  await page.getByRole("cell", { name: "13 062,50 €" }).waitFor();
  await page.setViewportSize({ width: 390, height: 844 });
  const sideways = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  );
  if (sideways > 0) throw new Error(`« Prix » scrolls sideways: ${sideways}px`);
  await page.setViewportSize({ width: 1280, height: 900 });
  step(
    "heures estimées: surfaces read with their page, cadences typed, a zone corrected and one added, the hours taken",
  );
  // an option: priced and written, its total apart from the offer's
  const optionBox = page.getByLabel(
    "Prix unitaire HT : OPTION : Vitrerie haute",
  );
  await optionBox.fill("1,50");
  await optionBox.press("Tab");
  await page.getByRole("cell", { name: "180,00 €" }).first().waitFor(); // 1,50 × 120
  await page.getByText("Total HT de l'offre de base").waitFor();
  await page.getByText("Options, chiffrées à part (hors total)").waitFor();
  await page.getByRole("cell", { name: "13 062,50 €" }).waitFor(); // unchanged by the option
  // ADR-107: the buyer left the quantity of a lump sum empty: it counts for 1, and it is said
  const lumpBox = page.getByLabel(
    "Prix unitaire HT : OPTION : Remise en état après travaux",
  );
  await lumpBox.fill("450");
  await lumpBox.press("Tab");
  await page.getByRole("cell", { name: "450,00 €" }).first().waitFor();
  const [dqeDownload] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: "Télécharger le fichier rempli" }).click(),
  ]);
  await dqeDownload.saveAs(`${S}/dqe_rempli.xlsx`);
  const filledDqe = execFileSync(PY, [
    "-c",
    "import sys, openpyxl; ws = openpyxl.load_workbook(sys.argv[1])['DQE']; print(ws['B5'].value, ws['C5'].value, ws['D5'].value, ws['B6'].value, ws['H5'].value, ws['B7'].value, ws['B9'].value, ws['I9'].value)",
    `${S}/dqe_rempli.xlsx`,
  ])
    .toString()
    .trim();
  if (filledDqe !== "62.5 2.5 25 31.25 =B5 1.5 450 1")
    throw new Error("the DQE was not filled: " + filledDqe);
  await page.screenshot({ path: `${S}/prix.png`, fullPage: true });
  step(
    "chiffrage: the DQE read, hours typed, an option apart, the buyer's own file filled",
  );
  // the filled workbook, read in Pilao as in Excel (ADR-082)
  // (the page left stays in the browser, hidden: only what is on the screen counts)
  const onScreen = (selector) =>
    page.locator(selector).filter({ visible: true }).first();
  await page.getByRole("button", { name: "Voir le fichier rempli" }).click();
  await page.waitForURL("**/fichier/*");
  const priceCell = onScreen('[data-cell="B5"]');
  await priceCell.waitFor({ timeout: 30000 });
  if (!/^62,50?/.test((await priceCell.innerText()).trim()))
    throw new Error(
      "the sheet does not show the price: " + (await priceCell.innerText()),
    );
  await priceCell.click();
  await page.keyboard.press("Shift+ArrowDown");
  await onScreen("text=/Somme\\s: 93,75/").waitFor(); // 62,50 + 31,25
  await page.keyboard.press("Control+f");
  await page.getByLabel("Chercher dans le fichier").fill("vitrerie");
  await page.getByText(/^1 sur \d+$/).waitFor();
  await page.screenshot({ path: `${S}/lecteur-excel.png` });
  await page.getByRole("button", { name: "Plein écran" }).click();
  await page.screenshot({ path: `${S}/lecteur-excel-plein.png` });
  await page.getByRole("button", { name: "Quitter le plein écran" }).click();
  await page.getByRole("button", { name: "← Retour" }).click();
  await page.waitForURL("**/dossiers/*");

  // 6e. Pre-filled DC1 (P2-06)
  await page.getByRole("tab", { name: "Documents" }).click();
  const docsCard = page.locator("section", {
    has: page.getByRole("heading", { name: "Documents remplis par Pilao" }),
  });
  const dc1Row = docsCard.locator("li", {
    hasText: "DC1 — Lettre de candidature",
  });
  await dc1Row.getByRole("button", { name: "Générer" }).click();
  const [dc1Download] = await Promise.all([
    page.waitForEvent("download"),
    dc1Row.getByRole("button", { name: /Télécharger/ }).click(),
  ]);
  await dc1Download.saveAs(`${S}/dc1.docx`);
  const dc1 = docxText(`${S}/dc1.docx`);
  if (
    !dc1.includes("Abdraouf Exemple, Gérant") ||
    !dc1.includes("Téléphone : 04 78 00 00 00") ||
    !dc1.includes("Acheteur : Ville de Lyon")
  )
    throw new Error("DC1 not pre-filled: " + dc1.slice(0, 400));
  step("DC1 generated and downloaded, pre-filled from profile and DCE");

  // 6e bis. What DC1 and DC2 lack, answered there: written in both at once (ADR-078)
  await docsCard.getByRole("button", { name: /^Générer DC2/ }).click();
  const lacks = (doc) =>
    docsCard.getByRole("list", {
      name: new RegExp(`Ce qui manque dans ${doc}`),
    });
  await lacks("DC1").waitFor();
  await lacks("DC2").waitFor();
  const where = "Réponse : Lieu et date";
  await lacks("DC1").getByLabel(where).fill("Lyon, le 5 janvier 2027");
  await lacks("DC1").getByLabel("Le candidat se présente seul").check();
  await docsCard.screenshot({ path: `${S}/documents-manques.png` });
  await page
    .getByRole("button", { name: "Écrire mes 2 réponses dans les documents" })
    .click();
  for (const doc of ["DC1", "DC2"])
    await lacks(doc).getByLabel(where).waitFor({ state: "detached" });
  for (const doc of ["DC1", "DC2"]) {
    const [again] = await Promise.all([
      page.waitForEvent("download"),
      docsCard
        .getByRole("button", { name: new RegExp(`^Télécharger ${doc}`) })
        .click(),
    ]);
    await again.saveAs(`${S}/${doc}-rempli.docx`);
    if (
      !docxText(`${S}/${doc}-rempli.docx`).includes("Lyon, le 5 janvier 2027")
    )
      throw new Error(`the answer is not in ${doc}`);
  }
  const dc2 = docxText(`${S}/DC2-rempli.docx`);
  if (!/Effectif total de l'entreprise\s*:?\s*17\b/.test(dc2))
    throw new Error("the headcount given once is not in DC2: " + dc2);
  step("what DC1 and DC2 lack answered in the dossier, written in both files");

  // 6e bis 2. The pieces the RC asks for, and the buyer's own « acte d'engagement » (ADR-098)
  const askedPieces = page.getByRole("list", { name: "Pièces demandées" });
  const askedRow = (name) => askedPieces.locator("> li", { hasText: name });
  await askedRow("Extrait Kbis")
    .getByText("À joindre", { exact: true })
    .waitFor();
  await askedRow("Détail quantitatif estimatif")
    .getByText("Prête", { exact: true })
    .waitFor();
  await askedRow("Acte d'engagement")
    .getByRole("button", { name: "Remplir : AE.docx" })
    .click();
  const actRow = docsCard.locator("li", {
    hasText: "Acte d'engagement : AE.docx",
  });
  await actRow
    .getByText(/comme dans votre fichier de prix \(DQE\.xlsx\)/)
    .waitFor();
  await actRow.getByText(/IBAN/).first().waitFor(); // left to the company, and said
  await page.screenshot({ path: `${S}/pieces-et-acte.png`, fullPage: true });
  const actLacks = lacks("Acte d'engagement");
  await actLacks.getByLabel("Réponse : Capital social").fill("10 000 €");
  await actRow
    .getByRole("button", { name: "Écrire ma réponse dans les documents" })
    .click();
  await actLacks
    .getByLabel("Réponse : Capital social")
    .waitFor({ state: "detached" });
  // an amount typed by hand that is not the one of the price file is said, then taken back
  await actRow.getByText(/^Corriger une ligne déjà remplie/).click();
  await actRow.getByRole("button", { name: /^Corriger : Montant.*HT/ }).click();
  await actRow.getByLabel(/^Réponse : Montant.*HT/).fill("1 000,00");
  await actRow.getByRole("button", { name: "Enregistrer" }).click();
  await askedRow("Acte d'engagement")
    .getByText(/^À vérifier/)
    .waitFor();
  await actRow
    .getByRole("button", { name: "Reprendre le montant du fichier de prix" })
    .click();
  await actRow.getByText(/comme dans votre fichier de prix/).waitFor();
  const [actDownload] = await Promise.all([
    page.waitForEvent("download"),
    actRow.getByRole("button", { name: /^Télécharger/ }).click(),
  ]);
  if (actDownload.suggestedFilename() !== "AE - rempli.docx")
    throw new Error("name of the act: " + actDownload.suggestedFilename());
  await actDownload.saveAs(`${S}/ae-rempli.docx`);
  const actText = docxText(`${S}/ae-rempli.docx`);
  for (const words of [
    "Pouvoir adjudicateur : Hôpital Exemple", // the buyer's text, as it was
    "10 000 €",
    "IBAN : ……", // never written
  ])
    if (!actText.includes(words))
      throw new Error(`the filled act lacks « ${words} »: ${actText}`);
  step(
    "the pieces the RC asks for with their state, the buyer's act filled, its amount checked against the price file",
  );

  // 6e ter. A passage of the memoir touched, corrected in place, then put back (ADR-078)
  await page.getByRole("tab", { name: "Mémoire" }).click();
  const chapter = await openRow("Méthodologie et organisation");
  const passageOf = (text) => chapter.locator("p", { hasText: text }).first();
  await passageOf("intervenir sous 2 heures").click();
  await chapter
    .getByLabel("Ce qu'il faut changer dans ce passage")
    .fill(
      "« intervenir sous 1 heure » au lieu de « intervenir sous 2 heures »",
    );
  await chapter.getByRole("button", { name: /^Corriger ce passage/ }).click();
  await chapter.getByText("Changé par Pilao").waitFor({ timeout: 60000 });
  await chapter.locator("ins", { hasText: "1" }).first().waitFor(); // the new words shown
  await chapter.screenshot({ path: `${S}/memoire-corrige.png` });
  await chapter.getByRole("button", { name: "Annuler", exact: true }).click();
  await chapter.getByText("Changé par Pilao").waitFor({ state: "detached" });
  await passageOf("intervenir sous 2 heures").waitFor();
  step("a passage of the memoir corrected as asked, then put back");

  // 6e quater. The reader who did not write it, and what the DCE does not agree on (ADR-108)
  const memoirReading = memoirPanel.locator("#bloc-relecture");
  await openRow("Relecture");
  await memoirReading
    .getByRole("button", { name: "Relire de nouveau" })
    .click();
  for (const gone of [
    "Le texte a changé depuis cette note.",
    "Relecture en cours…",
  ])
    await memoirReading
      .getByText(gone)
      .waitFor({ state: "detached", timeout: 60000 });
  await memoirReading.getByText("6,5 / 10").waitFor({ timeout: 60000 });
  await memoirReading.getByText("Trop général").first().waitFor();
  await memoirReading.screenshot({ path: `${S}/memoire-relecture.png` });
  const general = memoirReading.locator("li li", {
    hasText: "Notre organisation pour ce marché",
  });
  const generalBefore = await general.count();
  await general
    .last()
    .getByRole("button", { name: /^Corriger ce passage/ })
    .click();
  await general.nth(generalBefore - 1).waitFor({
    state: "detached",
    timeout: 60000,
  }); // corrected: it leaves the list
  const corrected = await openRow("Moyens"); // and waits in its chapter, to keep or undo
  await corrected.getByText("Notre organisation pour la mairie").waitFor();
  await corrected.getByRole("button", { name: "Garder", exact: true }).click();
  await corrected.getByText("Changé par Pilao").waitFor({ state: "detached" });
  await openRow("Ce que Pilao a remarqué dans le DCE");
  const noticed = memoirPanel.locator("#bloc-preparation");
  await noticed
    .getByText("La vitrerie trimestrielle peut-elle être faite après 8 h ?")
    .waitFor();
  await noticed.screenshot({ path: `${S}/memoire-remarque.png` });
  await noticed.getByRole("button", { name: /CCTP\.pdf p\. 1/ }).click();
  await page.getByRole("dialog").waitFor();
  await page.keyboard.press("Escape");
  step(
    "the memoir scored by criterion, a sentence too general corrected from there; a question for the buyer, with its page",
  );

  // 6f. Export of the complete folder, warnings first (P2-07)
  await page.getByRole("tab", { name: "Envoi" }).click();
  const exportCard = page.locator("section", {
    has: page.getByRole("heading", { name: "Export", exact: true }),
  });
  // its look first (ADR-108): the compact one, proposed because the pages are limited
  const look = exportCard.locator("#bloc-mise-en-page");
  await look
    .getByText("Compact, proposé car le règlement limite le mémoire à 10 pages")
    .waitFor();
  await look.locator("h3 > button").click();
  await look.getByRole("radio", { name: /^Moderne/ }).check();
  await look.getByRole("checkbox", { name: "Sommaire" }).uncheck();
  await look.screenshot({ path: `${S}/memoire-mise-en-page.png` });
  await look.locator("h3 > button").click();
  await look.getByText("Moderne, avec page de garde").waitFor();
  await exportCard
    .getByRole("button", { name: "Dossier complet (.zip)" })
    .click();
  await exportCard
    .getByRole("alertdialog")
    .getByText("La matrice de conformité date d'avant", { exact: false })
    .waitFor();
  await exportCard.getByRole("button", { name: "Exporter quand même" }).click();
  const zipButton = exportCard.getByRole("button", { name: /^Télécharger/ });
  await zipButton.waitFor({ timeout: 120000 });
  await exportCard.getByText(/^\d+ pages?$/).waitFor(); // counted on the PDF
  await exportCard.screenshot({ path: `${S}/08-export.png` });
  const [zipDownload] = await Promise.all([
    page.waitForEvent("download"),
    zipButton.click(),
  ]);
  await zipDownload.saveAs(`${S}/dossier.zip`);
  // ADR-051: the memoir written into the buyer's own frame
  await exportCard
    .getByText("cadre de mémoire à compléter", { exact: false })
    .waitFor();
  await exportCard
    .getByRole("button", {
      name: "Mémoire dans le cadre de l'acheteur (.docx)",
    })
    .click();
  await exportCard.getByRole("button", { name: "Exporter quand même" }).click();
  const frameRow = exportCard
    .locator("li")
    .filter({ hasText: "Mémoire dans le cadre de l'acheteur" });
  const frameButton = frameRow.getByRole("button", { name: /^Télécharger/ });
  await frameButton.waitFor({ timeout: 120000 });
  const [frameDownload] = await Promise.all([
    page.waitForEvent("download"),
    frameButton.click(),
  ]);
  await frameDownload.saveAs(`${S}/cadre.docx`);
  const framed = docxText(`${S}/cadre.docx`);
  if (
    !framed.includes("Nom du candidat : Nettoyage E2E") ||
    !framed.includes("CADRE DE MEMOIRE TECHNIQUE") ||
    framed.indexOf("1. Moyens humains et materiels") >
      framed.indexOf("2. Methodologie et organisation")
  )
    throw new Error(
      "the buyer's frame was not filled: " + framed.slice(0, 400),
    );
  step(
    "memoir written into the buyer's frame: the candidate's name, the boxes kept",
  );
  // The steps follow the work done: the dossier is exported, it waits for its deposit
  await page.getByRole("tab", { name: "Envoi" }).click();
  await page.getByRole("tab", { name: /Envoi.*à déposer/ }).waitFor();
  const names = zipNames(`${S}/dossier.zip`);
  for (const expected of [
    "01 - Mémoire technique.docx",
    "01 - Mémoire technique.pdf",
    "02 - Pièces administratives/DC2 — Déclaration du candidat.docx",
    "LISEZ-MOI.txt",
  ])
    if (!names.includes(expected))
      throw new Error(`${expected} missing from the ZIP: ${names.join(", ")}`);
  if (
    !names.some((n) =>
      n.startsWith("03 - Attestations/Attestation de vigilance URSSAF"),
    )
  )
    throw new Error("valid URSSAF attestation missing from the ZIP");
  step(
    `complete folder exported after warnings: ${names.length} files (Word, PDF, forms, attestation)`,
  );
  await page
    .locator("h1 + p")
    .filter({ visible: true })
    .getByText("Ville de Lyon")
    .waitFor({ timeout: 15000 });
  const subtitle = await page
    .locator("h1 + p")
    .filter({ visible: true })
    .textContent();
  if (!subtitle.includes("Ville de Lyon"))
    throw new Error("bid not pre-filled: " + subtitle);
  step("bid pre-filled from the DCE: " + subtitle);

  // 6g. Consultations (ADR-052): « Ma liste de prix », a general contractor's request for
  // a quote on the cleaning of a lot, its other rubriques set aside, the quote in PDF
  await page.goto(`${WEB}/profil?onglet=chiffre-affaires`);
  await page.getByRole("heading", { name: "Ma liste de prix" }).waitFor();
  await page
    .getByLabel("Prestation 1", { exact: true })
    .fill("Nettoyage de fin de chantier avant OPR");
  await page.getByLabel("Unité de la prestation 1").selectOption("m²");
  await page.getByLabel("Prix HT de la prestation 1").fill("1,50");
  await page.getByRole("button", { name: "Enregistrer la liste" }).click();
  await page.getByText("Liste enregistrée.").waitFor();
  // 25/11: the documents first; Pilao fills the card and reads the price file it found
  await page.goto(`${WEB}/dossiers?nouveau=1`);
  await page.getByLabel("Consultation d'une entreprise (devis)").check();
  if (await page.locator("#bid-title").count())
    throw new Error(
      "a consultation still asks for its title before its documents",
    );
  await page.setInputFiles("#consultation-upload", `${S}/consultation.zip`);
  await page
    .getByRole("button", { name: "Créer et lire les documents" })
    .click();
  await page.waitForURL(/\/dossiers\/[0-9a-f-]+\?onglet=dce$/);
  await page.getByRole("heading", { name: "La consultation" }).waitFor();
  await page
    .getByRole("cell", { name: "DPGF lot 16.xlsx", exact: true })
    .waitFor({ timeout: 60000 });
  await page
    .getByRole("heading", { name: "Annexe du lycée — nettoyage" })
    .waitFor({ timeout: 60000 });
  await page.getByText("Entreprise générale Exemple").first().waitFor();
  await page.getByText("(lu dans Demande de prix.pdf, p. 1)").first().waitFor();
  await page.getByText("Lycée du Parc, 1 boulevard Anatole France").waitFor();
  await page.getByText("EG-26-016").first().waitFor();
  // the phone number the model gave is not the one written: dropped, to fill by hand
  if (await page.getByText("04 72 99 99 99").count())
    throw new Error(
      "a phone number not written in the documents reached the card",
    );
  await page.getByText("À compléter").first().waitFor();
  await page.screenshot({
    path: `${S}/consultation-fiche.png`,
    fullPage: true,
  });
  await page.getByRole("button", { name: "Compléter", exact: true }).click();
  await page.fill("#c-contact_phone", "04 72 00 00 00");
  await page.fill("#c-lot", "Lot 16");
  await page.getByRole("button", { name: "Enregistrer", exact: true }).click();
  await page.getByText("04 72 00 00 00").waitFor();
  const consultTabs = await page.getByRole("tab").allTextContents();
  for (const name of ["Documents reçus", "Prix", "Devis"])
    if (!consultTabs.some((t) => t.includes(name)))
      throw new Error(
        `the consultation has no « ${name} » tab: ${consultTabs}`,
      );
  if (consultTabs.some((t) => /Analyse|Mémoire/.test(t)))
    throw new Error("a consultation shows the tender's tabs: " + consultTabs);
  await page.getByRole("tab", { name: "Prix" }).click();
  // the one price file found is read at once, paid by the reading of the documents
  await page.getByText("Le fichier de prix est un autre document ?").waitFor();
  await page
    .getByText("prix de votre liste : Nettoyage de fin de chantier avant OPR")
    .first()
    .waitFor({ timeout: 60000 });
  // the plasterwork is not the company's: set aside, not shown, neither priced nor counted
  await page.getByText("1 rubrique mise de côté n'est pas affichée").waitFor();
  if (await page.getByText("Cloisons", { exact: true }).count())
    throw new Error("a rubrique set aside is still shown");
  await page.getByRole("button", { name: "1 rubrique chiffrée sur 2" }).click();
  const plaster = page.getByRole("checkbox", { name: "4 Plâtrerie" });
  if (await plaster.isChecked())
    throw new Error("the plasterwork rubrique was not set aside");
  await page.screenshot({ path: `${S}/consultation-rubriques.png` });
  // taken back from the list it shows again, then it is set aside again
  await plaster.check();
  await page.getByText("Cloisons", { exact: true }).waitFor();
  await plaster.uncheck();
  await page.getByText("1 rubrique mise de côté n'est pas affichée").waitFor();
  await page.getByRole("button", { name: "Fermer", exact: true }).click();
  await page.getByRole("cell", { name: "7 500,00 €" }).last().waitFor(); // 1,50 × 2 × 2 500
  await page.screenshot({ path: `${S}/consultation-prix.png`, fullPage: true });
  await page.getByRole("tab", { name: "Devis" }).click();
  await page.getByRole("button", { name: /^Préparer le devis/ }).click();
  const year = new Date().getFullYear();
  await page
    .getByRole("heading", { name: `Devis n° D-${year}-0001` })
    .waitFor({ timeout: 90000 });
  await page.getByText("9 000,00 €").waitFor(); // 7 500 € HT + 20 %
  await page.getByText("(CCTP lot 16.pdf, p. 2)").waitFor();
  if (await page.getByText("Peinture des plafonds").count())
    throw new Error("a bullet citing a page not sent reached the quote");
  const [quotePdf] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: "Télécharger le PDF" }).click(),
  ]);
  await quotePdf.saveAs(`${S}/devis.pdf`);
  if (
    !fs
      .readFileSync(`${S}/devis.pdf`)
      .subarray(0, 5)
      .equals(Buffer.from("%PDF-"))
  )
    throw new Error("the quote is not a PDF");
  const [quoteWord] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: "Télécharger le Word" }).click(),
  ]);
  await quoteWord.saveAs(`${S}/devis.docx`);
  const quoteText = docxText(`${S}/devis.docx`);
  for (const expected of [
    `DEVIS\nN° D-${year}-0001`,
    "Entreprise générale Exemple",
    "À l'attention de Mme Exemple",
    "contact@eg-exemple.fr",
    "Nettoyage avant OPR",
    "Total TTC",
  ])
    if (!quoteText.includes(expected))
      throw new Error(`the quote lacks « ${expected} »`);
  if (quoteText.includes("Cloisons"))
    throw new Error("a line set aside reached the quote");
  // the company numbers its quotes in its office software: its own number (25/11)
  await page.fill("#quote-number", "EG-2026-118");
  await page
    .getByRole("button", { name: "Enregistrer et refaire le devis" })
    .click();
  await page
    .getByRole("heading", { name: "Devis n° EG-2026-118" })
    .waitFor({ timeout: 90000 });
  await page.getByText(`Numéro de votre série : D-${year}-0001`).waitFor();
  // 30/11: a line the company adds to its quote, kept in its price list
  await page.getByRole("button", { name: "Ajouter une ligne" }).click();
  await page
    .getByLabel("Désignation de la ligne 1")
    .fill("Évacuation des déchets");
  await page.getByLabel("Prix unitaire HT de la ligne 1").fill("250");
  await page.getByLabel("Garder dans ma liste de prix").check();
  await page
    .getByRole("button", { name: "Enregistrer et refaire le devis" })
    .click();
  await page.getByText("9 300,00 €").waitFor({ timeout: 90000 }); // (7 500 + 250) HT + 20 %
  // a lump-sum quote, without documents: its lines, the next number, one global price
  await page.goto(`${WEB}/dossiers?nouveau=1`);
  await page.getByLabel("Consultation d'une entreprise (devis)").check();
  await page.getByRole("button", { name: "Créer sans documents" }).click();
  await page.waitForURL(/\/dossiers\/[0-9a-f-]+$/);
  await page.getByRole("tab", { name: "Devis" }).click();
  await page.getByRole("heading", { name: "Lignes du devis" }).waitFor();
  const proposed = await page.locator("#quote-number-new").inputValue();
  if (proposed !== "EG-2026-119")
    throw new Error("the next quote does not follow EG-2026-118: " + proposed);
  await page.getByRole("button", { name: "Ajouter une ligne" }).click();
  await page
    .getByLabel("Désignation de la ligne 1")
    .fill("Nettoyage de fin de chantier");
  await page.getByLabel("Prix unitaire HT de la ligne 1").fill("1 200");
  const kept = page.getByLabel("Ajouter depuis ma liste de prix");
  const keptValue = await kept
    .locator("option", { hasText: "Évacuation des déchets" })
    .getAttribute("value");
  await kept.selectOption(keptValue);
  await page.getByLabel(/Afficher seulement le prix global/).check();
  await page.screenshot({ path: `${S}/devis-forfait.png`, fullPage: true });
  await page.getByRole("button", { name: /^Préparer le devis/ }).click();
  await page
    .getByRole("heading", { name: "Devis n° EG-2026-119" })
    .waitFor({ timeout: 90000 });
  await page.getByText("1 740,00 €").waitFor(); // (1 200 + 250) HT + 20 %
  const [lumpWord] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: "Télécharger le Word" }).click(),
  ]);
  await lumpWord.saveAs(`${S}/devis-forfait.docx`);
  const lumpText = docxText(`${S}/devis-forfait.docx`);
  for (const expected of [
    "DEVIS\nN° EG-2026-119",
    "Nettoyage de fin de chantier",
    "Évacuation des déchets",
    "Prix global et forfaitaire HT",
  ])
    if (!lumpText.includes(expected))
      throw new Error(`the lump-sum quote lacks « ${expected} »`);
  if (lumpText.includes("PU HT"))
    throw new Error("the lump-sum quote shows its unit prices");
  await page.screenshot({
    path: `${S}/consultation-devis.png`,
    fullPage: true,
  });
  step(
    "consultation: created from its documents (card read with its pages, a phone number not written dropped and typed), price file read at once, plasterwork set aside, cleaning prefilled, quote D-…-0001 in PDF and Word, then the company's own number, a line added and kept in the price list, a lump-sum quote without documents numbered EG-2026-119 with one global price",
  );

  // 7. Knowledge base: upload, indexing, search
  await page
    .getByRole("link", { name: "Base documentaire", exact: true })
    .click();
  await page.waitForURL(`${WEB}/documents`);
  await page.reload(); // hidden routes stay in the DOM (Activity): start from a clean page
  await page.setInputFiles("#kb-upload", `${S}/memoire_2025.docx`);
  await page.getByRole("button", { name: "Déposer", exact: true }).click();
  await page.getByText("Prêt", { exact: true }).waitFor({ timeout: 60000 });
  // sent with the wrong type: corrected without sending it again, then put back
  for (const [from, to] of [
    ["past_memoir", "qse_policy"],
    ["qse_policy", "past_memoir"],
  ]) {
    await page
      .getByRole("button", { name: /^Modifier le type de/ })
      .first()
      .click();
    const select = page.getByRole("combobox", {
      name: "Type de memoire_2025.docx",
      exact: true,
    });
    if ((await select.inputValue()) !== from)
      throw new Error(`type ${from} expected`);
    await select.selectOption(to);
    await page
      .getByRole("button", { name: "Enregistrer", exact: true })
      .click();
    await page
      .getByText(to === "qse_policy" ? "Politique QSE ·" : "Ancien mémoire ·", {
        exact: false,
      })
      .first()
      .waitFor();
  }
  await page.getByLabel("Recherche").fill("autolaveuses");
  await page.getByRole("button", { name: "Rechercher", exact: true }).click();
  await page
    .getByText("monobrosses professionnelles", { exact: false })
    .waitFor();
  step("knowledge base: indexed, type corrected, searchable");

  // 7b. Profile pre-filled from the memoir, after review (US-1.6)
  await page.goto(`${WEB}/profil?onglet=moyens`);
  await page.getByRole("button", { name: "Lire mes documents" }).click();
  const tennant = page.getByLabel("Matériel — Autolaveuse Tennant T5", {
    exact: true,
  });
  await tennant.waitFor({ timeout: 60000 });
  if ((await page.getByLabel("Qualification — Agent de service").count()) > 0)
    throw new Error("a staff line already in the profile was proposed again");
  await page.getByLabel("Nombre — Chef d'équipe").fill("2");
  await page.getByLabel("Retenir Chef d'équipe").check();
  for (const [group, row] of [
    ["Moyens humains", page.getByLabel("Nombre — Chef d'équipe")],
    ["Matériel", tennant],
  ]) {
    await page
      .getByRole("region", { name: group })
      .getByRole("button", { name: /Ajouter les lignes cochées/ })
      .click();
    await row.waitFor({ state: "detached" });
  }
  await page.getByText("1 ligne ajoutée au profil.").waitFor();
  const panel = page.getByRole("tabpanel");
  await panel.getByText("Autolaveuse Tennant T5").waitFor();
  await panel.getByText("Chef d'équipe", { exact: true }).waitFor();
  await page.screenshot({
    path: `${S}/07b-pre-remplissage.png`,
    fullPage: true,
  });
  step(
    "profile pre-filled from the memoir: equipment and staff added after review",
  );

  // 9. Watch: notices through the importer path, pre-filtered and scored (P3-01..P3-04)
  const inDays = (d) => new Date(Date.now() + d * 86400000).toISOString();
  const notice = (id, title, cpv, dep, amount) => ({
    source: "boamp",
    source_id: `E2E-${n}-${id}`,
    title: `${title} ${n}`,
    buyer_name: "Ville de Lyon",
    procedure: "Procédure adaptée",
    cpv_codes: [cpv],
    departments: [dep],
    estimated_amount_eur: amount,
    published_at: inDays(-1),
    deadline_at: inDays(15),
    notice_url: `https://www.boamp.fr/avis/detail/E2E-${n}-${id}`,
  });
  fs.writeFileSync(
    `${S}/annonces.json`,
    JSON.stringify([
      notice(
        1,
        "Nettoyage des locaux de la médiathèque",
        "90911200",
        "69",
        150000,
      ),
      notice(2, "Vitrerie de la piscine municipale", "90911300", "01", 40000),
      notice(3, "Travaux de voirie", "45233140", "69", 300000),
      notice(4, "Nettoyage du lycée", "90911200", "75", 90000),
    ]),
  );
  const loaded = execFileSync(
    PY,
    ["-m", "app.cli", "load-tenders", `${S}/annonces.json`],
    { cwd: `${__dirname}/../../api` },
  ).toString();
  if (!loaded.includes("4 créée(s)"))
    throw new Error("load-tenders: " + loaded);
  await page.getByRole("link", { name: "Annonces", exact: true }).click();
  await page.waitForURL(`${WEB}/annonces`);
  const media = `Nettoyage des locaux de la médiathèque ${n}`;
  // Open notices of earlier runs match this company too: look at this run's own.
  const mediaItem = page.locator("li", {
    has: page.getByRole("heading", { name: media }),
  });
  for (let i = 0; i < 30; i++) {
    await page.reload();
    await page.getByRole("heading", { name: media }).waitFor();
    if ((await mediaItem.getByText("82 / 100").count()) > 0) break;
    await page.waitForTimeout(1000);
  }
  await mediaItem.getByText("82 / 100").waitFor();
  await mediaItem.getByText("Cœur de métier dans votre département.").waitFor();
  if ((await page.getByText(`Travaux de voirie ${n}`).count()) > 0)
    throw new Error("an unrelated notice passed the pre-filter");
  if ((await page.getByText(`Nettoyage du lycée ${n}`).count()) > 0)
    throw new Error("a notice outside the departments passed the pre-filter");
  await page.screenshot({ path: `${S}/09-annonces.png`, fullPage: true });
  const vitrerie = page.locator("li", {
    has: page.getByRole("heading", {
      name: `Vitrerie de la piscine municipale ${n}`,
    }),
  });
  await vitrerie.getByRole("button", { name: "Écarter" }).click();
  await vitrerie.getByLabel("Raison").selectOption("Trop petit");
  await vitrerie.getByRole("button", { name: "Confirmer" }).click();
  await vitrerie.waitFor({ state: "detached" });
  await page.getByRole("tab", { name: "Écartées" }).click();
  await page.getByText("Écartée : Trop petit").waitFor();
  await page.getByRole("tab", { name: "À traiter" }).click();
  // « Qui a gagné avant » (ADR-096): on the notice, then in its dossier without a new search
  await mediaItem.getByRole("button", { name: "Qui a gagné avant ?" }).click();
  const formerly = mediaItem.getByRole("region", { name: "Marché d'avant" });
  await formerly.getByText("SIRET 55210055400013").waitFor(); // no registry here: its number
  await formerly.getByText("400 000 € HT").waitFor();
  await formerly.getByText("soit 100 000 € par an").waitFor();
  await formerly.getByText("Finit bientôt").waitFor();
  await formerly.getByText("7 offres reçues").waitFor();
  const listed = formerly.getByRole("link", {
    name: "Ministère de l'Économie",
  });
  if (
    !(await listed.getAttribute("href")).startsWith(
      "https://data.economie.gouv.fr/",
    )
  )
    throw new Error("the public source of the past contract is not linked");
  await mediaItem
    .getByRole("region", { name: "Autres marchés" })
    .getByText("Avis publié le 1 mars 2024")
    .waitFor(); // only the day of the notice is known
  await mediaItem
    .getByText("Lot 1 : VITRES ET CIE pour 61 000 euros HT")
    .waitFor();
  await page.screenshot({ path: `${S}/09b-gagnant.png`, fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  if (
    await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth + 1,
    )
  )
    throw new Error("the past contracts make the phone's page too wide");
  await formerly.scrollIntoViewIfNeeded();
  await page.screenshot({ path: `${S}/09b-gagnant-telephone.png` });
  await page.setViewportSize({ width: 1280, height: 900 });
  await mediaItem.getByRole("button", { name: "Suivre" }).click();
  await page.waitForURL(/\/dossiers\/[0-9a-f-]+$/);
  await page.getByRole("heading", { name: media }).waitFor();
  await page.getByRole("button", { name: /^Qui a gagné avant/ }).click();
  await page
    .getByRole("region", { name: "Marché d'avant" })
    .getByText("400 000 € HT")
    .waitFor();
  await page.screenshot({ path: `${S}/09c-gagnant-dossier.png` });
  await page.getByRole("button", { name: /^Qui a gagné avant/ }).click();
  step(
    "notices pre-filtered (area, CPV) and scored; one dismissed with a reason, one followed",
  );
  step(
    "who won before: the company, the amount, the end of its contract and the public source",
  );

  // 10. Result of a bid (US-5.4) and dashboard (US-5.3): once deposited, the next step asks
  // for the result; its detail is in the last step
  await page
    .getByLabel("Statut", { exact: true })
    .filter({ visible: true })
    .selectOption("submitted");
  await page.getByRole("heading", { name: "Noter le résultat" }).waitFor();
  await page.getByRole("button", { name: "Marché gagné" }).waitFor();
  await page.getByRole("tab", { name: "Envoi" }).click();
  await page.getByLabel("Montant proposé (€ HT)").fill("148 000");
  await page.getByLabel("Classement").fill("1");
  await page
    .getByLabel("Notes obtenues, retours de l'acheteur")
    .fill("Technique 52/60");
  await page.getByRole("button", { name: "Enregistrer le résultat" }).click();
  await page.getByRole("status").getByText("Enregistré.").waitFor();
  // P4-02: time spent with Pilao, against the usual time, and an idea for the team
  await page.getByLabel("Avec Pilao (heures)").fill("2h30");
  await page.getByLabel("Habituellement, sans Pilao (heures)").fill("8");
  await page
    .locator("form", { has: page.getByLabel("Avec Pilao (heures)") })
    .getByRole("button", { name: "Enregistrer" })
    .click();
  await page.getByText("Temps gagné sur ce dossier : 5 h 30 (69 %)").waitFor();
  await page.getByRole("button", { name: "Votre avis" }).click();
  const dialog = page.getByRole("dialog", { name: "Votre avis" });
  await dialog.getByLabel("C'est…").selectOption("idea");
  await dialog
    .getByLabel("Votre message")
    .fill("Pouvoir dupliquer un ancien dossier.");
  await dialog.getByRole("button", { name: "Envoyer" }).click();
  await dialog
    .getByText("Merci ! L'équipe Pilao lit chaque message.")
    .waitFor();
  await dialog.getByRole("button", { name: "Fermer" }).click();
  await page
    .getByRole("link", { name: "Tableau de bord", exact: true })
    .click();
  await page.waitForURL(`${WEB}/tableau-de-bord`);
  await page.reload();
  await page.getByRole("heading", { name: /^Bonjour/ }).waitFor();
  await page
    .getByRole("heading", { name: "Nouvelles annonces pour vous" })
    .waitFor();
  // the followed notice is now a dossier whose offer awaits its result
  const followed = page.getByRole("listitem").filter({
    has: page.getByRole("link", { name: media }),
  });
  await followed.getByText("Résultat attendu").first().waitFor();
  // the first dossier, analysed and drafted earlier, says what is left to do
  await page
    .getByRole("listitem")
    .filter({ has: page.getByRole("link", { name: "Nettoyage mairie E2E" }) })
    .getByText("Prochaine étape : relire, exporter puis déposer l'offre.")
    .waitFor();
  const results = page.locator("section", {
    has: page.getByRole("heading", { name: "Vos résultats" }),
  });
  await results
    .locator("div", { has: page.getByText("Temps gagné", { exact: true }) })
    .getByText("5 h 30", { exact: true })
    .waitFor();
  await results
    .locator("div", { has: page.getByText("Offres déposées", { exact: true }) })
    .getByText("1", { exact: true })
    .waitFor();
  await page.screenshot({
    path: `${S}/10-tableau-de-bord.png`,
    fullPage: true,
  });
  step(
    "result and time saved recorded, idea sent; dashboard: dossier awaiting its result, 1 offer, 5 h 30 saved",
  );

  // 11. GDPR: full export, then a deletion scheduled and cancelled (ADR-026)
  await page.getByRole("link", { name: "Profil", exact: true }).click();
  await page.waitForURL(`${WEB}/profil`);
  await page.goto(`${WEB}/profil?onglet=donnees`); // the tab is in the address
  await page.getByRole("button", { name: "Préparer un export" }).click();
  const exportButton = page.getByRole("button", {
    name: /^Télécharger l'export du/,
  });
  for (let i = 0; i < 60 && (await exportButton.count()) === 0; i++) {
    await page.waitForTimeout(1000);
    await page.reload();
  }
  const [exportDownload] = await Promise.all([
    page.waitForEvent("download"),
    exportButton.click(),
  ]);
  await exportDownload.saveAs(`${S}/export.zip`);
  const exported = zipNames(`${S}/export.zip`);
  if (
    !exported.includes("donnees.json") ||
    !exported.some((n) => n.startsWith("fichiers/"))
  )
    throw new Error("export incomplete: " + exported.join(", "));
  await page
    .getByLabel("Pour confirmer, recopiez le nom de l'entreprise", {
      exact: false,
    })
    .fill("Nettoyage E2E");
  await page.getByRole("button", { name: "Programmer la suppression" }).click();
  await page.getByRole("button", { name: "Annuler la suppression" }).waitFor();
  await page.reload();
  await page
    .getByRole("alert")
    .getByText("Toutes les données de l'entreprise seront supprimées le", {
      exact: false,
    })
    .waitFor();
  await page.getByRole("button", { name: "Annuler la suppression" }).click();
  await page
    .getByRole("button", { name: "Programmer la suppression" })
    .waitFor();
  step(
    `GDPR export downloaded (${exported.length} entries), deletion scheduled then cancelled`,
  );

  // 13. A colleague invited by e-mail joins the company, then is removed (US-1.5)
  const colleague = `collegue${n}@example.fr`;
  await page.goto(`${WEB}/profil`);
  await tab("Utilisateurs");
  await page.getByLabel("E-mail du collaborateur").fill(colleague);
  await page.getByLabel("Nom (facultatif)").fill("Sophie Collègue");
  await page.getByRole("button", { name: "Inviter", exact: true }).click();
  await page.getByText(`Invitation envoyée à ${colleague}.`).waitFor();
  await page
    .getByRole("listitem", { name: colleague })
    .getByText("Invitation envoyée")
    .waitFor();
  await page.waitForTimeout(500);
  const invites = [
    ...fs
      .readFileSync(`${S}/api.log`, "utf8")
      .matchAll(/(http:\/\/localhost:3000\/invitation\?token=\S+)/g),
  ];
  const other = await browser.newContext({ locale: "fr-FR" });
  const second = await other.newPage();
  await second.goto(invites[invites.length - 1][1]);
  await second
    .getByRole("heading", { name: "Rejoindre Nettoyage E2E" })
    .waitFor();
  await second.getByLabel("Mot de passe").fill("correct-horse-battery");
  await second.getByLabel("J'accepte les", { exact: false }).check();
  await second.getByRole("button", { name: "Créer mon accès" }).click();
  await second.waitForURL(`${WEB}/tableau-de-bord`);
  await second.goto(`${WEB}/profil?onglet=utilisateurs`);
  await second
    .getByText(
      "Seul un administrateur peut inviter ou retirer des collaborateurs.",
    )
    .waitFor();
  await page.reload();
  const row = page.getByRole("listitem", { name: colleague });
  await row.getByText("Actif").waitFor();
  await row.getByRole("button", { name: "Retirer" }).click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Retirer l'accès" })
    .click();
  await page.getByText(`Accès de ${colleague} retiré.`).waitFor();
  await second.reload();
  await second.waitForURL(/\/connexion/);
  await other.close();
  step("colleague invited, joined with the link, then removed (session ended)");

  // 12. Legal pages, from the footer of the application (ADR-029)
  for (const [link, title] of [
    ["Mentions légales", "Mentions légales"],
    ["Confidentialité", "Politique de confidentialité"],
    ["Conditions d'utilisation", "Conditions générales d'utilisation"],
    ["Accord de traitement des données", "Accord de traitement des données"],
  ]) {
    await page.goto(`${WEB}/tableau-de-bord`);
    await page
      .getByRole("navigation", { name: "Informations légales" })
      .getByRole("link", { name: link, exact: true })
      .click();
    await page.getByRole("heading", { level: 1, name: title }).waitFor();
  }
  step("legal pages reachable from the footer");

  // 12b. DCE retrieval (spec « Récupération des DCE »): a fake Atexo platform on :8765
  // (`python -m tests.fixtures.fake_atexo`), the worker's robot allowed on local addresses.
  const ATEXO = "http://127.0.0.1:8765";
  async function newBid(title) {
    await page.goto(`${WEB}/dossiers?nouveau=1`);
    await page.reload();
    await page.getByLabel("Intitulé").fill(title);
    await page.getByRole("button", { name: "Créer", exact: true }).click();
    await page.waitForURL(/\/dossiers\/[0-9a-f-]+$/);
    const url = page.url();
    // the next step's button opens the DCE step (ADR-053), then only the robot's button stays
    await page
      .getByRole("button", { name: "Récupérer le DCE", exact: true })
      .click();
    await page.getByLabel("Collez le lien de la consultation").waitFor();
    return url;
  }
  async function pasteLink(url) {
    await page.getByLabel("Collez le lien de la consultation").fill(url);
    await page
      .getByRole("button", { name: "Enregistrer", exact: true })
      .click();
  }
  await newBid("Nettoyage PLACE E2E");
  await pasteLink(`${ATEXO}/entreprise/consultation/1001?orgAcronyme=t1x`);
  await page
    .getByRole("button", { name: "Récupérer le DCE", exact: true })
    .click();
  const choice = page.getByRole("dialog", {
    name: "Comment récupérer le DCE ?",
  });
  await choice.getByLabel("Prénom").fill("Camille");
  await choice.getByLabel("Nom", { exact: true }).fill("Durand");
  await choice.getByLabel("E-mail du contact").fill("camille@example.fr");
  await choice.getByRole("button", { name: "Récupérer le DCE" }).click();
  await page
    .getByRole("cell", { name: "CCTP.pdf", exact: true })
    .waitFor({ timeout: 150000 });
  await page.getByText("Récupéré sur 127.0.0.1", { exact: false }).waitFor();
  await page.screenshot({ path: `${S}/dce-recupere.png`, fullPage: true });
  step(
    "DCE retrieved by the robot on a (fake) Atexo platform, on the company's behalf, pieces read",
  );
  // ADR-100: what was kept in the first dossier is not asked again in this one
  await page
    .getByRole("tab", { name: /Analyse.*faite/ })
    .waitFor({ timeout: 90000 });
  await page.getByRole("tab", { name: "À remplir" }).click();
  await fillTab(/^Équipe/).click();
  await fillRow("Suppléant du responsable")
    .getByText("Vient de : Profil")
    .waitFor();
  await fillRow("Suppléant du responsable").getByText("Paul Girard").waitFor();
  step(
    "« À remplir » of the next dossier: the deputy kept before is there, not asked again",
  );
  await newBid("Nettoyage AWS E2E");
  await pasteLink(
    "https://www.marches-publics.info/mpiaws/index.cfm?fuseaction=dematEnt.login&IDM=1878216",
  );
  await page.getByRole("link", { name: "Ouvrir la page du DCE" }).waitFor();
  await page
    .getByText("1. Cliquez sur « retirer le DCE en mode anonyme ».")
    .waitFor();
  await page.getByText("Glissez ici le DCE téléchargé").first().waitFor();
  // a wrong link can be corrected: the robot comes back for an Atexo consultation
  await page.getByRole("button", { name: "Modifier le lien" }).click();
  await pasteLink(`${ATEXO}/entreprise/consultation/1002?orgAcronyme=t1x`);
  await page
    .getByRole("button", { name: "Récupérer le DCE", exact: true })
    .waitFor();
  step(
    "guided retrieval on AWS: the page's link, the memo, the drop zone; the link corrected",
  );
  const robotOffBid = await newBid("Nettoyage Atexo sans robot E2E");
  await pasteLink(`${ATEXO}/entreprise/consultation/1002?orgAcronyme=t1x`);
  await page
    .getByRole("button", { name: "Récupérer le DCE", exact: true })
    .waitFor();
  await page.goto(`${WEB}/profil?onglet=identite`);
  const remembered = page.getByRole("radio", {
    name: "Au nom de l'entreprise (recommandé)",
  });
  await remembered.waitFor();
  if (!(await remembered.isChecked()))
    throw new Error("the retrieval mode was not remembered");
  if ((await page.getByLabel("Prénom du contact").inputValue()) !== "Camille")
    throw new Error("the buyers' contact was not saved");
  step("profile: the remembered mode and the buyers' contact");
  await page.goto(`${WEB}/profil`);

  // 13b. The DCE e-mail address (ADR-055): the company's own address in its profile; an
  // e-mail for no dossier waits « À classer », becomes a dossier; a platform's notice shows
  const mailCard = page.getByRole("region", { name: "Adresse e-mail des DCE" });
  await mailCard.waitFor();
  const address = (await mailCard.locator("code").innerText()).trim();
  if (!/^dce\+[a-z0-9]{6}@pilao\.pro$/.test(address))
    throw new Error("unexpected DCE address: " + address);
  await mailCard.screenshot({ path: `${S}/13b-adresse-dce.png` });
  const received = receiveMail(
    address,
    "TR: Mise à disposition du DCE - Nettoyage de la piscine municipale",
    "Bonjour, veuillez trouver le DCE en pièce jointe.",
    `${S}/DCE_mairie.zip`,
  );
  if (!received.includes("to_sort"))
    throw new Error("the e-mail should wait « À classer »: " + received);
  await page.goto(`${WEB}/dossiers`);
  const inbox = page.getByRole("region", { name: "À classer (1)" });
  await inbox.getByText("1 pièce : DCE_mairie.zip").waitFor();
  await page.screenshot({ path: `${S}/13c-a-classer.png`, fullPage: true });
  await inbox.getByRole("button", { name: "Créer le dossier" }).click();
  await page.waitForURL(/\/dossiers\/[0-9a-f-]{36}$/);
  await page
    .getByRole("heading", { name: "Nettoyage de la piscine municipale" })
    .first()
    .waitFor();
  step(
    "DCE e-mail: the address in the profile, an unsorted e-mail made a dossier",
  );
  receiveMail(
    address,
    "Avis de modification - Nettoyage de la piscine municipale",
    "Le DCE a été modifié : https://www.marches-publics.info/dce?id=42",
    null,
  );
  await page.reload();
  await page.getByRole("tab", { name: "DCE" }).click();
  await page.getByText(/^Reçu par e-mail le/).waitFor({ timeout: 60000 });
  await page
    .getByRole("cell", { name: "DCE/CCTP.pdf", exact: true })
    .waitFor({ timeout: 60000 });
  await page
    .getByText("E-mail reçu de la plateforme", { exact: false })
    .waitFor();
  await page.getByText("Ou transférez l'e-mail", { exact: false }).waitFor();
  await page.screenshot({
    path: `${S}/13d-avis-modification.png`,
    fullPage: true,
  });
  await page.getByRole("button", { name: "C'est noté" }).click();
  await page
    .getByText("E-mail reçu de la plateforme", { exact: false })
    .waitFor({ state: "detached" });
  // the pieces received by e-mail wait for the click (the page is read again every 3 s)
  await page
    .getByRole("button", { name: /^Lancer l'analyse/ })
    .first()
    .waitFor();
  step(
    "DCE e-mail: pieces read as version 1, the platform's notice shown then noted",
  );
  await page.goto(`${WEB}/profil`);

  // 14. Platform administration (US-6.1, US-6.2): its own account, created from the server
  const adminEmail = `admin-e2e${n}@example.fr`;
  const adminPassword = "un-mot-de-passe-d-administration";
  const granted = execFileSync(
    PY,
    ["-m", "app.cli", "admin-access", adminEmail, "--name", "Admin E2E"],
    { cwd: `${__dirname}/../../api` },
  ).toString();
  const link = granted
    .split("\n")
    .find((l) => l.includes("/admin/activation?jeton="));
  if (!link) throw new Error("admin-access: " + granted);
  const adminContext = await browser.newContext({
    viewport: { width: 1280, height: 900 },
    locale: "fr-FR",
  });
  const admin = await adminContext.newPage();
  current = admin;
  admin.on("console", (m) => {
    if (m.type() === "error") consoleErrors.push(m.text());
  });
  admin.on("pageerror", (e) => consoleErrors.push(`page error: ${e.stack}`));
  await admin.goto(
    `${WEB}${new URL(link.trim()).pathname}${new URL(link.trim()).search}`,
  );
  await admin.getByLabel("Choisissez un mot de passe").fill(adminPassword);
  await admin.getByLabel("Saisissez-le une seconde fois").fill(adminPassword);
  await admin.getByRole("button", { name: "Continuer" }).click();
  await admin.getByAltText("QR code").waitFor();
  const secret = (await admin.getByTestId("totp-secret").innerText()).trim();
  await admin.getByLabel("Code affiché par l'application").fill(totp(secret));
  await admin.getByRole("button", { name: "Activer mon accès" }).click();
  const codes = admin.getByLabel("Codes de secours").locator("li");
  await codes.first().waitFor();
  if ((await codes.count()) !== 8) throw new Error("8 recovery codes expected");
  const recovery = await codes.allInnerTexts(); // asked again before the irreversible (lot 2)
  await admin.getByLabel("J'ai noté mes codes").check();
  await admin.getByRole("button", { name: "Ouvrir l'administration" }).click();
  await admin.waitForURL(`${WEB}/admin`);
  await admin.getByRole("heading", { name: "Vue d'ensemble" }).waitFor();
  await admin.getByText("Lecture seule").first().waitFor();
  await admin
    .getByRole("link", { name: "Nettoyage E2E", exact: true })
    .first()
    .waitFor();
  step(
    "super admin created from the server, activated with an authenticator code",
  );

  await admin.getByRole("button", { name: "Déconnexion" }).click();
  await admin.waitForURL(`${WEB}/admin/connexion`);
  await admin.getByLabel("E-mail").fill(adminEmail);
  await admin.getByLabel("Mot de passe").fill(adminPassword);
  await admin.getByLabel("Code").fill(totp(secret, 1)); // the current step activated the access
  await admin.getByRole("button", { name: "Se connecter" }).click();
  await admin.waitForURL(`${WEB}/admin`);
  await admin.getByText("Votre connexion précédente").waitFor();
  for (const [path, heading] of [
    ["/admin/entreprises", "Entreprises"],
    ["/admin/couts-ia", "Coûts de l'IA"],
    ["/admin/technique", "Technique"],
    ["/admin/plateformes", "Plateformes des DCE"],
    ["/admin/avis", "Avis des testeurs"],
  ]) {
    await admin.getByRole("link", { name: heading, exact: true }).click();
    await admin.waitForURL(`${WEB}${path}`);
    await admin.getByRole("heading", { name: heading }).waitFor();
    if (path === "/admin/plateformes") {
      // 24/11: where the DCE of the notices and dossiers are, robot or guided
      await admin.getByRole("columnheader", { name: "Récupération" }).waitFor();
      await admin.screenshot({
        path: `${S}/admin-plateformes.png`,
        fullPage: true,
      });
    }
  }
  await admin.getByRole("link", { name: "Entreprises", exact: true }).click();
  await admin
    .getByRole("link", { name: "Nettoyage E2E", exact: true })
    .first()
    .click();
  await admin.getByRole("heading", { name: "Nettoyage E2E" }).waitFor();
  await admin.getByText("n'est jamais affiché ici").waitFor();
  // the company's user is listed, never its documents
  await admin.getByText(email, { exact: true }).first().waitFor();
  await admin.screenshot({ path: `${S}/admin-fiche.png`, fullPage: true });

  // 15. Lot 2: accounts. Pilao opens a company's space, its person joins with the link.
  const lastLink = (pattern) => {
    const all = [...fs.readFileSync(`${S}/api.log`, "utf8").matchAll(pattern)];
    return all[all.length - 1][1];
  };
  const createCompany = async (siretPrefix, name, email) => {
    await admin.goto(`${WEB}/admin/entreprises`);
    await admin.getByRole("link", { name: "Créer une entreprise" }).click();
    await admin.getByLabel("SIRET").fill(luhnSiret(siretPrefix));
    await admin.getByRole("button", { name: "Rechercher" }).click();
    await admin.getByText("Annuaire injoignable").waitFor(); // no registry here
    await admin.getByLabel("Nom de l'entreprise").fill(name);
    await admin.getByLabel("Nom du responsable").fill("Jean Patron");
    await admin.getByLabel("E-mail du responsable").fill(email);
    await admin
      .getByRole("button", { name: "Créer et envoyer l'invitation" })
      .click();
    await admin.getByRole("heading", { name }).waitFor();
  };
  const boss = `patron${n}@example.fr`;
  await createCompany(
    `7${String(n).padStart(6, "0")}654321`.slice(0, 13),
    `Propreté ${n}`,
    boss,
  );
  await admin.waitForTimeout(500);
  const bossContext = await browser.newContext({ locale: "fr-FR" });
  const bossPage = await bossContext.newPage();
  await bossPage.goto(
    lastLink(/(http:\/\/localhost:3000\/invitation\?token=\S+)/g),
  );
  await bossPage
    .getByRole("heading", { name: `Rejoindre Propreté ${n}` })
    .waitFor();
  await bossPage.getByLabel("Mot de passe").fill("correct-horse-battery");
  await bossPage.getByLabel("J'accepte les", { exact: false }).check();
  await bossPage.getByRole("button", { name: "Créer mon accès" }).click();
  await bossPage.waitForURL(`${WEB}/tableau-de-bord`);

  // Suspended: the page already open is sent to sign-in, which says why.
  await admin.reload();
  await admin.getByRole("button", { name: "Suspendre" }).click();
  await admin.getByLabel("Raison", { exact: true }).fill("Essai du parcours");
  await admin.getByRole("button", { name: "Suspendre l'accès" }).click();
  await admin.getByText("Essai du parcours").waitFor();
  await bossPage.goto(`${WEB}/dossiers`);
  await bossPage.waitForURL(/\/connexion\?suspendu=1/);
  await bossPage
    .getByText("L'accès de votre entreprise à Pilao est suspendu.")
    .waitFor();
  await bossPage.getByLabel("E-mail").fill(boss);
  await bossPage.getByLabel("Mot de passe").fill("correct-horse-battery");
  await bossPage.getByRole("button", { name: "Se connecter" }).click();
  await bossPage.getByText("Contactez Pilao", { exact: false }).waitFor();
  await admin.getByRole("button", { name: "Réactiver" }).click();
  await admin
    .getByRole("dialog")
    .getByRole("button", { name: "Réactiver" })
    .click();
  await admin.getByRole("button", { name: "Suspendre" }).waitFor();
  await bossPage.getByRole("button", { name: "Se connecter" }).click();
  await bossPage.waitForURL(`${WEB}/tableau-de-bord`);
  step(
    "company created from the administration, its person joined; suspended (the open page sent to sign-in, with the message), reactivated",
  );

  // « Mot de passe oublié ? »: a link by e-mail, a new password, the other sessions closed.
  const forgotContext = await browser.newContext({ locale: "fr-FR" });
  const forgot = await forgotContext.newPage();
  await forgot.goto(`${WEB}/connexion`);
  await forgot.getByRole("link", { name: "Mot de passe oublié ?" }).click();
  // the page must be shown before typing: the sign-in form stays a moment (client navigation)
  await forgot.getByRole("button", { name: "Recevoir un lien" }).waitFor();
  // by role: the sign-in page stays in the DOM, hidden (Next), with its own « E-mail »
  await forgot.getByRole("textbox", { name: "E-mail" }).fill(boss);
  await forgot.getByRole("button", { name: "Recevoir un lien" }).click();
  await forgot.getByText("Si un compte existe pour cette adresse").waitFor();
  await forgot.waitForTimeout(500);
  await forgot.goto(
    lastLink(/(http:\/\/localhost:3000\/nouveau-mot-de-passe\?token=\S+)/g),
  );
  await forgot.getByText(`Pour le compte ${boss}`).waitFor();
  if (forgot.url().includes("token="))
    throw new Error("the token stayed in the address bar");
  await forgot
    .getByLabel("Nouveau mot de passe")
    .fill("un-nouveau-mot-de-passe");
  await forgot
    .getByLabel("Le même, une seconde fois")
    .fill("un-nouveau-mot-de-passe");
  await forgot.getByRole("button", { name: "Enregistrer" }).click();
  await forgot.waitForURL(`${WEB}/tableau-de-bord`);
  await bossPage.goto(`${WEB}/dossiers`);
  await bossPage.waitForURL(/\/connexion\?suite=/); // its session was closed
  await forgotContext.close();
  await bossContext.close();
  step(
    "forgotten password: link by e-mail, new password, other sessions closed",
  );

  // A user added, then removed with a recovery code; the journal tells it all.
  await admin.goto(`${WEB}/admin/entreprises`);
  await admin.getByRole("link", { name: `Propreté ${n}`, exact: true }).click();
  await admin.getByRole("button", { name: "Ajouter un utilisateur" }).click();
  await admin.getByLabel("E-mail", { exact: true }).fill(`aide${n}@example.fr`);
  await admin.getByRole("button", { name: "Inviter" }).click();
  await admin.getByText(`Invitation envoyée à aide${n}@example.fr.`).waitFor();
  await admin
    .getByRole("row", { name: new RegExp(`aide${n}@example.fr`) })
    .getByRole("button", { name: "Retirer" })
    .click();
  await admin
    .getByLabel("Code de l'application d'authentification")
    .fill(recovery[0]);
  await admin.getByRole("button", { name: "Retirer l'utilisateur" }).click();
  await admin.getByText(`aide${n}@example.fr a été retiré`).waitFor();
  await admin.screenshot({ path: `${S}/admin-comptes.png`, fullPage: true });
  await admin.getByRole("link", { name: "Journal", exact: true }).click();
  await admin.getByRole("heading", { name: "Journal", level: 1 }).waitFor(); // a card is called « Lignes du journal »
  await admin.getByRole("button", { name: "Comptes" }).click();
  for (const action of [
    "Utilisateur retiré",
    "Utilisateur invité",
    "Entreprise réactivée",
    "Entreprise suspendue",
    "Entreprise créée",
  ])
    await admin
      .getByRole("cell", { name: action, exact: true })
      .first()
      .waitFor();
  await admin.screenshot({ path: `${S}/admin-journal.png`, fullPage: true });

  // A space nobody ever entered goes at once.
  await createCompany(
    `6${String(n).padStart(6, "0")}987654`.slice(0, 13),
    `Jamais ${n}`,
    `jamais${n}@example.fr`,
  );
  await admin.getByRole("button", { name: "Supprimer" }).click();
  await admin.getByText("tout de suite, définitivement").waitFor();
  await admin
    .getByLabel(`Recopiez le nom de l'entreprise : Jamais ${n}`)
    .fill(`Jamais ${n}`);
  await admin
    .getByLabel("Code de l'application d'authentification")
    .fill(recovery[1]);
  await admin
    .getByRole("dialog")
    .getByRole("button", { name: "Supprimer" })
    .click();
  await admin.getByText(`Jamais ${n} a été supprimée.`).waitFor();
  step(
    "a user added then removed with a code, the journal read, a never-used company deleted at once",
  );

  // 16. Lot 3: modules. « Réponse » turned off for the company of the journey: its menu
  // entry still shown leads to the card, the menu then loses it; turned on, all comes back.
  await page.goto(`${WEB}/tableau-de-bord`);
  await page.getByRole("heading", { name: /^Bonjour/ }).waitFor();
  const menu = page.getByRole("navigation", { name: "Navigation principale" });
  await admin.goto(`${WEB}/admin/entreprises`);
  await admin
    .getByRole("row", { name: /Nettoyage E2E/ })
    .getByText("Réponse", { exact: true })
    .waitFor(); // the « Modules » column
  await admin
    .getByRole("link", { name: "Nettoyage E2E", exact: true })
    .first()
    .click();
  await admin.getByRole("heading", { name: "Nettoyage E2E" }).waitFor();
  await admin
    .getByRole("button", { name: "Désactiver Réponse aux appels d'offres" })
    .click();
  await admin
    .getByText("Rien n'est effacé : vous pourrez le réactiver.")
    .waitFor();
  await admin
    .getByRole("dialog")
    .getByRole("button", { name: "Désactiver" })
    .click();
  await admin.getByText("« Réponse aux appels d'offres » désactivé.").waitFor();
  await menu.getByRole("link", { name: "Dossiers" }).click(); // the menu loaded before
  await page
    .getByText("Ce module n'est pas activé pour votre entreprise.")
    .first()
    .waitFor();
  await menu.getByRole("link", { name: "Annonces" }).waitFor();
  if (await menu.getByRole("link", { name: "Dossiers" }).count())
    throw new Error("« Dossiers » still in the menu without « Réponse »");
  await page.screenshot({ path: `${S}/module-non-active.png`, fullPage: true });
  await admin.screenshot({
    path: `${S}/admin-modules-fiche.png`,
    fullPage: true,
  });
  await admin
    .getByRole("button", { name: "Activer Réponse aux appels d'offres" })
    .click();
  await admin.getByText("« Réponse aux appels d'offres » activé.").waitFor();
  await page.reload();
  await menu.getByRole("link", { name: "Dossiers" }).click();
  await page
    .getByRole("heading", { name: "Dossiers de réponse" })
    .first()
    .waitFor();
  await admin.getByRole("link", { name: "Modules", exact: true }).click();
  await admin.getByRole("heading", { name: "Modules" }).first().waitFor();
  await admin.getByRole("heading", { name: "Veille des annonces" }).waitFor();
  await admin
    .getByRole("heading", { name: "Réponse aux appels d'offres" })
    .waitFor();
  await admin.screenshot({ path: `${S}/admin-modules.png`, fullPage: true });
  step(
    "« Réponse » turned off: the menu entry leads to the card, then leaves the menu; turned on again; the catalogue read",
  );
  // 16 bis. Module CRM, lot 1 (ADR-058), turned on by Pilao: the menu shows two blocks and
  // the open one folds the other; a client typed by hand (the directory is closed), a quote
  // with an hour line and its margin, sent then accepted, its contract; the won dossier's
  // contract; the CRM's dashboard; the two blocks on a phone.
  await admin.goto(`${WEB}/admin/entreprises`);
  await admin
    .getByRole("link", { name: "Nettoyage E2E", exact: true })
    .first()
    .click();
  await admin.getByRole("heading", { name: "Nettoyage E2E" }).waitFor();
  await admin.getByRole("button", { name: "Activer CRM" }).click();
  await admin.getByText("« CRM » activé.").waitFor();
  await page.goto(`${WEB}/tableau-de-bord`);
  await page.getByRole("heading", { name: /^Bonjour/ }).waitFor();
  const offersHead = menu.getByRole("button", { name: "Appels d'offres" });
  const crmHead = menu.getByRole("button", { name: "CRM" });
  if ((await offersHead.getAttribute("aria-expanded")) !== "true")
    throw new Error("« Appels d'offres » should be open on its dashboard");
  if ((await crmHead.getAttribute("aria-expanded")) !== "false")
    throw new Error("« CRM » should be folded");
  await crmHead.click();
  await page.waitForURL(`${WEB}/crm`);
  await page.getByRole("heading", { name: "CRM", exact: true }).waitFor();
  await menu.getByRole("link", { name: "Clients" }).waitFor();
  if ((await offersHead.getAttribute("aria-expanded")) !== "false")
    throw new Error("« Appels d'offres » not folded by « CRM »");
  if (await menu.getByRole("link", { name: "Dossiers" }).count())
    throw new Error("« Dossiers » still shown in the CRM");
  await page.screenshot({ path: `${S}/crm-menu.png` });
  // the hourly cost of the staff, for the margin only
  await page.goto(`${WEB}/profil?onglet=chiffre-affaires`);
  await page.fill("#rate-labour", "22");
  await page.getByRole("button", { name: "Enregistrer les taux" }).click();
  await page.getByRole("status").getByText("Taux enregistrés").waitFor();
  await page
    .getByLabel("Coût de revient de la prestation 1 (facultatif)")
    .waitFor();
  // a client typed by hand: the directory does not answer in the journey
  await menu.getByRole("link", { name: "Clients" }).click();
  await page.waitForURL(`${WEB}/crm/clients`);
  await page.getByRole("button", { name: "Nouveau client" }).click();
  await page.getByLabel("SIRET ou nom de l'entreprise").fill("Les Tilleuls");
  await page
    .getByText("L'annuaire ne répond pas : saisissez les informations.")
    .waitFor();
  const clientName = `Syndic Les Tilleuls ${n}`;
  await page.getByLabel("Nom", { exact: true }).fill(clientName);
  await page.getByLabel("Ville").fill("Lyon");
  await page.getByLabel("Téléphone").fill("04 72 00 00 00");
  await page.getByRole("button", { name: "Créer le client" }).click();
  await page.waitForURL(/\/crm\/clients\/[0-9a-f-]+$/);
  await page.getByRole("heading", { name: clientName }).waitFor();
  await page.getByRole("button", { name: "Ajouter un contact" }).click();
  await page.fill("#contact-new-name", "Claire Martin");
  await page.fill("#contact-new-email", "claire.martin@example.fr");
  await page.getByRole("button", { name: "Enregistrer", exact: true }).click();
  await page.getByText("claire.martin@example.fr").first().waitFor();
  await page.screenshot({ path: `${S}/crm-client.png`, fullPage: true });
  step(
    "CRM turned on: two blocks in the menu, « CRM » folds the other; a client typed by hand with a contact",
  );
  // a quote with an hour line: the profile's rate proposed, 30 € typed, 22 € of cost
  const ratesRead = page.waitForResponse(
    (r) => r.url().endsWith("/profile/rates") && r.request().method() === "GET",
  );
  await page.getByRole("link", { name: "Nouveau devis" }).click();
  await page.waitForURL(/\/crm\/devis\/nouveau\?client=/);
  await ratesRead; // the rate is proposed only once the profile's rates are read
  await page
    .getByLabel("Objet du devis")
    .fill("Entretien des parties communes");
  await page
    .getByLabel("Désignation de la ligne 1")
    .fill("Entretien hebdomadaire");
  await page.getByLabel("Unité de la ligne 1").selectOption("heure");
  const linePrice = page.getByLabel("Prix unitaire HT de la ligne 1");
  if ((await linePrice.inputValue()) !== "25")
    throw new Error("the hourly rate of the profile is not proposed");
  await linePrice.fill("30");
  await page.getByLabel("Quantité de la ligne 1").fill("10");
  await page
    .getByRole("button", { name: "Enregistrer et préparer le document" })
    .click();
  await page.waitForURL(/\/crm\/devis\/[0-9a-f-]+$/);
  const crmQuoteUrl = page.url();
  await page
    .getByRole("button", { name: "Télécharger le PDF" })
    .waitFor({ timeout: 60000 });
  await page.getByText("Marge : 26,7 %").waitFor();
  const [crmPdf] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: "Télécharger le PDF" }).click(),
  ]);
  await crmPdf.saveAs(`${S}/crm-devis.pdf`);
  if (
    !fs
      .readFileSync(`${S}/crm-devis.pdf`)
      .subarray(0, 4)
      .equals(Buffer.from("%PDF"))
  )
    throw new Error("the CRM quote is not a PDF");
  await page.screenshot({ path: `${S}/crm-devis.png`, fullPage: true });
  // « Voir »: the PDF in the reader, larger, a word looked for, the whole screen (ADR-082)
  await page.getByRole("button", { name: "Voir", exact: true }).click();
  await page.waitForURL("**/fichier/*");
  await onScreen(".page[data-page-number='1'] .textLayer span").waitFor({
    timeout: 30000,
  });
  const drawn = () =>
    onScreen(".page[data-page-number='1']").evaluate((p) => p.clientWidth);
  const width = await drawn();
  await page.getByRole("button", { name: "Agrandir" }).click();
  if ((await drawn()) <= width) throw new Error("the PDF does not grow");
  await page.keyboard.press("Control+f");
  await page.getByLabel("Chercher dans le fichier").fill("total ttc");
  await page.getByText(/^1 sur \d+$/).waitFor();
  await onScreen(".textLayer .highlight.selected").waitFor();
  await page.screenshot({ path: `${S}/lecteur-pdf.png` });
  await page.getByRole("button", { name: "Plein écran" }).click();
  await page.screenshot({ path: `${S}/lecteur-pdf-plein.png` });
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Plein écran" }).waitFor();
  await page.goto(crmQuoteUrl);
  step(
    "the reader: the filled workbook with its colours, a sum, a word found; the quote's PDF larger, searched, on the whole screen",
  );
  await page.getByRole("button", { name: "Marquer comme envoyé" }).click();
  await page.getByText(/^Envoyé le /).waitFor();
  await page.getByRole("button", { name: "Accepté", exact: true }).click();
  await page.getByRole("button", { name: "Créer le contrat" }).click();
  await page.waitForURL(/\/crm\/contrats\/[0-9a-f-]+$/);
  await page
    .getByRole("heading", { name: /^Contrat n° C-\d{4}-\d{4}$/ })
    .waitFor();
  const crmContractUrl = page.url();
  await page.screenshot({ path: `${S}/crm-contrat.png`, fullPage: true });
  step(
    "quote with an hour line: rate proposed, margin 26,7 %, PDF, sent, accepted, its contract",
  );
  // the dossier waiting for its result is won: its contract in the CRM
  await page.goto(`${WEB}/dossiers?filtre=deposes`);
  await page.getByRole("link", { name: media }).first().click();
  await page.getByRole("heading", { name: media }).waitFor();
  await page.getByRole("button", { name: "Marché gagné" }).click();
  await page
    .getByRole("button", { name: "Créer le contrat dans le CRM" })
    .click();
  await page.waitForURL(/\/crm\/contrats\/[0-9a-f-]+$/);
  await page.getByRole("link", { name: "du marché gagné" }).waitFor();
  await menu.getByRole("link", { name: "Tableau de bord" }).click();
  await page.waitForURL(`${WEB}/crm`);
  await page.getByText("Rien à traiter aujourd'hui").waitFor();
  await page.screenshot({
    path: `${S}/crm-tableau-de-bord.png`,
    fullPage: true,
  });
  // on a phone: the two blocks in the menu
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "Menu" }).click();
  await crmHead.waitFor();
  await offersHead.waitFor();
  await page.screenshot({ path: `${S}/crm-menu-telephone.png` });
  await page.setViewportSize({ width: 1280, height: 900 }); // the open menu stays on a phone only
  await page.goto(`${WEB}/tableau-de-bord`); // back in « Appels d'offres »
  await page.getByRole("heading", { name: /^Bonjour/ }).waitFor();
  step(
    "won dossier → contract in the CRM; CRM dashboard with nothing to do; two blocks on a phone",
  );

  // 16 ter. Module CRM, lot 2 (ADR-059): the team and the agent's link, a product; the
  // contract's rhythm and its visits; the planning (today, the week, a visit's panel); the
  // agent's page on a phone with no cookie (arrive, leave, a note, a product, never a «€»);
  // the clock corrected by the office, the contract's follow-up; a works from the quote.
  const parisHm = (minutes) =>
    `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;
  const [nowH, nowM] = new Intl.DateTimeFormat("fr-FR", {
    timeZone: "Europe/Paris",
    hour: "2-digit",
    minute: "2-digit",
  })
    .format(new Date())
    .split(":")
    .map(Number);
  const nowMinutes = nowH * 60 + nowM;
  const visitStart = parisHm(nowMinutes);
  await page.goto(`${WEB}/crm`);
  await menu.getByRole("link", { name: "Équipe" }).click();
  await page.waitForURL(`${WEB}/crm/equipe`);
  await page.getByRole("button", { name: "Ajouter un agent" }).click();
  await page.fill("#agent-new-name", "Karim Benali");
  await page.fill("#agent-new-phone", "06 12 34 56 78");
  await page.fill("#agent-new-qualification", "Agent de propreté");
  await page.selectOption("#agent-new-contract", "cdi");
  await page.getByRole("button", { name: "Enregistrer", exact: true }).click();
  await page
    .getByRole("button", { name: "Créer le lien", exact: true })
    .click();
  const agentLink = page.locator("p.font-mono");
  await agentLink.waitFor();
  const agentUrl = (await agentLink.innerText()).trim();
  if (!/^http:\/\/localhost:3000\/a\/[A-Za-z0-9_-]{20,}$/.test(agentUrl))
    throw new Error(`unexpected agent link: ${agentUrl}`);
  await page.getByRole("link", { name: "Envoyer par SMS" }).waitFor();
  await page
    .getByText("Actif", { exact: true })
    .filter({ visible: true })
    .waitFor();
  await page.screenshot({ path: `${S}/crm-equipe.png`, fullPage: true });
  // the products live in « Stock » since lot 4 (the old tab's address leads there)
  await page.goto(`${WEB}/crm/equipe?onglet=produits`);
  await page.waitForURL(`${WEB}/crm/stock`);
  await page.getByRole("button", { name: "Nouvel article" }).click();
  await page.fill("#article-new-name", "Détergent");
  await page.fill("#article-new-unit", "bidon");
  await page.fill("#article-new-cost", "3,20");
  await page.getByRole("button", { name: "Enregistrer", exact: true }).click();
  await page
    .locator("li", { hasText: "Détergent" })
    .filter({ visible: true })
    .getByText("0 bidon")
    .waitFor();
  step("CRM team: an agent and their personal link (shown once), a product");

  // the contract's rhythm: Monday and Thursday at 07:00 for 2 h, with Karim
  await page.goto(crmContractUrl);
  await page.getByRole("button", { name: "Modifier le rythme" }).click();
  await page.getByRole("button", { name: "Ajouter une plage" }).click();
  await page
    .locator("li", { has: page.locator("#slot-0-day") })
    .getByLabel("Karim Benali")
    .check();
  await page.getByRole("button", { name: "Ajouter une plage" }).click();
  await page.selectOption("#slot-1-day", "3");
  await page.getByRole("button", { name: "Enregistrer", exact: true }).click();
  await page.getByText("Lun. et jeu. à 07:00, 2 h").waitFor();
  // The « Suivi » card reloads with the rhythm (it showed « 0 min » before).
  await page
    .getByText("17 h 20", { exact: true })
    .filter({ visible: true })
    .waitFor();
  await page
    .getByRole("link", { name: /^(lun|jeu)\. \d+ / })
    .first()
    .waitFor();
  // a visit today, now, with a note for the agent
  await page.getByRole("button", { name: "Ajouter un passage" }).click();
  await page.fill("#visit-new-start", visitStart);
  await page.fill("#visit-new-length", "1 h");
  await page
    .locator("form", { has: page.locator("#visit-new-day") })
    .getByLabel("Karim Benali")
    .check();
  await page.fill("#visit-new-note", "Code porte 1234");
  await page.getByRole("button", { name: "Enregistrer", exact: true }).click();
  await page.locator("#visit-new-day").waitFor({ state: "detached" });
  await page.screenshot({ path: `${S}/crm-passages.png`, fullPage: true });
  step(
    "contract rhythm Monday and Thursday 07:00 with Karim: visits created; one added now",
  );

  // the planning: today, the visit's panel, the week
  await menu.getByRole("link", { name: "Planning" }).click();
  await page.waitForURL(`${WEB}/crm/planning`);
  const todayRow = page
    .locator("li", { hasText: `${visitStart} · 1 h` })
    .filter({ visible: true });
  await todayRow.waitFor();
  await page.screenshot({ path: `${S}/crm-planning.png`, fullPage: true });
  await todayRow.getByRole("link").click();
  const visitPanel = page.getByRole("dialog");
  await visitPanel.getByText("Code porte 1234").waitFor();
  await visitPanel.getByRole("button", { name: "Fermer" }).click();
  await visitPanel.waitFor({ state: "hidden" });
  await page.getByRole("tab", { name: "Semaine" }).click();
  await page.waitForURL(/vue=semaine/);
  await page.getByRole("rowheader", { name: "Karim Benali" }).waitFor();
  await page.screenshot({ path: `${S}/crm-semaine.png`, fullPage: true });
  step("planning: today with the visit, its panel, the week by agent");

  // the agent's page on a phone, in a browser with no session
  const phoneContext = await browser.newContext({
    viewport: { width: 390, height: 844 },
    isMobile: true,
    hasTouch: true,
    locale: "fr-FR",
  });
  const agentPage = await phoneContext.newPage();
  await agentPage.goto(agentUrl);
  await agentPage.getByRole("heading", { name: "Bonjour Karim" }).waitFor();
  const agentRobots = await agentPage
    .locator('meta[name="robots"]')
    .getAttribute("content");
  if (!/noindex/.test(agentRobots ?? ""))
    throw new Error("the agent's page may be indexed");
  const agentCard = agentPage.locator("article", {
    hasText: "Code porte 1234",
  });
  await agentCard.getByRole("button", { name: "J'arrive" }).click();
  await agentCard.getByText(/^Arrivé à \d\d:\d\d/).waitFor();
  await agentCard.getByRole("button", { name: "Je pars" }).click();
  await agentCard.getByText(/Parti à \d\d:\d\d/).waitFor();
  await agentCard.getByRole("button", { name: "Ajouter une note" }).click();
  await agentCard
    .getByLabel("Ma note pour le bureau")
    .fill("Clé rendue au gardien.");
  await agentCard.getByRole("button", { name: "Enregistrer" }).click();
  await agentCard.getByText("Clé rendue au gardien.").waitFor();
  await agentCard
    .getByLabel("Produit")
    .selectOption({ label: "Détergent (bidon)" });
  await agentCard.getByLabel("Quantité").fill("2");
  await agentCard.getByRole("button", { name: "Ajouter" }).click();
  await agentCard.getByText("Détergent : 2 bidon").waitFor();
  if ((await agentPage.locator("body").innerText()).includes("€"))
    throw new Error("a price on the agent's page");
  await agentPage.screenshot({
    path: `${S}/crm-agent-telephone.png`,
    fullPage: true,
  });
  await phoneContext.close();
  step(
    "agent's page on a phone, no cookie: arrive, leave, a note, a product, no price",
  );

  // back in the planning: the visit is done; the office corrects the clock (1 h of work)
  await page.goto(`${WEB}/crm/planning`);
  await todayRow.getByText("Fait", { exact: true }).waitFor();
  await todayRow.getByRole("link").click();
  await visitPanel.getByText("Clé rendue au gardien.").waitFor();
  await visitPanel.getByText(/^Détergent : 2 bidon/).waitFor();
  await visitPanel.getByRole("button", { name: "Corriger" }).click();
  // one hour, even when the journey runs between midnight and 1 a.m.
  const leftAt = Math.max(60, nowMinutes);
  await visitPanel.getByLabel("Arrivée").fill(parisHm(leftAt - 60));
  await visitPanel.getByLabel("Départ").fill(parisHm(leftAt));
  await visitPanel
    .getByRole("button", { name: "Enregistrer", exact: true })
    .click();
  await visitPanel.getByText("corrigé", { exact: true }).waitFor();
  await visitPanel.getByRole("button", { name: "Fermer" }).click();
  await page.goto(crmContractUrl);
  const followUp = page.locator("section", {
    has: page.getByRole("heading", { name: "Suivi" }),
  });
  await followUp.getByText("Pointé ce mois-ci").waitFor();
  await followUp.getByText("1 h", { exact: true }).first().waitFor();
  step(
    "visit done in the planning; clock corrected; the contract's follow-up shows the hour",
  );

  // a works from the accepted quote, with a date tomorrow
  await page.goto(crmQuoteUrl);
  await page.getByRole("button", { name: "Planifier le chantier" }).click();
  await page.waitForURL(/\/crm\/chantiers\/[0-9a-f-]+$/);
  await page
    .getByRole("heading", { name: "Entretien des parties communes" })
    .waitFor();
  await page.getByRole("link", { name: "du devis accepté" }).waitFor();
  await page.getByRole("button", { name: "Ajouter une date" }).click();
  const tomorrow = new Date(Date.now() + 24 * 3600 * 1000);
  await page.fill(
    "#visit-new-day",
    new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Paris" }).format(
      tomorrow,
    ),
  );
  await page.fill("#visit-new-start", "09:00");
  await page.getByRole("button", { name: "Enregistrer", exact: true }).click();
  await page.locator("#visit-new-day").waitFor({ state: "detached" });
  await page
    .getByText("Sans agent")
    .filter({ visible: true })
    .first()
    .waitFor();
  await page.getByText("Heures vendues").filter({ visible: true }).waitFor();
  // Nothing clocked yet: no made-up 100 % margin.
  await page
    .getByText("Rien de pointé pour l'instant")
    .filter({ visible: true })
    .waitFor();
  await page.screenshot({ path: `${S}/crm-chantier.png`, fullPage: true });
  await menu.getByRole("link", { name: "Chantiers" }).click();
  await page.waitForURL(`${WEB}/crm/chantiers`);
  await page
    .getByRole("link", { name: "Entretien des parties communes" })
    .waitFor();
  await menu.getByRole("link", { name: "Tableau de bord" }).click();
  await page.waitForURL(`${WEB}/crm`);
  await page
    .getByText(/passage\(s\) aujourd/)
    .filter({ visible: true })
    .waitFor();
  await page.goto(`${WEB}/tableau-de-bord`); // back in « Appels d'offres »
  await page.getByRole("heading", { name: /^Bonjour/ }).waitFor();
  step(
    "works planned from the accepted quote, a date added; the CRM dashboard's « Aujourd'hui »",
  );

  // 16 quater. Module CRM, lot 3 (ADR-060): a contract's period invoiced; its missing
  // mentions completed through their links (company, billing details, client); issued
  // (number, Factur-X PDF), sent by e-mail and paid; the accepted quote invoiced in two
  // parts (30 % advance, balance) down to nothing left; the statistics; the hours for the
  // payroll; nothing of the invoices on the agent's page.
  await page.goto(crmContractUrl);
  await page.getByRole("button", { name: "Facturer une période" }).click();
  await page.waitForURL(/\/crm\/factures\/[0-9a-f-]+$/);
  const contractInvoiceUrl = page.url();
  await page.getByRole("heading", { name: "Brouillon de facture" }).waitFor();
  await page.getByText("À compléter avant d'émettre").waitFor();
  if (
    !(await page
      .getByRole("button", { name: "Émettre la facture" })
      .isDisabled())
  )
    throw new Error("an invoice can be issued without its mentions");
  // the company: legal form and address (Profil → Identité), through the box's link
  await page.getByRole("link", { name: "adresse de l'entreprise" }).click();
  await page.waitForURL(`${WEB}/profil?onglet=identite`);
  await page.getByLabel("Forme juridique").fill("SAS");
  await page.getByLabel("Adresse du siège").fill("12 rue de la République");
  await page.getByLabel("Code postal").fill("69002");
  await page.getByLabel("Ville").fill("Lyon");
  await page.getByRole("button", { name: "Enregistrer l'identité" }).click();
  await page.getByRole("status").getByText("Enregistré.").waitFor();
  // the billing details (Profil → Facturation): a wrong IBAN is refused, never guessed
  await page.goto(`${WEB}/profil?onglet=facturation`);
  await page.fill("#billing-vat_number", "FR44 732829320");
  await page.fill("#billing-capital", "10 000 €");
  await page.fill("#billing-registry", "RCS Lyon 732 829 320");
  await page.fill("#billing-iban", "FR76 0000 0000 0000");
  await page
    .getByRole("button", { name: "Enregistrer la facturation" })
    .click();
  await page.getByText("IBAN invalide.").waitFor();
  await page.fill("#billing-iban", "FR76 3000 6000 0112 3456 7890 189");
  await page.fill("#billing-bic", "AGRIFRPP");
  await page
    .getByRole("button", { name: "Enregistrer la facturation" })
    .click();
  await page.getByRole("status").getByText("Facturation enregistrée").waitFor();
  await page.screenshot({ path: `${S}/crm-facturation.png`, fullPage: true });
  // the client: SIRET and address, through the box's link
  await page.goto(contractInvoiceUrl);
  await page.getByRole("link", { name: "adresse du client" }).click();
  await page.waitForURL(/\/crm\/clients\/[0-9a-f-]+$/);
  await page
    .locator("section", {
      has: page.getByRole("heading", { name: "Coordonnées" }),
    })
    .getByRole("button", { name: "Modifier", exact: true })
    .click();
  await page
    .getByLabel("SIRET", { exact: true })
    .fill(luhnSiret("4123456780001"));
  await page.getByLabel("Adresse", { exact: true }).fill("4 place Bellecour");
  await page.getByLabel("Code postal").fill("69002");
  await page.getByRole("button", { name: "Enregistrer", exact: true }).click();
  await page.getByText("4 place Bellecour").first().waitFor();
  // nothing missing now: issued with the next number, the Factur-X PDF made in the background
  await page.goto(contractInvoiceUrl);
  await page.getByRole("heading", { name: "Brouillon de facture" }).waitFor();
  if (await page.getByText("À compléter avant d'émettre").count())
    throw new Error("mentions still missing once completed");
  await page.getByRole("button", { name: "Émettre la facture" }).click();
  const issueWindow = page.getByRole("dialog");
  const invoiceYear = new Intl.DateTimeFormat("fr-FR", {
    timeZone: "Europe/Paris",
    year: "numeric",
  }).format(new Date());
  await issueWindow.getByText(`F-${invoiceYear}-0001`).waitFor();
  await issueWindow.getByRole("button", { name: "Émettre la facture" }).click();
  await page
    .getByRole("heading", { name: `Facture F-${invoiceYear}-0001` })
    .waitFor();
  const invoicePdfButton = page.getByRole("button", {
    name: "Télécharger le PDF",
  });
  await invoicePdfButton.waitFor({ timeout: 90000 });
  const [invoicePdf] = await Promise.all([
    page.waitForEvent("download"),
    invoicePdfButton.click(),
  ]);
  await invoicePdf.saveAs(`${S}/crm-facture.pdf`);
  const invoiceBytes = fs.readFileSync(`${S}/crm-facture.pdf`);
  if (!invoiceBytes.subarray(0, 4).equals(Buffer.from("%PDF")))
    throw new Error("the invoice is not a PDF");
  const attached = execFileSync(PY, [
    "-I",
    "-c",
    "import sys; from pypdf import PdfReader; print(list(PdfReader(sys.argv[1]).attachments))",
    `${S}/crm-facture.pdf`,
  ]).toString();
  if (!attached.includes("factur-x.xml"))
    throw new Error(`the invoice PDF carries no Factur-X file: ${attached}`);
  // sent by e-mail to the client's contact, then paid in full
  await page.getByRole("button", { name: "Envoyer par e-mail" }).click();
  const mailWindow = page.getByRole("dialog");
  await mailWindow
    .getByText("Le PDF est joint. Vous recevez une copie.")
    .waitFor();
  if (
    (await mailWindow.getByLabel("À").inputValue()) !==
    "claire.martin@example.fr"
  )
    throw new Error("the invoice is not addressed to the client's contact");
  await mailWindow
    .getByRole("button", { name: "Envoyer", exact: true })
    .click();
  await mailWindow.waitFor({ state: "hidden" });
  await page.getByText("Envoyée", { exact: true }).first().waitFor();
  await page.getByRole("button", { name: "Enregistrer un paiement" }).click();
  const payWindow = page.getByRole("dialog");
  await payWindow
    .getByRole("button", { name: "Enregistrer le paiement" })
    .click();
  await payWindow.waitFor({ state: "hidden" });
  await page.getByText("Payée", { exact: true }).first().waitFor();
  await page.screenshot({ path: `${S}/crm-facture.png`, fullPage: true });
  step(
    "contract period invoiced: mentions completed through their links (wrong IBAN refused), issued F-AAAA-0001, Factur-X PDF, sent by e-mail, paid",
  );

  // the accepted quote (300 € HT): a 30 % advance, then the balance; nothing left to invoice
  const quoteBilling = page.locator("section", {
    has: page.getByRole("heading", { name: "Facturation du devis" }),
  });
  for (const [part, amount] of [
    ["Acompte", "90,00 €"],
    ["Solde", "210,00 €"],
  ]) {
    await page.goto(crmQuoteUrl);
    await quoteBilling.getByRole("button", { name: "Facturer" }).click();
    const billWindow = page.getByRole("dialog");
    await billWindow.getByRole("radio", { name: part }).click();
    await billWindow
      .getByText(`Montant de la facture : ${amount} HT`)
      .waitFor();
    await billWindow
      .getByRole("button", { name: "Préparer le brouillon" })
      .click();
    await page.waitForURL(/\/crm\/factures\/[0-9a-f-]+$/);
    await page.getByRole("button", { name: "Émettre la facture" }).click();
    await page
      .getByRole("dialog")
      .getByRole("button", { name: "Émettre la facture" })
      .click();
    await page
      .getByRole("heading", { name: /^Facture F-\d{4}-\d{4}$/ })
      .waitFor();
  }
  await page.goto(crmQuoteUrl);
  await quoteBilling.getByText("300,00 € HT").first().waitFor();
  await quoteBilling.getByText("0,00 € HT", { exact: true }).waitFor();
  if (await quoteBilling.getByRole("button", { name: "Facturer" }).isEnabled())
    await quoteBilling.getByRole("button", { name: "Facturer" }).click();
  await page
    .getByRole("dialog")
    .getByText("Rien à facturer : c'est déjà facturé.")
    .waitFor();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Retour" })
    .click();
  await page.screenshot({ path: `${S}/crm-devis-facture.png`, fullPage: true });
  step(
    "accepted quote: 30 % advance then balance issued, nothing left to invoice",
  );

  // the invoices list, the statistics of the year, the CRM dashboard's money tiles
  await menu.getByRole("link", { name: "Factures" }).click();
  await page.waitForURL(`${WEB}/crm/factures`);
  await page
    .getByText(`F-${invoiceYear}-0003`)
    .filter({ visible: true })
    .first()
    .waitFor();
  await page.screenshot({ path: `${S}/crm-factures.png`, fullPage: true });
  await menu.getByRole("link", { name: "Statistiques" }).click();
  await page.waitForURL(`${WEB}/crm/statistiques`);
  await page
    .getByText("CA facturé", { exact: true })
    .filter({ visible: true })
    .waitFor();
  await page
    .getByText("HT, avoirs déduits")
    .filter({ visible: true })
    .waitFor();
  if ((await page.getByText(`CA par mois — ${invoiceYear}`).count()) !== 1)
    throw new Error("no chart of the year's months");
  await page.getByText("Voir les chiffres").first().click();
  await page.screenshot({ path: `${S}/crm-statistiques.png`, fullPage: true });
  await menu.getByRole("link", { name: "Tableau de bord" }).click();
  await page.waitForURL(`${WEB}/crm`);
  await page
    .getByText("Encaissé ce mois", { exact: true })
    .filter({ visible: true })
    .waitFor();
  await page.screenshot({
    path: `${S}/crm-tableau-de-bord-chiffres.png`,
    fullPage: true,
  });
  step(
    "invoices list, statistics of the year (chart and its table), dashboard tiles",
  );

  // the hours of the month for the payroll, exported to Excel
  await menu.getByRole("link", { name: "Équipe" }).click();
  await page.waitForURL(`${WEB}/crm/equipe`);
  await page.getByRole("tab", { name: "Heures" }).click();
  await page.waitForURL(`${WEB}/crm/equipe?onglet=heures`);
  await page
    .getByRole("button", { name: /Karim Benali/ })
    .first()
    .waitFor();
  const [payroll] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("link", { name: "Exporter pour la paie" }).click(),
  ]);
  await payroll.saveAs(`${S}/crm-paie.xlsx`);
  if (
    !fs
      .readFileSync(`${S}/crm-paie.xlsx`)
      .subarray(0, 2)
      .equals(Buffer.from("PK"))
  )
    throw new Error("the payroll export is not an Excel file");
  await page.screenshot({ path: `${S}/crm-heures.png`, fullPage: true });
  // the agent's page still says nothing of invoices or prices
  const phoneAgain = await browser.newContext({
    viewport: { width: 390, height: 844 },
    isMobile: true,
    locale: "fr-FR",
  });
  const agentAgain = await phoneAgain.newPage();
  await agentAgain.goto(agentUrl);
  await agentAgain.getByRole("heading", { name: "Bonjour Karim" }).waitFor();
  const agentText = await agentAgain.locator("body").innerText();
  if (/factur|€/i.test(agentText))
    throw new Error("invoices or prices on the agent's page");
  await phoneAgain.close();
  await page.goto(`${WEB}/tableau-de-bord`); // back in « Appels d'offres »
  await page.getByRole("heading", { name: /^Bonjour/ }).waitFor();
  step(
    "payroll: the month's hours by agent, Excel export; nothing of invoices for the agent",
  );

  // 16 quinquies. Module CRM, lot 4 (ADR-061): a supplier and a stocked article with its
  // threshold; the contract's list « à emporter »; Karim loads it on his phone (no price, no
  // supplier) and reports « Il manque… »; the stock goes down; « Préparer les commandes »,
  // ordered BC-AAAA-0001, its PDF, sent by e-mail on a click; received in part, then in
  // full: the stock goes up; the day's list « 1 sur 1 chargés ».
  await page.goto(`${WEB}/crm`);
  await menu.getByRole("link", { name: "Commandes" }).click();
  await page.waitForURL(`${WEB}/crm/commandes`);
  await page.getByRole("tab", { name: "Fournisseurs" }).click();
  await page.waitForURL(/onglet=fournisseurs/);
  await page.getByRole("button", { name: "Nouveau fournisseur" }).click();
  await page.fill("#supplier-new-name", "Hygiène Pro");
  await page.fill("#supplier-new-email", "commandes@hygiene-pro.fr");
  await page.fill("#supplier-new-delay", "3");
  await page.getByRole("button", { name: "Enregistrer", exact: true }).click();
  await page
    .getByText("commandes@hygiene-pro.fr")
    .filter({ visible: true })
    .waitFor();
  await menu.getByRole("link", { name: "Stock" }).click();
  await page.waitForURL(`${WEB}/crm/stock`);
  const newArticle = async (name, unit, fields) => {
    await page.getByRole("button", { name: "Nouvel article" }).click();
    await page.fill("#article-new-name", name);
    await page.fill("#article-new-unit", unit);
    for (const [id, value] of Object.entries(fields))
      if (id === "supplier")
        await page.selectOption("#article-new-supplier", { label: value });
      else await page.fill(`#article-new-${id}`, value);
    await page
      .getByRole("button", { name: "Enregistrer", exact: true })
      .click();
    await page.locator("#article-new-name").waitFor({ state: "detached" });
  };
  await newArticle("Sac poubelle 90 l", "rouleau", {
    storage: "A2",
    stock: "10",
    supplier: "Hygiène Pro",
    ref: "SP90",
    cost: "4,50",
    alert: "5",
    reorder: "20",
  });
  await newArticle("Savon 5 l", "bidon", { storage: "B1", cost: "12" });
  const bagsRow = page
    .locator("li", { hasText: "Sac poubelle 90 l" })
    .filter({ visible: true });
  await bagsRow.getByText("10 rouleau").waitFor();
  step(
    "logistics: supplier Hygiène Pro, article « Sac poubelle 90 l » (A2, 10, threshold 5, order 20)",
  );

  // the contract's list « à emporter »: 3 bags at each visit
  await page.goto(crmContractUrl);
  const pickCard = page.getByRole("region", { name: "À emporter" });
  await pickCard.getByRole("button", { name: "Ajouter", exact: true }).click();
  await pickCard.getByRole("button", { name: "Ajouter", exact: true }).click();
  await pickCard
    .getByLabel("Article")
    .selectOption({ label: "Sac poubelle 90 l" });
  await pickCard.getByLabel(/^Quantité/).fill("3");
  await pickCard.getByRole("button", { name: "Enregistrer" }).click();
  await pickCard.getByText("3 rouleau · à chaque passage").waitFor();
  step("contract's list « à emporter »: 3 bags at each visit");

  // Karim's phone: today's list, loaded; nothing of prices or suppliers; « Il manque… »
  const phonePicks = await browser.newContext({
    viewport: { width: 390, height: 844 },
    isMobile: true,
    hasTouch: true,
    locale: "fr-FR",
  });
  const agentPicks = await phonePicks.newPage();
  await agentPicks.goto(agentUrl);
  const pickList = agentPicks.getByRole("region", { name: "À emporter" });
  const bagsBox = pickList.getByLabel(/Sac poubelle 90 l/);
  await bagsBox.click();
  await pickList.getByText("Tout est chargé.").waitFor();
  const phoneText = await agentPicks.locator("body").innerText();
  if (/€|Hygiène|BC-/.test(phoneText))
    throw new Error("a price, a supplier or an order on the agent's page");
  const reportCard = agentPicks.locator("article", {
    hasText: "Code porte 1234",
  });
  await reportCard.getByRole("button", { name: "Il manque…" }).click();
  await reportCard
    .getByLabel("Article")
    .selectOption({ label: "Savon 5 l (bidon)" });
  await reportCard.getByLabel("Quantité").last().fill("2");
  await reportCard.getByRole("button", { name: "Signaler" }).click();
  await reportCard.getByText("Savon 5 l × 2").waitFor();
  await agentPicks.screenshot({
    path: `${S}/crm-agent-a-emporter.png`,
    fullPage: true,
  });
  await phonePicks.close();
  step(
    "agent's phone: today's list loaded, no price nor supplier; « Il manque… » Savon × 2",
  );

  // the stock went down; prepared, ordered, its PDF, sent on a click; received in two goes
  await page.goto(`${WEB}/crm/stock`);
  // 3 bags left for the visit added now (and 3 more when the rhythm also falls today)
  await bagsRow.getByText(/\b[47] rouleau$/).waitFor();
  await bagsRow.getByText(/^À commander/).waitFor();
  await page.screenshot({ path: `${S}/crm-stock.png`, fullPage: true });
  await page.getByRole("button", { name: "Préparer les commandes" }).click();
  await page.getByText("Sans fournisseur : Savon 5 l.").waitFor();
  await page.getByRole("link", { name: "Voir les commandes" }).click();
  await page.waitForURL(`${WEB}/crm/commandes`);
  await page
    .locator("li", { hasText: "Hygiène Pro" })
    .filter({ visible: true })
    .getByRole("link", { name: "Brouillon" })
    .click();
  await page.waitForURL(/\/crm\/commandes\/[0-9a-f-]+$/);
  await page
    .getByRole("heading", { name: "Brouillon de commande — Hygiène Pro" })
    .waitFor();
  await page.getByRole("button", { name: "Passer la commande" }).click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Passer la commande" })
    .click();
  const orderYear = new Intl.DateTimeFormat("fr-FR", {
    timeZone: "Europe/Paris",
    year: "numeric",
  }).format(new Date());
  await page
    .getByRole("heading", { name: `Commande BC-${orderYear}-0001` })
    .waitFor();
  await page
    .getByRole("button", { name: "Télécharger le PDF" })
    .waitFor({ timeout: 90000 });
  await page.getByRole("button", { name: "Envoyer par e-mail" }).click();
  const orderMail = page.getByRole("dialog");
  if (
    (await orderMail.getByLabel("À").inputValue()) !==
    "commandes@hygiene-pro.fr"
  )
    throw new Error("the order is not addressed to the supplier");
  await orderMail.getByRole("button", { name: "Envoyer", exact: true }).click();
  await orderMail.waitFor({ state: "hidden" });
  await page
    .getByText(/^par e-mail le .* à commandes@hygiene-pro\.fr$/)
    .waitFor();
  await page.getByRole("button", { name: "Réception", exact: true }).click();
  const receive = page.getByRole("dialog");
  await receive.getByLabel("Reçu aujourd'hui").fill("5");
  await receive
    .getByRole("button", { name: "Enregistrer la réception" })
    .click();
  await receive.waitFor({ state: "hidden" });
  await page.getByText("Livrée en partie", { exact: true }).first().waitFor();
  await page.getByRole("button", { name: "Tout reçu" }).click();
  await receive
    .getByRole("button", { name: "Enregistrer la réception" })
    .click();
  await receive.waitFor({ state: "hidden" });
  await page.getByText("Livrée", { exact: true }).first().waitFor();
  await page.screenshot({ path: `${S}/crm-commande.png`, fullPage: true });
  await page.goto(`${WEB}/crm/stock`);
  const bagsNow = await bagsRow.innerText();
  if (!/\b(2[4-9]|[3-9]\d) rouleau/.test(bagsNow))
    throw new Error(`the stock did not go up on reception: ${bagsNow}`);
  step(
    "stock 7 « À commander »; prepared, ordered BC-AAAA-0001, PDF, e-mailed; received 5 then all: stock up",
  );

  // the day's lists: Karim's is loaded
  await menu.getByRole("link", { name: "À emporter" }).click();
  await page.waitForURL(`${WEB}/crm/a-emporter`);
  const karimList = page.locator("section", { hasText: "Karim Benali" });
  await karimList.getByText(/^1 sur [12] chargé$/).waitFor();
  if (
    !(await karimList
      .getByRole("checkbox", { name: /Sac poubelle 90 l/ })
      .isChecked())
  )
    throw new Error(
      "the bags loaded on the phone are not loaded at the office",
    );
  await page.screenshot({ path: `${S}/crm-a-emporter.png`, fullPage: true });
  await page.goto(`${WEB}/tableau-de-bord`); // back in « Appels d'offres »
  await page.getByRole("heading", { name: /^Bonjour/ }).waitFor();
  step("the day's lists « à emporter »: Karim's bags loaded");

  // 16 quinquies bis. The profile takes from the CRM what it already holds, and the stock what
  // the profile holds (ADR-099): nothing without a click, nothing typed twice.
  await page.goto(`${WEB}/crm/stock`);
  const soapRow = page
    .locator("li", { hasText: "Savon 5 l" })
    .filter({ visible: true })
    .first();
  await page.getByRole("button", { name: "Actions sur Savon 5 l" }).click();
  await page.getByRole("menuitem", { name: "Modifier" }).click();
  await soapRow.getByText("Pour vos appels d'offres (facultatif)").click();
  await soapRow.getByLabel("Marque").fill("Tork");
  await soapRow.getByLabel("Norme ou écolabel").fill("Ecolabel européen");
  await soapRow
    .getByRole("button", { name: "Enregistrer", exact: true })
    .click();
  await soapRow.getByLabel("Marque").waitFor({ state: "detached" });
  await page.goto(`${WEB}/profil?onglet=moyens`);
  await page.getByRole("heading", { name: "Déjà dans votre CRM" }).waitFor();
  await page.getByRole("checkbox", { name: /^Sac poubelle 90 l/ }).uncheck();
  await page.getByRole("checkbox", { name: /^Détergent/ }).uncheck();
  await page.screenshot({ path: `${S}/profil-crm.png`, fullPage: true });
  await page.getByRole("button", { name: /^Reprendre dans le profil/ }).click();
  const soapLine = page
    .getByRole("list", { name: "Produits d'entretien" })
    .locator("li", { hasText: "Savon 5 l" });
  await soapLine.getByText("Tork · Ecolabel européen").waitFor();
  await soapLine.getByText("Stock", { exact: true }).waitFor();
  await soapLine.getByRole("link", { name: "Changer dans le stock" }).waitFor();
  if (await soapLine.getByRole("button", { name: /^Modifier/ }).count())
    throw new Error("a line of the stock can be changed in the profile");
  await page
    .getByRole("list", { name: "Moyens humains" })
    .locator("li", { hasText: "Agent de propreté" })
    .getByText("× 1 · 1 CDI")
    .waitFor();
  await page.goto(`${WEB}/crm/stock`);
  await page.getByText(/articles de votre profil ne sont pas/).click();
  await page.getByRole("checkbox", { name: /^Aspirateur Numatic/ }).uncheck();
  await page.getByRole("button", { name: /^Mettre dans le stock/ }).click();
  await page
    .getByText("1 article de votre profil n'est pas dans le stock")
    .waitFor();
  await page.getByText("Monobrosse Taski Ergodisc").first().waitFor();
  step(
    "profile and CRM tied: a product and the team taken from the CRM and changed there only, a machine of the profile put in the stock",
  );

  // 16 quinquies ter. Fill without typing (ADR-101): the photo of a plate, the CV of a person
  // already there, a safety sheet in the stock, then a Word given to someone and given back.
  await page.goto(`${WEB}/profil?onglet=moyens`);
  await page.getByRole("button", { name: "Photographier la plaque" }).click();
  await page.setInputFiles("#read-equipment", `${S}/plaque.jpg`);
  const readBox = page.getByRole("region", { name: /^À vérifier/ });
  await readBox.getByText("Lu sur une photo", { exact: false }).waitFor();
  if ((await readBox.getByLabel("Modèle").inputValue()) !== "SC401")
    throw new Error("the plate did not fill the form");
  await page.screenshot({ path: `${S}/profil-plaque.png`, fullPage: true });
  await readBox.getByRole("button", { name: "Enregistrer" }).click();
  await readBox.waitFor({ state: "detached" });
  await page
    .getByRole("list", { name: "Moyens matériels" })
    .getByText(/Nilfisk · SC401 · 66 dB\(A\)/)
    .waitFor();
  await page.getByRole("button", { name: "Lire un CV" }).click();
  await page.setInputFiles("#read-person", `${S}/CV Ana Silva.docx`);
  await page.getByRole("button", { name: "Lire le CV" }).click();
  await readBox
    .getByRole("radio", { name: /déjà dans votre profil : compléter/ })
    .waitFor();
  await readBox.getByText(/Ce CV montre une adresse/).waitFor();
  await readBox.getByRole("button", { name: "Enregistrer" }).click();
  await readBox.waitFor({ state: "detached" });
  const leaders = page.getByRole("list", { name: "Encadrement" });
  await leaders.getByText(/CQP chef d'équipe/).waitFor();
  if ((await leaders.getByText("Ana Silva", { exact: true }).count()) !== 1)
    throw new Error("a person already in the profile was added twice");
  await page.goto(`${WEB}/crm/stock`);
  await page.getByRole("button", { name: "Nouvel article" }).click();
  await page
    .getByRole("button", { name: "Lire une fiche ou une étiquette" })
    .click();
  await page.setInputFiles("#article-read-product", `${S}/FDS Sani Plus.docx`);
  await page.getByLabel("Norme ou écolabel").waitFor();
  if ((await page.getByLabel("Norme ou écolabel").inputValue()) !== "EN 14476")
    throw new Error("the safety sheet did not fill the article");
  await page.getByRole("button", { name: "Annuler", exact: true }).click();
  await page.goto(`${WEB}/profil`);
  await page
    .getByRole("button", { name: "Faire remplir par quelqu'un" })
    .click();
  const askWindow = page.getByRole("dialog");
  const [askWord] = await Promise.all([
    page.waitForEvent("download"),
    askWindow.getByRole("link", { name: "Télécharger le Word" }).click(),
  ]);
  await askWord.saveAs(`${S}/a-remplir.docx`);
  execFileSync(PY, [
    "-c",
    [
      "import sys, docx",
      "d = docx.Document(sys.argv[1])",
      "row = next(r for t in d.tables for r in t.rows if r.cells[0].text.startswith('Niveau de bruit'))",
      "row.cells[1].text = '70 dB(A)'",
      "d.save(sys.argv[2])",
    ].join("\n"),
    `${S}/a-remplir.docx`,
    `${S}/a-remplir-rendu.docx`,
  ]);
  await page.setInputFiles("#filled-word", `${S}/a-remplir-rendu.docx`);
  await askWindow.getByText("70 dB(A)", { exact: true }).waitFor();
  await page.screenshot({ path: `${S}/profil-word-rendu.png` });
  await askWindow
    .getByRole("button", { name: "Enregistrer 1 réponse" })
    .click();
  await askWindow.getByText("1 réponse est enregistrée.").waitFor();
  await askWindow.getByRole("button", { name: "Fermer" }).click();
  await page.goto(`${WEB}/profil?onglet=engagements`);
  await page
    .getByLabel("Niveau de bruit à ne pas dépasser")
    .and(page.locator('[value="70 dB(A)"]'))
    .waitFor();
  step(
    "filled without typing: a machine from its plate, a person completed from a CV, an article from a safety sheet, a Word filled by someone and given back",
  );

  // 16 sexies. ADR-066: the search of the CRM (its words stay in the address), then a
  // colleague without « Voit les prix »: not one amount on their screens, the pages made of
  // prices closed even by their address, the box ticked again gives them back.
  await page.goto(`${WEB}/crm`);
  await page.getByLabel("Rechercher dans le CRM").fill("tilleuls");
  await page
    .getByRole("heading", { name: "Résultats pour « tilleuls »" })
    .waitFor();
  const crmResults = page.locator("section", {
    has: page.getByRole("heading", { name: /^Résultats pour/ }),
  });
  await crmResults.getByRole("link", { name: /^Client / }).waitFor();
  await crmResults
    .getByRole("link", { name: /^Devis / })
    .first()
    .waitFor();
  await page.waitForURL(/\/crm\?q=tilleuls$/);
  await page.screenshot({ path: `${S}/crm-recherche.png`, fullPage: true });
  await crmResults.getByRole("link", { name: /^Client / }).click();
  await page.getByRole("heading", { name: clientName }).waitFor();
  const crmClientUrl = page.url();
  await page.goBack();
  await crmResults.getByRole("link", { name: /^Client / }).waitFor();
  await page.goto(`${WEB}/crm/devis`);
  await page.getByRole("button", { name: /^Acceptés/ }).click();
  await page.getByLabel("Rechercher un devis").fill("tilleuls");
  await page.waitForURL(/filtre=acceptes&q=tilleuls$/);
  await page.reload();
  await page
    .getByRole("button", { name: /^Acceptés/, pressed: true })
    .waitFor();
  await page.getByText(clientName).first().waitFor();
  await page.getByLabel("Rechercher un devis").fill("introuvable-e2e");
  await page.waitForURL(/q=introuvable-e2e$/);
  await page.getByText(clientName).waitFor({ state: "detached" });
  step(
    "CRM search: the client and the quote found, « Précédent » gives the results back; a list's tab and words kept by a reload",
  );
  // quotes made before Pilao (ADR-080): an Excel read, checked beside its file, saved with
  // its number, its date and its client; two photos of a paper quote; the same Excel again
  await page.goto(`${WEB}/crm/devis`);
  await page.getByRole("link", { name: "Importer un devis" }).click();
  const importOne = async (files) => {
    await page.setInputFiles("#import-files", files);
    await page.getByRole("button", { name: /^Lire le devis · 1/ }).click();
    await page.waitForURL(/\/crm\/devis\/importer\/[0-9a-f-]{36}$/);
    await page
      .getByRole("button", { name: "Enregistrer le devis" })
      .waitFor({ timeout: 30000 });
  };
  await importOne(`${S}/devis_bellevue.xlsx`);
  await page.getByText(/Total juste : 400,00\s€ HT/).waitFor();
  await onScreen('[data-cell="A1"]').waitFor({ timeout: 30000 });
  for (const [field, value] of [
    ["#import-client-name", "Copropriété Bellevue"],
    ["#import-client-email", "bellevue@example.fr"],
    ["#import-number", "EG-2025-041"],
    ["#import-date", "2025-03-12"],
  ])
    if ((await page.inputValue(field)) !== value)
      throw new Error(`${field}: ${await page.inputValue(field)}`);
  await page.screenshot({ path: `${S}/import-relecture.png`, fullPage: true });
  await page.selectOption("#import-stage", "sent");
  await page.getByRole("button", { name: "Enregistrer le devis" }).click();
  await page.getByRole("heading", { name: "Devis n° EG-2025-041" }).waitFor();
  await page.getByRole("button", { name: "Télécharger le PDF" }).waitFor();
  await page.screenshot({ path: `${S}/import-devis.png`, fullPage: true });
  await page.getByRole("link", { name: "voir le fichier d'origine" }).click();
  await onScreen('[data-cell="A1"]').waitFor({ timeout: 30000 });
  await page.goto(`${WEB}/crm/clients?q=bellevue`);
  await page.getByText("Copropriété Bellevue").first().waitFor();
  // the paper quote: what was not read is yellow, the date asked before saving
  await page.goto(`${WEB}/crm/devis/importer`);
  await importOne([`${S}/devis_papier_1.jpg`, `${S}/devis_papier_2.jpg`]);
  await page.getByText(/Devis lu sur une photo/).waitFor();
  await onScreen(".page[data-page-number='2']").waitFor({ timeout: 30000 });
  await page.getByText("Date pas lue : à compléter.").waitFor();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: `${S}/import-telephone.png`, fullPage: true });
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.getByRole("button", { name: "Enregistrer le devis" }).click();
  await page.getByText("Indiquez la date du devis.").waitFor();
  await page.fill("#import-date", "2024-11-05");
  await page.getByRole("button", { name: "Enregistrer le devis" }).click();
  await page.waitForURL(/\/crm\/devis\/[0-9a-f-]{36}$/);
  await page
    .getByText(/Mme Durand/)
    .first()
    .waitFor();
  // the same Excel: its number is taken, its client found; not imported, nothing is left
  await page.goto(`${WEB}/crm/devis/importer`);
  await importOne(`${S}/devis_bellevue.xlsx`);
  await page.getByText(/Ce numéro est déjà celui d'un de vos devis/).waitFor();
  await page.getByRole("radio", { name: "Déjà dans mes clients" }).waitFor();
  if (!(await page.locator("#import-client").inputValue()))
    throw new Error("the client already known is not chosen");
  await page.getByRole("button", { name: "Ne pas importer" }).click();
  await page.getByRole("button", { name: "Supprimer le fichier" }).click();
  await page.waitForURL(/\/crm\/devis\/importer$/);
  await page.getByText("À relire").waitFor({ state: "detached" });
  step(
    "a quote made before imported from its Excel (client, number, date, discount, total checked) and from two photos (what was not read asked); the same one again: number taken, client found",
  );

  const blindEmail = `chef${n}@example.fr`;
  await page.goto(`${WEB}/profil?onglet=utilisateurs`);
  await page.getByLabel("E-mail du collaborateur").fill(blindEmail);
  await page.getByLabel("Nom (facultatif)").fill("Nadia Chef d'équipe");
  await page
    .getByLabel("Voit les prix (un administrateur les voit toujours)")
    .uncheck();
  await page.getByRole("button", { name: "Inviter", exact: true }).click();
  await page.getByText(`Invitation envoyée à ${blindEmail}.`).waitFor();
  await page.screenshot({ path: `${S}/voit-les-prix.png`, fullPage: true });
  await page.waitForTimeout(500);
  const blindInvite = [
    ...fs
      .readFileSync(`${S}/api.log`, "utf8")
      .matchAll(/(http:\/\/localhost:3000\/invitation\?token=\S+)/g),
  ].at(-1)[1];
  const blindContext = await browser.newContext({
    locale: "fr-FR",
    viewport: { width: 1280, height: 900 },
    deviceScaleFactor: 2,
  });
  const blind = await blindContext.newPage();
  current = blind;
  await blind.goto(blindInvite);
  await blind.getByLabel("Mot de passe").fill("correct-horse-battery");
  await blind.getByLabel("J'accepte les", { exact: false }).check();
  await blind.getByRole("button", { name: "Créer mon accès" }).click();
  await blind.waitForURL(`${WEB}/tableau-de-bord`);
  const refused = [];
  blind.on("response", (r) => {
    if (r.status() === 403) refused.push(r.url());
  });
  const readBlind = async (url, name) => {
    await blind.goto(url);
    await blind.locator("main h1, main h2").first().waitFor();
    await blind.waitForLoadState("networkidle");
    await blind.getByText("Chargement…").waitFor({ state: "detached" });
    const text = await blind.locator("main").innerText();
    if (/\d\s*€|undefined|NaN/.test(text))
      throw new Error(
        `${name}: an amount is shown: ${text.match(/.{0,60}(\d\s*€|undefined|NaN)/)[0]}`,
      );
    await blind.screenshot({
      path: `${S}/sans-prix-${name}.png`,
      fullPage: true,
    });
    return text;
  };
  await readBlind(`${WEB}/crm?q=tilleuls`, "crm");
  for (const closed of ["Devis", "Factures", "Commandes", "Statistiques"])
    if (await blind.getByRole("link", { name: closed, exact: true }).count())
      throw new Error(`« ${closed} » is in the menu of a blind account`);
  await blind
    .getByRole("link", { name: "Contrats", exact: true })
    .first()
    .waitFor();
  if (await blind.getByRole("link", { name: /^Devis / }).count())
    throw new Error("the search gives a quote to a blind account");
  await readBlind(`${WEB}/crm/clients`, "clients");
  const card = await readBlind(crmClientUrl, "client");
  if (!card.includes("Entretien des parties communes"))
    throw new Error("the quote left the client's history");
  await readBlind(`${WEB}/crm/contrats`, "contrats");
  await readBlind(crmContractUrl, "contrat");
  await readBlind(`${WEB}/crm/chantiers`, "chantiers");
  await blind
    .getByRole("link", { name: "Entretien des parties communes" })
    .first()
    .click();
  await blind.waitForURL(/\/crm\/chantiers\/[0-9a-f-]+$/);
  await readBlind(blind.url(), "chantier");
  await readBlind(`${WEB}/crm/planning`, "planning");
  await readBlind(`${WEB}/crm/a-emporter`, "a-emporter");
  await readBlind(`${WEB}/crm/equipe`, "equipe");
  await readBlind(`${WEB}/crm/equipe?onglet=heures`, "heures");
  await readBlind(`${WEB}/crm/stock`, "stock");
  // an article changed without its cost: the cost is kept for those who see it
  await blind
    .getByRole("button", { name: /^Actions sur / })
    .first()
    .click();
  await blind.getByRole("menuitem", { name: "Modifier" }).click();
  await blind.getByLabel("Rangement").fill("B7");
  if (await blind.getByLabel(/^Coût unitaire/).count())
    throw new Error("the article's cost is shown to a blind account");
  await blind.getByRole("button", { name: "Enregistrer", exact: true }).click();
  await blind.getByText("B7").first().waitFor();
  for (const closed of [
    crmQuoteUrl,
    `${WEB}/crm/devis`,
    `${WEB}/crm/factures`,
    `${WEB}/crm/commandes`,
    `${WEB}/crm/statistiques`,
    `${WEB}/crm/contrats/nouveau`,
  ]) {
    await blind.goto(closed);
    await blind
      .getByText("Réservé aux comptes qui voient les prix.", { exact: false })
      .waitFor();
  }
  await readBlind(`${WEB}/profil?onglet=references`, "references");
  await readBlind(`${WEB}/profil?onglet=chiffre-affaires`, "profil");
  if (await blind.locator("#rate-labour").count())
    throw new Error("the rates are shown to a blind account");
  await blind.goto(bidUrl);
  await blind.locator("#prochaine-etape").waitFor();
  await blind.waitForLoadState("networkidle");
  if (await blind.getByRole("button", { name: /Prix/ }).count())
    throw new Error("the « Prix » step is shown to a blind account");
  await blind.screenshot({
    path: `${S}/sans-prix-dossier.png`,
    fullPage: true,
  });
  if (refused.length)
    throw new Error(`a blind screen calls a closed route: ${refused[0]}`);
  // the box ticked by the administrator: at the next page, the prices are back
  current = page;
  await page.reload();
  // flips once the server has saved it
  await page.getByLabel(`${blindEmail} voit les prix`).click();
  await page.getByText(`${blindEmail} voit maintenant les prix.`).waitFor();
  current = blind;
  await blind.goto(`${WEB}/crm/devis?filtre=tous`);
  await blind.getByText(clientName).first().waitFor();
  await blindContext.close();
  current = page;
  step(
    "a colleague without the prices: not one amount on 13 screens, six pages closed by their address, no « Prix » step, an article changed with its cost kept; the box ticked gives the prices back",
  );

  // 16 septies. ADR-069: the assistant, turned on for this company; a written request makes a
  // draft quote with the dictated price, said on its page; before that, the route is closed.
  const askAssistant = (text) =>
    page.request.post(`${API}/assistant/messages`, {
      headers: { origin: WEB },
      data: { text },
    });
  if ((await askAssistant("bonjour")).status() !== 403)
    throw new Error("the assistant answers without its module");
  await admin.goto(`${WEB}/admin/entreprises`);
  await admin
    .getByRole("link", { name: "Nettoyage E2E", exact: true })
    .first()
    .click();
  await admin.getByRole("button", { name: "Activer Assistant" }).click();
  await admin.getByText("« Assistant » activé.").waitFor();
  step("the assistant turned on by Pilao for one company");

  // the window (ADR-070): beside the page on a computer. The AI down first, then the same
  // question asked again: written once, one draft.
  const question =
    "un devis pour Tilleuls : Lavage des halls à 480 euros le forfait";
  const messages = "**/assistant/messages";
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(`${WEB}/crm`);
  await page.getByRole("button", { name: "Ouvrir l'assistant" }).click();
  await page.getByText("Que puis-je faire pour vous ?").waitFor();
  // « Le point du jour » (ADR-086), before anything is asked
  await page
    .getByRole("region", { name: "Le point du jour" })
    .getByText("Date limite passée — Nettoyage PLACE E2E")
    .waitFor();
  await page.screenshot({ path: `${S}/assistant-accueil.png` });
  await page.route(messages, (route) =>
    route.fulfill({
      status: 503,
      contentType: "application/json",
      headers: {
        "access-control-allow-origin": WEB,
        "access-control-allow-credentials": "true",
      },
      body: JSON.stringify({
        error: {
          code: "assistant_unavailable",
          message: "L'IA ne répond pas.",
        },
      }),
    }),
  );
  await page.getByLabel("Votre demande").fill(question);
  await page.keyboard.press("Enter");
  await page.getByText("L'IA ne répond pas.").waitFor();
  await page.unroute(messages);
  await page.getByRole("button", { name: "Réessayer" }).click();
  await page.waitForURL("**/crm/devis/*");
  await page.getByText("Brouillon créé par l'assistant.").waitFor();
  await page.getByText("Lavage des halls").first().waitFor();
  const talk = page.getByRole("log");
  if ((await talk.getByText(question).count()) !== 1)
    throw new Error("the question is written twice in the conversation");
  await talk.getByText(/480,00\s€/).waitFor();
  await page.screenshot({ path: `${S}/assistant-devis.png` });
  // its lines changed by saying it, then put back (ADR-083): the page beside follows
  for (const [words, total] of [
    ["mets 10 % de remise", /432,00\s€/],
    ["annule la remise", /480,00\s€/],
  ]) {
    await page.getByLabel("Votre demande").fill(words);
    await page.keyboard.press("Enter");
    await talk.getByText(total).last().waitFor();
    await page.getByRole("main").getByText(total).first().waitFor();
  }
  // kept through a reload; the draft deleted from its card
  await page.reload();
  await talk.getByRole("link", { name: "Relire" }).last().waitFor();
  await talk.getByRole("button", { name: "Supprimer" }).last().click();
  await talk.getByRole("button", { name: "Oui, supprimer" }).click();
  await page.waitForURL("**/crm/devis");
  await talk
    .getByRole("link", { name: "Relire" })
    .first()
    .waitFor({ state: "detached" }); // every card of it
  // on a phone: the whole screen, then the answer above the bubble when a record opens
  await page.getByRole("button", { name: "Fermer", exact: true }).click();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "Ouvrir l'assistant" }).click();
  await page
    .getByLabel("Votre demande")
    .fill("Je veux voir la fiche de Tilleuls");
  await page.keyboard.press("Enter");
  await page.waitForURL("**/crm/clients/*");
  await page.getByText("Continuer la conversation").waitFor();
  await page.screenshot({ path: `${S}/assistant-telephone.png` });
  await page.getByRole("button", { name: "Fermer la réponse" }).click();
  await page.setViewportSize({ width: 1280, height: 900 });
  step(
    "the assistant's window: the AI down then asked again, one draft opened beside the talk, a discount put on it then taken off by saying it, kept by a reload, deleted from its card; on a phone the answer stays above the bubble",
  );

  // ADR-077: it acts. A comment on the very element, seen at once beside; validated, its answer
  // told by itself; the CCTP opened at its page; a public client without a SIRET; a quote sent
  // by e-mail after a « oui », and not before.
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(`${bidUrl}?onglet=analyse`);
  // ADR-106: beside the analysis and the memoir, it is there without being called
  await page.getByRole("button", { name: "Nouvelle conversation" }).click();
  await page.getByText("J'ai lu tout le DCE.", { exact: false }).waitFor();
  const asked = []; // never faster than a person: 20 questions a minute at most (HTTP 429)
  const order = async (words) => {
    const now = Date.now();
    while (asked.length && asked[0] < now - 61000) asked.shift();
    if (asked.length >= 14) await page.waitForTimeout(asked[0] + 61000 - now);
    asked.push(Date.now());
    await page.getByLabel("Votre demande").fill(words);
    await page.waitForFunction(() => {
      // nothing is sent while the talk of the day is still being read
      const send = document.querySelector('button[aria-label="Envoyer"]');
      return send && !send.disabled;
    });
    await page.keyboard.press("Enter");
  };
  const sheet = page.getByRole("article", {
    name: "À surveiller",
    exact: true,
  });
  await sheet.waitFor();
  await order("mets un commentaire sur les pénalités : pas de problème");
  await sheet.getByText("« pas de problème »").waitFor({ timeout: 20000 });
  await sheet.getByRole("button", { name: "Valider · 1 crédit" }).waitFor();
  await page.screenshot({ path: `${S}/assistant-commentaire.png` });
  await order("valide-le");
  await sheet
    .getByRole("button", { name: "Garder ma version" })
    .waitFor({ timeout: 60000 });
  await talk
    .getByText("Le RC renvoie aux pénalités du CCAP.", { exact: false })
    .waitFor({ timeout: 30000 }); // told by itself, without any question
  await order("relance l'analyse");
  await talk
    .getByText(/Ce qui a changé|Rien n'a changé/)
    .waitFor({ timeout: 90000 }); // what changed, told when it is over
  await page.screenshot({ path: `${S}/assistant-relance.png` });
  // ADR-078: a line of the documents and a passage of the memoir, changed by saying it
  await page.getByRole("tab", { name: "Documents" }).click();
  const beside = page.waitForResponse((r) => /\/documents$/.test(r.url()));
  await order("le lieu et la date : Paris, le 6 janvier 2027");
  await talk
    .getByText("Paris, le 6 janvier 2027", { exact: false })
    .nth(1) // the person's words, then what Pilao wrote
    .waitFor({ timeout: 30000 });
  await (await beside).finished(); // the page beside reads itself again
  await page.waitForTimeout(300);
  const [toldDc1] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: /^Télécharger DC1/ }).click(),
  ]);
  await toldDc1.saveAs(`${S}/DC1-assistant.docx`);
  if (!docxText(`${S}/DC1-assistant.docx`).includes("Paris, le 6 janvier 2027"))
    throw new Error("what the assistant was told is not in DC1");
  await order(
    "dans le mémoire mets « intervenir sous 1 heure » au lieu de « intervenir sous 2 heures »",
  );
  // (a page left stays in the browser, hidden: only what is on the screen counts)
  const written = page
    .getByText("Changé par l'assistant")
    .filter({ visible: true });
  await written.first().waitFor({ timeout: 60000 }); // seen beside without any click
  await page.waitForURL(/chapitre=/); // open at the chapter that changed
  await page.waitForFunction(() => {
    const change = document.querySelector("article [data-change]");
    const top = change?.getBoundingClientRect().top ?? -1;
    return top >= 0 && top < window.innerHeight;
  });
  await page.screenshot({ path: `${S}/assistant-memoire.png` });
  await page
    .getByRole("button", { name: "Garder", exact: true })
    .first()
    .click();
  // ADR-106: a passage touched, and only « mets … au lieu de … »: it knows which one
  const touched = page
    .locator("article[id^=chapter-] p", { hasText: "intervenir sous 1 heure" })
    .filter({ visible: true })
    .first();
  await touched.click();
  await page
    .getByRole("button", { name: "Ne plus parler de ce passage" })
    .waitFor();
  await order(
    "mets « intervenir sous 30 minutes » au lieu de « intervenir sous 1 heure »",
  );
  await written.first().waitFor({ timeout: 60000 });
  await page
    .getByRole("button", { name: "Annuler", exact: true })
    .first()
    .click();
  await written.first().waitFor({ state: "hidden" });
  await touched.waitFor();
  // on a phone: the memoir, and the assistant in a bar at its foot
  await page.getByRole("button", { name: "Fermer", exact: true }).click();
  await page.setViewportSize({ width: 390, height: 844 });
  const footBar = page.getByRole("region", { name: "Assistant" });
  await footBar.waitFor();
  await touched.click();
  await footBar
    .getByRole("button", { name: "Ne plus parler de ce passage" })
    .waitFor();
  if (
    await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth + 1,
    )
  )
    throw new Error("the memoir widens the page on a phone");
  await page.screenshot({ path: `${S}/assistant-memoire-telephone.png` });
  await footBar
    .getByRole("button", { name: "Ne plus parler de ce passage" })
    .click();
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.getByRole("button", { name: "Ouvrir l'assistant" }).click();
  await order("ouvre le CCTP à la page 2");
  await page.waitForURL("**/fichier/*?page=2");
  await onScreen(".page[data-page-number='2'] .textLayer span").waitFor({
    timeout: 30000,
  });
  if ((await page.getByLabel("Aller à la page").inputValue()) !== "2")
    throw new Error("the CCTP does not open at the page asked for");
  await page.screenshot({ path: `${S}/assistant-cctp.png` });
  const consulate = `Consulat d'essai ${n}`;
  await order(`ajoute le client public ${consulate}`);
  await page.waitForURL("**/crm/clients/*");
  await page.getByRole("heading", { name: consulate }).waitFor();
  await page.screenshot({ path: `${S}/assistant-client.png` });
  await order(
    `un devis pour ${consulate} : Lavage du hall à 300 euros le forfait`,
  );
  await page.waitForURL("**/crm/devis/*");
  const heading = page.getByRole("heading", { name: /Devis n° / });
  await heading.waitFor();
  const quoteNumber = (await heading.first().innerText())
    .replace("Devis n° ", "")
    .trim();
  await page
    .getByRole("button", { name: "Envoyer par e-mail" })
    .and(page.locator(":enabled"))
    .waitFor({ timeout: 60000 }); // its PDF is ready
  // « ouvre » is its PDF; « modifier » its page, known from the PDF on the screen (ADR-092)
  await order(`ouvre le devis ${quoteNumber}`);
  await page.waitForURL("**/fichier/*");
  await onScreen(".page[data-page-number='1'] .textLayer span").waitFor({
    timeout: 30000,
  });
  await page.screenshot({ path: `${S}/assistant-devis-pdf.png` });
  await page.getByRole("link", { name: "Page du devis" }).click();
  await page.waitForURL("**/crm/devis/*");
  await order(`ouvre le devis ${quoteNumber}`);
  await page.waitForURL("**/fichier/*");
  await order("je veux modifier ce devis");
  await page.waitForURL("**/crm/devis/*");
  await order(`envoie le devis ${quoteNumber} à consulat@example.fr`);
  await talk.getByText(/J'envoie .*consulat@example\.fr.*\?/).waitFor();
  await page.getByText("Étape :").waitFor();
  if (
    await page
      .getByText("à consulat@example.fr", { exact: false })
      .locator("visible=true")
      .and(page.locator("main *"))
      .count()
  )
    throw new Error("the quote is sent before the yes");
  await page.screenshot({ path: `${S}/assistant-envoi.png` });
  await order("oui");
  await page
    .getByText(/^Envoyé le .* à consulat@example\.fr$/)
    .waitFor({ timeout: 30000 });
  await page.getByRole("button", { name: "Renvoyer par e-mail" }).click();
  await page.getByRole("dialog", { name: "Envoyer par e-mail" }).waitFor();
  await page.screenshot({ path: `${S}/devis-email.png` });
  await page
    .getByRole("dialog", { name: "Envoyer par e-mail" })
    .getByRole("button", { name: "Retour" })
    .click();
  await page.getByRole("button", { name: "Fermer", exact: true }).click();
  await page.setViewportSize({ width: 1280, height: 900 });
  step(
    "the assistant acts: a comment on the element, seen at once and validated, its answer told by itself; a line of DC1 and a passage of the memoir changed by saying it; the CCTP opened at its page; a public client without a SIRET; a quote sent by e-mail only after « oui »",
  );

  // 16 octies bis. ADR-090 and ADR-091: the company's own template, prefix and first number, a
  // quote that starts with them; then its own mailbox, a wrong password told, and that quote
  // leaves from its address. In the administration, Pilao's own mail server, tried then undone.
  await page.goto(`${WEB}/crm/reglages`);
  await page.getByRole("radio", { name: /^Moderne/ }).check();
  await page.getByRole("button", { name: "Voir une facture" }).click();
  await page
    .getByRole("img", { name: "Exemple de facture à votre nom" })
    .waitFor({ timeout: 40000 });
  await page.fill("#number-quote-prefix", "ne-dev");
  await page.fill("#number-quote-next", "118");
  await page.fill("#number-contract-prefix", "ct");
  await page.fill("#number-contract-next", "45");
  await page.fill("#start-deposit", "30");
  const firstNumber = `NE-DEV-${new Date().getFullYear()}-0118`;
  await page.getByText(firstNumber).waitFor();
  await page.screenshot({ path: `${S}/reglages-crm.png`, fullPage: true });
  await page.getByRole("button", { name: "Enregistrer les réglages" }).click();
  await page.getByText("Réglages enregistrés").waitFor();
  const ownBox = page.locator("#envoi");
  await ownBox.getByText(/via Pilao/).waitFor();
  await ownBox.getByRole("button", { name: "Relier ma boîte e-mail" }).click();
  await ownBox.getByLabel("Votre adresse e-mail").fill("contact@netpro.fr");
  await ownBox.getByRole("button", { name: "Continuer" }).click();
  await ownBox.getByLabel("Serveur d'envoi (SMTP)").fill("127.0.0.1");
  await ownBox.getByLabel("Port", { exact: true }).fill("5465");
  await ownBox.getByLabel("Nom que vos clients verront").fill("Net Pro");
  await ownBox.getByLabel("Mot de passe").fill("pas le bon");
  const tryMailbox = ownBox.getByRole("button", {
    name: "Envoyer un e-mail d'essai et enregistrer",
  });
  await tryMailbox.click();
  await ownBox.getByText(/refuse l'identifiant ou le mot de passe/).waitFor();
  await ownBox.getByLabel("Mot de passe").fill(MAIL_PASSWORD);
  await tryMailbox.click();
  await ownBox.getByText(/Un e-mail d'essai est parti à/).waitFor();
  await ownBox.getByText("Net Pro <contact@netpro.fr>").waitFor();
  await ownBox.screenshot({ path: `${S}/boite-entreprise.png` });
  if ((await page.content()).includes(MAIL_PASSWORD))
    throw new Error("the password of the mailbox is shown again");

  await page.goto(`${WEB}/crm/contrats/nouveau`);
  await page.selectOption("#contract-client", { index: 1 });
  await page.fill("#contract-title", "Entretien des bureaux");
  await page.fill("#contract-price", "1200");
  await page.getByRole("button", { name: "Enregistrer le contrat" }).click();
  await page
    .getByRole("heading", {
      name: `Contrat n° CT-${new Date().getFullYear()}-0045`,
    })
    .waitFor();

  await page.goto(`${WEB}/crm/devis/nouveau`);
  await page.selectOption("#quote-client", { index: 1 });
  await page.fill("#quote-title", "Entretien des bureaux");
  await page.getByLabel("Désignation de la ligne 1").fill("Bureaux");
  await page.getByLabel("Prix unitaire HT de la ligne 1").fill("250");
  if ((await page.inputValue("#quote-deposit")) !== "30")
    throw new Error("the quote does not start with the company's deposit");
  await page.screenshot({ path: `${S}/devis-reglages.png`, fullPage: true });
  await page
    .getByRole("button", { name: "Enregistrer et préparer le document" })
    .click();
  await page
    .getByRole("heading", { name: `Devis n° ${firstNumber}` })
    .waitFor({ timeout: 30000 });
  await page
    .getByRole("button", { name: "Envoyer par e-mail" })
    .and(page.locator(":enabled"))
    .click({ timeout: 60000 });
  const letter = page.getByRole("dialog", { name: "Envoyer par e-mail" });
  await letter.getByText("Net Pro <contact@netpro.fr>").waitFor();
  await letter.getByLabel("À", { exact: true }).fill("client@example.fr");
  await letter.getByRole("button", { name: "Envoyer", exact: true }).click();
  await page.getByText(/^Envoyé le .* à client@example\.fr$/).waitFor();
  const posted = fs
    .readFileSync(`${S}/smtp.log`, "utf8")
    .trim()
    .split("\n")
    .map((line) => JSON.parse(line))
    .at(-1);
  if (
    posted.From !== "Net Pro <contact@netpro.fr>" ||
    posted.To !== "client@example.fr" ||
    !posted.files.some((f) => f.includes(firstNumber) && f.endsWith(".pdf"))
  )
    throw new Error(`the quote did not leave: ${JSON.stringify(posted)}`);

  // ADR-093: the client opens the link of the e-mail on a phone, without account; signs with a
  // finger; the quote is « Accepté », the signed copy leaves to both, the company sees it
  const quoteLink = posted.body.match(/http:\/\/localhost:3000\/d\/\S+/)?.[0];
  if (!quoteLink || posted.body.includes("[lien du devis]"))
    throw new Error(`no link in the e-mail: ${posted.body}`);
  const signedQuoteUrl = page.url();
  const clientPhone = await browser.newContext({
    viewport: { width: 390, height: 844 },
    hasTouch: true,
    isMobile: true,
    locale: "fr-FR",
    acceptDownloads: true,
  });
  const reading = await clientPhone.newPage();
  await reading.goto(quoteLink);
  await reading.getByText(`Devis n° ${firstNumber}`).first().waitFor();
  const paper = reading.getByRole("img", { name: /^Page 1 sur \d+ du devis$/ });
  await paper.evaluate((img) => img.decode());
  await reading.screenshot({ path: `${S}/devis-client.png` });
  await reading.screenshot({
    path: `${S}/devis-client-entier.png`,
    fullPage: true,
  });
  await reading.getByRole("button", { name: "Poser une question" }).click();
  await reading
    .getByLabel(/^Votre question à /)
    .fill("Pouvez-vous commencer un lundi ?");
  await reading.getByLabel("Votre téléphone ou e-mail").fill("06 12 34 56 78");
  await reading.getByRole("button", { name: "Envoyer ma question" }).click();
  await reading.getByText(/^Votre question est envoyée à /).waitFor();
  await reading.getByRole("button", { name: "Accepter et signer" }).click();
  await reading
    .getByRole("button", { name: "Signer et accepter le devis" })
    .click();
  await reading.getByText("Écrivez votre nom.").waitFor(); // nothing leaves half filled
  await reading.getByLabel("Votre nom et prénom").fill("Amélie Lefèvre");
  const frame = reading.locator("[data-signature]");
  await frame.scrollIntoViewIfNeeded();
  const at = await frame.boundingBox();
  const scrolled = await reading.evaluate(() => window.scrollY);
  const touch = await clientPhone.newCDPSession(reading);
  const finger = (type, x, y) =>
    touch.send("Input.dispatchTouchEvent", {
      type,
      touchPoints:
        type === "touchEnd"
          ? []
          : [{ x: at.x + x * at.width, y: at.y + y * at.height }],
    });
  await finger("touchStart", 0.12, 0.55);
  for (let i = 1; i <= 40; i++)
    await finger("touchMove", 0.12 + i * 0.016, 0.5 - 0.3 * Math.sin(i / 3));
  await finger("touchEnd");
  await finger("touchStart", 0.2, 0.75);
  for (let i = 1; i <= 12; i++)
    await finger("touchMove", 0.2 + i * 0.05, 0.75 - i * 0.008);
  await finger("touchEnd");
  if ((await frame.locator("path").count()) !== 2)
    throw new Error("the finger's strokes are not drawn");
  if ((await reading.evaluate(() => window.scrollY)) !== scrolled)
    throw new Error("the page moves while the client signs");
  await reading.getByLabel(/^Bon pour accord/).check();
  await reading.screenshot({
    path: `${S}/devis-client-signature.png`,
    fullPage: true,
  });
  await reading
    .getByRole("button", { name: "Signer et accepter le devis" })
    .click();
  await reading
    .getByRole("heading", { name: "Devis accepté et signé" })
    .waitFor();
  const [signedCopy] = await Promise.all([
    reading.waitForEvent("download", { timeout: 60000 }),
    reading
      .getByRole("link", { name: "Télécharger ma copie signée" })
      .click({ timeout: 60000 }),
  ]);
  await signedCopy.saveAs(`${S}/devis-signe.pdf`);
  await reading.screenshot({ path: `${S}/devis-client-accepte.png` });
  await clientPhone.close();
  const copies = fs
    .readFileSync(`${S}/smtp.log`, "utf8")
    .trim()
    .split("\n")
    .map((line) => JSON.parse(line))
    .filter((mail) => mail.files.includes(`Devis ${firstNumber} signé.pdf`));
  if (
    !copies.some(
      (m) =>
        m.To === "client@example.fr" &&
        m.From === "Net Pro <contact@netpro.fr>",
    )
  )
    throw new Error("the client's signed copy did not leave");
  await page.goto(`${WEB}/crm`);
  await page.getByText("Devis signé", { exact: true }).waitFor();
  await page.getByText("« Pouvez-vous commencer un lundi ? »").waitFor();
  await page.goto(signedQuoteUrl);
  await page
    .getByText(/^Accepté et signé en ligne par Amélie Lefèvre/)
    .waitFor();
  await page.getByText("Copie envoyée à client@example.fr.").waitFor();
  await page.getByRole("button", { name: "J'ai répondu" }).click();
  await page.getByText("Répondu", { exact: true }).waitFor();
  if (await page.getByRole("button", { name: "Modifier" }).count())
    throw new Error("a signed quote can be changed");
  await page.screenshot({ path: `${S}/devis-accepte.png`, fullPage: true });
  await page.getByRole("link", { name: "Voir le devis signé" }).click();
  await page.waitForURL("**/fichier/*");
  await onScreen(".page[data-page-number='1'] .textLayer span").waitFor({
    timeout: 30000,
  });
  step(
    "the client reads the quote on a phone without account, asks, signs with a finger; « Accepté », the signed copy to both, « À traiter »",
  );

  // ADR-097: the assistant does what the screens do. The signed copy opens; a supplier is
  // created, and its order placed, only after the « oui ».
  await page.goto(`${WEB}/crm/commandes`);
  await page.getByRole("button", { name: "Ouvrir l'assistant" }).click();
  await page.getByRole("button", { name: "Nouvelle conversation" }).click();
  await order("crée le fournisseur Gants du Rhône, vente@gants.example");
  await talk.getByText(/Gants du Rhône.*vente@gants\.example.*\?/).waitFor();
  await page.getByRole("tab", { name: "Fournisseurs" }).click();
  const newSupplier = page
    .locator("main")
    .getByText("Gants du Rhône")
    .filter({ visible: true });
  await page.locator("main").getByText("Hygiène Pro").first().waitFor();
  if (await newSupplier.count())
    throw new Error("the supplier is created before the yes");
  await order("oui");
  await newSupplier.first().waitFor({ timeout: 30000 }); // the page beside follows
  await order("commande 3 gants nitrile à 6,50 euros chez Gants du Rhône");
  await page.waitForURL(/\/crm\/commandes\/[0-9a-f-]+$/);
  await page
    .getByRole("heading", { name: "Brouillon de commande — Gants du Rhône" })
    .waitFor();
  await talk
    .getByText(/Je passe la commande à Gants du Rhône \(19,50.€ HT\)/)
    .waitFor();
  await page.screenshot({ path: `${S}/assistant-commande.png` });
  await order("oui");
  await page
    .getByRole("heading", { name: /^Commande BC-\d{4}-\d{4}$/ })
    .waitFor({ timeout: 30000 });
  await order(`montre-moi le devis signé ${firstNumber}`);
  await page.waitForURL("**/fichier/*");
  await onScreen(".page[data-page-number='1'] .textLayer span").waitFor({
    timeout: 30000,
  });
  await page
    .getByText(`Devis ${firstNumber} signé.pdf`)
    .filter({ visible: true })
    .first()
    .waitFor();
  await page.screenshot({ path: `${S}/assistant-devis-signe.png` });
  await page.getByRole("button", { name: "Fermer", exact: true }).click();
  step(
    "the assistant does what the screens do: a supplier created and its order placed only after « oui », the page beside follows; the quote signed by the client opened",
  );

  await admin.goto(`${WEB}/admin/reglages`);
  const smtp = admin.locator("#smtp");
  if (await smtp.getByRole("button", { name: "Changer de serveur" }).count())
    await smtp.getByRole("button", { name: "Changer de serveur" }).click();
  await smtp.getByLabel("Adresse d'envoi").fill("contact@netpro.fr");
  await smtp.getByLabel("Serveur d'envoi (SMTP)").fill("127.0.0.1");
  await smtp.getByLabel("Port", { exact: true }).fill("5465");
  await smtp.getByLabel("Mot de passe").fill(MAIL_PASSWORD);
  await smtp.getByLabel("Code à 6 chiffres").fill(recovery[4]);
  await smtp.screenshot({ path: `${S}/admin-smtp-saisie.png` });
  await smtp
    .getByRole("button", { name: "Envoyer un e-mail d'essai et enregistrer" })
    .click();
  await smtp.getByText(/Un e-mail d'essai est parti à/).waitFor();
  await smtp.getByText("Pilao <contact@netpro.fr>").waitFor();
  await smtp
    .getByRole("button", { name: "Envoyer un e-mail d'essai", exact: true })
    .click();
  await smtp.getByText(/^E-mail d'essai parti à/).waitFor();
  await smtp.screenshot({ path: `${S}/admin-smtp.png` });
  if ((await admin.content()).includes(MAIL_PASSWORD))
    throw new Error("the password of the mail server is shown again");
  await smtp
    .getByRole("button", { name: "Revenir au serveur d'origine" })
    .click();
  await smtp
    .getByText("Pilao <contact@netpro.fr>")
    .waitFor({ state: "detached" });
  step(
    "the CRM's settings: a template seen with the company's data, its prefix and first number, a quote that starts with them; its own mailbox (a wrong password told), the quote leaves from its address; Pilao's mail server set in the administration, tried, undone",
  );

  // 16 octies. ADR-081: a quote given to the assistant. The Excel of above again: its number is
  // taken, so it is asked; one « oui » saves it and sends it. Then, on a phone, two photos of a
  // paper quote taken now: its date is not on it, it is asked.
  await page.goto(`${WEB}/crm`);
  await page.getByRole("button", { name: "Ouvrir l'assistant" }).click();
  await page.getByRole("button", { name: "Nouvelle conversation" }).click();
  await page.setInputFiles('[aria-label="Fichiers à joindre"]', [
    `${S}/devis_bellevue.xlsx`,
    `${S}/devis_papier_1.jpg`,
  ]);
  await page.getByText(/^Lire un devis : 1\s?crédit/).waitFor();
  const taken = page.getByRole("button", {
    name: "Retirer devis_papier_1.jpg",
  });
  await taken.click();
  await taken.waitFor({ state: "detached" });
  await page.screenshot({ path: `${S}/assistant-devis-joint.png` });
  await order("enregistre ce devis et envoie-le au client");
  await talk.getByText(/Je lis «\sdevis_bellevue\.xlsx\s»/).waitFor();
  await talk
    .getByText(/déjà un devis EG-2025-041.*je l'envoie à bellevue@example\.fr/)
    .waitFor({ timeout: 30000 }); // told by itself
  await order("oui");
  await page.waitForURL("**/crm/devis/*");
  await page
    .getByText(/^Envoyé le .* à bellevue@example\.fr$/)
    .waitFor({ timeout: 30000 });
  await page.screenshot({ path: `${S}/assistant-devis-envoye.png` });
  await page.getByRole("button", { name: "Fermer", exact: true }).click();
  const phone = await browser.newContext({
    storageState: await page.context().storageState(),
    viewport: { width: 390, height: 844 },
    hasTouch: true,
    isMobile: true,
  });
  const inHand = await phone.newPage();
  await inHand.goto(`${WEB}/crm`);
  await inHand.getByRole("button", { name: "Ouvrir l'assistant" }).click();
  for (const photo of ["devis_papier_1.jpg", "devis_papier_2.jpg"]) {
    await inHand
      .getByRole("button", { name: "Ajouter un fichier ou une photo" })
      .click();
    const [camera] = await Promise.all([
      inHand.waitForEvent("filechooser"),
      inHand.getByRole("menuitem", { name: "Prendre une photo" }).click(),
    ]);
    await camera.setFiles(`${S}/${photo}`);
  }
  await inHand.getByText("2 photos").waitFor(); // the pages of one quote
  await inHand.screenshot({ path: `${S}/assistant-devis-photos.png` });
  await inHand.getByRole("button", { name: "Envoyer", exact: true }).click();
  await inHand.getByText("Voici un fichier.", { exact: true }).waitFor();
  await inHand
    .getByText(/mais pas sa date/)
    .last()
    .waitFor({ timeout: 30000 });
  await inHand.getByLabel("Votre demande").fill("il est du 2024-11-05");
  await inHand.getByRole("button", { name: "Envoyer", exact: true }).click();
  await inHand
    .getByText(/lu sur une photo.*Je l'enregistre\s\?/)
    .last()
    .waitFor({ timeout: 30000 });
  await inHand.screenshot({ path: `${S}/assistant-devis-question.png` });
  await phone.close(); // not said yes: nothing is saved
  step(
    "a quote given to the assistant: an Excel saved and sent after one « oui », its number already taken told; two photos taken on a phone read as one quote, the missing date asked, nothing saved without a yes",
  );

  // 16 nonies. ADR-085: a paper of the company goes to the coffre-fort, its date asked. ADR-087: a
  // reminder comes at its time, on whatever page; what is kept is seen and removed; an earlier
  // conversation is opened again.
  await page.goto(`${WEB}/crm`);
  await page.getByRole("button", { name: "Ouvrir l'assistant" }).click();
  await page.getByRole("button", { name: "Nouvelle conversation" }).click();
  await order("rappelle-moi dans 1 minute : Appeler le comptable");
  await talk.getByText(/Je vous le rappelle aujourd'hui à/).waitFor();
  await order("retiens que Tilleuls paie le 25");
  await talk.getByText(/C'est retenu/).waitFor();
  await page.setInputFiles(
    '[aria-label="Fichiers à joindre"]',
    `${S}/attestation_urssaf.pdf`,
  );
  await order("range-le");
  await talk
    .getByText(/fin de validité\. Jusqu'à quelle date\s\?/)
    .waitFor({ timeout: 30000 }); // told by itself, once it is read
  await order("il est valable jusqu'au 2027-06-30");
  await talk.getByText(/30\sjuin\s2027/).waitFor();
  await page.screenshot({ path: `${S}/assistant-fichier-range.png` });
  await page
    .getByRole("button", { name: "Rappels et anciennes conversations" })
    .click();
  const memory = page.getByRole("region", { name: "Ce que je retiens" });
  await memory.getByText("Tilleuls paie le 25").waitFor();
  await page.screenshot({ path: `${S}/assistant-historique.png` });
  await memory.getByRole("button", { name: /^Oublier/ }).click();
  await memory.getByRole("button", { name: /: confirmer$/ }).click();
  await memory.getByText(/^Rien\. Dites par exemple/).waitFor();
  await page
    .getByRole("region", { name: "Conversations" })
    .getByRole("button", { name: /^enregistre ce devis et envoie-le/ })
    .first()
    .click();
  await talk.getByText(/déjà un devis EG-2025-041/).waitFor();
  await page.getByRole("button", { name: "Fermer", exact: true }).click();
  await page.goto(`${WEB}/dossiers`);
  await page.getByText(/^Rappel\. Aujourd'hui à/).waitFor({ timeout: 90000 });
  await page
    .getByRole("button", { name: "Ouvrir l'assistant : un rappel attend" })
    .waitFor();
  await page.screenshot({ path: `${S}/assistant-rappel.png` });
  await page.getByRole("button", { name: "C'est fait" }).click();
  await page.getByText("Appeler le comptable").waitFor({ state: "detached" });
  step(
    "the assistant keeps: a paper of the company put in the coffre-fort with the date it asked for; a reminder shown at its time on another page then done; what it was told to remember seen and forgotten; an earlier conversation opened again",
  );

  // 17. Lot 4: plans and credits. A small plan for the company of the journey: no credits
  // left this month, the paid buttons are greyed out; Pilao adds credits, the analysis runs.
  await admin.getByRole("link", { name: "Formules", exact: true }).click();
  await admin.getByRole("heading", { name: "Formules" }).first().waitFor();
  await admin.getByRole("button", { name: "Nouvelle formule" }).click();
  const planName = `Parcours ${n}`;
  await admin.getByLabel("Nom", { exact: true }).fill(planName);
  await admin.getByLabel("Phrase vue par le client").fill("Formule d'essai.");
  await admin.getByLabel("Crédits par mois").fill("3");
  await admin.getByRole("button", { name: "Enregistrer" }).click();
  await admin.getByRole("cell", { name: new RegExp(`^${planName}`) }).waitFor();
  await admin.getByText("Prix des actions").waitFor();
  await admin.screenshot({ path: `${S}/admin-formules.png`, fullPage: true });
  await admin.getByRole("link", { name: "Entreprises", exact: true }).click();
  await admin
    .getByRole("link", { name: "Nettoyage E2E", exact: true })
    .first()
    .click();
  await admin.getByRole("heading", { name: "Nettoyage E2E" }).waitFor();
  const changePlan = async (name) => {
    await admin.getByLabel("Changer de formule").selectOption({ label: name });
    await admin.getByRole("button", { name: "Changer", exact: true }).click();
    await admin
      .getByRole("dialog")
      .getByRole("button", { name: "Changer de formule" })
      .click();
    await admin.getByRole("dialog").waitFor({ state: "detached" });
  };
  await changePlan(planName);
  await admin.getByText("Crédits du mois : 0 sur 3").waitFor(); // this month's use counts
  await page.goto(`${bidUrl}?onglet=analyse`); // the paid relaunch is in the analysis tab
  await page
    .getByText("Vous n'avez plus de crédits", { exact: false })
    .first()
    .waitFor();
  await page.getByRole("button", { name: "Actions sur l'analyse" }).click();
  await page.getByRole("menuitem", { name: "Relancer l'analyse" }).click();
  await page
    .getByRole("dialog")
    .getByText("Il faut 2 crédits, il vous en reste 0.", { exact: false })
    .waitFor();
  await page.getByRole("button", { name: "Compris" }).click();
  await page
    .getByRole("button", { name: "Voir l'analyse complète" })
    .first()
    .click();
  await page
    .getByRole("button", { name: "Relancer l'analyse · 2 crédits" })
    .first()
    .waitFor();
  if (
    !(await page
      .getByRole("button", { name: "Relancer l'analyse · 2 crédits" })
      .first()
      .isDisabled())
  )
    throw new Error("a paid button stays active without credits");
  await page
    .getByText("Il faut 2 crédits, il vous en reste 0.")
    .first()
    .waitFor();
  await admin.getByLabel("Ajouter des crédits").fill("10");
  await admin.getByLabel("Raison de l'ajout").fill("Parcours");
  await admin.getByRole("button", { name: "Ajouter", exact: true }).click();
  await admin.getByText("10 crédits ajoutés.").waitFor();
  await page.reload();
  const relaunched = page.waitForResponse(
    (r) => r.request().method() === "POST" && r.url().endsWith("/analysis"),
  ); // leaving the page before would cut the request
  await page.getByRole("button", { name: "Actions sur l'analyse" }).click();
  await page.getByRole("menuitem", { name: "Relancer l'analyse" }).click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Relancer l'analyse · 2 crédits" })
    .click();
  await relaunched;
  await page.goto(`${WEB}/profil?onglet=formule`);
  await page.getByText("8 crédits").first().waitFor();
  await page.getByRole("cell", { name: "Analyse du DCE" }).first().waitFor();
  await page
    .getByRole("cell", { name: /Crédits ajoutés par Pilao/ })
    .first()
    .waitFor();
  await page.screenshot({ path: `${S}/credits.png`, fullPage: true });
  await changePlan("Pilote");
  step(
    "a small plan given to the company: buttons greyed out without credits, Pilao adds 10, the analysis is paid and in the history",
  );
  // 18. Lot 5: the platform settings. The fake server plays OpenRouter too (catalogue, key,
  // credit); a model is tried before it is saved, the key is never shown again.
  await admin.getByRole("link", { name: "Réglages", exact: true }).click();
  await admin.getByRole("heading", { name: "Réglages" }).first().waitFor();
  await admin
    .getByRole("button", { name: "Changer le modèle de « Note des annonces »" })
    .click();
  await admin.getByLabel("Chercher un modèle").fill("scoring 2");
  await admin.getByRole("option", { name: /Fake Scoring 2/ }).click();
  await admin.getByRole("button", { name: "Essayer et enregistrer" }).click();
  await admin.getByText("openai/fake-scoring-2", { exact: true }).waitFor();
  await admin.getByRole("button", { name: "Essayer la voix" }).click();
  await admin.getByText("Enregistrez d'abord la clé OpenRouter.").waitFor();
  await admin.getByLabel("Remplacer la clé").fill("sk-or-v1-e2e-test-0000abcd");
  await admin.locator("#openrouter-key-code").fill(recovery[2]); // asked again: the key sees every prompt
  await admin
    .getByRole("button", { name: "Vérifier et enregistrer" })
    .first()
    .click();
  await admin.getByText("•••• abcd — réglée ici", { exact: false }).waitFor();
  await admin.getByText("3,68 $ restants sur 5,00 $").waitFor();
  if ((await admin.content()).includes("sk-or-v1-e2e-test"))
    throw new Error("the key is shown again");
  // ADR-088: the search on the Internet, tried with the key just saved, then off and on
  const internet = admin.getByRole("region", {
    name: "Recherche sur Internet de l'assistant",
  });
  await internet.getByRole("button", { name: "Essayer la recherche" }).click();
  await internet.getByText("La recherche marche", { exact: false }).waitFor();
  await internet
    .getByRole("link", { name: "Consulat d'essai — Annuaire" })
    .waitFor();
  await internet.scrollIntoViewIfNeeded();
  await admin.screenshot({ path: `${S}/admin-internet.png` });
  const search = internet.getByLabel("Recherche sur Internet active");
  await search.click();
  await admin.waitForFunction(
    () => !document.querySelector("#internet input").checked,
  );
  await search.click();
  await admin.waitForFunction(
    () => document.querySelector("#internet input").checked,
  );
  await admin.getByLabel("Import TED actif").click(); // flips once the server has saved it
  await admin
    .getByRole("button", { name: "Importer maintenant" })
    .waitFor({ state: "detached" }); // a source switched off cannot be imported now
  await admin.getByLabel("Import TED actif").click();
  await admin
    .getByRole("button", { name: "Importer maintenant" })
    .first()
    .click();
  await admin
    .getByText("Passage lancé : il apparaîtra dans Technique.")
    .waitFor();
  await admin
    .getByRole("textbox", { name: "Adresse de support" })
    .fill("support-e2e@example.fr");
  await admin
    .getByRole("button", { name: "Enregistrer « Adresse de support »" })
    .click();
  await admin
    .getByRole("button", {
      name: "Enregistrer « Adresse de support »",
      disabled: true,
    })
    .waitFor(); // saved: the value shown is the one typed
  // the DCE robot switched off: the client is guided, then it is switched on again
  await admin.getByLabel("Robot de récupération des DCE actif").click();
  await admin.getByText("Coupé — mode guidé pour tous les clients").waitFor();
  await page.goto(`${robotOffBid}?onglet=dce`);
  await page.getByRole("link", { name: "Ouvrir la page du DCE" }).waitFor();
  if (
    await page
      .getByRole("button", { name: "Récupérer le DCE", exact: true })
      .count()
  )
    throw new Error("the robot's button is still shown");
  await admin.getByLabel("Robot de récupération des DCE actif").click();
  await admin.getByText(/^Activé — /).waitFor();
  await page.reload();
  await page
    .getByRole("button", { name: "Récupérer le DCE", exact: true })
    .waitFor();
  // the DCE mailbox (ADR-055): switched on by the server here, its two e-mails of the day
  const mailbox = admin.getByRole("region", { name: "Adresse e-mail des DCE" });
  await mailbox
    .getByText("Active — 2 e-mails reçus sur 24 h", { exact: false })
    .waitFor();
  await mailbox.getByText("Mot de passe du serveur").waitFor();
  await admin.screenshot({ path: `${S}/admin-reglages.png`, fullPage: true });
  await page.goto(`${WEB}/profil?onglet=formule`);
  await page
    .getByText("contactez Pilao : support-e2e@example.fr", { exact: false })
    .first()
    .waitFor();
  await admin.getByRole("link", { name: "Journal", exact: true }).click();
  for (const label of [
    "Réglage changé",
    "Clé OpenRouter remplacée",
    "Import lancé à la main",
  ])
    await admin.getByRole("cell", { name: label }).first().waitFor();
  step(
    "settings: a model tried then saved, the key replaced (never shown again), TED off and on, imported now, the support address seen by the client, the DCE robot off then on, all in the journal",
  );
  // 18 bis. ADR-071: the voice, tried (with the key saved above) then switched on by Pilao.
  // A question said to the microphone is written down, opens the record, and its answer is
  // read aloud.
  // the plan given above put its own modules back: the two needed here are switched on again
  await admin.goto(`${WEB}/admin/entreprises`);
  await admin
    .getByRole("link", { name: "Nettoyage E2E", exact: true })
    .first()
    .click();
  for (const name of ["CRM", "Assistant"]) {
    await admin.getByRole("button", { name: `Activer ${name}` }).click();
    await admin.getByText(`« ${name} » activé.`).waitFor();
  }
  await page.goto(`${WEB}/crm`);
  const mic = page.getByRole("button", {
    name: "Parler à Pilao",
  });
  await page.getByRole("button", { name: "Ouvrir l'assistant" }).click();
  await page.getByLabel("Votre demande").waitFor();
  if (await mic.count()) throw new Error("a microphone before the voice is on");
  await admin.getByRole("link", { name: "Réglages", exact: true }).click();
  await admin.getByText("À essayer avant de l'activer").waitFor();
  const voiceSwitch = admin.getByLabel("Voix de l'assistant active");
  if (await voiceSwitch.isEnabled())
    throw new Error("a voice never tried can be switched on");
  await admin.getByRole("button", { name: "Essayer la voix" }).click();
  await admin.getByText("La voix marche.").waitFor();
  await voiceSwitch.click();
  await admin.getByText("Activée : le micro est dans la fenêtre").waitFor();
  await admin.locator("#voix").scrollIntoViewIfNeeded();
  await admin.screenshot({ path: `${S}/admin-voix.png` });
  await page.addInitScript(fakeMicrophone);
  await page.goto(`${WEB}/crm`);
  const turnOf = (words) => page.locator("section").getByText(words).last();
  const said = talk.getByText("Je veux voir la fiche de Tilleuls", {
    exact: true,
  });
  await mic.click(); // once for the whole conversation
  await turnOf("Je vous écoute").waitFor();
  const before = await said.count(); // written on the phone above
  await page.evaluate(() => window.say(1.5));
  await page.waitForTimeout(900);
  await page.screenshot({ path: `${S}/assistant-ecoute.png` });
  await page.waitForURL("**/crm/clients/*");
  await turnOf("Je vous réponds…").waitFor();
  if (await page.evaluate(() => window.microphone.enabled))
    throw new Error("the microphone listens while the answer is read");
  await turnOf("Je vous écoute").waitFor(); // again, by itself
  await page.evaluate(() => window.say(1.5));
  await turnOf("Je vous réponds…").waitFor();
  if ((await said.count()) !== before + 2)
    throw new Error("the two questions said are not in the conversation");
  await page.getByRole("button", { name: "Terminer la conversation" }).click();
  await mic.waitFor();
  if (await page.evaluate(() => window.microphone.readyState !== "ended"))
    throw new Error("the microphone stays open after the conversation");
  // a quote joined goes with the words said (ADR-081)
  await page.setInputFiles(
    '[aria-label="Fichiers à joindre"]',
    `${S}/devis_bellevue.xlsx`,
  );
  await mic.click();
  await turnOf("Je vous écoute").waitFor();
  await page.evaluate(() => window.say(1.5));
  await turnOf(/Je lis «\sdevis_bellevue\.xlsx\s»/).waitFor();
  await turnOf("Je vous écoute").waitFor();
  await page.getByRole("button", { name: "Terminer la conversation" }).click();
  await mic.waitFor();
  await page.getByRole("button", { name: "Fermer", exact: true }).click();
  step(
    "the assistant's voice: refused until tried, tried and switched on by Pilao; one tap, two questions said and answered aloud, each end found by itself, the microphone given back; a quote joined goes with the words said",
  );

  // 18 bis, continued. ADR-088: what Pilao does not have, looked for on the Internet; the page
  // opens apart, and the address goes into a new client
  await page.goto(`${WEB}/crm`);
  await page.getByRole("button", { name: "Ouvrir l'assistant" }).click();
  await order("quelle est l'adresse du consulat d'essai ?");
  await page.getByText("Je cherche sur Internet…").waitFor(); // what takes time (ADR-089)
  await talk
    .getByText(/6 rue de l'Essai.*D'après annuaire\.example, à vérifier\./)
    .waitFor();
  const site = talk.getByRole("link", { name: /Consulat d'essai — Annuaire/ });
  await site.last().waitFor();
  if (
    (await site.last().getAttribute("href")) !==
      "https://annuaire.example/consulat" ||
    (await site.last().getAttribute("target")) !== "_blank"
  )
    throw new Error("the site found does not open apart");
  await page.screenshot({ path: `${S}/assistant-internet.png` });
  const abroad = `Consulat de l'Essai ${n}`;
  await order(`ajoute ${abroad} avec son adresse`);
  await page.waitForURL("**/crm/clients/*");
  await page.getByRole("heading", { name: abroad }).waitFor();
  await page
    .getByText("6 rue de l'Essai", { exact: false })
    .filter({ visible: true })
    .first()
    .waitFor();
  await page.screenshot({ path: `${S}/assistant-internet-client.png` });
  await page.getByRole("button", { name: "Fermer", exact: true }).click();
  step(
    "the assistant on the Internet: tried by Pilao with its price, off and on; an address Pilao does not have found with its site, then put in a new client",
  );

  // 18 ter. ADR-073: the same in real time, with a stand-in for ElevenLabs that really asks
  // Pilao. The operator's key, a trial, the switch; then one tap, a question, a second one said
  // over Pilao's answer, and « merci ».
  const live = admin.locator("#temps-reel");
  await admin.goto(`${WEB}/admin/reglages`);
  await live.getByText("Coupée — clé ElevenLabs à enregistrer").waitFor();
  await live.getByLabel("Clé ElevenLabs", { exact: true }).fill(LABS_KEY);
  await live.getByLabel("Code de l'application").fill(recovery[3]);
  const save = live.getByRole("button", { name: "Vérifier et enregistrer" });
  if (await save.isEnabled())
    throw new Error("the key is taken without a word about the training");
  await live.getByLabel("J'ai coupé l'entraînement").check();
  await save.click();
  await live.getByText("À essayer avant de l'activer").waitFor();
  if ((await admin.content()).includes(LABS_KEY))
    throw new Error("the key of ElevenLabs is shown again");
  // the voice is chosen in ElevenLabs' library, then kept by the trial (ADR-076)
  await live
    .getByRole("button", { name: "Écouter et choisir une voix" })
    .click();
  await live.getByRole("button", { name: "Écouter Anne" }).waitFor();
  await live.getByLabel("Anne").first().check();
  await live.getByLabel("Vitesse").selectOption("1.1");
  await live.getByText("rien ne change pour vos clients").waitFor();
  await live.screenshot({ path: `${S}/admin-choix-voix.png` });
  await live.getByRole("button", { name: "Essayer la conversation" }).click();
  await live.getByText("La conversation marche.").waitFor({ timeout: 40_000 });
  await live.getByText(/Dernier essai réussi.*Anne/).waitFor();
  await live.getByText("dans votre compte").waitFor(); // added there by the trial
  if (!(await live.getByLabel("Anne").first().isChecked()))
    throw new Error("the voice kept is not the one ticked in the list");
  await live.getByLabel("Conversation en temps réel active").click();
  await live.getByText("Activée : on parle à Pilao en temps réel").waitFor();
  await live.screenshot({ path: `${S}/admin-temps-reel.png` });

  await page.request.post(`${LABS}/script`, {
    data: {
      sentences: [
        "Je veux voir la fiche de Tilleuls",
        "Je veux voir la fiche de Tilleuls",
        "Merci, au revoir.",
      ],
    },
  });
  await page.goto(`${WEB}/crm`);
  await page.getByText("Contrats actifs").waitFor();
  if (!(await mic.isVisible()))
    await page.getByRole("button", { name: "Ouvrir l'assistant" }).click();
  await mic.click();
  // the usual way in (WebRTC) is out of reach here: the page takes the plain line by itself
  await turnOf("Je vous écoute").waitFor({ timeout: 45_000 });
  await page.getByText("En temps réel. Parlez quand vous voulez").waitFor();
  const already = await said.count();
  await page.evaluate(() => window.say(1.5));
  await page.waitForURL("**/crm/clients/*");
  await turnOf("Je vous réponds…").waitFor();
  await page.evaluate(() => window.say(1)); // over his voice
  await said.nth(already + 1).waitFor(); // he stopped, and listened
  await page.screenshot({ path: `${S}/assistant-temps-reel.png` });
  await turnOf("Je vous réponds…").waitFor();
  await turnOf("Je vous écoute").waitFor();
  await page.evaluate(() => window.say(1));
  await mic.waitFor(); // « Merci, au revoir. »
  if (await page.evaluate(() => window.microphone.readyState !== "ended"))
    throw new Error("the microphone stays open after « au revoir »");
  await page.getByRole("button", { name: "Fermer", exact: true }).click();
  step(
    "the conversation in real time: ElevenLabs' key with a code, a trial that comes back to Pilao, a voice chosen in the library, switched on; the second way in when the first is blocked; a record opened by voice, Pilao interrupted by speaking, « merci » ends it",
  );

  // 18 quater. ADR-094: LiveKit, the second choice, with a real LiveKit server on this machine
  // (README). The project, a trial in a room, the choice; the same conversation by LiveKit
  // alone; then LiveKit out of reach, and ElevenLabs answers in the same gesture.
  const { LIVEKIT_URL, LIVEKIT_KEY, LIVEKIT_SECRET } = process.env;
  if (!LIVEKIT_URL) console.log("– LiveKit left out: LIVEKIT_URL is empty");
  else {
    const card = admin.locator("#livekit");
    await admin.goto(`${WEB}/admin/reglages`);
    await card.getByText("Pas encore réglé").waitFor();
    await card.getByLabel("Adresse du projet").fill(LIVEKIT_URL);
    await card.getByLabel("Clé (API key)").fill(LIVEKIT_KEY);
    await card.getByLabel("Secret (API secret)").fill(LIVEKIT_SECRET);
    await card.getByLabel("Code de l'application").fill(recovery[5]);
    await card.getByRole("button", { name: "Vérifier et enregistrer" }).click();
    await card.getByText("À essayer avant de le choisir").waitFor();
    if ((await admin.content()).includes(LIVEKIT_SECRET))
      throw new Error("the secret of LiveKit is shown again");
    const choice = card.getByLabel("Passer par LiveKit").first();
    if (await choice.isEnabled())
      throw new Error("LiveKit can be chosen before it was tried");
    const works = card.getByText("LiveKit marche.");
    const late = card.getByText("ne s'est pas relié à LiveKit");
    for (let turn = 1; ; turn += 1) {
      // the service starts for the first time: the page says to try again, and only then
      await card.getByRole("button", { name: "Essayer LiveKit" }).click();
      await works.or(late).first().waitFor({ timeout: 60_000 });
      if (await works.isVisible()) break;
      if (turn === 3)
        throw new Error("the voice service never came to LiveKit");
      await page.waitForTimeout(5_000);
    }
    await choice.click();
    await card.getByText("les conversations passent par LiveKit").waitFor();
    await card.screenshot({ path: `${S}/admin-livekit.png` });

    const ways = [];
    page.on("request", (req) => {
      if (req.method() === "POST" && req.url().endsWith("/assistant/live"))
        ways.push(req.postDataJSON().transport);
    });
    await page.request.post(`${LABS}/script`, {
      data: {
        sentences: [
          "Je veux voir la fiche de Tilleuls",
          "Je veux voir la fiche de Tilleuls",
          "Merci, au revoir.",
        ],
      },
    });
    const talkFrom = async (path) => {
      await page.goto(`${WEB}${path}`);
      await page.getByText("Contrats actifs").waitFor();
      if (!(await mic.isVisible()))
        await page.getByRole("button", { name: "Ouvrir l'assistant" }).click();
      await page.getByText("le son passe par LiveKit et ElevenLabs").waitFor(); // it is said
      await mic.click();
      await turnOf("Je vous écoute").waitFor({ timeout: 45_000 });
    };
    await talkFrom("/crm");
    const before = await said.count();
    await page.evaluate(() => window.say(1.5));
    await page.waitForURL("**/crm/clients/*");
    await turnOf("Je vous réponds…").waitFor();
    await page.evaluate(() => window.say(1)); // from his first words on
    await said.nth(before + 1).waitFor();
    await turnOf("Je vous écoute").waitFor();
    await page.evaluate(() => window.say(1));
    await mic.waitFor();
    if (await page.evaluate(() => window.microphone.readyState !== "ended"))
      throw new Error(
        "the microphone stays open after « au revoir » (LiveKit)",
      );
    if (ways.join() !== "") throw new Error(`not by LiveKit alone: ${ways}`);

    await page.routeWebSocket(/:7880\//, (ws) => ws.close());
    ways.length = 0;
    await talkFrom("/crm");
    if (ways.map(String).join() !== "null,elevenlabs,websocket")
      throw new Error(`the ways tried after LiveKit: ${ways}`);
    await page.keyboard.press("Escape");
    await mic.waitFor();
    await admin.reload();
    await card.getByText("l'autre voix a répondu. Raison : room").waitFor();
    await choice.click();
    await card.getByText("Essayé, pas choisi").waitFor();
    await page.getByRole("button", { name: "Fermer", exact: true }).click();
    step(
      "LiveKit, the second choice: its project with a code, a trial in a real room, chosen; the same conversation by LiveKit, Pilao interrupted from his first words, « merci »; LiveKit out of reach: ElevenLabs answers in the same gesture, and the administration says why",
    );
  }

  // 18b. « Tous les DCE » (ADR-063): two notices the robot takes (one only gives the platform's
  // home page: found by its reference), two by hand, one ZIP
  const forAll = (id, title, days, link, reference = `26-0${id}`) => ({
    ...notice(id, title, "90911200", "2A", null),
    buyer_name: "Ville d'Ajaccio",
    buyer_reference: reference,
    deadline_at: inDays(days),
    documents_url: link,
  });
  const byHand = "https://www.marches-publics.info/mpiaws/index.cfm?IDM=";
  fs.writeFileSync(
    `${S}/annonces-dce.json`,
    JSON.stringify([
      forAll(21, "Nettoyage du port", 4, `${byHand}21`),
      forAll(22, "Nettoyage du musée", 5, `${byHand}22`),
      forAll(
        23,
        "Nettoyage du théâtre",
        2,
        `${ATEXO}/entreprise/consultation/1001?orgAcronyme=t1x`,
      ),
      forAll(
        24,
        "Nettoyage de la mairie et des écoles",
        3,
        `${ATEXO}/?page=Entreprise.EntrepriseHome`,
        "TEST-1001",
      ),
    ]),
  );
  execFileSync(
    PY,
    ["-m", "app.cli", "load-tenders", `${S}/annonces-dce.json`],
    { cwd: `${__dirname}/../../api` },
  );
  await admin.getByRole("link", { name: "Tous les DCE", exact: true }).click();
  await admin.waitForURL(`${WEB}/admin/dce`);
  await admin.getByText("En attente du robot (2)", { exact: true }).waitFor();
  await admin
    .getByRole("button", { name: "Lancer le robot maintenant" })
    .click();
  await admin.getByText("Le robot travaille").waitFor();
  // by hand: the notice a company opened comes first (ADR-064); then, among the others, the
  // nearest deadline is open; the next one opens when its DCE is complete
  const hand = admin.getByRole("region", { name: "À prendre à la main" });
  await hand.getByRole("heading", { name: media }).waitFor();
  await hand.getByText("Consultée par 1 entreprise").waitFor();
  await hand.getByRole("button", { name: "Avec le temps (4)" }).click();
  const port = `Nettoyage du port ${n}`;
  const museum = `Nettoyage du musée ${n}`;
  await hand.getByRole("heading", { name: port }).waitFor();
  await hand.getByText("26-021", { exact: true }).waitFor();
  if (
    (await hand
      .getByRole("link", { name: "Ouvrir la page" })
      .getAttribute("href")) !== `${byHand}21`
  )
    throw new Error("« Ouvrir la page » does not open the notice's DCE page");
  await admin.screenshot({ path: `${S}/admin-dce.png`, fullPage: true });
  // ADR-067: each file is sent apart, in small parts (ADR-065), then the worker checks it and
  // opens the ZIP. One refused says why and never stops the others; the notice stays open
  const pdf = (name) => ({
    name,
    mimeType: "application/pdf",
    buffer: Buffer.from(`%PDF-1.4 ${name}`),
  });
  const going = admin.getByRole("region", {
    name: "Fichiers en cours d'envoi",
  });
  await admin.locator("#dce-file:visible").setInputFiles([
    pdf("Plan du port.pdf"),
    {
      name: "DCE.zip",
      mimeType: "application/zip",
      buffer: Buffer.from("pas un ZIP"),
    },
  ]);
  await going.getByRole("alert").waitFor({ timeout: 60000 });
  await hand.getByText("Plans (1)").waitFor({ timeout: 60000 });
  await hand.getByRole("heading", { name: port }).waitFor();
  await admin.screenshot({ path: `${S}/admin-dce-refuse.png` });
  await going.getByRole("button", { name: "Fermer : DCE.zip" }).click();
  await going.waitFor({ state: "detached" });
  // a cut during the sending: said on the screen, the part goes again by itself
  let cut = false;
  await admin.route("**/uploads/*/parts/0", async (route) => {
    if (cut) return route.continue();
    cut = true;
    return route.abort();
  });
  await admin.locator("#dce-file:visible").setInputFiles(`${S}/DCE_mairie.zip`);
  await going.getByText(/^Connexion coupée/).waitFor();
  await admin.screenshot({ path: `${S}/admin-dce-envoi.png` });
  await hand.getByText("CCTP (1)").waitFor({ timeout: 60000 });
  await hand.getByText("Pas encore disponible pour vos clients").waitFor();
  await admin.screenshot({
    path: `${S}/admin-dce-fichiers.png`,
    fullPage: true,
  });
  // one file taken away, one opened, then the DCE is given to the companies
  await hand
    .getByRole("button", { name: "Supprimer Plan du port.pdf" })
    .click();
  await admin
    .getByRole("dialog")
    .getByRole("button", { name: "Supprimer le fichier" })
    .click();
  await hand.getByText("Plans (1)").waitFor({ state: "detached" });
  const [piece] = await Promise.all([
    admin.waitForEvent("download"),
    hand.getByRole("button", { name: /^Télécharger .*CCTP/ }).click(),
  ]);
  if (!/CCTP/.test(piece.suggestedFilename()))
    throw new Error(`a file of the DCE: ${piece.suggestedFilename()}`);
  const complete = hand.getByRole("button", {
    name: "DCE complet : mettre à disposition",
  });
  await complete.click();
  await hand.getByRole("heading", { name: museum }).waitFor();
  await hand
    .getByText(`Le DCE de « ${port} » est disponible pour vos clients`)
    .waitFor();
  const keptDce = admin.getByRole("region", { name: "Récupérés" });
  await keptDce.getByText(port).waitFor();
  // opened again later: checked, and a forgotten file added
  await keptDce
    .getByRole("link", { name: `Voir les fichiers de « ${port} »` })
    .click();
  await admin.getByText(/^Disponible pour vos clients \(/).waitFor();
  // by the button: the list left behind is still in the page, hidden, with its own drop zone
  const [picker] = await Promise.all([
    admin.waitForEvent("filechooser"),
    admin.locator("label:visible", { hasText: "Choisir sur mon" }).click(),
  ]);
  await picker.setFiles(pdf("Plan des quais.pdf"));
  await admin.getByText("Plans (1)").waitFor({ timeout: 60000 });
  await admin.screenshot({
    path: `${S}/admin-dce-annonce.png`,
    fullPage: true,
  });
  await admin
    .getByRole("main")
    .getByRole("link", { name: "Tous les DCE", exact: true })
    .click();
  await hand.getByRole("button", { name: /^Avec le temps \(/ }).click();
  await hand.getByRole("heading", { name: museum }).waitFor();
  await hand.getByRole("button", { name: "Passer cette annonce" }).click();
  await admin.getByText("Passées (1)", { exact: true }).click();
  await admin
    .getByRole("button", { name: `Remettre « ${museum} » dans la liste` })
    .click();
  await admin
    .getByText("Passées (1)", { exact: true })
    .waitFor({ state: "detached" });
  const theatre = `Nettoyage du théâtre ${n}`;
  const schools = `Nettoyage de la mairie et des écoles ${n}`;
  for (let i = 0; i < 60; i++) {
    if (
      (await keptDce.getByText(theatre).count()) > 0 &&
      (await keptDce.getByText(schools).count()) > 0
    )
      break;
    await admin.waitForTimeout(3000);
    await admin.reload();
    await keptDce.getByText(port).waitFor();
  }
  for (const title of [theatre, schools])
    await keptDce
      .getByRole("row")
      .filter({ hasText: title })
      .getByText("Robot", { exact: true })
      .waitFor();
  const [allDce] = await Promise.all([
    admin.waitForEvent("download"),
    keptDce.getByRole("link", { name: "Télécharger 3 DCE" }).click(),
  ]);
  await allDce.saveAs(`${S}/tous-les-dce.zip`);
  const inZip = zipNames(`${S}/tous-les-dce.zip`);
  if (
    !allDce.suggestedFilename().startsWith("DCE nettoyage ") ||
    !inZip.includes("liste.xlsx") ||
    new Set(inZip.map((name) => name.split("/")[0])).size !== 4 ||
    !inZip.some((name) =>
      name.endsWith(`Ville d'Ajaccio - ${port}/Plan des quais.pdf`),
    )
  )
    throw new Error(`Tout télécharger: ${inZip.join(", ")}`);
  await keptDce
    .getByRole("link", { name: "Télécharger la liste" })
    .waitFor({ timeout: 15000 }); // nothing new is left
  await admin.screenshot({ path: `${S}/admin-dce-fin.png`, fullPage: true });
  step(
    "Tous les DCE: the notice a company opened first, the robot takes one and finds another by its reference, a third is deposited by hand file by file (refused, cut, removed, completed), one set aside then back, everything in one ZIP with its list",
  );

  // 18c. The shared DCE (ADR-064): a client follows a notice without DCE, the bell rings, the
  // DCE deposited arrives in the dossier; another one is downloaded from the notices
  fs.writeFileSync(
    `${S}/annonces-partage.json`,
    JSON.stringify(
      [
        notice(25, "Nettoyage de la crèche", "90911200", "69", 120000),
        notice(26, "Nettoyage du gymnase", "90911200", "69", 130000),
      ].map((x, i) => ({ ...x, documents_url: `${byHand}${25 + i}` })),
    ),
  );
  execFileSync(
    PY,
    ["-m", "app.cli", "load-tenders", `${S}/annonces-partage.json`],
    { cwd: `${__dirname}/../../api` },
  );
  const nursery = `Nettoyage de la crèche ${n}`;
  const gym = `Nettoyage du gymnase ${n}`;
  const inList = (title) =>
    page.locator("li", { has: page.getByRole("heading", { name: title }) });
  current = page;
  await page.goto(`${WEB}/annonces`);
  for (let i = 0; i < 30; i++) {
    if (
      (await inList(nursery)
        .getByText(/^\d+ \/ 100$/)
        .count()) > 0 &&
      (await inList(gym)
        .getByText(/^\d+ \/ 100$/)
        .count()) > 0
    )
      break;
    await page.waitForTimeout(1000);
    await page.reload();
    await page.getByRole("heading", { name: "Annonces" }).first().waitFor();
    await page.waitForTimeout(500);
  }
  const [popup, seen] = await Promise.all([
    page.waitForEvent("popup"),
    page.waitForResponse((r) => r.url().endsWith("/view")),
    inList(nursery).getByRole("link", { name: "Voir l'annonce" }).click(),
  ]);
  await popup.close();
  if (seen.status() !== 204) throw new Error(`notice opened: ${seen.status()}`);
  await inList(nursery).getByRole("button", { name: "Suivre" }).click();
  await page.waitForURL(/\/dossiers\/[0-9a-f-]+$/);
  const nurseryBid = page.url();
  current = admin;
  await admin.getByRole("link", { name: "Technique", exact: true }).click();
  await admin.reload();
  await admin
    .getByRole("button", {
      name: "Notifications : 1 DCE attendu par des clients",
    })
    .click();
  const bell = admin.getByRole("region", { name: "Notifications" });
  await bell.getByText(/^Un client attend ce DCE depuis \d+ min$/).waitFor();
  await admin.screenshot({ path: `${S}/admin-cloche.png` });
  await bell.getByRole("link").filter({ hasText: nursery }).click();
  await admin.waitForURL(`${WEB}/admin/dce`);
  await hand.getByRole("heading", { name: nursery }).waitFor();
  await hand.getByText("Dans 1 dossier client", { exact: true }).waitFor();
  await hand.getByRole("button", { name: "Urgent (1)" }).waitFor();
  await admin.screenshot({ path: `${S}/admin-dce-urgent.png`, fullPage: true });
  await admin.locator("#dce-file:visible").setInputFiles(`${S}/DCE_mairie.zip`);
  await complete.click({ timeout: 60000 });
  await admin.getByRole("button", { name: "Notifications : aucune" }).waitFor();
  // the next to work: opened by a company, then the ones proposed
  await hand.getByRole("button", { name: `Prendre « ${gym} »` }).click();
  await hand.getByRole("heading", { name: gym }).waitFor();
  await hand
    .getByText("Proposée à 1 entreprise", { exact: true })
    .first()
    .waitFor();
  await admin.locator("#dce-file:visible").setInputFiles(`${S}/DCE_mairie.zip`);
  await complete.click({ timeout: 60000 });
  await keptDce.getByText(gym).waitFor();
  // the same bell on a phone
  await admin.setViewportSize({ width: 390, height: 844 });
  await admin.getByRole("button", { name: "Notifications : aucune" }).click();
  await admin
    .getByText("Rien à signaler : chaque dossier client a son DCE.")
    .waitFor();
  await admin.screenshot({ path: `${S}/admin-cloche-telephone.png` });
  const wide = await admin.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  );
  if (wide > 0) throw new Error(`« Tous les DCE » is ${wide} px too wide`);
  await admin.keyboard.press("Escape");
  await admin.setViewportSize({ width: 1280, height: 900 });
  // ADR-105: the Windows program, with the key of this page. The sites are stand-ins, a script
  // types the code in place of the person; the list, the files and « DCE complet » are real
  const school = "Nettoyage du collège"; // « notice » adds the number of this run
  fs.writeFileSync(
    `${S}/annonces-programme.json`,
    JSON.stringify([
      forAll(31, school, 6, `${byHand}31`),
      forAll(32, `${school}, vitres`, 7, `${byHand}32`),
    ]),
  );
  execFileSync(
    PY,
    ["-m", "app.cli", "load-tenders", `${S}/annonces-programme.json`],
    { cwd: `${__dirname}/../../api` },
  );
  await admin.reload();
  const program = admin.getByRole("region", { name: "Programme pour Windows" });
  await program.getByText("Aucune clé pour le moment.").waitFor();
  await program.getByRole("button", { name: "Créer la clé" }).click();
  const deskKey = (
    await program.getByTestId("dce-desk-key").innerText()
  ).trim();
  await program.screenshot({ path: `${S}/admin-dce-programme.png` });
  const DESK = `${__dirname}/../../../tools/dce-desk`;
  const sent = execFileSync(
    `${DESK}/.venv/bin/python`,
    ["-m", "tests.against_pilao", "http://localhost:8000", school],
    {
      cwd: DESK,
      env: { ...process.env, PILAO_DCE_KEY: deskKey },
      timeout: 90000,
    },
  ).toString();
  if ((sent.match(/^given · /gm) ?? []).length !== 2)
    throw new Error(`the Windows program: ${sent}`);
  await admin.reload();
  await program.getByText(/Utilisée pour la dernière fois/).waitFor();
  await keptDce.getByText(`${school} ${n}`, { exact: true }).waitFor();
  await keptDce.getByText(`${school}, vitres ${n}`, { exact: true }).waitFor();
  await program.getByRole("button", { name: "Fermer la clé" }).click();
  await admin
    .getByRole("dialog")
    .getByRole("button", { name: "Fermer la clé" })
    .click();
  await program.getByText("Aucune clé pour le moment.").waitFor();
  const shut = await fetch("http://localhost:8000/dce-desk", {
    headers: { Authorization: `Bearer ${deskKey}` },
  });
  if (shut.status !== 401) throw new Error(`a closed key: ${shut.status}`);
  step("the Windows program: key, two notices taken and given, key closed");
  // the client: the DCE is in the dossier, its analysis waits for a click
  current = page;
  await page.goto(`${nurseryBid}?onglet=dce`);
  await page.getByText(/^Fourni par Pilao le \d\d\/\d\d · \d+ pièce/).waitFor();
  await page
    .getByRole("button", { name: /^Lancer l'analyse \(/ })
    .first()
    .waitFor();
  await page.screenshot({ path: `${S}/dce-fourni.png`, fullPage: true });
  // the other one from the notices: downloaded, then in the new dossier by itself
  await page.goto(`${WEB}/annonces`);
  await inList(gym).getByText("DCE disponible", { exact: true }).waitFor();
  await page.screenshot({ path: `${S}/annonces-dce.png`, fullPage: true });
  const [shared] = await Promise.all([
    page.waitForEvent("download"),
    inList(gym)
      .getByRole("button", { name: /^Télécharger le DCE \(/ })
      .click(),
  ]);
  if (shared.suggestedFilename() !== "DCE.zip")
    throw new Error(`shared DCE: ${shared.suggestedFilename()}`);
  await inList(gym).getByRole("button", { name: "Suivre" }).click();
  await page.waitForURL(/\/dossiers\/[0-9a-f-]+$/);
  await page.goto(`${page.url()}?onglet=dce`);
  await page.getByText(/^Fourni par Pilao le /).waitFor();
  step(
    "shared DCE: the bell rings for a client's dossier, the DCE deposited arrives in it, another is downloaded from the notices then put in the new dossier",
  );
  // the clients' requests (marketplace, ADR-095): a client, two companies, the administration
  await clientRequests({
    browser,
    S,
    step,
    admin,
    photo: `${S}/devis_papier_1.jpg`,
    watch: (p) => {
      current = p;
      p.setDefaultTimeout(20000);
      p.on("load", () => (current = p));
    },
  });
  current = admin;
  // the account closed from the server: the next screen asks to sign in again
  execFileSync(PY, ["-m", "app.cli", "admin-access", adminEmail, "--disable"], {
    cwd: `${__dirname}/../../api`,
  });
  await admin.getByRole("link", { name: "Technique", exact: true }).click();
  await admin.waitForURL(`${WEB}/admin/connexion?suite=%2Fadmin%2Ftechnique`);
  await adminContext.close();
  current = page;
  // the company's session opens nothing in the administration
  await page.goto(`${WEB}/admin`);
  await page.waitForURL(/\/admin\/connexion\?suite=%2Fadmin$/);
  await page.goto(`${WEB}/profil`);
  step(
    "signed in again, five screens and the company page read; a closed account is sent to sign-in; a company session is refused",
  );

  // The list of dossiers (ADR-102): « ⋯ » on a line, the tabs, the search, « Remettre »
  await page.goto(`${WEB}/dossiers`);
  await page.getByRole("button", { name: "Nouveau dossier" }).click();
  await page.getByLabel("Intitulé").fill("Dossier à ranger E2E");
  await page.getByRole("button", { name: "Créer", exact: true }).click();
  await page.waitForURL(/\/dossiers\/[0-9a-f-]+$/);
  await page.goto(`${WEB}/dossiers`);
  const toSort = page.getByRole("listitem").filter({
    has: page.getByRole("link", { name: "Dossier à ranger E2E" }),
  });
  const onDossier = async (title, action) => {
    await page.getByRole("button", { name: `Actions sur ${title}` }).click();
    await page.getByRole("menuitem", { name: action }).click();
  };
  const sortDialog = page.getByRole("dialog");
  await onDossier("Dossier à ranger E2E", "Reporter la date limite");
  const nextYear = new Date().getUTCFullYear() + 1;
  await sortDialog
    .getByLabel("Nouvelle date limite (heure de Paris)")
    .fill(`${nextYear}-12-15T12:00`);
  await sortDialog.getByRole("button", { name: "Enregistrer" }).click();
  await toSort.getByText(`15/12/${nextYear}`).waitFor();
  await onDossier("Dossier à ranger E2E", "Changer le statut");
  await sortDialog.getByRole("radio", { name: /^Déposé/ }).check();
  await sortDialog.getByRole("button", { name: "Enregistrer" }).click();
  await page
    .getByText("« Dossier à ranger E2E » est maintenant dans « Déposés ».")
    .waitFor();
  await toSort.waitFor({ state: "detached" });
  await page.getByRole("button", { name: /^Déposés/ }).click();
  await onDossier("Dossier à ranger E2E", "Archiver");
  await page.getByText("« Dossier à ranger E2E » est archivé.").waitFor();
  await page.screenshot({ path: `${S}/dossiers-liste.png`, fullPage: true });
  await page.getByLabel("Rechercher un dossier").fill("ranger");
  await page.getByRole("button", { name: "1 dans « Archivés »" }).click();
  await toSort.getByRole("button", { name: "Remettre" }).click();
  await toSort.waitFor({ state: "detached" });
  await page.getByRole("button", { name: "Effacer la recherche" }).click();
  await page.getByRole("button", { name: /^Déposés/ }).click();
  await onDossier("Dossier à ranger E2E", "Supprimer");
  await sortDialog.getByText("sans retour possible").waitFor();
  await sortDialog.getByRole("button", { name: "Annuler" }).click();
  await toSort.waitFor();
  await onDossier("Dossier à ranger E2E", "Supprimer");
  await sortDialog
    .getByRole("button", { name: "Supprimer définitivement" })
    .click();
  await page.getByText("« Dossier à ranger E2E » est supprimé.").waitFor();
  await toSort.waitFor({ state: "detached" });
  // an attestation, a client: a question first, and what is archived comes back
  await page.goto(`${WEB}/coffre-fort`);
  const papers = page.getByRole("button", { name: "Supprimer", exact: true });
  await papers.first().click();
  await sortDialog.getByRole("button", { name: "Annuler" }).click();
  await papers.first().waitFor();
  await page.goto(`${WEB}/crm/clients`);
  const lastClient = page
    .getByRole("listitem")
    .getByRole("link")
    .filter({ hasNotText: /^[+\d]/ })
    .last();
  const putBackName = (await lastClient.textContent()).trim();
  await lastClient.click();
  await page.waitForURL(/\/crm\/clients\/[0-9a-f-]+$/);
  await page.getByRole("heading", { name: putBackName }).waitFor();
  await page.getByRole("button", { name: /^Actions sur / }).click();
  await page.getByRole("menuitem", { name: "Archiver" }).click();
  await page.getByText(/^Client archivé le /).waitFor();
  await page.goto(`${WEB}/crm/clients`);
  await page.getByRole("button", { name: "Archivés", exact: true }).click();
  await page.getByRole("button", { name: `Remettre ${putBackName}` }).click();
  await page.getByText("Aucun client archivé.").waitFor();
  step(
    "dossiers sorted from their list: postponed, said to be sent, archived, found by the search, put back, deleted after a question; an attestation asks before it goes; an archived client put back",
  );

  // 7 octies. The same « ⋯ » in the lists of the CRM (ADR-103): what each line allows, a window
  // of Pilao before what is lost, « Annuler » after what can be taken back.
  const onLine = async (what, action) => {
    await page.getByRole("button", { name: `Actions sur ${what}` }).click();
    await page.getByRole("menuitem", { name: action, exact: true }).click();
  };
  const says = (text) => page.getByRole("status").getByText(text);
  await page.goto(`${WEB}/crm/devis?filtre=acceptes`);
  const signedQuote = (
    await page
      .getByRole("button", { name: /^Actions sur le devis / })
      .first()
      .getAttribute("aria-label")
  ).replace("Actions sur ", "");
  await onLine(signedQuote, "Copier en brouillon");
  await page.waitForURL(/\/crm\/devis\/[0-9a-f-]+$/);
  const copyNumber = (
    await page.getByRole("heading", { level: 1 }).innerText()
  ).replace(/^.*n° /, "");
  await page.goto(`${WEB}/crm/devis`);
  await onLine(`le devis ${copyNumber}`, "Marquer comme envoyé");
  await says(`Le devis ${copyNumber} est marqué comme envoyé.`).waitFor();
  await page.getByRole("button", { name: "Annuler", exact: true }).click();
  const copyLine = page.getByRole("listitem").filter({
    has: page.getByRole("link", { name: copyNumber, exact: true }),
  });
  await copyLine.getByText("Brouillon", { exact: true }).waitFor();
  await onLine(`le devis ${copyNumber}`, "Perdu ou sans suite");
  if (
    await sortDialog
      .getByRole("button", { name: "Marquer comme perdu" })
      .isEnabled()
  )
    throw new Error("a quote is lost without its reason");
  await sortDialog.getByRole("button", { name: "Annuler" }).click();
  await onLine(`le devis ${copyNumber}`, "Supprimer");
  await page.screenshot({ path: `${S}/crm-menu-question.png` });
  await sortDialog
    .getByRole("button", { name: "Supprimer le brouillon" })
    .click();
  await says(`Le brouillon ${copyNumber} est supprimé.`).waitFor();
  await copyLine.waitFor({ state: "detached" });
  // a contract: paused then taken back; one that has served is stopped, never deleted
  await page.goto(`${WEB}/crm/contrats`);
  const served = (
    await page
      .getByRole("listitem")
      .filter({ hasText: clientName })
      .getByRole("button", { name: /^Actions sur le contrat / })
      .last()
      .getAttribute("aria-label")
  ).replace("Actions sur ", "");
  await onLine(served, "Mettre en pause");
  const contractLine = page.getByRole("listitem").filter({
    has: page.getByRole("button", { name: `Actions sur ${served}` }),
  });
  await contractLine.waitFor({ state: "detached" });
  await page
    .getByRole("status")
    .getByRole("button", { name: "Annuler" })
    .click();
  await contractLine.waitFor();
  await onLine(served, "Supprimer");
  await sortDialog
    .getByRole("button", { name: "Supprimer définitivement" })
    .click();
  await sortDialog.getByRole("alert").waitFor();
  await sortDialog.getByRole("button", { name: "Annuler" }).click();
  // a work finished leaves « En cours », and opens again
  await page.goto(`${WEB}/crm/chantiers`);
  const work = "Entretien des parties communes";
  await onLine(work, "Terminer le chantier");
  await sortDialog
    .getByRole("button", { name: "Terminer le chantier" })
    .click();
  await page.getByRole("button", { name: "Terminés", exact: true }).click();
  await onLine(work, "Rouvrir le chantier");
  await page.getByRole("button", { name: "En cours", exact: true }).click();
  await page.getByRole("link", { name: work }).waitFor();
  // a supplier archived, « Annuler »; the name of an article opens it to be changed
  await page.goto(`${WEB}/crm/commandes?onglet=fournisseurs`);
  await onLine("Gants du Rhône", "Archiver");
  await says(/« Gants du Rhône » est archivé/).waitFor();
  await page
    .getByRole("status")
    .getByRole("button", { name: "Annuler" })
    .click();
  await page
    .getByRole("button", { name: "Actions sur Gants du Rhône" })
    .waitFor();
  await page.goto(`${WEB}/crm/stock`);
  await page.getByRole("button", { name: "Savon 5 l", exact: true }).click();
  await page
    .getByRole("button", { name: "Enregistrer", exact: true })
    .waitFor();
  await page.getByRole("button", { name: "Savon 5 l", exact: true }).click();
  // on a phone the menu stays whole on the screen
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`${WEB}/crm/factures?filtre=toutes`);
  await page
    .getByRole("button", { name: /^Actions sur F-/ })
    .last()
    .click();
  await page.getByRole("menu").waitFor();
  const phoneMenu = await page.getByRole("menu").boundingBox();
  if (
    phoneMenu.x < 0 ||
    phoneMenu.x + phoneMenu.width > 390 ||
    phoneMenu.y < 0 ||
    phoneMenu.y + phoneMenu.height > 844
  )
    throw new Error(`the menu leaves the screen: ${JSON.stringify(phoneMenu)}`);
  await page.screenshot({ path: `${S}/crm-menu-ligne-telephone.png` });
  await page.keyboard.press("Escape");
  await page.setViewportSize({ width: 1280, height: 900 });
  step(
    "the same « ⋯ » in the CRM's lists: a quote copied, sent and taken back, deleted after a question; a contract paused and taken back, not deleted once it served; a work finished and opened again; a supplier put back; whole on a phone",
  );

  // ADR-104: on a phone the first line of a list is seen without scrolling, dates and filters
  // are folded, and the assistant hides nothing (nor on a small laptop)
  const lists = {
    devis: "/crm/devis?filtre=tous",
    factures: "/crm/factures?filtre=toutes",
    contrats: "/crm/contrats?filtre=tous",
    clients: "/crm/clients",
    stock: "/crm/stock",
    commandes: "/crm/commandes?filtre=toutes",
    dossiers: "/dossiers",
  };
  /** Page controls under the assistant's button, at the top and at the bottom of the page. */
  const hidden = () =>
    page.evaluate(async () => {
      const opener = [...document.querySelectorAll("button")].find(
        (b) =>
          b.getAttribute("aria-label")?.startsWith("Ouvrir l'assistant") &&
          b.offsetWidth,
      );
      if (!opener) return ["no assistant button"];
      if (opener.closest(".sticky")) return []; // in the top bar: beside the page
      const under = new Set();
      for (const y of [0, document.documentElement.scrollHeight]) {
        window.scrollTo(0, y);
        await new Promise((r) => setTimeout(r, 150));
        const o = opener.getBoundingClientRect();
        for (const e of document.querySelectorAll(
          "main a, main button, main input, main select",
        )) {
          const r = e.getBoundingClientRect();
          if (
            r.width &&
            r.left < o.right - 1 &&
            r.right > o.left + 1 &&
            r.top < o.bottom &&
            r.bottom > o.top
          )
            under.add(e.innerText || e.getAttribute("aria-label") || e.tagName);
        }
      }
      return [...under];
    });
  for (const [width, height] of [
    [390, 844],
    [1280, 900],
  ]) {
    await page.setViewportSize({ width, height });
    for (const [name, path] of Object.entries(lists)) {
      await page.goto(WEB + path);
      const first = page.getByRole("button", { name: /^Actions sur/ }).first();
      await first.waitFor();
      const at = (await first.boundingBox()).y;
      if (at > 700)
        throw new Error(`${name} at ${width}: the first line is at ${at}px`);
      const wide = await page.evaluate(
        () => document.documentElement.scrollWidth - window.innerWidth,
      );
      if (wide > 0) throw new Error(`${name} at ${width}: ${wide}px too wide`);
      const under = await hidden();
      if (under.length)
        throw new Error(
          `${name} at ${width}: hidden by the assistant: ${under}`,
        );
    }
  }
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`${WEB}/crm/devis?filtre=tous`);
  const quotesFrom = page.getByLabel("Date du devis, à partir du");
  await page.getByRole("button", { name: "Dates", exact: true }).waitFor();
  if (await quotesFrom.isVisible())
    throw new Error("the dates are not folded on a phone");
  await page.getByRole("button", { name: "Dates", exact: true }).click();
  await quotesFrom.fill("2099-01-01");
  await page
    .getByText("Chercher partout")
    .or(page.getByText(/Aucun devis/))
    .first()
    .waitFor();
  await page.getByRole("button", { name: "Effacer la recherche" }).click();
  await page
    .getByRole("button", { name: /^Actions sur/ })
    .first()
    .waitFor();
  await page.screenshot({ path: `${S}/telephone-devis.png` });
  await page.goto(`${WEB}/annonces?statut=tracked`);
  const mediaCard = page.locator("li", {
    has: page.getByRole("heading", { name: media }),
  });
  await mediaCard.waitFor();
  await page.screenshot({ path: `${S}/telephone-annonces.png` });
  if (await page.getByLabel("Score minimum").isVisible())
    throw new Error("the filters are not folded");
  await page.getByRole("button", { name: "Filtres", exact: true }).click();
  await page.getByLabel("Score minimum").selectOption("80");
  await page.getByRole("button", { name: "Filtrer", exact: true }).click();
  await page.getByRole("button", { name: "Filtres (1)" }).waitFor();
  await page.getByRole("button", { name: "Effacer les filtres" }).click();
  await page.getByLabel("Rechercher une annonce").fill("médiathèque");
  await mediaCard.getByRole("button", { name: /^Actions sur/ }).click();
  await page.getByRole("menuitem", { name: "Qui a gagné avant ?" }).click();
  await mediaCard.getByText("400 000 € HT").waitFor();
  // the assistant from the top bar, and back
  await page.getByRole("button", { name: "Ouvrir l'assistant" }).click();
  await page.getByLabel("Votre demande").waitFor();
  await page.getByRole("button", { name: "Fermer", exact: true }).click();
  await page.getByRole("button", { name: "Ouvrir l'assistant" }).waitFor();
  await page.setViewportSize({ width: 1280, height: 900 });
  step(
    "on a phone: the first line of seven lists seen at once, nothing under the assistant (on a small laptop too), dates and filters folded, the notice's other actions in « ⋯ »",
  );

  // 8. Logout
  await page.getByRole("button", { name: "Déconnexion" }).click();
  await page.waitForURL(/\/connexion/);
  await page.goto(`${WEB}/dossiers`);
  await page.waitForURL(/\/connexion\?suite=%2Fdossiers/);
  step("logout, guard still enforced");

  const relevant = consoleErrors.filter((e) => !/401|Unauthorized/.test(e));
  console.log("browser console errors:", relevant.length ? relevant : "none");
  await browser.close();
})().catch(async (err) => {
  console.error("✗", err.message);
  console.error("last browser errors:", consoleErrors.slice(-5));
  if (current)
    await current
      .screenshot({ path: `${S}/failure.png`, fullPage: true })
      .catch(() => {});
  process.exit(1);
});
