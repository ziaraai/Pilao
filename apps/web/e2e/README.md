# Parcours de bout en bout (navigateur réel)

Rejoue le parcours complet d'un utilisateur dans Chromium (Playwright) contre la **vraie** API,
le **vrai** worker RQ, PostgreSQL + pgvector, Redis, un S3 simulé (`moto_server`) et un faux
modèle compatible OpenAI (`fake_openai.py`) pour l'analyse du DCE et la rédaction : inscription,
confirmation d'e-mail, connexion, profil et import Excel (références, moyens humains avec une ligne en double et une ligne en erreur, matériel), coffre-fort, dépôt du DCE, analyse avec
sources cliquables, commentaires de l'analyse (ADR-068 : la visite mise de côté par l'IA, un point que le DCE contredit, les deux annulés, toute l'analyse relancée avec un commentaire), l'assistant (ADR-069 : refusé sans son module, puis un devis en brouillon demandé par écrit, marqué sur sa page), plan du mémoire, rédaction, matrice de conformité et « compléter ce point »,
modification d'un chapitre et restauration d'une version, « Ce qu'il manque » (une ligne pour deux chapitres, vérifiée sur téléphone, moyens humains ajoutés depuis la fenêtre du dossier, phrases complétées), chiffrage (taux saisis, DQE du DCE lu, heures tapées, prix de nuit majoré, fichier de l'acheteur téléchargé rempli), heures estimées (surfaces du CCTP lues avec leur page, une zone absente écartée, cadences saisies, une surface corrigée, une zone ajoutée, heures proposées reprises, vue téléphone), mémoire rendu dans le cadre de l'acheteur (nom du candidat, encadrés gardés), consultation d'une entreprise (« Ma liste de prix » saisie, dossier « Consultation (devis) » créé en déposant les documents, sa fiche lue avec la page de chaque information — un téléphone que la page ne porte pas écarté puis saisi dans la case jaune —, ses trois étapes, DPGF trouvé et lu tout de suite avec le nettoyage pré-rempli et la plâtrerie mise de côté, devis D-AAAA-0001 préparé avec « Prestations comprises » et sa page du CCTP, PDF et Word téléchargés, puis le numéro de l'entreprise, une ligne ajoutée au devis et gardée dans la liste de prix, un devis forfaitaire sans documents numéroté à la suite (EG-2026-119) avec un seul prix global), adresse e-mail des DCE (adresse du Profil, e-mail injecté par `receive-dce-mail` attendant « À classer », dossier créé depuis l'e-mail avec sa version « Reçu par e-mail », avis de modification affiché puis « C'est noté »), DC1 téléchargé, export du dossier complet
(ZIP avec le PDF de LibreOffice) après avertissements, base documentaire, annonces chargées par
`python -m app.cli load-tenders` puis filtrées, notées, écartée ou suivie, résultat du dossier,
tableau de bord (le dossier guidé : aucune étape ouverte au départ, la carte « Prochaine étape » et son bouton, les quatre chiffres clés et les rappels, l'analyse en notes sourcées puis complète, l'étape gardée dans l'adresse, « Noter le résultat » après le dépôt), puis l'administration de la plateforme (accès créé par `python -m app.cli admin-access`, activation avec un code TOTP calculé par le parcours, nouvelle connexion, les cinq écrans et la fiche de l'entreprise ; lot 2 : création d'une entreprise et arrivée de son responsable par le lien, suspension (la page ouverte renvoie à la connexion avec le message) et réactivation, « Mot de passe oublié ? » de bout en bout, ajout puis retrait d'un utilisateur avec un code de secours, journal, suppression immédiate d'une entreprise jamais utilisée ; lot 3 : « Réponse aux appels d'offres » désactivé pour l'entreprise du parcours — son entrée de menu mène à la carte « Ce module n'est pas activé », puis quitte le menu — réactivé, catalogue des modules ; module CRM (ADR-058) : activé par l'admin, deux blocs dans le menu où « CRM » replie « Appels d'offres », client saisi à la main (annuaire coupé) avec un contact, devis avec une ligne en heures (taux du profil proposé, marge 26,7 % avec le coût horaire chargé), PDF, envoyé, accepté, « Créer le contrat », le dossier en attente gagné donne son contrat dans le CRM, tableau de bord sans rien à traiter, les deux blocs sur téléphone ; CRM, lot 2 (ADR-059) : agent ajouté dans « Équipe » et son lien lu une fois, un produit (créé dans « Stock », où mène l'ancien onglet « Produits »), rythme du contrat (lundi et jeudi 07:00, 2 h) et ses passages, un passage ajouté à l'heure qu'il est, planning « Aujourd'hui » et « Semaine » avec le panneau du passage, page de l'agent sur téléphone dans un navigateur sans session (« J'arrive », « Je pars », une note, un produit, aucun « € », jamais indexée), passage « Fait » et pointage corrigé par le bureau, heure dans le « Suivi » du contrat, chantier planifié depuis le devis accepté avec une date ; CRM, lot 3 (ADR-060) : « Facturer une période » sur le contrat, brouillon bloqué tant qu'il manque des mentions, chaque manque ouvert par son lien (forme juridique et adresse dans l'Identité, TVA, capital, RCS et IBAN dans « Facturation » avec un IBAN faux refusé, SIRET et adresse du client), émise sous F-AAAA-0001, PDF Factur-X téléchargé (fichier `factur-x.xml` joint), envoyée par e-mail au contact du client, payée ; devis accepté facturé en acompte de 30 % puis en solde, « Reste à facturer 0,00 € » ; liste des factures, « Statistiques » (CA facturé, graphique et « Voir les chiffres »), tuiles du tableau de bord ; « Heures » de l'Équipe et l'export Excel pour la paie ; la page de l'agent ne parle ni de factures ni de prix ; CRM, lot 4 (ADR-061) : fournisseur « Hygiène Pro » créé dans Commandes, article « Sac poubelle 90 l » (rangement A2, 10 au dépôt, seuil 5, 20 à commander) et un second sans fournisseur, liste « à emporter » du contrat (3 à chaque passage), sur le téléphone de l'agent la liste du jour cochée (ni « € », ni fournisseur, ni « BC- ») et « Il manque… » sur son passage, le stock qui baisse et « À commander », « Préparer les commandes » (l'article sans fournisseur nommé à part), brouillon passé sous BC-AAAA-0001, son PDF, envoyé par e-mail au fournisseur, réception de 5 puis « Tout reçu », le stock qui remonte, la liste du jour de l'agent chargée dans « À emporter » ; « Voit les prix » et recherche (ADR-066) : client et devis trouvés depuis le tableau de bord du CRM, « Précédent » rend les résultats, une liste filtrée gardée par un rechargement, un collaborateur invité sans les prix (aucun montant sur treize écrans, six pages fermées par leur adresse, pas d'étape « Prix », un article modifié dont le coût est gardé), puis la case cochée qui les rend ; lot 4 : une petite formule donnée à l'entreprise du parcours, boutons payants grisés sans crédits, recharge par Pilao, analyse payée et dans l'historique ; lot 5 : réglages ; récupération des DCE : lien collé d'une fausse plateforme Atexo, fenêtre du premier clic « au nom de l'entreprise », ZIP récupéré par le robot du worker et pièces lues, aide-mémoire AWS, mode retenu dans le profil, robot coupé puis rétabli dans l'admin ; « Tous les DCE » (ADR-063) : un faux ZIP refusé après la vérification puis « Fermer », un morceau coupé renvoyé tout seul (ADR-065), robot lancé, un DCE pris par lien et un par référence, un à la main, ZIP et liste Excel ; DCE partagé (ADR-064) : une entreprise suit une annonce sans DCE, la cloche de l'admin sonne (ordinateur et téléphone) et ouvre l'annonce en « Urgent », le DCE déposé arrive dans le dossier « Fourni par Pilao » sans analyse, l'annonce le propose au téléchargement ; refus d'une session d'entreprise), déconnexion. Le parcours lance la CLI : exécutez-le avec les variables ci-dessus. Le worker
a besoin de LibreOffice (`libreoffice-writer-nogui`) pour le PDF.

```bash
W=$(mktemp -d)                                     # dossier de travail (journaux, captures)
cd apps/api && uv run python ../web/e2e/fixtures.py $W
export NO_PROXY=127.0.0.1,localhost ENVIRONMENT=local REDIS_URL=redis://127.0.0.1:6390/0 \
  DATABASE_URL=postgresql+psycopg://pilao:pilao@localhost:5432/pilao \
  S3_ENDPOINT=http://127.0.0.1:5555 S3_BUCKET=e2e S3_ACCESS_KEY=k S3_SECRET_KEY=s S3_REGION=us-east-1 \
  LLM_MODEL_EXTRACTION=openai/fake-extraction LLM_MODEL_GENERATION=openai/fake-generation \
  LLM_MODEL_SCORING=openai/fake-scoring \
  OPENAI_API_BASE=http://127.0.0.1:5577/v1 OPENAI_API_KEY=fake \
  RECHERCHE_ENTREPRISES_BASE_URL=http://127.0.0.1:9 \
  OPENROUTER_API_URL=http://127.0.0.1:5577/api/v1 LLM_CATALOGUE_PREFIX=openai/ \
  TED_API_URL=http://127.0.0.1:9 BOAMP_API_URL=http://127.0.0.1:9 \
  DCE_ROBOT_ALLOW_PRIVATE_HOSTS=true PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers \
  DCE_MAIL_ENABLED=true DCE_MAIL_PASSWORD=parcours-seulement
# annuaire et sources d'annonces injoignables (saisie manuelle, « Importer maintenant » échoue
# sans rien importer) ; le faux serveur sert aussi le catalogue, la clé et le crédit d'OpenRouter
redis-server --port 6390 --save "" --daemonize yes
uv run moto_server -p 5555 &                       # puis créer le bucket « e2e »
uv run python ../web/e2e/fake_openai.py 5577 &
uv run python -m tests.fixtures.fake_atexo --port 8765 &   # fausse plateforme Atexo (robot des DCE)
uv run alembic upgrade head && uv run python ../web/e2e/run_api.py > $W/api.log 2>&1 &
uv run rq worker --with-scheduler -u $REDIS_URL default &
uv run rq worker --with-scheduler -u $REDIS_URL dce dce-library &   # les gros DCE à part, comme en production (ADR-065)
cd ../web && pnpm build && pnpm start -p 3000 &
node e2e/journey.cjs $W                            # captures dans $W/*.png
```

L'annuaire des entreprises pointe vers un port fermé et la lecture IA des attestations n'est pas
configurée : le parcours vérifie donc la saisie manuelle dans ces deux cas.

Erreurs de console attendues à la fin du parcours : 2 × 422 (deux formulaires refusés exprès, dont l'IBAN faux de « Facturation »), une soixantaine de 404 (45 à 70 selon la vitesse de la machine : la carte du DCE demande aussi l'analyse avant qu'elle soit lancée, et le dossier gagné ouvert par le CRM en ajoute)
(ressources effacées ou absentes exprès, et l'analyse et le mémoire des dossiers qui n'en ont pas encore : les trois dossiers de la récupération des DCE en ajoutent), 1 × `net::ERR_FAILED` (le morceau de DCE coupé exprès) et 2 × 403 (la page « Dossiers » et sa boîte « À classer » refusées pendant que le
module « Réponse » est désactivé). Avant de relancer, videz les entreprises et les annonces des
parcours précédents (`delete from organizations; delete from tenders where source_id like 'E2E-%';`
sur la base locale) : sinon la file des notes ralentit le parcours, et l'annonce du parcours peut
passer en deuxième page.
`fixtures.py` fait de « Pilote » (100 crédits par mois) la formule par défaut de la base locale :
l'entreprise inscrite par le parcours a de quoi payer ses actions. Videz aussi les formules
d'essai des parcours précédents (`delete from plans where name like 'Parcours %';`).
Videz enfin les réglages de la plateforme (`delete from platform_settings;`) : la clé OpenRouter
enregistrée par un parcours précédent s'afficherait avant l'enregistrement du suivant.
Après un parcours interrompu, videz aussi le travail du robot resté « en cours »
(`delete from jobs where kind = 'collect_dce';`) : « Lancer le robot maintenant » n'apparaîtrait pas.
