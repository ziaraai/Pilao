# Pilao — mémoire de projet pour Claude Code

> **Pilao, le pilote de vos appels d'offres.**
> Plateforme SaaS qui aide les PME (d'abord le **nettoyage**, ensuite le **BTP**) à trouver les appels d'offres publics qui leur correspondent, puis à **générer un mémoire technique et des documents adaptés au DCE** de chaque appel d'offres.

Ce fichier est le point d'entrée. Lis-le en entier au début de chaque session, puis ouvre les documents de `docs/` utiles à la tâche.

## 1. Résumé en 30 secondes

- **Utilisateur cible** : une PME française qui répond à des marchés publics (persona de référence : Abdraouf, entreprise de nettoyage / BTP).
- **Problème** : chercher les annonces, lire le DCE (RC, CCTP…), adapter le mémoire technique et réunir les attestations prend des heures par dossier, souvent fait à la main par une secrétaire.
- **Solution** : profil d'entreprise saisi une fois → veille automatique BOAMP/TED avec score → dépôt du DCE → analyse automatique → mémoire technique adapté + documents pré-remplis → relecture → export Word/PDF.
- **Principe absolu** : la plateforme produit un **brouillon à relire**. Elle ne dépose **jamais** une offre à la place de l'entreprise.

## 2. Où trouver quoi

| Besoin | Fichier |
|---|---|
| Vision, cible, positionnement | `docs/01-vision-produit.md` |
| Vocabulaire métier (DCE, CCTP, DC1, DUME…) | `docs/02-glossaire-metier.md` |
| Comment une entreprise répond à un AO aujourd'hui | `docs/03-processus-metier.md` |
| Spécifications fonctionnelles et user stories | `docs/04-specifications-fonctionnelles.md` |
| Architecture, stack, arborescence, variables d'env | `docs/05-architecture.md` |
| Modèle de données | `docs/06-modele-de-donnees.md` |
| API externes (BOAMP, TED, SIRENE…) | `docs/07-integrations-api.md` |
| Pipeline IA (extraction, RAG, génération) | `docs/08-pipeline-ia.md` |
| Sécurité, RGPD | `docs/09-securite-rgpd.md` |
| Roadmap et tickets | `docs/10-roadmap-taches.md` |
| Protocole de test et d'évaluation IA | `docs/11-tests-evaluation.md` |
| Décisions d'architecture (ADR) | `docs/12-decisions.md` |
| Questions ouvertes | `docs/13-questions-ouvertes.md` |
| Déploiement (images Docker, production) | `docs/14-deploiement.md` |
| Prompts IA | `prompts/*.md` |
| Schémas JSON | `schemas/*.json` |
| Codes CPV du nettoyage | `data/cpv-nettoyage.md` |

## 3. Stack (décision ADR-001, modifiable)

- **Front** : Next.js (App Router, TypeScript), Tailwind, interface 100 % en français.
- **Back** : Python 3.12, FastAPI, SQLAlchemy 2 + Alembic, Pydantic v2.
- **Worker** : file de tâches (RQ ou Celery) sur Redis pour l'import des annonces, l'analyse des DCE et la génération.
- **Base** : PostgreSQL 16 + extension `pgvector`.
- **Fichiers** : stockage objet compatible S3 (MinIO en local, Scaleway ou OVHcloud en production, région UE).
- **IA** : appels via une couche d'abstraction (LiteLLM) branchée sur OpenRouter pendant les tests. **Jamais** d'appel direct à un SDK fournisseur dans le code métier : tout passe par `app/ai/llm.py`.
- **Export** : `python-docx` pour le Word, conversion PDF (LibreOffice headless ou équivalent).
- **Paiement** : Stripe (plus tard). **E-mails** : service transactionnel (plus tard).

## 4. Conventions

- Code, noms de variables, tables et API en **anglais**. Textes de l'interface, prompts et documentation en **français**.
- Python : `ruff` + `black` + `mypy` strict sur `app/`. TypeScript : `eslint` + `prettier`, `strict: true`.
- Chaque endpoint a un test (`pytest`). Chaque prompt a au moins un cas de test dans `tests/ai/`.
- Migrations Alembic pour **tout** changement de schéma.
- Multi-tenant : **toute** table métier porte `org_id`, et **toute** requête filtre par `org_id` (voir `docs/09-securite-rgpd.md`). Pas d'exception.
- Les sorties IA structurées sont validées par un schéma Pydantic (ou `schemas/*.json`). En cas d'échec de validation : 1 nouvelle tentative, puis erreur explicite.
- Chaque appel IA est journalisé dans `ai_calls` (tâche, modèle, tokens, coût, durée).
- Dates en UTC en base, affichées en heure de Paris. Montants en euros HT, stockés en centimes (`integer`).

## 5. Règles métier non négociables

1. L'IA **n'invente jamais** une donnée de l'entreprise (effectif, chiffre d'affaires, référence, certification, matériel). Si l'info manque : `[À COMPLÉTER : …]` dans le texte + alerte.
2. Chaque information extraite d'un DCE garde sa **source** (fichier + page).
3. Les données d'une entreprise ne servent **jamais** à générer pour une autre entreprise.
4. Le plan imposé par le RC prime toujours sur le plan modèle de l'entreprise.
5. Le DCE n'est récupéré par le robot que sur PLACE et les plateformes Atexo, à la demande de l'entreprise (au nom de l'entreprise avec son accord, ou anonymement) ; **jamais** de captcha contourné, robots.txt respecté, adresses publiques seulement ; ailleurs, l'utilisateur dépose le DCE avec une aide (ADR-045, qui remplace l'ADR-004). Dans l'administration, « Tous les DCE » (ADR-063) suit les mêmes règles pour les annonces des métiers choisis par l'exploitant : ces DCE sont donnés à toutes les entreprises clientes pendant la phase de test, sur décision de l'exploitant (ADR-064) ; avis d'un juriste avant l'ouverture commerciale (Q17).

## 6. Phase en cours

Phases 1 (socle) et 2 (mémoire, documents, export) faites ; Phase 3 (veille) faite : TED et BOAMP importés toutes les 2 h (ADR-036, `docs/10-roadmap-taches.md`).
Administration de la plateforme (back-office du SaaS, ADR-040) : lot 1 fait (compte super admin séparé, supervision en lecture seule sur `/admin`) ; lot 2 fait (créer, suspendre, réactiver, supprimer une entreprise, dépanner ses utilisateurs, journal ; « Mot de passe oublié ? » côté client, ADR-042) ; lot 3 fait (deux modules activables par entreprise, « Veille des annonces » et « Réponse aux appels d'offres », registre `app/modules.py`, ADR-041) ; lot 4 fait (formules et crédits réglés dans l'admin, prix des actions en crédits, journal des crédits, le client ne voit jamais d'euros, ADR-043) ; lot 5 fait (réglages dans l'admin : modèle d'IA par tâche choisi dans le catalogue OpenRouter et essayé, clé OpenRouter chiffrée, imports TED/BOAMP, budget d'IA et adresses ; la valeur de l'admin passe avant celle du serveur, ADR-044).
Récupération des DCE faite (ADR-045) : « Récupérer le DCE » dans le dossier (robot Playwright dans le worker sur PLACE et Atexo, au nom de l'entreprise ou anonymement), récupération guidée ailleurs (aide-mémoire, dépôt du ZIP), surveillance chaque matin (nouvelle version, date limite), interrupteur du robot dans l'admin. Lot suivant prévu : le DCE récupéré par l'équipe Pilao pour les sites à captcha (`docs/13-questions-ouvertes.md`).
« Ce qu'il manque » fait (ADR-048) : dans l'onglet Mémoire, la liste des informations à compléter, chaque manque relié à son tiroir du profil (ajout depuis le dossier, puis la phrase complétée par l'IA), réponse sur place, phrase retirée, profil vide signalé avant la rédaction.
Chiffrage fait (ADR-049) : onglet « Prix » du dossier, le BPU / DPGF / DQE lu par l'IA, heures ou prix saisis avec les taux du profil, le fichier de l'acheteur rempli case par case et téléchargé, les heures données au mémoire (jamais un prix).
Heures estimées faites (ADR-062) : « Mes cadences » dans le Profil (m² par heure, jamais proposées par Pilao), « Lire les surfaces » dans l'étape Prix (1 crédit, chaque zone avec sa page), tableau des zones corrigé ou complété à la main, « Proposé : 2,5 h par jour » avec son calcul sous chaque ligne, « Reprendre » (une ligne) ou « Reprendre toutes les heures » (lignes vides seulement).
Consultations faites (ADR-052) : un dossier « Consultation (devis) » pour une entreprise qui demande un devis sur une partie d'un lot (onglets Aperçu, Documents reçus, Prix, Devis, jamais d'analyse) ; « Ma liste de prix » dans le Profil, rapprochée des lignes du fichier de prix (même unité seulement) ; rubriques des autres corps d'état mises de côté ; devis numéroté (D-AAAA-NNNN) en Word, PDF et ZIP, « Prestations comprises » lues dans le CCTP avec leur page (1 crédit seulement avec un CCTP).
Consultation lue dans ses documents faite (ADR-056) : « Nouvelle consultation » commence par le dépôt ; la fiche (objet, client, adresses, contact, e-mail, téléphone, référence) est lue avec sa page, cases vides en jaune, jamais sur ce que l'utilisateur a saisi ; le fichier de prix est trouvé par son contenu (lu aussitôt s'il est seul, compris dans le crédit de la lecture) ; un PDF ou un Word se lit (OCR des lignes dessinées en image) et donne un DPGF Excel ; numéro de devis modifiable ; signature sans répétition du nom de l'entreprise.
Devis forfaitaire fait (ADR-057) : lignes ajoutées au devis (saisies ou reprises de « Ma liste de prix », « Garder dans ma liste de prix »), devis sans fichier de prix, « Afficher seulement le prix global », numéro proposé qui suit le dernier saisi (EG-2026-118 → EG-2026-119).
DCE en plusieurs fois fait (ADR-054) : dossiers glissés, fichiers ajoutés un par un, fichier illisible listé sans bloquer ; « pièces oubliées » complètent la version en cours (`mode=add`) ou « nouvelle version » ; un dépôt à la main attend « Lancer l'analyse » (le robot reste automatique), « Mettre à jour l'analyse » après un ajout.
Dossier guidé fait (ADR-053) : plus d'onglet Aperçu ; en haut les chiffres clés, la barre des étapes (« Prix » seulement avec un bordereau) et la carte « Prochaine étape » (un bouton, trois rappels, « J'ai déposé mon offre ») ; aucune étape ouverte par défaut, le détail au clic ; l'analyse se lit en notes sourcées, « Voir l'analyse complète » au besoin.
Adresse e-mail des DCE faite (ADR-055) : chaque entreprise a `dce+CODE@pilao.pro` (Profil, étape DCE) ; la boîte `dce@pilao.pro` est relue toutes les 2 minutes, les pièces vont au dossier reconnu sans DCE (analyse au feu vert), sinon « À classer » sur la page Dossiers ; avis de modification dans l'étape DCE ; boîte mise en service dans l'admin (Réglages, mot de passe chiffré) ; « Plateformes des DCE » dans l'admin.
Cadre de l'acheteur fait (ADR-051) : quand le DCE fournit un cadre de mémoire, l'onglet Export rend le Word de l'acheteur rempli (nom du candidat, chaque chapitre sous son encadré, rapprochements incertains signalés), le ZIP le contient, et l'analyse reprend ses rubriques comme plan.
Module CRM, lot 1 fait (ADR-058) : un second espace dans le menu (« Appels d'offres » et « CRM », l'espace ouvert replie l'autre), activé par l'admin ; tableau de bord du CRM (« À traiter »), clients (annuaire, import Excel ou CSV, contacts, adresses d'intervention, historique), devis sans dossier dans le même registre que ceux des consultations (étapes, relances, marge avec le coût horaire chargé et le coût des prestations, jamais sur le document), contrats d'entretien (échéance, date limite de résiliation), marché gagné → contrat.
Module CRM, lot 2 fait (ADR-059) : « Équipe » (agents sans compte avec un lien personnel envoyé par SMS ou WhatsApp, produits), rythme des contrats (passages créés chaque nuit 8 semaines à l'avance, jours fériés), chantiers (« Planifier le chantier » sur un devis accepté), « Planning » (Aujourd'hui, Semaine, panneau d'un passage, pointages corrigés), page de l'agent `/a/{jeton}` (J'arrive, Je pars, gardés hors ligne, note, produits, jamais un prix), marge réelle sur le contrat et le chantier, passages dans « À traiter ».
Module CRM, lot 3 fait (ADR-060) : « Factures » (brouillons des contrats créés chaque nuit pour la période échue, acompte, situation et solde d'un devis accepté, chantier au temps passé, facture libre ; numéro F-AAAA-NNNN donné à l'émission, mentions obligatoires vérifiées, facture émise figée, avoir pour annuler), PDF Factur-X et Word, envoi par e-mail avec copie, Chorus Pro guidé pour un client public, encaissements et relances (+7 et +21 jours), « Facturation » dans le Profil (TVA, IBAN, numérotation reprise), « Statistiques » (CA de l'année sur les factures émises, mois, sources, rentabilité), « Heures » de l'Équipe pour la paie (nuit 21 h – 6 h, export Excel), vue Mois du planning, exports Excel et comptables.
Module CRM, lot 4 fait (ADR-061) : « Stock » (les produits quittent Équipe ; produit ou matériel jamais décompté, fournisseur, rangement, seuil, besoin des 7 jours, inventaire, mouvements, stock sous zéro « à compter » sans jamais bloquer), « Commandes » (fournisseurs, « Préparer les commandes » un brouillon par fournisseur, BC-AAAA-NNNN en Word et PDF, e-mail sur un clic, réception partielle, nouveau prix proposé au coût de l'article, commande sur chantier dans sa marge), « À emporter » fait depuis le planning (liste type des contrats et chantiers avec rythme, panneau du passage, page imprimable, téléphone de l'agent : aujourd'hui et demain, « Il manque… » au passage suivant), alertes dans « À traiter ».
« Tous les DCE » fait (ADR-063) : page de l'administration `/admin/dce`, le DCE de chaque annonce ouverte par métier ; robot du soir sur PLACE et 20 sites Atexo (nettoyage au départ, un DCE par tâche, sans compte ; consultation cherchée par sa référence quand l'avis ne donne que l'accueil), file à la main pour les autres sites (page ouverte, fichier déposé, la suivante), « Tout télécharger » en un ZIP avec `liste.xlsx`, limite de place sur le serveur et « Libérer la place », hors de la sauvegarde de nuit.
DCE partagés et classement faits (ADR-064) : un DCE de « Tous les DCE » est disponible pour toutes les entreprises (« DCE disponible » sur l'annonce, copié tout seul dans les dossiers ouverts sans DCE et les nouveaux, « Fourni par Pilao », l'analyse attend un clic) ; la liste de l'admin va dans l'ordre Urgent (dossier client sans DCE), Demandé (consultée), Proposé, Avec le temps, Trop tard, et le robot aussi ; cloche de l'administration quand un client attend un DCE (des nombres, jamais le nom de l'entreprise).
DCE volumineux faits (ADR-065) : un DCE part en morceaux (2 Mo depuis l'ADR-067) avec son avancement (« Tous les DCE », étape DCE, nouvelle consultation), jusqu'à 1 Go, plans compris ; un morceau coupé est renvoyé seul ; la vérification (antivirus, 14 minutes au plus) se fait dans le worker, page fermée ou non, un refus reste affiché ; une page plus grande que l'A3 (plan) est lue par son texte, sans OCR ; table `dce_uploads`, morceaux dans `uploads/` hors sauvegarde.
DCE fichier par fichier fait (ADR-067) : dans « Tous les DCE », chaque fichier a sa ligne (taille, avancement, refus), les ZIP sont ouverts et rangés par type, on ajoute, on supprime, puis « DCE complet : mettre à disposition » le donne aux entreprises (avant : brouillon) ; « Voir les fichiers » (`/admin/dce/{id}`) rouvre un DCE ; une coupure ne perd rien, partout : l'envoi reprend seul, ou aux morceaux déjà reçus quand on redépose les mêmes fichiers (24 h) ; table `tender_dce_files`, file d'envoi `lib/upload-queue.ts`, `open_dces_job` ouvre les anciens ZIP.
Commenter l'analyse fait (ADR-068) : « Commenter » sous chaque point de l'analyse, l'IA relit le DCE pour ce point (1 crédit) et le corrige sur place, avec sa page ou « D'après votre commentaire » ; « Garder ma version » quand le DCE dit le contraire, « Annuler la correction », « Signaler un oubli », « Commenter toute l'analyse » (un bouton par lot, relance avec le commentaire) ; les commentaires sont donnés à chaque analyse suivante ; table `analysis_comments`, `app/services/analysis_comments.py`.
Commentaires repris fait (ADR-074) : une nouvelle analyse reprend tous les commentaires ; ce qui était corrigé, mis de côté ou ajouté est remis par le serveur (`app/services/comment_carry.py`, règles dans `app/domain/analysis_carry.py`), l'IA répond à chacun (`comment_answers`) et chaque commentaire dit ce qu'il est devenu ; « Noter pour plus tard » (gratuit) ; une page nouvelle du DCE ou un commentaire plus récent l'emporte, jamais l'IA seule.
« Voit les prix » et recherche du CRM faits (ADR-066, premier lot de l'assistant vocal) : une case par collaborateur (Profil, Utilisateurs) ; sans elle, ni prix, ni coût, ni marge (routes fermées, montants vidés à la sortie de l'API, fichiers de prix refusés, écrans sans case vide) ; « Rechercher » sur le tableau de bord du CRM et sur chaque liste, filtre, mots et dates gardés dans l'adresse.
Assistant, lot 2 fait côté serveur (ADR-069) : douze outils (`app/services/assistant/`) qui retrouvent, lisent, comptent, ouvrent un écran ou préparent un devis ou une facture en brouillon, selon les droits du compte ; question écrite `POST /assistant/messages` (`prompts/assistant.md`), chiffres vérifiés, rien créé sur un doute ; journal personnel effacé après 90 jours ; « Brouillon créé par l'assistant » sur la page ; module « Assistant » éteint au départ.
Assistant, la fenêtre faite (ADR-070, à l'écrit) : bulle sur chaque page, conversation à côté de la page (tout l'écran sur téléphone, réponse en note), quatre idées selon les modules et les droits, carte d'un brouillon « Relire » / « Supprimer », « Réessayer » sans rien refaire en double ; un devis en brouillon se supprime. Les tableaux suivent la largeur de la page (`@container/page`), jamais `md:` ou `lg:` dans une page de l'application. Suite : essai avec un vrai modèle.
Assistant, la voix faite (ADR-071, éteinte au départ) : micro dans la barre, question écrite puis réponse lue par une voix française, « Écouter » sous chaque réponse, « Couper la voix » ; deux appels OpenRouter autour de l'assistant écrit (`app/ai/speech.py`), le son n'est gardé nulle part ; « Essayer la voix » puis l'interrupteur dans l'administration (Réglages). Suite : `docs/10`, VOC-4.
Conversation directe faite (ADR-072) : on touche le micro une seule fois ; la page trouve la fin de la phrase (`hears` et `ending` dans `lib/voice.ts`), Pilao répond à voix haute, puis réécoute tout seul ; la croix, « Échap », « merci » ou 8 secondes sans personne terminent ; elle continue dans la note sur téléphone ; micro coupé pendant que Pilao cherche et répond, jamais d'écoute permanente.
Conversation en temps réel faite (ADR-073, éteinte au départ, à essayer avec une vraie clé) : ElevenLabs écoute et parle, Pilao répond par `POST /voice/chat/completions` (mêmes outils, droits et chiffres vérifiés, table `assistant_calls`) ; on lui coupe la parole en parlant ; l'écran relit la réponse chez Pilao ; la voix directe prend la suite si elle ne s'ouvre pas ; clé, essai et interrupteur dans l'administration ; `lib/live.ts` (logique), `components/assistant/elevenlabs.ts` (seul fichier de la bibliothèque), `app/ai/realtime.py`. Avant de l'ouvrir aux clients : Q31.
Dossier à jour et assistant qui lit tout faits (ADR-075) : une date limite reportée par une pièce du DCE ou par un commentaire change le dossier (`app/services/bid_facts.py`, sa page, l'ancienne date reprise en un clic ; une date plus proche est seulement proposée ; la date saisie à la main et celle de la plateforme ne bougent pas), le mémoire est rédigé avec les commentaires ; l'assistant lit l'analyse, les commentaires, le mémoire, les manques et le chiffrage, cherche dans les pièces du DCE avec la page, connaît annonces, coffre-fort et profil, note un commentaire.
Voix en temps réel au choix faite (ADR-076) : voix, langue, vitesse et réactivité dans l'administration (`components/admin/live-voices.tsx`, gardées quand l'essai réussit, jamais une voix clonée) ; l'écran dit « En temps réel » ou « Voix de secours », un second chemin (WebSocket) quand un réseau bloque, la raison d'un échec dans l'administration.
Assistant qui agit fait (ADR-077) : quarante outils (`app/services/assistant/`) pour faire ce que la personne demande : commenter un point et le valider, relancer l'analyse et dire ce qui a changé (`app/domain/analysis_diff.py`), créer un client (nom ou SIRET, public sans SIRET), envoyer devis, factures et commandes, actions du CRM, du planning, du stock, des dossiers et du mémoire ; un « oui » de la personne, lu par Pilao (`app/domain/consent.py`), avant ce qui part ou ne se rattrape pas ; la suite d'un travail racontée dans la conversation ; la page à côté se relit seule (`lib/written.ts`) ; fichiers ouverts page par page (`/fichier/{id}?page=`) ; « Envoyer par e-mail » sur un devis. Jamais une offre signée ou déposée.
Ce qui manque se dit sur place fait (ADR-078) : sous DC1, DC2, les listes et le planning, chaque manque se répond dans le dossier (`bids.document_answers`, `app/services/document_answers.py`), tous les documents concernés refaits aussitôt, déclaration sur l'honneur et signature jamais remplies ; dans le mémoire, on touche un passage et on dit quoi changer (`memoir_comments`, `app/services/memoir_comments.py`, `prompts/correction_memoire.md`), le reste du chapitre ne bouge pas, « Annuler la correction » ; l'assistant fait les deux (`fill_missing`, `change_memoir`).
Assistant plus rapide fait (ADR-079) : plusieurs outils en un tour, un ordre simple dit fait par Pilao sans second tour (`last`), la fiche de l'écran ouvert donnée avec la question, outils écrits en lignes (`tools.written`), début de la question identique et gardé par le fournisseur (`cache_control`), « Réponses rapides » dans l'administration (`assistant.fast`, `LLM_EFFORT_MODELS`). Rien de propre au jour, à la personne ou à l'écran dans la partie « Système » de `prompts/assistant.md`.
Importer un devis fait (ADR-080) : « Importer un devis » dans Devis et « Nouveau devis » (Excel, PDF, Word, photos d'un même devis), lu en arrière-plan (`app/services/quote_import.py`, règles et calculs dans `app/domain/quote_import.py`, `prompts/lecture_devis.md`, 1 crédit), relu à côté du fichier (en jaune ce qui n'est pas sûr), client retrouvé ou créé, numéro, date (`quotes.dated_on`) et fichier d'origine gardés ; une remise est une ligne à prix négatif ; import jamais enregistré effacé après 30 jours.
Devis donné à l'assistant fait (ADR-081) : « + » dans la barre (fichier, photo, glisser, coller), même import que l'ADR-080 ; outil `import_quote` (`app/services/assistant/quote_files.py`), l'ordre donné repris à la fin de la lecture (`talk.resume`) ; enregistré sans question seulement si tout tombe juste, un montant faux (`serious`) renvoie à la relecture, rien ne part sans « oui ».
Lecteur de fichiers fait (ADR-082) : `/fichier/{id}?page=` ouvre un PDF (PDF.js servi par Pilao, `scripts/pdfjs.mjs` ; zoom, pages, petites pages, recherche, plein écran), un Excel ou un CSV en feuilles (`app/documents/workbook.py`, `app/domain/cell_text.py`, écran `components/reader/`), un Word par son PDF, une photo ; « Voir » à côté de « Télécharger » (`lib/use-made-file.ts`) ; le « + » de l'assistant ouvre un menu (fichier, photo, prendre une photo).
Ce qu'il reste chez OpenRouter et ElevenLabs fait : carte « Ce qu'il vous reste » dans l'administration (Coûts de l'IA et Réglages ; US-6.24, `app/services/admin/balances.py`), la clé ElevenLabs a besoin du droit de lire « User ».
Assistant, suite faite (ADR-083 à ADR-087) : il change les lignes, la remise et le total d'un brouillon (`change_lines`, Pilao compte, « annule »), remplit l'étape Prix (`price_tender`, jamais un prix proposé), reçoit tous les fichiers et les range (`place_files`, `read_file`, table `assistant_files`) ; « Le point du jour » à l'ouverture (`app/domain/brief.py`, sans IA ni crédit, une conversation par jour) ; rappels à la personne seule (`remind`, carte et e-mail, tâche toutes les 5 minutes), « Retiens que… » (`remember`, jamais de lui-même, jamais un « oui »), anciennes conversations, le tout dans « Rappels et historique » (`components/assistant/kept.tsx`).
Recherche sur Internet faite (ADR-088) : l'assistant cherche ce que Pilao n'a pas (`search_web`, `app/ai/web_search.py`, `prompts/recherche_internet.md`), la question seule envoyée, les sites sous la réponse, une réponse sans site jetée ; jamais une donnée de l'entreprise ; 50 par jour et par entreprise ; modèle, interrupteur et « Essayer la recherche » dans l'administration. Modèle choisi en comparant (`LLM_MODEL_SEARCH`, `docs/11`).
Tout plus rapide fait (ADR-089) : une page lit tout en une fois (`app/db/lookup.py`, `tests/api/test_page_questions.py` compte les questions à la base) ; plusieurs travaux à la fois (`app/workers/run.py`, files `default`, `background`, `dce`) ; questions d'un même travail posées ensemble (`llm.together`) ; ce qui est chargé au démarrage mis à part (`app/core/warm.py`) ; JSON compressé (`app/core/compress.py`) ; lecture partagée entre les parties d'une page (`lib/api.ts`) ; « Je cherche sur Internet… » (`talk.doing`).
Devis et factures à l'image de l'entreprise faits (ADR-090) : « Réglages » du CRM (et onglet « Devis et factures » du Profil) : trois modèles vus avec ses données (`app/exports/commercial_docx.py`, commun aux devis, factures, avoirs et commandes), préfixe et premier numéro par sorte, contrats compris (`app/domain/numbering.py`, `app/services/numbers.py`), valeurs de départ d'un devis, acompte ; images des modèles refaites par `python -m app.cli template-pictures ../web/public/modeles`.
Envoi des e-mails fait (ADR-091) : le serveur SMTP réglé et essayé dans l'administration (passe avant celui du serveur, `app/services/admin/smtp.py`) ; la boîte de chaque entreprise (`app/services/mailbox.py`, serveur trouvé d'après l'adresse) pour ses devis, factures, relances et commandes, jamais de repli en silence ; tout envoi d'un document passe par `mailbox.post` ; vrai petit serveur pour les tests et le parcours (`tests/smtp_server.py`).
En attente : **Phase 0 — test des modèles d'IA** (clé OpenRouter, 3 vrais DCE + mémoires techniques + plan type envoyés par Abdraouf, à placer dans `samples/` — dossier **non versionné**, ajouté au `.gitignore`).

## 7. Commandes (à compléter quand le repo sera initialisé)

```bash
docker compose -f infra/docker-compose.yml up -d   # postgres+pgvector, redis, minio
cp .env.example apps/api/.env                       # contient ENVIRONMENT=local (sinon règles de production)
cd apps/api && uv sync && uv run alembic upgrade head && uv run fastapi dev app/main.py
cd apps/api && uv run python -m app.workers.run default,dce,dce-library,background  # un ouvrier pour tout (un mot par ouvrier, ADR-089) : indexation, lecture IA, DCE, rédaction, exports, veille
cd apps/api && uv run rq cron app/workers/cron.py -u $REDIS_URL  # tâches planifiées (alertes, veille, travaux bloqués remboursés)
cd apps/api && uv run python -m app.cli load-tenders annonces.json  # charger des annonces au format normalisé
cd apps/api && uv run python -m app.cli import-tenders --source ted [--since 2026-10-01] [--essai]  # importer TED / BOAMP maintenant
cd apps/api && uv run python -m app.cli eval-models --models a,b,c  # phase 0 : comparer des modèles (docs/11, base *_eval)
cd apps/api && uv run python -m app.cli compare-search --models a,b,c  # recherche sur Internet : le meilleur modèle pour son prix (payant, docs/11)
cd apps/api && uv run python -m app.cli feedback-report --days 30 --csv retours.csv  # avis des testeurs et temps gagné
cd apps/api && uv run python -m app.cli admin-access vous@exemple.fr --name "Nom"  # accès super admin (lien d'activation ; --disable ferme), ADR-040
cd apps/api && uv run python -m app.cli receive-dce-mail message.eml  # lire un e-mail comme la boîte des DCE (« - » : entrée standard), ADR-055
sudo apt-get install tesseract-ocr tesseract-ocr-fra libreoffice-writer-nogui fonts-liberation  # OCR et export PDF (worker)
cd apps/web && pnpm install && pnpm dev               # NEXT_PUBLIC_API_URL=http://localhost:8000 par défaut
cd apps/web && pnpm test                             # tests unitaires du front ; parcours navigateur : apps/web/e2e/README.md
cd apps/api && uv run pytest
# Déploiement du pilote (app.pilao.pro) : pousser sur la branche par défaut, CI verte → workflow Deploy (docs/14, ADR-033)
```

## 8. Comment travailler avec moi (Claude Code)

- Avant de coder une fonctionnalité, relis la user story correspondante dans `docs/04-specifications-fonctionnelles.md` et ses critères d'acceptation.
- Propose un plan court, puis code par petites étapes testées.
- Si une information de `docs/07-integrations-api.md` est marquée **« à vérifier »**, vérifie-la d'abord (appel réel ou doc officielle) et mets le document à jour.
- Toute décision structurante → une entrée dans `docs/12-decisions.md`.
- Toute question sans réponse → `docs/13-questions-ouvertes.md`.
