# 12 — Journal des décisions (ADR)

Format : numéro, date, décision, raison, statut. Ajouter une entrée pour chaque choix structurant.

## ADR-001 — Stack technique
- **Date** : 2026-11-04
- **Décision** : Next.js (front) + FastAPI Python (back et worker) + PostgreSQL/pgvector + Redis + stockage S3 en UE.
- **Raison** : Python est le meilleur écosystème pour le traitement de documents (PDF, OCR, DOCX) et l'IA ; pgvector évite une base vectorielle séparée.
- **Statut** : proposé, à confirmer par le développeur.

## ADR-002 — Cible : entreprises qui répondent, nettoyage d'abord
- **Date** : 2026-11-04
- **Décision** : on vend aux entreprises candidates (pas aux acheteurs). Marché visé : BTP ; premier segment : nettoyage.
- **Raison** : besoin exprimé par Abdraouf, premier utilisateur test dans le nettoyage.
- **Statut** : validé.

## ADR-003 — Accès aux modèles d'IA
- **Date** : 2026-11-04
- **Décision** : OpenRouter pendant les tests via une couche d'abstraction (LiteLLM) ; en production, accès direct ou région UE avec engagement de non-entraînement.
- **Raison** : comparer facilement les modèles, puis maîtriser la confidentialité et les coûts.
- **Statut** : validé pour la phase 0.

## ADR-004 — Pas de téléchargement automatique des DCE en V1
- **Date** : 2026-11-04
- **Décision** : l'utilisateur ouvre le lien du DCE et dépose les fichiers.
- **Raison** : les profils acheteurs n'ont pas d'API publique et demandent souvent un compte ; l'automatisation est longue et fragile.
- **Statut** : **remplacée par l'ADR-045** (2026-11-13) : un essai sur les vraies plateformes a montré que PLACE et les plateformes Atexo permettent un retrait sans compte ni captcha.

## ADR-005 — Choix des modèles par tâche
- **Date** : à remplir après la phase 0.
- **Décision** : …
- **Raison** : résultats de l'évaluation (`docs/11-tests-evaluation.md`).
- **Statut** : en attente.

## ADR-006 — Attestations par coffre-fort, sans API
- **Date** : 2026-11-04
- **Décision** : dépôt manuel des attestations, lecture IA des dates, alertes.
- **Raison** : l'API Entreprise est réservée aux acteurs publics ; pas d'API URSSAF ni assurance ouverte aux entreprises.
- **Statut** : validé.

## ADR-007 — Isolation multi-tenant appliquée dans l'ORM
- **Date** : 2026-11-04
- **Décision** : toute table avec `org_id` hérite de `OrgScoped` ou `OptionalOrgScoped`. `scope_session(session, org_id)` ajoute automatiquement le filtre `org_id` à tous les SELECT/UPDATE/DELETE de ces modèles (et limite `organizations` à la seule org de la session), retire de l'identity map les lignes d'autres orgs déjà chargées, et refuse (`TenancyViolation`) toute écriture pour une autre org : insertion, modification ou suppression d'objet, et instructions `insert()`/`update()` qui affectent un autre `org_id`. Une session sans `scope_session` est réservée à l'authentification, aux jobs de plateforme et au back-office.
- **Raison** : le filtre ne dépend plus de la vigilance de chaque développeur. Défense en profondeur : Row Level Security PostgreSQL à ajouter avant l'ouverture aux clients (voir `docs/09-securite-rgpd.md`).
- **Statut** : validé.

## ADR-008 — Migrations : pgvector ajouté avec la base documentaire
- **Date** : 2026-11-04
- **Décision** : l'extension `vector` et la dimension des embeddings sont créées dans la migration du ticket P1-07, après le choix du modèle (phase 0). `citext` est créée dès la migration 0001.
- **Statut** : validé.

## ADR-009 — Authentification par sessions serveur
- **Date** : 2026-11-04
- **Décision** : mot de passe haché Argon2id ; session opaque stockée côté serveur (table `user_sessions`, seul le SHA-256 du jeton est en base), envoyée en cookie `httpOnly` + `SameSite=Lax` (+ `Secure` en production). Révocable (déconnexion, futur « déconnecter tous les appareils »). Protection CSRF par contrôle de l'en-tête `Origin`/`Referer` sur les requêtes non sûres. Limitation des tentatives de connexion par e-mail et par IP (table `login_attempts`, 5 échecs / 15 min par e-mail). Vérification d'e-mail obligatoire avant la première connexion ; jetons à usage unique, hachés, expirables (`auth_tokens`).
- **Raison** : sessions révocables et simples à auditer, sans dépendance à Redis pour l'authentification ; compatible avec une montée en charge horizontale (état en base).
- **À faire plus tard** : réinitialisation de mot de passe, lien magique (même table `auth_tokens`), invitation de collaborateurs, fournisseur d'e-mail réel (aujourd'hui `ConsoleMailer` qui journalise). Derrière un proxy, lancer uvicorn avec `--proxy-headers`.
- **Statut** : validé.

## ADR-010 — Profil d'entreprise : règles de saisie et de complétude
- **Date** : 2026-11-04
- **Décision** : montants en centimes, départements normalisés (`2A`, `974`…), CPV sur 8 chiffres (le chiffre de contrôle `-3` est toléré et retiré). Un mot-clé ne peut pas être à la fois inclus et exclu. Un seul `company_profiles` par organisation, créé à la première lecture. Tous les membres d'une organisation peuvent modifier le profil et les moyens (pas de restriction par rôle en V1). Complétude = 9 critères pondérés (`app/domain/completeness.py`) recalculée à chaque écriture ; la liste de ce qui manque est renvoyée à l'écran (US-1.3 CA3).
- **Import Excel des références** : `.xlsx` uniquement, 5 Mo et 500 lignes maximum, lecture sans évaluation de formules. Les lignes valides sont importées, les autres sont listées avec leur numéro de ligne ; `dry_run` valide sans enregistrer ; les colonnes non reconnues sont signalées au lieu d'être ignorées en silence.
- **Reporté** : le recalcul des scores après modification des paramètres (US-1.2 CA4) attend le moteur de scoring (P3-03) ; la colonne `embedding` des références arrive avec P1-07 (dimension à fixer après la phase 0) ; l'upload des photos arrive avec P1-06 (les `photo_file_ids` sont déjà validés contre l'organisation).
- **Statut** : validé.

## ADR-011 — Dépôt de fichiers : contrôles et stockage
- **Date** : 2026-11-04
- **Décision** : les fichiers passent par l'API (`POST /files`), jamais servis directement : téléchargement par URL signée S3 (5 min, `Content-Disposition: attachment`). Clé de stockage `{org_id}/{uuid}` (aucun nom fourni par l'utilisateur). Le type est détecté **sur le contenu** (PDF, DOCX, XLSX, ZIP, PNG, JPEG) ; l'extension et le type MIME du client sont ignorés. Limites : 50 Mo par fichier, 5 Go par organisation (configurables). Antivirus ClamAV (protocole `INSTREAM`) avant tout stockage ; **refus par défaut** si le scanner est injoignable, et démarrage impossible en production sans `CLAMAV_HOST`. Un fichier infecté n'est jamais stocké ; la tentative est journalisée (`upload_blocked`). Si la base échoue après l'envoi S3, l'objet est supprimé ; si la suppression S3 échoue après la suppression en base, l'orphelin est journalisé pour un job de nettoyage.
- **Limites connues** : la limite de taille est contrôlée sur `Content-Length` puis sur les octets réellement reçus (les envois en « chunked » sont donc bornés aussi) ; le quota est revérifié sous verrou de la ligne `organizations` juste avant l'enregistrement (envois simultanés). Les ZIP ne sont pas ouverts à l'envoi : la décompression sûre (taille, profondeur, nombre de fichiers, ZIP imbriqués) est faite dans `process_dce` (P1-09). Le job de nettoyage des objets orphelins reste à écrire. Chiffrement côté serveur AES256 activé en production.
- **Statut** : validé.

## ADR-012 — Base documentaire : extraction, découpage, embeddings
- **Date** : 2026-11-04
- **Décision** : PDF lus avec `pdfplumber` (licence MIT ; PyMuPDF écarté car AGPL pour un SaaS), DOCX avec `python-docx` (tableaux inclus). Découpage par titres puis blocs de ~650 tokens (max 800) avec chevauchement de 12 % dans une même section ; chaque passage garde pages et titre. Les PDF « scan » sans texte sont refusés avec un message clair : l'OCR arrive avec P1-09, puis réindexation. Indexation en tâche de fond (RQ/Redis, 2 relances), idempotente (les passages sont remplacés) ; statut visible `pending / processing / ready / error` ; erreurs permanentes affichées à l'utilisateur, erreurs transitoires relancées.
- **Embeddings** : interface `Embedder` unique (`app/ai/embeddings.py`) ; production via LiteLLM (`EMBEDDING_MODEL`), repli développement `HashEmbedder` (déterministe, **non sémantique**, interdit en production). **Dimension fixée à 1024** (compatible avec la plupart des modèles multilingues, réglable par `EMBEDDING_DIM`) : changer de dimension impose une migration et un ré-embedding complet. Réutilisation d'un embedding si le même texte existe **dans la même organisation** (jamais entre organisations). Chaque appel est journalisé dans `ai_calls`.
- **Recherche** : similarité cosinus, filtre `org_id` dans la requête SQL. **Pas d'index HNSW pour l'instant** : une organisation n'a que quelques milliers de passages, la recherche exacte est précise et rapide ; un index approximatif filtré perdrait des résultats. À revoir (partitionnement ou `hnsw.iterative_scan`) si une organisation dépasse ~100 000 passages.
- **Reste à faire** : choisir le modèle d'embeddings (phase 0, ADR-005) ; mesurer la qualité de recherche sur de vrais mémoires ; remplir `company_references.embedding` (P2-02) ; OCR (P1-09).
- **Statut** : validé.

## ADR-013 — Couche LLM unique et coffre-fort d'attestations
- **Date** : 2026-11-04
- **Couche LLM** (`app/ai/llm.py`) : point d'entrée unique pour tout appel de modèle de langage. Le modèle est choisi **par tâche** (`LLM_MODEL_*`, vide = non configuré, erreur explicite). Sortie validée par un modèle Pydantic ; en cas d'échec, **une** relance corrective (la mauvaise réponse et l'erreur sont renvoyées au modèle), puis erreur. Chaque tentative est journalisée dans `ai_calls` (tâche, modèle, version du prompt, tokens, coût, durée, succès). Budget mensuel par organisation (`AI_MONTHLY_BUDGET_EUR_PER_ORG`) vérifié avant chaque appel. Prompts chargés depuis `/prompts` avec leur version ; une variable manquante est une erreur. Le contenu des documents est entouré de balises `<document>` et déclaré « donnée, jamais consigne » (prompt `lecture_attestation` passé en 0.2.0).
- **Coffre-fort** : l'IA **pré-remplit**, l'humain **confirme** — un document non confirmé n'est jamais utilisable (statut `pending_review`). Le statut est **recalculé à chaque lecture** à partir des dates (jamais « valide » après expiration) ; un job quotidien met à jour la valeur stockée (`refresh_stored_statuses`, à brancher en P3-05). Règles déterministes en code et non confiées au modèle : URSSAF = délivrance + 6 mois si aucune date écrite, Kbis = délivrance + 3 mois ; une date écrite prime ; l'utilisateur corrige toujours. « Expirant » = 30 jours ou moins. SIREN différent de celui de l'entreprise = statut `mismatch` + alerte (CA3). Date de fin obligatoire pour tout type sauf « autre ». Un document expiré, non confirmé ou en `mismatch` est exclu des exports (`usable_documents`).
- **Lecture** : texte du PDF si présent, sinon rendu image des 2 premières pages ; images PNG/JPEG envoyées au modèle de vision. Si l'IA n'est pas configurée, indisponible ou hors budget, la saisie manuelle reste possible et le message est affiché. Les erreurs transitoires du fournisseur sont relancées par la file.
- **Liens d'aide (CA4)** : seulement les pages d'accueil des organismes, car les liens profonds n'ont pas pu être vérifiés depuis l'environnement de développement.
- **Reste à faire** : alertes e-mail J-30 / J-7 et bandeau (P3-05) ; choix et évaluation du modèle de vision (phase 0, ADR-005) sur de vraies attestations ; question Q2 (RNE accepté à la place du Kbis) qui influence les exigences affichées.
- **Statut** : validé.

## ADR-014 — Dépôt du DCE : versions, décompression sûre, typage
- **Date** : 2026-11-04
- **Décision** : chaque dépôt (ZIP et/ou documents, 50 fichiers max, 250 Mo par fichier pour ce point d'entrée seulement) crée une **version** (`dce_versions`) traitée en tâche de fond (`process_dce`). Un seul dépôt en traitement à la fois par dossier. Les fichiers déposés sont conservés tels quels ; chaque pièce extraite devient un fichier à part (`dce_files`) qui repasse par les contrôles d'envoi (type réel, antivirus, quota) — une pièce refusée (format, virus) est **signalée** dans la version (`skipped`) sans faire échouer le dépôt.
- **Décompression** (`app/documents/archive.py`) : ZIP imbriqués jusqu'à 3 niveaux ; tailles mesurées sur les octets réellement décompressés ; refus des taux de compression anormaux (ZIP bombe), de plus de 2 000 fichiers ou de 1 Go décompressé ; fichiers protégés par mot de passe signalés ; noms « Windows » (cp850) reconstitués ; chemins neutralisés (`..`, chemins absolus) ; fichiers parasites ignorés (`__MACOSX`, `Thumbs.db`, fichiers de verrouillage Office). Rien n'est écrit sur disque sous un nom venant de l'archive.
- **Typage** : déterministe, d'abord par le nom (RC, CCAP, CCTP, AE/ATTRI1, BPU, DPGF, DQE, annexe), puis par le contenu de la première page (livraison 2) ; l'utilisateur corrige (`PATCH /dce-files/{id}`), sa correction est marquée `user`.
- **Différences entre versions (CA4)** : comparaison par chemin relatif et empreinte SHA-256 : fichiers ajoutés, supprimés, modifiés, avec une phrase de synthèse. Un fichier seulement déplacé ou renommé n'est pas compté comme modifié. La comparaison du **contenu** (quelles exigences ont changé) viendra avec l'analyse (P1-10).
- **Choix** : un même contenu présent sous deux noms est gardé deux fois (on ne retire jamais en silence un fichier déposé).
- **Texte page par page (CA3)** : chaque pièce est découpée en pages (`dce_pages`) pour que toute information extraite cite « fichier + page ». PDF : couche texte ; une page de moins de 40 caractères passe à l'**OCR Tesseract (français)** à 200 dpi, 200 pages OCR maximum par pièce. DOCX : un seul bloc, marqué « non paginé ». XLSX : une « page » par feuille (BPU, DPGF, DQE). Images : OCR. Sans moteur OCR, la pièce est marquée `ocr_unavailable` et la version reste exploitable. Le typage par **contenu** ne regarde que le début de la première page (un CCTP cite souvent le RC plus loin).
- **Performances mesurées (4 cœurs)** : 300 pages avec couche texte ≈ 14 s ; page scannée ≈ 1,4 s. Un DCE de 300 pages surtout textuel tient l'objectif de 5 min (CA8) ; un DCE entièrement scanné en demande ≈ 7 : à paralléliser (une page par cœur) si cela se présente.
- **Déploiement** : Tesseract et la langue `fra` doivent être installés sur les machines du worker (`apt-get install tesseract-ocr tesseract-ocr-fra`) ; la CI les installe.
- **Statut** : validé.

## ADR-015 — Analyse du DCE : découpage, sources vérifiées, déclenchement
- **Date** : 2026-11-04
- **Déclenchement** : l'analyse démarre automatiquement quand une version du DCE est prête ; elle peut être relancée (`POST /bids/{id}/analysis`, une seule à la fois). Sans modèle configuré, hors budget ou en cas de réponse inexploitable, l'analyse passe en erreur avec un message clair ; le DCE reste utilisable. Les pannes du fournisseur sont relancées par la file.
- **Découpage** : si le texte tient dans `DCE_ANALYSIS_MAX_CHARS` (300 000 caractères ≈ 80 000 tokens), un seul appel. Sinon : un appel pour RC, CCAP, AE, annexes (dans cet ordre, la dernière pièce tronquée avec avertissement), puis un appel par tranche du CCTP limité aux exigences (8 appels maximum). Les exigences sont fusionnées et renumérotées `CCTP-1…n` sans trou. BPU / DPGF / DQE ne sont pas envoyés (chiffrage hors V1).
- **Sources (CLAUDE.md §5.2)** : une source n'est acceptée que si elle désigne un fichier réellement fourni et une page **effectivement transmise au modèle** dans cette analyse (le nom de base est accepté s'il est sans ambiguïté). Sinon l'élément est écarté (ou le champ vidé) et un avertissement l'explique. Le plan imposé et le nombre de pages ne sont jamais conservés sans source (ils pilotent le mémoire). Chaque source stockée porte `dce_file_id` pour ouvrir la page citée.
- **Robustesse** : modèles Pydantic tolérants sur la forme (pourcentages en texte, catégorie inconnue → `other`, élément mal formé écarté seul) ; une réponse non JSON déclenche une relance corrective puis une erreur. Le texte des documents ne peut pas fermer sa balise `<document>` (injection).
- **Horodatage** : `created_at` est désormais posé par l'application à l'insertion (en plus du défaut base) : `now()` de Postgres est figé pour toute une transaction, ce qui rendait ambigu l'ordre « le plus récent ».
- **Pièces demandées / coffre-fort (CA5)** : chaque pièce citée par le RC est rattachée à un type du coffre-fort (indication du modèle si valide, sinon reconnaissance du nom : URSSAF, Kbis, fiscal, RC pro, décennale, CIBTP, qualification) et reçoit un statut **recalculé à chaque lecture** : disponible, expire avant la date limite, expirée, non confirmée, SIREN différent, manquante, ou « à préparer » (DC1, mémoire…). Kbis et attestation RNE sont acceptés l'un pour l'autre avec une mention (question Q2).
- **Go / No-Go (US-3.3)** : règles déterministes, **sans IA** : métier (mots-clés du profil et des métiers, mot-clé exclu = bloquant), montant estimé vs fourchette, délai restant (dépassé = 0), visite obligatoire passée, pièces manquantes, points de vigilance bloquants. Score sur 100, verdict « go / à étudier / no-go » (un facteur bloquant empêche « go »), chaque facteur expliqué ; un facteur non vérifiable est dit « non évalué » plutôt que deviné. Recalculé à la lecture ; le score au moment de l'analyse est conservé. Toujours présenté comme indicatif.
- **Pré-remplissage** : acheteur et date limite du dossier remplis s'ils sont vides ; une saisie de l'utilisateur n'est jamais écrasée, une différence de date limite est signalée. Une date sans heure vaut fin de journée (heure de Paris).
- **À évaluer en phase 0** : qualité de l'extraction sur les 3 vrais DCE (critères, plan imposé, exigences), coût et durée par DCE (`docs/11-tests-evaluation.md`).
- **Statut** : validé.

## ADR-016 — Revue de P1-09 / P1-10 : relances, antivirus, date limite
- **Date** : 2026-11-04
- **Relance en attente** : après une panne passagère (antivirus, IA), la version du DCE ou l'analyse reste « en traitement » avec un message, au lieu de passer en erreur, tant que la file doit la relancer. Un nouveau dépôt ou une nouvelle analyse est refusé pendant ce temps, sauf si le traitement ne donne plus signe de vie depuis plus de deux fois sa durée maximale (worker arrêté). Cela évite qu'une ancienne version relancée passe devant la nouvelle.
- **Antivirus et gros fichiers** : ClamAV refuse par défaut les flux de plus de 100 Mo (`StreamMaxLength`). Ce refus est désormais une erreur claire « trop volumineux pour l'analyse antivirus » (413), et non plus « antivirus indisponible ». **À configurer** pour accepter les DCE jusqu'à 250 Mo : `StreamMaxLength 260M` dans `clamd.conf` (local et production).
- **Date limite de l'avis Go / No-Go** : celle du dossier prime (pré-remplie depuis le DCE, puis éventuellement corrigée par l'utilisateur, par exemple après un avis rectificatif) ; la date lue dans le DCE ne sert que si le dossier n'en a pas.
- **Autres corrections** : l'attestation valable le plus longtemps est retenue quand plusieurs du même type existent ; détails de visite et contraintes de format sans source vérifiable écartés ; un lot mal formé n'invalide plus l'analyse ; aucun appel vide quand le DCE n'est qu'un CCTP trop long ; une pièce qui ne tient pas du tout est nommée dans les avertissements ; un fichier identique déposé deux fois sous le même chemin est signalé comme doublon, un fichier différent est gardé sous un chemin distinct ; mémoire bornée sur les longs PDF.
- **Statut** : validé.

## ADR-017 — Front : appels directs à l'API, URL en français, rechargement à la connexion
- **Date** : 2026-11-04
- **Appels** : le navigateur appelle l'API directement (`NEXT_PUBLIC_API_URL`), avec le cookie de session `httpOnly` + `SameSite=Lax` et l'origine autorisée par CORS. Pas de proxy par Next.js : les dépôts de DCE vont jusqu'à 250 Mo. **En production, l'API doit être sur le même site** que l'application (ex. `app.pilao.fr` et `api.pilao.fr`), sinon le cookie n'est pas envoyé.
- **Pages** : client components (données dynamiques par utilisateur) ; rafraîchissement automatique toutes les 3 s tant qu'un traitement de fond est en cours (lecture IA, indexation, DCE, analyse). URL en français : `/inscription`, `/connexion`, `/verifier-email`, `/dossiers`, `/dossiers/[id]`, `/profil`, `/coffre-fort`, `/documents`.
- **Cache Components (Next.js 16)** : les routes masquées restent montées (`<Activity>`). La connexion et la déconnexion font donc un **rechargement complet** : sinon la mise en page gardait l'état « non connecté » (ou des données de la session précédente). Le cadre de l'application lit l'URL et se trouve sous `<Suspense>`.
- **Accessibilité / langue** : sélecteur de fichier maison en français (le bouton natif suit la langue du navigateur), champs étiquetés, fenêtre de source fermable par Échap, messages d'erreur de validation traduits.
- **Vérification** : tests unitaires (vitest, CI) sur la logique (montants, dates à l'heure de Paris, messages) ; parcours de bout en bout dans Chromium contre la vraie pile (`apps/web/e2e/`), à lancer en local.
- **Statut** : validé.

## ADR-018 — Mémoire : plan, exigences par chapitre, références
- **Date** : 2026-11-04
- **Plan (US-4.1)** : règles déterministes (`app/domain/memoir_plan.py`). Plan imposé par le RC repris **mot pour mot et dans l'ordre** ; sinon titres de premier niveau du dernier « mémoire modèle » indexé, ordonnés selon les sous-critères de notation du RC (chapitres sans critère à la fin, dans leur ordre) ; sinon plan type du nettoyage. Chaque chapitre est rattaché au sous-critère dont il partage le plus de mots (prix exclu). Le plan est modifiable (titres, ordre, ajout, suppression, exigences, nombre de mots) tant que la rédaction n'a pas commencé ; les exigences rattachées à aucun chapitre sont signalées. Chaque préparation est une nouvelle version du mémoire. Les chapitres sont le plan : pas de colonne `outline` séparée.
- **Exigences → chapitres** : par catégorie de l'exigence (personnel, matériel, fréquence, qualité, sécurité, environnement…) retrouvée dans le titre du chapitre, puis par mots communs ; à défaut, chapitre « méthodologie » ou premier chapitre. Une exigence n'est jamais perdue.
- **Budget de mots (US-4.2 CA5)** : pages maximum du RC (12 par défaut) × 500 mots × 90 %, réparti selon le poids des sous-critères (un chapitre sans critère pèse la moitié d'un chapitre moyen), arrondi à 50, 150 minimum.
- **Références (US-4.2 CA4)** : uniquement celles de l'entreprise. Score = proximité de contenu (embeddings, recalculés seulement si la référence change) 60 %, montant comparable 20 %, client public 10 %, moins de 5 ans 10 % ; 5 proposées avec leurs raisons, sélection automatique de celles au-dessus de 0,25 (au moins 3 si l'entreprise en a 3, au plus 5), modifiable. Sans IA disponible, choix sur les autres critères avec un avertissement.
- **Statut** : validé.

## ADR-019 — Rédaction par chapitre et matrice de conformité
- **Date** : 2026-11-04
- **Rédaction (US-4.2)** : un job RQ par chapitre, donc plusieurs workers rédigent un mémoire en parallèle (CA1). Le statut du mémoire est recalculé sous verrou de ligne (`SELECT … FOR UPDATE`) à la fin de chaque chapitre : « prêt » quand plus aucun n'est en cours, et la matrice de conformité démarre seule si tous sont rédigés. Un chapitre en erreur ne bloque pas les autres ; il se relance seul. Panne du fournisseur d'IA : le chapitre reste « en cours » pour la relance RQ (2 relances). Un chapitre bloqué par un worker tué se relance après 4 × la durée maximale d'un job.
- **Garde-fous déterministes** (`app/domain/memoir_checks.py`), quoi que le modèle écrive : titre forcé au titre du plan (le plan imposé prime) ; exigences « traitées » limitées à celles du chapitre ; sources limitées aux extraits réellement fournis au modèle (un identifiant inconnu est supprimé, jamais affiché) ; `[À COMPLÉTER]`, engagements et longueur signalés ; tout nombre absent des données fournies est signalé. Ces données comprennent les extraits, le profil, les références, les exigences et la consigne de l'utilisateur, mais pas les identifiants techniques des balises (un uuid peut commencer par « 37 »). Le modèle ne voit que les données de l'entreprise (profil, références cochées, base documentaire filtrée par `org_id` dans le SQL).
- **Matrice (US-4.3)** : « couverte » exige une citation **mot pour mot** du mémoire (casse et espaces ignorés), retrouvée par le code. Sans citation, ou avec une citation introuvable, le statut devient « partielle, à vérifier ». Le chapitre cité est corrigé s'il ne contient pas la citation. Une exigence oubliée par le modèle prend le statut déclaré par son chapitre (partielle, jamais couverte) ou « absente ». Si le modèle échoue, toute la matrice repose sur ces déclarations, avec un avertissement. Affichage : absentes, puis partielles, puis couvertes (CA2).
- **« Compléter ce point »** : régénère le chapitre cité, sinon celui du plan, sinon un chapitre choisi. L'exigence est ajoutée au chapitre, avec une consigne qui la cite. La régénération envoie au modèle la version précédente et la consigne libre de l'utilisateur (US-4.4 CA2).
- **Pages (US-4.2 CA5)** : estimation à 500 mots par page sur le texte rédigé, avec un avertissement au-delà du maximum du RC.
- **Affichage du Markdown** : petit analyseur maison (titres, paragraphes, listes, tableaux, gras, italique) rendu en éléments React. Aucune chaîne HTML n'est injectée, quoi que le modèle écrive, aucune dépendance n'est ajoutée, et les `[À COMPLÉTER]` sont surlignés.
- **Statut** : validé.

## ADR-020 — Édition d'un chapitre, passages à vérifier, historique
- **Date** : 2026-11-05
- **Éditeur (US-4.4 CA1)** : le texte reste en Markdown, édité dans une zone de texte. Une barre de mise en forme (gras, italique, sous-titre, listes, tableau, « [À COMPLÉTER] ») est placée au-dessus, avec un aperçu à côté. Le titre du chapitre n'est pas modifiable : il vient du plan, et le plan imposé par le RC prime. Ce choix n'ajoute aucune dépendance et garde un format unique pour la page, la matrice et l'export. Un éditeur visuel reste possible plus tard (question Q13).
- **Versions (CA4)** : chaque texte qu'un chapitre reçoit (rédigé ou régénéré par Pilao, modifié ou restauré par l'utilisateur) devient une version numérotée (`memoir_section_revisions`), relisible et restaurable. Une modification indique la version dont elle part : si le chapitre a changé entre-temps (régénération, collègue), elle est refusée (`edit_conflict`) au lieu d'écraser le texte plus récent. Les versions du mémoire (une par préparation du plan) sont listées et consultables.
- **Passages à vérifier (CA3)** : chaque alerte porte le passage à surligner (`term`). En plus des chiffres, les noms propres sont signalés : mots en majuscule hors début de phrase, de puce ou de cellule, absents des données fournies au modèle, sauf mots administratifs courants et sigles du secteur. Après une modification, les mots de l'utilisateur ne sont pas « inventés » : seuls les `[À COMPLÉTER]`, les engagements et la longueur sont recalculés, et un chiffre ou un nom inventé par le modèle reste signalé tant qu'il est dans le texte.
- **Matrice** : une modification ou une restauration la marque « à relancer » (`stale`) sans la supprimer. Une vérification pendant laquelle un chapitre change se termine aussi en `stale`.
- **Statut** : validé.

## ADR-021 — Documents pré-remplis (DC1, DC2, moyens, références, planning)
- **Date** : 2026-11-05
- **Principe (US-4.5)** : des fonctions pures construisent chaque document Word à partir d'un instantané du profil de l'entreprise et du DCE analysé. Chaque donnée du DCE garde sa source (« source : DCE/RC.pdf p. 1 »), et ce qui manque est écrit « [À COMPLÉTER : …] » puis listé. Les cases qui engagent l'entreprise (candidat seul ou groupement, redressement judiciaire, déclaration sur l'honneur, sous-traitance) restent vides : Pilao n'atteste jamais à sa place. Le DC1 et le DC2 suivent les rubriques des formulaires de la DAJ (vérification : question Q12) ; les mêmes données servent au DUME en ligne, qui n'a donc pas de document séparé.
- **Identité de l'entreprise** : une fiche du profil (adresse, téléphone, e-mail de contact, signataire et sa qualité, logo PNG/JPEG, couleur) est saisie une fois. Le numéro de TVA est calculé depuis le SIREN (clé = (12 + 3 × (SIREN mod 97)) mod 97), jamais demandé ni deviné.
- **Génération** : synchrone (quelques millisecondes avec python-docx). Les fichiers sont stockés comme les autres (quota de l'organisation), et les 3 derniers de chaque type sont gardés par dossier. Liste des références : celles retenues pour le mémoire, sinon toutes, des plus récentes aux plus anciennes. Trame de planning : seules les dates connues du DCE sont remplies ; l'étape de reprise du personnel (annexe 7 de la convention collective de la propreté) n'apparaît que pour les métiers du nettoyage.
- **Statut** : validé.

## ADR-022 — Export Word, PDF et dossier ZIP
- **Date** : 2026-11-05
- **Word (US-4.6 CA1)** : A4 ; Arial, rendu par LibreOffice avec Liberation Sans aux mêmes dimensions ; titres à la couleur de l'entreprise ; logo dans l'en-tête et sur la page de garde ; « Page X / Y » en pied de page ; chaque chapitre sur une nouvelle page ; « [À COMPLÉTER] » surlignés en jaune ; tableau de correspondance exigence → chapitre en fin de document. Le statut des exigences n'y figure pas, car ce document est destiné à l'acheteur.
- **Sommaire automatique** : une ligne par chapitre avec un champ PAGEREF vers un signet sur le titre. Word met ces champs à jour à l'ouverture, car le fichier le lui demande (`updateFields`), et LibreOffice les calcule pendant la mise en page du PDF. Un vrai champ TOC a été essayé d'abord : LibreOffice le transforme en index figé et imprime les numéros mis en cache. Un test convertit un mémoire avec le vrai LibreOffice et vérifie que le sommaire donne la page où commence réellement chaque chapitre.
- **PDF (CA2)** : LibreOffice headless dans le worker, avec un profil temporaire par conversion (deux conversions ne se bloquent pas). Un échec ou une absence de LibreOffice est définitif : l'utilisateur garde le Word. LibreOffice est installé dans la CI.
- **ZIP (CA3)** : mémoire Word et PDF, les six pièces administratives générées au moment de l'export, les attestations utilisables du coffre-fort (confirmées et à jour) et un LISEZ-MOI qui rappelle que le dossier est un brouillon et liste ce qui reste à faire ainsi que les attestations écartées.
- **Avertissements (CA4)** : avant l'export, l'API calcule les points ouverts : `[À COMPLÉTER]` par chapitre, exigences absentes de la matrice, matrice absente, en cours ou dépassée, chapitres non rédigés, pages en trop. Elle refuse l'export (`export_needs_confirmation`) tant que l'utilisateur ne les a pas acceptés, et les avertissements acceptés sont gardés avec le fichier. Les exports sont construits par le worker, et la page suit leur état.
- **Statut** : validé.

## ADR-023 — Veille : format d'import commun, pré-filtre, score, actions
- **Date** : 2026-11-05
- **Annonces globales** : `tenders` n'a pas d'`org_id`, car ce sont des données publiques partagées (exception déjà prévue au modèle de données). Tout ce qui concerne une entreprise est dans `tender_matches`, rattaché à son `org_id`.
- **Format commun** : chaque source (BOAMP, TED) sera convertie au même format (`TenderIn`). L'import (`ingest`) ne dépend donc pas de la source.
  - Déduplication par `(source, source_id)` ; une annonce republiée est mise à jour.
  - Un rectificatif met à jour l'annonce qu'il modifie, garde la trace de ce qui a changé et prévient par e-mail les entreprises qui la suivent, une seule fois. Il reporte aussi la nouvelle date limite sur leur dossier, sauf si l'utilisateur avait mis sa propre date.
  - Les avis d'attribution sont stockés pour la V2 et n'entrent jamais dans la veille.
  - Le même marché reçu de l'autre source (même acheteur, date limite à 36 h près, objets proches) est marqué doublon et n'est proposé qu'une fois.
  - Les lecteurs BOAMP et TED restent à écrire après un appel réel (P1-INT-01, P3-INT-02). En attendant, `python -m app.cli load-tenders` charge des annonces au format commun par le même chemin.
- **Pré-filtre (US-2.2 CA1)** : déterministe et gratuit (`app/domain/tender_filter.py`).
  - Règle : (code CPV ou mot-clé) et département et date limite future et montant dans la fourchette quand il est connu. Un mot-clé exclu écarte l'annonce.
  - Les codes CPV sont hiérarchiques : 90910000 couvre 90911200. Les mots-clés sont comparés sans accents, en mots entiers, pluriel compris.
  - Un lieu, un montant ou une date limite inconnus n'écartent pas une annonce : le score en tient compte.
  - Seules les annonces retenues sont stockées pour l'entreprise, avec les raisons affichées.
- **Score (CA2)** : `prompts/scoring_annonce.md` passe en 0.2.0, car la variable `departments` y désignait à la fois l'entreprise et l'annonce. Le modèle reçoit le seul profil de l'entreprise concernée, une tâche de score par entreprise et par lot de 100 annonces. Sans modèle configuré ou une fois le budget atteint, les annonces restent listées sans score. Une sortie invalide est notée en erreur sur l'annonce, qui reste visible.
- **Changement de profil (US-1.2 CA4)** : les annonces ouvertes sont filtrées à nouveau. Une annonce « à traiter » qui ne correspond plus disparaît, une annonce suivie ou écartée reste, et les scores sont recalculés.
- **Actions (US-2.3)** : « Suivre » crée le dossier à étudier ; l'action est idempotente. Si le dossier est supprimé, l'annonce revient dans la liste. « Écarter » demande une raison (liste courte ou texte libre), et l'annonce peut être remise dans la liste. Tri : score décroissant, puis date limite la plus proche ; filtres : secteur (codes CPV du métier), département, procédure, score minimum, date limite, montant, recherche.
- **Statut** : validé.

## ADR-024 — Alertes quotidiennes, planification, tableau de bord
- **Date** : 2026-11-05
- **Planification** : le planificateur intégré à RQ 3 (`rq cron app/workers/cron.py`) lance chaque heure une tâche qui décide seule de ce qu'elle envoie. Elle est donc sans effet si elle est relancée, si une heure est manquée ou si deux planificateurs tournent. La table `notifications` garde chaque envoi : clé `(entreprise, type, clé)`.
- **E-mail quotidien (US-2.4)** : un par entreprise et par jour, heure de Paris, entre 7 h et 12 h. Il contient les nouvelles annonces notées au-dessus du seuil du profil (60 par défaut), au plus 20, des meilleures aux moins bonnes. Chaque annonce notée n'est prise en compte qu'une fois (`digested_at`), et les annonces suivies ou écartées n'y figurent pas.
- **Attestations (US-5.2)** : un e-mail à 30 jours puis à 7 jours de la fin de validité, et un à l'expiration (l'attestation n'est plus jointe aux exports). La clé contient la date de fin : une attestation renouvelée est surveillée à nouveau. Le statut stocké est recalculé chaque jour. Un bandeau sur toutes les pages signale les attestations expirées ou à renouveler.
- **Tableau de bord (US-5.3)** : nouvelles annonces des 7 derniers jours et les 3 meilleures, dossiers en colonnes par statut (le statut se change depuis la carte), dates limites dans les 10 jours, attestations à renouveler, taux de réussite = gagnés / (gagnés + perdus). C'est la page d'accueil après connexion.
- **Résultat (US-5.4)** : sur un dossier déposé, gagné ou perdu, on saisit le montant proposé, le classement et les notes ou retours de l'acheteur.
- **Statut** : validé.


## ADR-025 — Images de production et garde-fous de démarrage
- **Date** : 2026-11-05
- **Deux images** :
  - `pilao-api` sert à l'API, au worker, au planificateur et aux migrations. Une seule image garantit qu'ils tournent toujours sur le même code.
  - `pilao-web` est le serveur Next.js autonome (`output: "standalone"`, activé seulement dans l'image ; `pnpm start` reste utilisable en local).
- **Base Ubuntu 24.04 pour `pilao-api`** : Python 3.12 (la version du projet), LibreOffice 24.2 (celle avec laquelle l'export PDF et son sommaire sont testés), Tesseract en français. L'image pèse environ 2 Go, surtout à cause de LibreOffice. On pourra plus tard une image API sans LibreOffice ni Tesseract, que seuls les workers utilisent.
- **Construction reproductible** :
  - `uv sync --frozen` à partir de `uv.lock`, `pnpm install --frozen-lockfile`.
  - Un certificat de proxy d'entreprise peut être passé en secret de construction : il n'est jamais écrit dans l'image.
  - apt garde ses sources signées et ne passe en HTTPS qu'avec ce certificat.
- **Fichiers d'exécution** : `prompts/` et `schemas/` sont copiés dans l'image, et un test vérifie le Dockerfile. Le parcours navigateur joué contre les images a révélé que `schemas/` manquait, et que le chemin par défaut des prompts supposait l'arborescence du dépôt (plantage à l'import).
- **Aucun téléchargement au démarrage** : LiteLLM utilise sa grille de prix embarquée.
- **Démarrage en production refusé** tant qu'un réglage de développement reste : adresse web non `https://`, base de données de développement, stockage S3 local ou sans clés, antivirus ou modèle d'embeddings absent. `/ready` contrôle la base et Redis.
- **Hébergeur** : non choisi (Q7). Les images ne dépendent d'aucun hébergeur, et `infra/docker-compose.prod.yml` sert d'exemple.
- **Statut** : validé.

## ADR-026 — Droits RGPD : export complet et suppression d'une entreprise
- **Date** : 2026-11-05
- **Export (accès, portabilité)** :
  - Demandé par un administrateur, préparé par le worker : une archive ZIP avec `donnees.json` (toutes les lignes de l'entreprise, table par table), les annonces suivies, chaque fichier sous sa forme d'origine et un LISEZ-MOI.
  - Le contenu est déduit du modèle : toute table qui porte `org_id`. Une nouvelle table est donc exportée sans y penser.
  - Sont exclus les secrets et ce qui se recalcule : mots de passe et jetons hachés, sessions, index vectoriels.
  - Seul le dernier export est gardé, et il n'est jamais refusé pour manque d'espace.
- **Suppression (effacement, résiliation)** :
  - Programmée à 30 jours (`DELETION_GRACE_DAYS`, durée proposée en `docs/09`), confirmée en recopiant le nom de l'entreprise, annulable jusque-là.
  - Chaque utilisateur est prévenu par e-mail, et un bandeau s'affiche sur toutes les pages.
  - La purge passe chaque heure, avec la tâche des alertes. Elle efface d'abord les objets du stockage S3 : en cas d'échec, rien n'est supprimé et elle recommence à l'heure suivante. Puis elle efface la ligne de l'entreprise, dont toutes les tables dépendent en cascade, index vectoriel compris.
  - Il reste un reçu sans donnée personnelle (`purge_logs` : identifiant, dates, nombre de lignes et d'objets) et un dernier e-mail de confirmation. Les annonces publiques ne sont pas touchées.
- **Sauvegardes** : une entreprise effacée subsiste dans les sauvegardes jusqu'à leur expiration. La durée de conservation des sauvegardes est à fixer avec l'hébergeur (Q7) et à écrire dans la politique de confidentialité.
- **Statut** : validé.


## ADR-027 — Évaluation des modèles par le pipeline du produit, coûts en euros
- **Date** : 2026-11-05
- **Décision** : la comparaison de la phase 0 (`python -m app.cli eval-models`, `app/evaluation.py`) ne passe pas par des scripts à part (`scripts/eval/` prévus dans la roadmap). Elle appelle les services du produit, avec les mêmes prompts, le même découpage du DCE, la même recherche dans la base documentaire et le même export Word :
  - les tâches de la file sont exécutées dans le même processus, dans l'ordre ;
  - les fichiers sont stockés sur le disque local ;
  - chaque couple (DCE, modèle) a sa propre organisation, dans une base dédiée (`*_eval`, jamais la production).
- **Raison** : on choisit un modèle pour ce que l'entreprise recevra vraiment. Un script séparé divergerait du produit dès la première modification de prompt. Le journal `ai_calls` donne le coût exact de chaque passage, sans compteur à part.
- **Anonymat** : les lettres sont tirées au hasard pour chaque DCE. Les fichiers envoyés au noteur (mémoires, analyses, grille) ne contiennent jamais le nom du modèle, et un test le vérifie. La correspondance reste dans `correspondance-a-garder.json`.
- **Coûts** : LiteLLM donne les prix en dollars, alors que `ai_calls.cost_eur` et le budget mensuel sont en euros. Le coût est donc converti avec `USD_EUR_RATE` (0,86 par défaut). Il faut mettre ce taux à jour de temps en temps : c'est un garde-fou de budget, pas de la comptabilité.
- **Statut** : validé.

## ADR-028 — Leçons du premier essai réel (OpenRouter)
- **Date** : 2026-11-05
- **Contexte** : premier passage de bout en bout avec un vrai modèle, via OpenRouter, sur un DCE fictif (`eval-models`). Coût : 0,04 €. L'analyse était juste du premier coup (12 exigences sur 12, pages justes). Cinq défauts sont apparus, invisibles avec les faux modèles des tests.
- **Coût réel** : la grille de prix de LiteLLM ne connaît pas tous les modèles et donnait 0 $. Le journal `ai_calls` et le budget mensuel auraient été aveugles. On prend désormais le coût facturé que renvoie le fournisseur, et la grille ne sert qu'à défaut.
- **Raisonnement caché** : les modèles récents raisonnent avant de répondre, et ce raisonnement est facturé et compte dans la limite de longueur (1 810 jetons sur 4 050 pour un chapitre). Chaque appel reçoit donc une marge en plus de la taille prévue de la réponse (`LLM_REASONING_TOKENS`, 8 000). C'est un plafond : seuls les jetons utilisés sont payés.
- **Réponse tronquée** : demander au modèle de « corriger son JSON » le faisait couper au même endroit, et l'appel était payé deux fois pour rien. Une réponse coupée (`finish_reason = length`) est désormais relancée une fois, avec une limite doublée. L'échec est journalisé (« réponse tronquée »). La règle « une nouvelle tentative, puis erreur explicite » est inchangée.
- **Relances du fournisseur** : LiteLLM a besoin de `tenacity` pour relancer un appel en cas de panne passagère. Sans ce paquet, l'erreur réelle était masquée et rien n'était relancé. Il est maintenant une dépendance déclarée.
- **Contexte de chaque chapitre** (prompt `generation_memoire_chapitre` 0.3.0) : un chapitre ne voyait que ses propres exigences. Celui sur le personnel demandait donc en `[À COMPLÉTER]` les horaires que le CCTP donne ailleurs. Chaque chapitre reçoit maintenant :
  - les données du site (surfaces, horaires, fréquences : jusqu'à 25, avec leur source) ;
  - la durée et le montant estimé du marché ;
  - la consigne de ne jamais demander ce qui y figure.
  Les `[À COMPLÉTER]` sont passés de 73 à 45. Ceux qui restent portent sur des données de l'entreprise réellement absentes (dates de formation, validité de certification…).
- **Évaluation** : les organisations d'évaluation portent le vrai nom de l'entreprise, sans étiquette que le modèle pourrait recopier. Leur SIRET ne dépend plus de `--seed`, pour qu'on puisse relancer la même évaluation. La comparaison des textes ignore les accents, qu'un PDF ou l'OCR peut perdre.
- **Statut** : validé.

## ADR-029 — Pages légales vraies : textes, preuve d'acceptation, rétention et IA appliquées par le code
- **Date** : 2026-11-05
- **Décision** : les quatre pages (mentions légales, politique de confidentialité, conditions d'utilisation, accord de traitement des données selon l'article 28 du RGPD) sont des pages publiques de l'application, avec un lien dans le pied de chaque page. Chaque engagement qu'elles prennent correspond à quelque chose que le code applique :
  - **Non-entraînement** : chaque appel via OpenRouter, texte comme embeddings, porte `provider.data_collection = deny`. OpenRouter n'envoie alors la requête qu'à des fournisseurs qui ne la conservent pas et ne s'en servent pas pour entraîner leurs modèles. Il refuse une valeur inconnue : l'option est vérifiée, pas seulement souhaitée (essai réel du 5 novembre 2026). `LLM_ZERO_DATA_RETENTION` est plus strict, mais rend certains modèles indisponibles.
  - **Rétention** : la tâche horaire efface :
    - les tentatives de connexion de plus de 30 jours (`LOGIN_ATTEMPTS_RETENTION_DAYS`) ;
    - les sessions expirées ou terminées ;
    - les liens à usage unique utilisés ou expirés.

    Le plafond de renvoi du lien de confirmation n'est pas affaibli : il compte les liens de la dernière heure d'un compte non confirmé, qui ne sont ni utilisés ni expirés.
  - **Preuve d'acceptation** : l'inscription exige la case à cocher (`accept_terms`, refus `terms_required`) et enregistre `users.terms_accepted_at` et `terms_version` (migration 0018). La version est la même côté API (`app/core/legal.py`) et côté pages (`lib/legal.ts`), et un test le vérifie.
- **Faits non décidés** : la société éditrice (Q5), l'hébergeur (Q7), les e-mails (Q11), les sauvegardes (Q15), les prix (Q3), le plafond de responsabilité et le tribunal sont centralisés dans `apps/web/lib/legal.ts`. Tant qu'ils manquent, les pages affichent `[À COMPLÉTER : …]` en surligné, comme les mémoires, et `missingFacts()` en donne la liste.
- **Ce que les textes ne promettent pas** : un journal des accès du support (pas encore construit), ni un chiffrement au repos qui dépend de l'hébergeur.
- **Relecture** : ces textes sont un projet sérieux, rédigé à partir du fonctionnement réel du produit, mais ils doivent être relus par un juriste avant l'ouverture aux clients (Q16). Quand la version change, `/auth/me` renvoie `terms_current: false`, et l'application affiche un écran bloquant jusqu'à la nouvelle acceptation (`POST /auth/accept-terms`, date et version enregistrées). L'écran ne bloque que sur un `false` explicite : pendant un déploiement, une API plus ancienne qui ne renvoie pas le champ ne bloque personne.
- **Statut** : validé (textes à relire).

## ADR-030 — Collaborateurs : invitation par lien, sans nouvelle table
- **Date** : 2026-11-05
- **Décision** : un administrateur invite un collaborateur par e-mail (US-1.5). Le compte est créé tout de suite, sans mot de passe, avec son rôle. Un lien à usage unique (`auth_tokens`, sorte `invitation`, `INVITATION_TTL_HOURS` = 7 jours) permet à l'invité de choisir son nom et son mot de passe et d'accepter les conditions (date et version enregistrées, ADR-029). Le lien prouve l'adresse e-mail, et une session s'ouvre aussitôt.
- **Pourquoi pas une table d'invitations** : les liens à usage unique existent déjà, avec leur expiration, leur verrou contre la double utilisation et leur purge horaire (ADR-029). Un compte en attente se reconnaît à l'absence de mot de passe. On ne peut pas s'y connecter, et le renvoi d'un lien de confirmation l'ignore : il le laisserait sans mot de passe.
- **Règles** :
  - seuls les administrateurs gèrent les collaborateurs, mais tout le monde voit la liste ;
  - l'entreprise garde toujours un administrateur : on ne peut pas rétrograder le dernier, et personne ne retire son propre accès ;
  - le renvoi d'invitation est plafonné par heure ;
  - une adresse n'a qu'un compte dans tout Pilao. C'est l'index unique (insensible à la casse) qui le garantit : la session de l'administrateur, filtrée sur son entreprise, ne lit jamais les comptes d'une autre ;
  - garde-fou `MAX_USERS_PER_ORG` (25), en attendant les formules (Q3).
- **Retrait** : le compte est supprimé, avec ses sessions et ses liens. Le travail reste dans les dossiers, car toutes les références à `users` sont `SET NULL`. Aucune donnée personnelle du collaborateur retiré n'est conservée (ses nom et e-mail ne sont pas recopiés dans le journal).
- **Sécurité** : le lien d'invitation est transmis dans le corps des requêtes (`/auth/invitations/lookup`, `/auth/invitations/accept`), jamais dans une URL d'API qui finirait dans les journaux d'accès.
- **Statut** : validé.

## ADR-031 — Retours des testeurs et temps gagné, dans l'application
- **Date** : 2026-11-05
- **Décision** : pour la phase de test (P4-02) :
  - **« Votre avis »** est accessible sur chaque page de l'application : une idée, un problème ou une question, en deux clics. Le message est enregistré avec la page d'où il part et, s'il vient d'un dossier, le lien vers ce dossier (table `feedback`, migration 0019). Il est aussi envoyé aussitôt à la boîte de l'équipe (`FEEDBACK_EMAIL`). Un échec d'envoi n'empêche pas l'enregistrement. Un utilisateur envoie au plus `FEEDBACK_MAX_PER_HOUR` avis par heure (20).
  - **Le temps gagné** se saisit dans chaque dossier déposé : le temps passé avec Pilao et le temps habituel sans Pilao (`bids.minutes_with_pilao`, `bids.minutes_usual`). On peut l'écrire en heures (« 2,5 », « 2h30 »). Le tableau de bord en fait le total, sur les dossiers où les deux durées sont renseignées.
  - **Côté équipe**, `python -m app.cli feedback-report [--days 30] [--csv retours.csv]` liste les avis de toutes les entreprises et le temps gagné par entreprise. Le CSV s'ouvre dans Excel.
- **Raison** : sans mesure du temps gagné, on ne saura pas si Pilao tient sa promesse (des heures par dossier) ni à quel prix le vendre (Q3). Les avis reçus dans l'application, avec la page concernée, sont plus précis que ceux recueillis au téléphone une semaine plus tard. Les entretiens restent à faire.
- **Données** : les avis et les durées font partie des données de l'entreprise. Ils figurent dans l'export, sont effacés avec elle, et un dossier d'une autre entreprise n'est jamais lié (session filtrée). La politique de confidentialité le dit.
- **Statut** : validé.

## ADR-032 — Envoi des e-mails par SMTP
- **Date** : 2026-11-05
- **Décision** : un seul expéditeur réel, `SmtpMailer`, utilisé dès que `SMTP_HOST` est réglé. Il fonctionne avec n'importe quel serveur SMTP : la messagerie de Plesk pour le pilote, Brevo ou Scaleway TEM plus tard. Les e-mails sont en texte, en UTF-8, avec STARTTLS et un certificat vérifié par défaut. Hors production et sans SMTP, la console sert toujours. En production sans SMTP, l'envoi est refusé, comme avant.
- **Messages automatiques** (alertes, avis de suppression, dernier message après effacement) : `send_quietly` journalise un échec sans l'élever. Un serveur de messagerie en panne n'arrête donc pas la tâche horaire, ni les purges qu'elle porte. Une alerte que personne n'a reçue n'est pas enregistrée et repart l'heure suivante. Les e-mails qu'un utilisateur attend (confirmation, invitation) signalent l'échec, car il lui faut le lien.
- **TLS local** : `SMTP_VERIFY_TLS=false` sert uniquement à joindre la messagerie du serveur lui-même depuis un conteneur (`host.docker.internal`). Son certificat est celui du serveur, et l'échange ne quitte pas la machine.
- **Vérification** : `python -m app.cli send-test-email adresse`.
- **Statut** : validé (Q11 : messagerie Plesk pour le pilote).

## ADR-033 — Pilote sur un seul serveur Plesk, déployé depuis GitHub
- **Date** : 2026-11-05
- **Décision** : le pilote tourne sur le VPS Contabo géré par Plesk (`app.pilao.pro`), en conteneurs Docker (`infra/server/`). Il est déployé comme Ziara : **un envoi sur la branche par défaut, une fois la CI verte, est le déploiement** (`.github/workflows/deploy.yml`).
  - Le runner construit les images et les publie sur ghcr.io.
  - Il se connecte en SSH avec une clé qui ne vit que dans les secrets GitHub, envoie les fichiers de `infra/server`, puis lance `deploy.sh`.
  - `deploy.sh` migre la base, démarre la nouvelle version et vérifie qu'elle répond. Sinon, il remet la précédente.
  - Le jeton qui sert à télécharger les images est celui du job : il expire avec lui, et il est effacé du serveur à la fin.
- **Secrets** : seuls trois secrets GitHub sont nécessaires (clé SSH, clé OpenRouter, mot de passe SMTP). Le mot de passe de la base et la clé de signature sont tirés au hasard sur le serveur au premier déploiement (`secrets.env`), et ne quittent jamais le serveur, sauf dans les sauvegardes. Les réglages sans secret sont versionnés (`infra/server/app.env`).
- **Fichiers sur le disque** (`STORAGE_BACKEND=disk`) : l'image MinIO n'est plus publiée, et un service de stockage de plus serait un service de plus à maintenir sur un serveur partagé. Les fichiers vont donc dans un volume Docker, écrits de façon atomique, sous des clés strictement contrôlées (`<organisation>/<fichier>`). Le téléchargement passe par des liens que l'API signe elle-même (HMAC-SHA256 avec `APP_SECRET_KEY`, expiration, nom de fichier inclus dans la signature) et sert sur `GET /files/download`, sans session, comme une URL S3 présignée. Le mode S3 reste disponible pour la suite. En production sur disque, il faut `API_PUBLIC_URL` en https et une clé de signature d'au moins 32 caractères.
- **Réseau** : l'API et l'interface ne sont publiées que sur `127.0.0.1` (ports 8100 et 3100). Le nginx de Plesk les sert sous `app.pilao.pro` et `app.pilao.pro/api/` : même origine, donc pas de CORS, et un seul cookie de session. Let's Encrypt est géré par Plesk.
- **Embeddings** : Mistral Embed (`openrouter/mistralai/mistral-embed-2312`, dimension 1024, celle de la colonne), essayé sur le vrai service. OpenRouter ne renvoie pas le coût des embeddings, donc le prix connu sert au calcul (`EMBEDDING_PRICE_USD_PER_MILLION`).
- **Répétition** : le déploiement a été joué de bout en bout avec Docker, avec les images construites depuis le code :
  - premier déploiement (secrets créés, migrations, contrôle) ;
  - redéploiement (rien de régénéré) ;
  - version cassée (détectée, version précédente remise, sortie en échec) ;
  - téléchargement signé (200, lien modifié refusé) ;
  - sauvegarde (base de 72 tables, fichiers, secrets).
- **Limites** : un seul serveur, donc pas de haute disponibilité. ClamAV prend environ 1,5 Go de mémoire. Les sauvegardes restent sur le serveur tant qu'elles ne sont pas copiées ailleurs (Plesk Backup Manager).
- **Statut** : validé pour le pilote. La production ouverte au public reste à décider (Q7).

## ADR-034 — Fichiers LibreOffice et Office 97-2003
- **Date** : 2026-11-06
- **Contexte** : le premier mémoire envoyé par Abdraouf est un `.odt` (LibreOffice). Pilao n'acceptait que PDF, DOCX et XLSX. Les PME utilisent souvent LibreOffice, et beaucoup d'acheteurs publient encore des pièces en `.doc` ou `.xls`.
- **Décision** : ODT, ODS, DOC et XLS sont acceptés.
  - **Reconnaissance par le contenu**, jamais par l'extension : le fichier `mimetype` des documents OpenDocument, et les flux `WordDocument` ou `Workbook` des fichiers Office 97-2003 (bibliothèque `olefile`).
  - **Lecture après une conversion LibreOffice** dans le worker. Le fichier déposé est conservé tel quel.
    - Une pièce de DCE texte (ODT, DOC) devient un **PDF**. Elle garde ainsi ses numéros de page, et chaque information extraite reste citée « fichier + page ».
    - Un document de la base documentaire devient un **DOCX**, ce qui garde ses titres pour le découpage.
    - Un tableur (ODS, XLS) devient un **XLSX**.
  - **Un seul lanceur LibreOffice** pour ces conversions et pour l'export PDF du mémoire : un profil par conversion, une durée bornée, aucune macro exécutée.
- **Conséquence** : l'image du serveur installe aussi Calc (`libreoffice-calc-nogui`). La CI vérifie qu'un tableur s'y convertit vraiment.
- **Statut** : validé.

## ADR-035 — Tableau de bord pour un chef d'entreprise
- **Date** : 2026-11-08
- **Contexte** : premier retour du pilote : le tableau de bord doit être clair et organisé pour un entrepreneur. L'ancienne version (5 chiffres de même poids, dossiers en 5 colonnes avec une liste déroulante par carte) ne disait pas quoi faire d'abord.
- **Décision** : d'abord ce qu'il y a à faire, ensuite les occasions, puis le suivi (US-5.3, CA1 à CA5).
  - « À faire » : une liste unique triée par urgence (rouge, orange, gris) puis par date, avec un bouton par ligne. Elle est calculée côté API (`app/domain/dashboard.py`, fonctions pures testées directement ; `app/services/dashboard.py` réunit les faits sur la session de l'entreprise).
  - « Pour bien démarrer » remplace la liste vide d'un compte neuf : 4 étapes cochées par ce qu'elles demandent (profil à 80 %, attestations recommandées, un ancien mémoire, un premier dossier).
  - La prochaine étape d'un dossier vient de sa dernière version du DCE, de sa dernière analyse et de son dernier mémoire (DCE › Analyse › Mémoire › Déposé). Le statut se change dans le dossier, plus sur le tableau de bord.
  - Les résultats n'apparaissent qu'après la première offre déposée, le taux et le montant gagné qu'après le premier résultat : pas de « — ».
- **Remplace** la partie « Tableau de bord » d'ADR-024.
- **Statut** : validé.

## ADR-036 — Import planifié des annonces TED et BOAMP
- **Date** : 2026-11-08
- **Contexte** : P3-01 et P3-02 attendaient l'accès réseau (Q14). TED et l'API Recherche d'entreprises répondent depuis la session de développement ; BOAMP non (l'hôte est autorisé mais ne répond pas à la poignée de main TLS).
- **Décision** :
  - Un lecteur par source (`app/integrations/ted.py`, `boamp.py`) convertit au format commun ; l'import (`app/services/tender_import.py`) est le même pour toutes : lecture, `ingest`, rapprochement avec les entreprises.
  - Planificateur RQ toutes les 2 heures, à :20 (`20 */2 * * *`), pour que l'envoi des alertes de :05 voie les nouvelles correspondances.
  - Chaque passe lit depuis le début de la dernière passe réussie moins un jour (14 jours la première fois). Le recouvrement est sans effet grâce à l'upsert. Un verrou Postgres (`pg_try_advisory_lock`) par source empêche deux passes simultanées. Chaque passe laisse une ligne `tender_imports` (lus, créés, mis à jour, rectifiés, ignorés, correspondances, erreur). Une passe en échec ne déplace pas le point de départ.
  - TED : recherche France + codes CPV de tous les métiers et de tous les profils (recherche hiérarchique côté TED) ; une annonce Pilao par procédure TED ; chaque avis de modification est un rectificatif sous son propre numéro, et devient l'annonce si l'avis d'origine est inconnu (`TenderIn.complete`).
  - `ingest` traite les avis du plus ancien au plus récent, et **une publication plus ancienne n'écrase jamais une plus récente**, rectificatifs compris : relire une période déjà lue ne fait jamais reculer une date limite.
  - BOAMP : lecteur écrit d'après la documentation, puis corrigé d'après `import-tenders --source boamp --essai` lancé sur le serveur (l'hôte ne répond pas depuis la session de développement).
  - Commande `python -m app.cli import-tenders [--source ted|boamp] [--since AAAA-MM-JJ] [--essai] [--limit N] [--relire]` pour une passe immédiate, un rattrapage, ou relire les annonces déjà en base après une amélioration d'un lecteur.
  - Une annonce modifiée (republiée plus complète, rectifiée) est filtrée et notée à nouveau pour les entreprises qui l'avaient « à traiter » ; une annonce suivie ou écartée n'est pas touchée.
  - BOAMP (vérifié depuis le serveur le 2026-11-08) : lecture d'un jour de parution après l'autre, en deux temps : une liste légère, puis l'avis complet (avec `donnees`, d'où viennent les CPV) seulement pour les avis encore ouverts, pas encore en base (ni comme annonce, ni comme rectificatif appliqué) et qui ne sont pas des attributions. Les attributions BOAMP ne sont donc pas gardées pour la V2 : trop nombreuses pour leur utilité actuelle.
- **Statut** : validé.

## ADR-037 — Titres d'un mémoire modèle sans styles de titres
- **Date** : 2026-11-08
- **Contexte** : le mémoire 2017 d'ENG PRO, tapé dans LibreOffice, n'a aucun style de titre (tout est « Normal ») : son plan était ignoré et le plan type du secteur servait à sa place. Son plan est un sommaire tapé en tête (« 1 – PRESENTATION » … « 12 – Nos interventions ») ; dans le corps, des sous-titres numérotés (« 2.1 - … ») ou en gras.
- **Décision** :
  - À l'extraction d'un document Word de la base documentaire, une ligne est un titre si elle a un style de titre, ou si elle est courte (120 caractères au plus) et numérotée avec un séparateur (« 1 – », « 2.1 - », « II. »), ou courte (80 caractères au plus) et entièrement en gras. Jamais une phrase (fin en « . », « ; », « , »). « 3 auto laveuses » (un nombre sans séparateur) reste du texte.
  - Le plan modèle garde les chapitres de premier niveau, **sans leur numéro** : les chapitres sont réordonnés selon les critères du RC, un ancien numéro serait faux. Un chapitre vu deux fois (sommaire, puis titre dans le corps) compte une fois.
- **Statut** : validé.


## ADR-038 — Tableau de bord en couleurs claires, une couleur par bloc
- **Date** : 2026-11-08
- **Contexte** : retour du pilote : l'écran moderne « tout d'une couleur » déroute des utilisateurs habitués aux plateformes publiques (profils acheteurs, BOAMP), où chaque partie a sa couleur, ses lignes de séparation et des boutons bien visibles. Deux maquettes montrées ; choisie : « bandeaux de couleur », éclaircie (la première version était jugée trop foncée).
- **Décision** :
  - En haut, quatre compteurs cliquables : urgences (→ À faire), nouvelles annonces, dossiers en cours, attestations à renouveler. Un compteur d'alerte à zéro reste blanc.
  - Chaque bloc a un bandeau de titre teinté et un trait de couleur, la même couleur que son compteur : rouge À faire, vert Annonces, bleu Dossiers, ambre Coffre-fort ; vert Pilao pour « Pour bien démarrer », violet pour les résultats.
  - Teintes claires et texte foncé (contraste suffisant), jamais de grand aplat sombre ; boutons d'action pleins bleu marine.
  - Listes avec une ligne de titres de colonnes, un trait entre chaque ligne et une ligne sur deux grisée ; sur téléphone, les lignes s'empilent.
  - Barre de gauche bleu clair, page actuelle en vert Pilao. Dates courtes « 24/11/2026 12:00 », comme sur les plateformes publiques.
  - Étendu à toutes les pages (2026-11-09) par le composant commun `Card` (`color`, `icon`, `accent`) et `PageTitle` (carré de couleur avec l'icône de la page) : Annonces vert, Dossiers bleu, Coffre-fort ambre, Base documentaire bleu ciel, Profil vert Pilao. Dans un dossier, la couleur dit le rôle du bloc : bleu ce qui vient du DCE, vert / ambre / rouge l'avis Go / No-Go selon son verdict, ambre les pièces à fournir, rouge les points de vigilance, violet la notation, les documents, l'export et le résultat, vert Pilao ce que Pilao rédige. Une annonce a un trait à gauche selon son score, une attestation selon son état. Les listes du profil et des dossiers sont des tableaux avec titres de colonnes.
- **Statut** : validé.

## ADR-039 — Pré-remplissage du profil : propositions sourcées, validées par l'utilisateur
- **Date** : 2026-11-09
- **Contexte** : remplir le profil à la main est long ; le mémoire 2017 d'ENG PRO contient déjà son matériel (« 6 auto laveuses marque TENANTE 5400 »…), son organigramme (sans effectifs) et ses clients (sans prestation). Spécification : `docs/superpowers/specs/2026-11-09-preremplissage-profil-design.md`.
- **Décision** :
  - Une lecture en arrière-plan (`jobs.kind = profile_prefill`) relit chaque document prêt de la base documentaire, **depuis son fichier** (pas depuis les passages indexés : le découpage perd un titre dont la partie est vide, et les lignes courtes d'un mémoire — organigramme, liste de machines — sont souvent prises pour des titres).
  - Un appel au modèle par document (`prompts/extraction_profil.md`) ; au-delà de 60 000 caractères, seuls les passages qui parlent de moyens, matériel, clients, références ou certifications sont envoyés.
  - Contrôles après le modèle (`app/domain/profile_prefill.py`) : la phrase source doit être dans le document ; le nom de la ligne doit y être écrit ; un nombre (effectif, quantité, année, montant) n'est gardé que s'il y est écrit, sinon le champ est à compléter ; pas de noms de personnes ; doublons (profil, propositions déjà ajoutées ou ignorées, répétitions) écartés.
  - Les propositions vont dans `profile_suggestions` ; rien n'entre dans le profil sans que l'utilisateur coche et ajoute, avec les mêmes contrôles qu'une saisie à la main et une entrée d'audit.
  - Les notes d'une lecture réussie (documents sans ligne trouvée) sont gardées dans `jobs.error`, faute de colonne dédiée.
- **Statut** : validé.

## ADR-040 — Administration de la plateforme : un compte à part, en cinq lots, d'abord en lecture seule
- **Date** : 2026-11-10
- **Contexte** : l'exploitant de Pilao veut un vrai back-office du SaaS (comptes, formules, crédits, clés API, modèles d'IA). Le rôle `platform_admin` existait dans `docs/04` et la table `platform_admins` en base, sans écran. Tout compte et toute session appartenaient à une entreprise. Spécification : `docs/superpowers/specs/2026-11-10-administration-lot1-supervision-design.md`.
- **Décision** :
  - Cinq lots, chacun conçu, validé et mis en ligne à part : 1. accès et supervision en lecture seule ; 2. gestion des comptes ; 3. socle des modules ; 4. formules et crédits ; 5. réglages de la plateforme.
  - Le super admin n'est pas un utilisateur d'entreprise : ses comptes (`platform_admins`), ses sessions (`platform_admin_sessions`) et son cookie (`pilao_admin_session`, 12 heures, `SameSite=Strict`) sont à part. Une session d'entreprise n'ouvre rien sous `/admin`, et l'inverse.
  - Un compte ne se crée, ne se réinitialise et ne se ferme que depuis le serveur : `python -m app.cli admin-access`. Le lien d'activation est à usage unique (30 minutes) ; seule son empreinte est en base.
  - Connexion : mot de passe (12 caractères) + code d'une application d'authentification (TOTP, RFC 6238, fenêtre d'un pas, chaque pas une seule fois) ou un des 8 codes de secours. Le secret est chiffré (Fernet, clé dérivée de `APP_SECRET_KEY` par HKDF, `app/core/crypto.py`, réutilisé pour les clés API du lot 5). Une seule réponse en cas d'échec ; 5 échecs en 15 minutes bloquent l'adresse.
  - La supervision lit dans une transaction en **lecture seule** (`SET TRANSACTION READ ONLY`) : PostgreSQL refuse toute écriture, même par erreur de code. Elle ne renvoie jamais le texte d'un mémoire, d'un DCE ou d'un document, un fichier, le titre d'un dossier ni une ligne de profil (test « témoin »).
  - Le journal `platform_audit_logs` garde 12 mois les actions de l'administration, dont chaque ouverture de la fiche d'une entreprise et chaque échec de connexion (qui sert aussi au blocage).
- **Statut** : validé (lot 1 livré).

## ADR-041 — Des modules internes activables, pas des plugins installables
- **Date** : 2026-11-10
- **Contexte** : l'exploitant veut pouvoir ajouter plus tard d'autres modules (CRM, gestion de stock…) et les ouvrir entreprise par entreprise. Deux voies : des modules dans le code de Pilao, activés par le super admin, ou de vrais plugins installés et mis à jour à part (comme le plugin de Ziara dans son application hôte).
- **Décision** : modules internes. Chaque module est un bloc séparé du code (écrans, données, entrée de menu), déclaré dans un registre ; le super admin l'active par entreprise ou par formule ; tout est mis en ligne ensemble. Des plugins installables ne seraient utiles qu'avec des développeurs tiers ou une boutique de modules ; des modules bien séparés pourront le devenir.
- **Précisé au lot 3** (2026-11-11, `docs/superpowers/specs/2026-11-11-administration-lot3-modules-design.md`) :
  - Le produit actuel fait **deux modules** : `veille` « Veille des annonces » (menu Annonces) et `reponse` « Réponse aux appels d'offres » (Dossiers, Coffre-fort, Base documentaire). Tableau de bord et Profil sont communs. Par défaut, toute entreprise a les deux.
  - Un **registre dans le code** (`app/modules.py`) et une liste par entreprise (`organizations.modules text[]`) ; pas une colonne par module, pas de service externe.
  - Une **barrière** par routeur (`require_module`, 403 `module_disabled`, après la suspension) ; le travail de fond d'un module saute les entreprises qui ne l'ont pas (veille, notes, e-mail du matin, avis rectificatifs ; rappels d'attestation).
  - Désactiver **masque, n'efface rien** : réactiver rend tout ; activer la Veille relance la recherche des annonces ouvertes. Chaque changement est au journal.
- **Statut** : réalisé (lot 3 livré) ; le lot 4 construira les formules sur ce socle.

## ADR-042 — Gestion des comptes depuis l'administration : les règles de l'espace client, au nom de Pilao
- **Date** : 2026-11-11
- **Contexte** : lot 2 du back-office (ADR-040). L'exploitant doit créer, suspendre, réactiver et supprimer des entreprises et dépanner leurs utilisateurs, sans entrer dans leur espace ni lire leur contenu. Spécification : `docs/superpowers/specs/2026-11-11-administration-lot2-comptes-design.md`.
- **Décision** :
  - Les actions passent par les **règles existantes** de l'espace client (`services/members.py`, `services/org_data.py`), qui prennent un auteur : un utilisateur de l'entreprise, ou Pilao (`PlatformActor`). Une seule règle pour tous (dernier administrateur, plafonds d'envoi, adresse unique). Dans l'historique de l'entreprise, une action de Pilao n'a pas d'utilisateur et porte `meta.by = "pilao"`.
  - Chaque route qui agit sur une entreprise travaille dans une session **limitée à cette entreprise** (`AdminOrg`, la même barrière que l'espace client) ; la supervision reste en lecture seule.
  - **Suspendre** bloque l'accès sans rien effacer (sessions fermées, liens refusés, aucun envoi, veille arrêtée) ; réactiver rend tout.
  - **Supprimer** : tout de suite si personne de l'entreprise ne s'est jamais connecté (décidé sous verrou de la ligne de l'entreprise), sinon suspension et effacement à 30 jours, annulable. Annuler laisse l'entreprise suspendue : la réactivation est un geste à part.
  - Le **code de l'application** est redemandé avant l'irréversible (supprimer, retirer) ; 5 codes faux en 15 minutes ferment la session.
  - L'exploitant ne choisit jamais un mot de passe et ne se connecte jamais à la place d'un utilisateur : il envoie des liens (invitation, confirmation, nouveau mot de passe). « Mot de passe oublié ? » est ouvert à tous.
- **Alternatives écartées** : des fonctions propres à l'administration (les règles divergeraient) ; « se connecter en tant que » (contraire à la promesse de ne jamais lire le contenu d'un client).
- **Statut** : validé (lot 2 livré).

## ADR-043 — Crédits par action, journal des crédits, jamais d'euros côté client
- **Date** : 2026-11-12
- **Contexte** : lot 4 du back-office (ADR-040). Une formule = des modules (ADR-041) + des crédits ; les prix ne sont pas décidés (Q3) et la plateforme aura d'autres modules (devis, CRM). Spécification : `docs/superpowers/specs/2026-11-12-administration-lot4-formules-credits-design.md`.
- **Décision** :
  - **Un prix en crédits par action** : chaque module déclare ses actions payantes (`PaidAction` dans `app/modules.py`) ; l'exploitant fixe leur prix dans l'admin et voit à côté leur coût réel moyen d'IA (journal `ai_calls`). Pas « 1 crédit = 1 dossier » (ne vaut pas pour d'autres modules), pas « 1 crédit = une somme d'IA » (illisible pour le client).
  - **Crédits du mois + crédits supplémentaires** : l'allocation de la formule est renouvelée chaque mois civil (Paris), le reste est perdu ; les recharges et crédits offerts n'expirent pas et passent après.
  - **Un journal** (`credit_entries`) ; le solde est calculé, rien n'est écrit le 1er du mois.
  - **Prise au lancement**, verrou de la ligne de l'entreprise (`FOR NO KEY UPDATE`, pris au début de chaque action payante, avant son contrôle « une à la fois » : deux clics simultanés ne paient qu'une fois et ne s'interbloquent pas) ; **remboursement automatique** quand le travail finit en erreur, une seule fois, au prix pris ; après la fin du mois, la part du mois revient en crédits supplémentaires.
  - **Un travail laissé pour mort** (worker tué, délai dépassé, toutes les reprises épuisées) est fermé en erreur, donc remboursé : par la relance qui le remplace, sinon par un balayage toutes les 15 minutes (`app/services/stale_works.py`) ; un travail fermé n'est jamais exécuté ensuite. Une lecture que RQ va reprendre reste « en cours » (non remboursée) jusqu'à sa dernière tentative.
  - **Relancer un chapitre en échec est gratuit tant que l'échec a gardé ses crédits** ; si l'échec les a rendus (régénération remboursée, ou rédaction remboursée quand tous les chapitres ont échoué), la relance est payante.
  - **Sans crédits, l'action est refusée** (402 `credits_exhausted`), tout le reste marche ; l'analyse automatique d'un DCE attend.
  - **Jamais d'euros côté client** : solde, prix et historique en crédits ; les euros (ton prix, le coût réel) restent dans l'admin.
  - La formule décide des modules ; les boutons du lot 3 restent pour les exceptions (« Hors formule »).
- **Alternatives écartées** : un compteur stocké (se dérègle, pas d'historique) ; une tâche de renouvellement le 1er (peut rater) ; Stripe tout de suite (prix non décidés).
- **Statut** : validé (lot 4 livré) ; le paiement en ligne viendra sur ce socle.

## ADR-044 — Réglages de la plateforme dans l'administration, la valeur de l'admin d'abord

- **Date** : 2026-11-12
- **Contexte** : lot 5 du back-office (ADR-040). Changer un modèle d'IA, la clé OpenRouter, un import ou une adresse demandait de modifier `infra/server/app.env` ou un secret GitHub, puis une remise en ligne. Spécification : `docs/superpowers/specs/2026-11-12-administration-lot5-reglages-design.md`.
- **Décision** :
  - Une table de la plateforme `platform_settings` (une ligne par réglage changé dans l'admin) ; **la valeur de l'admin passe avant celle du serveur**, sans ligne c'est celle du serveur ; « Revenir à la valeur du serveur » supprime la ligne.
  - Douze réglages déclarés dans `app/platform_settings.py` : le modèle de chacune des 6 tâches d'IA, la clé OpenRouter, les imports TED et BOAMP, le budget d'IA par entreprise et par mois, l'adresse de support, celle des avis.
  - Lecture par `app/core/runtime.py` : un instantané par processus relu au plus toutes les 30 s (le processus qui écrit le relit aussitôt) ; un changement compte partout en moins d'une minute.
  - **Les modèles se choisissent dans le catalogue d'OpenRouter** (JSON, prix connu, ni « :free » ni alias « ~ », images pour la lecture des attestations) et sont **essayés** avant d'être enregistrés.
  - **La clé** est vérifiée auprès d'OpenRouter, le code de l'application d'authentification est redemandé (qui choisit la clé reçoit tous les textes envoyés à l'IA : une session volée ne doit pas suffire), puis elle est chiffrée (Fernet, `APP_SECRET_KEY`), jamais renvoyée ; illisible → la clé du serveur prend le relais et « À surveiller » le dit.
  - Restent sur le serveur : base, stockage, antivirus, e-mails, modèle d'indexation (en changer oblige à tout réindexer), taux dollar → euro.
- **Alternatives écartées** : l'admin réécrit `app.env` et redémarre les conteneurs (il faudrait piloter Docker ; une erreur arrête le site) ; les réglages dans Redis (ni durable, ni sauvegardé) ; taper le nom du modèle (une faute ne se voit qu'à l'usage).
- **Statut** : validé (lot 5 livré).

## ADR-045 — Récupération des DCE : un robot sur PLACE et Atexo, une aide ailleurs

- **Date** : 2026-11-13
- **Contexte** : chercher et télécharger le DCE de chaque annonce prend du temps à l'entreprise. Un essai sur les vraies plateformes (depuis GitHub, 2026-11-13) a montré, sur 250 avis TED récents : PLACE et les plateformes Atexo régionales (55 avis) permettent un retrait sans compte ni captcha, robots.txt autorise tout, leurs conditions d'utilisation n'interdisent pas l'accès automatisé, et deux vrais ZIP ont été obtenus (11 et 12 Mo) ; AWS (65), e-marchespublics (24) et achatpublic (31, qui interdit aussi les robots) demandent un captcha. Spécification : `docs/superpowers/specs/2026-11-13-recuperation-dce-design.md`.
- **Décision** :
  - **Un robot** (navigateur Chromium sans écran, Playwright, dans le worker) fait sur PLACE et toute plateforme Atexo le parcours d'une personne : page de la consultation, formulaire de retrait, conditions d'utilisation, téléchargement. Le ZIP suit le chemin d'un dépôt (antivirus, décompression sûre, typage, version, différences, analyse).
  - **Ailleurs, une récupération guidée** : la page ouverte au bon endroit, un aide-mémoire par plateforme, la zone de dépôt. **Jamais de captcha** contourné ou résolu ; robots.txt respecté ; le robot se présente (« Pilao/1.0 », lien vers les mentions légales) ; une tâche à la fois par site, 10 s entre deux pages ; seulement des adresses publiques en HTTPS (protection du réseau interne).
  - **Au nom de l'entreprise par défaut, avec son accord** au premier clic (raison sociale, SIREN/SIRET, contact) : l'acheteur la prévient des modifications. Anonymement si elle le préfère, ou si la plateforme refuse l'identification.
  - **Surveillance quotidienne** des DCE récupérés par le robot jusqu'à la date limite : taille et date limite relues sur la page publique ; une nouvelle version est récupérée seule, ses différences montrées et un e-mail envoyé, **son analyse attend un clic** ; la date limite du dossier suit la plateforme.
  - **Crédits** : récupérer est gratuit ; le clic « Récupérer le DCE » vaut un dépôt (l'analyse coûte ses crédits) ; une mise à jour n'est jamais analysée sans clic.
  - **Rien n'est téléchargé quand on clique « Suivre »** : un retrait au nom de l'entreprise l'enregistre chez l'acheteur, ce doit être voulu.
  - Un interrupteur dans l'admin (`dce_robot.enabled`, lot 5) coupe tout si une plateforme se plaint ; le mode guidé reste.
  - **Après la revue** : le robot ne visite que les plateformes Atexo connues (`ATEXO_SITES` ; un autre site au bon chemin est reconnu mais reste guidé), vérifie chaque étape des redirections, lit robots.txt sans redirection ; les liens `http://` de PLACE passent en HTTPS ; le worker tourne avec `--with-scheduler` (sans lui, ni les nouvelles tentatives ni les reports d'un site occupé ne partent).
- **Alternatives écartées** : appels HTTP sans navigateur (le formulaire PRADO d'Atexo dépend de son script ; fragile) ; extension de navigateur (publication sur trois magasins, installation chez chaque utilisateur ; à revoir si le dépôt à la main gêne) ; résoudre les captchas (contraire à la volonté des sites, risque juridique).
- **Statut** : validé ; à vérifier au premier vrai usage avec l'entreprise d'Abdraouf (champ SIRET d'Atexo, mode identifié). Lot suivant : le DCE récupéré par l'équipe Pilao pour les sites à captcha.

## ADR-046 — Montants d'accord-cadre, police du RC, fichiers grisés : relire ce qui est déjà extrait

- **Date** : 2026-11-14
- **Contexte** : premier vrai DCE déposé (nettoyage des gymnases de Rillieux-la-Pape, sur AWS). L'avis Go/No-Go disait « Montant estimé non indiqué » alors que le RC donne un minimum et un maximum annuels ; le RC impose « Times New Roman, taille 11 » et l'export était toujours en Arial ; sur la tablette, un PDF envoyé par AWS sans type était grisé dans « Téléchargements ».
- **Décision** :
  - L'analyse demande `key_info.framework_amounts` (minimum, maximum, `period` = année ou durée totale, source vérifiée comme les autres) ; prompt `extraction_dce` 0.3.0. **Une analyse faite avant est relue** dans le texte de la durée ou de la procédure (`app/domain/framework_amounts.py`) : pas de nouvelle analyse payante.
  - Go/No-Go sans montant estimé : sous le minimum du profil si le maximum de l'accord-cadre y est inférieur, au-dessus du maximum du profil si le minimum garanti le dépasse, sinon dans la fourchette ; montants comparés tels qu'écrits (annuels ou totaux).
  - **La police du RC** est lue dans les contraintes de forme déjà extraites (`app/domain/imposed_font.py`, liste de polices connues, taille de 8 à 16) : corps du texte, titres (jamais plus petits que le corps) et notes la suivent ; l'en-tête et le pied de page restent petits. Le PDF de LibreOffice prend la police métriquement identique (Liberation Serif pour Times New Roman). Les mots par page suivent la taille (500 à 10,5 pt, au carré de la taille).
  - **Les zones de dépôt ne filtrent plus par type** dans le sélecteur de fichiers : la zone refuse elle-même un nom de fichier non pris en charge, le serveur vérifie le contenu réel (`app/domain/filetypes.py`).
- **Alternatives écartées** : relancer l'analyse des dossiers existants (payant pour le client) ; demander la police à l'IA (déjà dans le texte extrait) ; garder le filtre sur ordinateur seulement (deux comportements à maintenir pour un gain faible).
- **Statut** : validé. Reste à concevoir avec Faycal : remplir directement le cadre de réponse fourni par l'acheteur (Q19).

## ADR-047 — Page du dossier en onglets, résumé en haut, blocs à déplier

- **Date** : 2026-11-14
- **Contexte** : sur le premier vrai DCE (Rillieux-la-Pape), la page du dossier « fait peur » : une douzaine de blocs ouverts, chaque élément en phrase complète. Deux maquettes montrées (A : résumé + titres à déplier ; B : onglets + tableaux) ; choix de Faycal : mélanger. Spécification : `docs/superpowers/specs/2026-11-14-dossier-onglets-design.md`.
- **Décision** :
  - Six onglets (Aperçu, DCE, Analyse, Mémoire, Documents, Export) ; l'onglet ouvert dans l'adresse (`?onglet=`) ; sans paramètre, l'onglet par défaut (DCE tant qu'aucun DCE n'est prêt, sinon Aperçu) est choisi **une fois, au chargement**.
  - Les onglets DCE, Analyse, Mémoire et Documents restent montés et cachés (le suivi en arrière-plan continue) ; l'Aperçu et l'Export se montent quand on les ouvre (données fraîches).
  - `GET/PATCH /bids/{id}` renvoient l'avancement (`progress`, calculé à la lecture) ; l'analyse renvoie la police imposée lue dans les contraintes de forme.
  - L'analyse écrit un **titre court** par point de vigilance (prompt `extraction_dce` 0.4.0) ; pour une analyse antérieure, le début de la phrase.
  - Briques réutilisables dans `apps/web/components/blocks.tsx` (onglets, bloc à déplier, case, pastille de niveau, tableau) ; règles sans écran dans `apps/web/lib/dossier.ts`, testées.
- **Alternatives écartées** : A seule (la page reste longue) ; B seule (pas de résumé avant d'ouvrir l'analyse) ; garder tous les blocs ouverts.
- **Statut** : validé (livré). Suite : les mêmes briques sur les autres pages (P4-10).

## ADR-048 — « Ce qu'il manque » : guider l'entreprise vers la donnée qui manque

- **Date** : 2026-11-15
- **Contexte** : en réunion, Abdraouf (ENG PRO) a vu l'analyse et le mémoire ; ce qui l'a inquiété, ce sont les « [À COMPLÉTER] » éparpillés, sans savoir combien il en reste ni où saisir chaque donnée. Il veut que compléter soit le plus facile possible. Spécification : `docs/superpowers/specs/2026-11-15-ce-qui-manque-design.md` (approche « mélange » choisie par Faycal).
- **Décision** :
  - La liste des manques est **calculée à la lecture** (`GET /bids/{id}/missing`) depuis le texte des chapitres de la dernière version du mémoire et les documents pré-remplis : elle reste juste après une modification à la main. Deux écritures d'un même manque partagent une clé (`marker_key`). Les manques des documents que le profil ne peut pas combler (nom de l'acheteur, lieu et date de signature) restent dans l'onglet Documents.
  - Le tiroir de chaque manque vient de l'IA (prompt `generation_memoire_chapitre` 0.4.0 : `to_complete` en `{text, kind}`), rangé dans les signalements du chapitre ; des mots-clés en secours (`app/domain/missing.py`).
  - Répondre et retirer modifient les chapitres **sans IA** (révision « edited »). Compléter passe par une tâche de fond et le prompt `completion_repere` : le modèle ne voit et ne renvoie que la phrase (ou la ligne, ou la cellule) qui contient le repère ; le serveur la recolle, refuse une phrase qui garde le repère ou contient un nombre ou un nom absent des données (contrôles de `check_chapter`), et laisse un chapitre modifié entre-temps (révision « generated », consigne « Complété : … », modèle et version du prompt de la complétion). Chaque demande est suivie dans `marker_fills`.
  - Action payante `marker_fill` « Compléter une information », 0 crédit par défaut, remboursée en cas d'échec ; tâche IA `marker_fill` (modèle de rédaction par défaut, réglable).
  - Front : bloc « Ce qu'il manque » en haut de l'onglet Mémoire, fenêtre d'ajout qui reprend les formulaires du profil, carte « Avant la rédaction » si le profil est vide, ligne de l'Aperçu, lien « Compléter maintenant » dans l'Export.
- **Alternatives écartées** : ouvrir la page Profil puis régénérer le chapitre (on quitte le dossier, la réécriture coûte et écrase les retouches) ; réponse sur place seulement (le profil ne s'enrichit pas) ; rapprochement « flou » des manques (risque de mélanger deux questions).
- **Statut** : validé. Suite : le cadre de réponse de l'acheteur (Q19), sur un vrai fichier.
- **Complément (2026-11-23, essai d'ENG PRO sur Louison Bobet)** : Faycal a rempli « Ajouter dans Moyens humains » pour « effectif affecté à chaque bâtiment et volume horaire hebdomadaire », sans que la phrase soit complétée : le profil ne porte que qualification, nombre et précisions. Désormais un manque qui parle de ce marché (mots du marché, d'un bâtiment, d'un site, d'une affectation ou d'un planning, `answersHere` dans `apps/web/lib/missing.ts`) ouvre d'abord la case de réponse ; le profil reste proposé en lien. Chaque case de réponse montre en gris un exemple adapté (`answerExample`, règles fixes, sans IA ni crédit), et les formulaires du profil un exemple par case. Écarté : faire écrire l'exemple par l'IA à la rédaction (un appel de plus, et le risque qu'un exemple passe pour une donnée de l'entreprise).

## ADR-049 — Chiffrage : remplir le fichier de prix de l'acheteur

- **Date** : 2026-11-15
- **Contexte** : sur le marché 26020M (Rillieux-la-Pape), Abdraouf ne trouvait pas les prix : les BPU, DPGF et DQE étaient écartés de l'analyse (« chiffrage hors périmètre ») et le mémoire restait plein de `[À COMPLÉTER]` sur les heures. Il veut que Pilao lui remplisse le DQE. Faycal a demandé d'avancer sans questions ; spécification : `docs/superpowers/specs/2026-11-15-chiffrage-design.md`.
- **Décision** :
  - Taux de l'entreprise (`pricing_rates`) : taux horaire HT, majorations nuit / dimanche / férié.
  - Une `price_sheets` par fichier de prix : l'IA (tâche `price_read`, prompt `lecture_bordereau_prix`) lit le classeur cellule par cellule et propose les lignes ; le serveur garde seulement les cases que le fichier confirme (jamais une formule ni un libellé) et lit lui-même les quantités. Action payante `price_read`, 1 crédit par défaut, remboursée en cas d'échec, lectures bloquées fermées par le balayage.
  - Prix = heures × taux, prix saisi, ou taux + majoration pour un prix à l'heure. Rien de deviné.
  - Le fichier rendu est **celui de l'acheteur**, modifié case par case dans son XML (`exports/xlsx_fill.py`) : openpyxl réécrit tout le classeur et perd les dessins (DPGF de Récamier). Les résultats en cache des formules sont retirés et `fullCalcOnLoad` posé : LibreOffice 24.2 ne recalcule pas sinon (vérifié). `.xls` / `.ods` convertis en `.xlsx` par LibreOffice, signalé. Lien rompu (colonne qui reprend le prix par `=B5` sauf sur une ligne à valeur fixe) : le prix y est écrit aussi, et signalé.
  - Les heures saisies vont au mémoire (`dossier_hours` dans les données de l'entreprise, prompt de rédaction 0.5.0, complétion « Ce qu'il manque ») ; jamais un prix.
- **Alternatives écartées** : openpyxl (perd les dessins et images) ; recalcul par LibreOffice puis renvoi de sa copie (change la mise en forme du fichier officiel) ; heures estimées par l'IA (règle 1 : l'IA n'invente pas les moyens de l'entreprise ; estimation par surfaces × cadences prévue, P4-14).
- **Statut** : validé par Faycal (« tu fonces ») ; à relire avec Abdraouf sur le DQE de Rillieux.
- **Complément (2026-11-16, options)** : le DPGF « nettoyage de livraison » rempli par Abdraouf (Lot 20, Bat E) se chiffre au m² et porte une ligne « OPTION : Shampouinage moquette » chiffrée mais notée « PM » (pour mémoire), hors du total de 20 868,70 € HT. Pilao la comptait dans son total (21 924,70 €). Une ligne est maintenant une **option** quand la lecture le dit (`option`, prompt 0.4.0) ou quand son libellé ou sa rubrique commence par « option », « PSE », « variante » ou « prestation supplémentaire éventuelle » (règle du serveur, si la lecture l'oublie). Son prix est écrit dans le fichier ; le total affiché est celui de l'offre de base, celui des options est à part ; ses heures ne vont pas au mémoire. Les formules de l'acheteur décident seules de ce que son propre total compte.


## ADR-050 — Mise en page professionnelle du mémoire

- **Date** : 2026-11-15
- **Contexte** : Abdraouf n'a pas aimé le Word du mémoire (page de garde nue, tableaux en grille noire, titres sans relief). Faycal : « faire un truc très professionnel ».
- **Décision** : page de garde avec bandeau de la couleur de l'entreprise (« MÉMOIRE TECHNIQUE »), logo, objet du marché, encadré clair Acheteur / Référence / Lot / Version, puis « Présenté par » avec les coordonnées **telles que le profil les contient** (adresse, téléphone, e-mail, SIRET, signataire ; rien d'inventé) ; sommaire numéroté souligné ; chaque chapitre ouvert par un bandeau (Titre 1 : lettres blanches sur la couleur de l'entreprise), sections soulignées d'un filet clair ; tableaux à en-tête coloré répété sur chaque page, lignes alternées teintées, filets clairs ; texte justifié (pas dans les tableaux) ; en-tête logo + entreprise + marché avec un filet, pied de page « Mémoire technique — entreprise — Réf. » à gauche et « Page X / Y » à droite. Les autres documents Word (DC1, DC2, listes) profitent des mêmes tableaux, titres et pieds de page. Prompt de rédaction 0.6.0 : introduction qui reprend le besoin, sous-parties, tableaux pour ce qui se compte, courte liste « Nos engagements » qui ne reprend que ce que le chapitre affirme.
- **Alternatives écartées** : une page « Synthèse de nos engagements » en tête (risque de dépasser le nombre de pages imposé par le RC, ex. 10 pages à Rillieux) ; reprendre la mise en page de 2017 d'ENG PRO (titres encadrés surlignés en jaune, datée).
- **Statut** : à faire valider par Abdraouf sur un vrai dossier.

## ADR-051 — Le mémoire rendu dans le cadre de l'acheteur

- **Date** : 2026-11-16
- **Contexte** : à Rillieux-la-Pape (26020M), le DCE contient « Mémoire technique et environnemental.docx » : « Ce cadre doit impérativement être complété par le candidat ; à défaut, son offre sera déclarée irrecevable ». Pilao rendait son propre Word (Q19). Faycal : « on fait le cadre de l'acheteur maintenant ».
- **Décision** :
  - Le cadre est un Word du dernier DCE nommé comme tel (`domain/frame.py`, « cadre », « mémoire », « réponse technique », `#U00e9` des ZIP décodé), typé annexe ou autre.
  - Export `memoir_frame_docx` (`exports/frame_docx.py`) : le fichier de l'acheteur ouvert par python-docx (qui garde styles, en-têtes, pieds, images), « Nom du candidat : ……… » rempli, chaque chapitre inséré **sous** l'encadré (tableau) ou l'intertitre qu'il traite, sans son titre, en mise en forme directe dans la police imposée ; le texte de l'acheteur n'est jamais modifié.
  - Rapprochement chapitres / encadrés : mots communs pondérés (les mots présents dans plusieurs titres de chapitre, comme « au regard du mémoire technique remis par le candidat », comptent peu), sans croisement de l'ordre ; ce qui reste entre deux chapitres placés est apparié dans l'ordre quand les nombres concordent, sinon par famille de mots (environnement / développement durable, moyens humains / personnel…) ; ces rapprochements sont signalés « à vérifier », un chapitre sans place est ajouté à la fin et signalé.
  - Le dossier complet (.zip) porte le mémoire rempli dans le cadre quand il existe ; l'onglet Export le propose en premier.
  - Analyse 0.5.0 : avec un cadre, le plan imposé reprend ses rubriques mot pour mot (un chapitre par encadré).
- **Alternatives écartées** : réponse dans la 2e case de l'encadré (nos tableaux s'y imbriquent mal ; le cadre de Rillieux laisse des lignes vides sous chaque encadré) ; rapprochement par l'IA (une étape payante de plus pour un appariement que les titres donnent presque toujours) ; reconstruire le cadre dans le Word de Pilao (ce n'est plus « le cadre fourni »).
- **Statut** : validé par Faycal ; à relire avec Abdraouf sur Rillieux.

## ADR-052 — Consultations d'entreprises : le devis en quelques minutes

- **Date** : 2026-11-17
- **Contexte** : ENG PRO reçoit aussi des consultations privées : Léon Grosse (annexe du lycée Récamier) envoie par e-mail le CCTP et la DPGF de tout le lot 16 « Plâtrerie – Peinture – Plafonds » et demande un devis pour le seul nettoyage (chapitre 12). Abdraouf isole les lignes, retape ses prix au m² et fait son devis à la main. Faycal : « il veut voir ça sur Pilao ». Conception : `docs/superpowers/specs/2026-11-17-consultations-design.md` (façon A, « go with best »).
- **Décision** :
  - Une consultation est un **type de dossier** (`bids.kind = 'consultation'`, contact du client) : mêmes dépôt, onglet Prix et exports que les appels d'offres ; onglets allégés (Aperçu · Documents reçus · Prix · Devis) ; jamais d'analyse du règlement (ni au dépôt, ni à la demande : 422).
  - **« Ma liste de prix »** (`price_services`) : prestation, unité parmi neuf, prix HT, description. À la lecture d'un fichier de prix (même crédit), une seconde petite étape d'IA (`rapprochement_prestations`) rapproche lignes et prestations ; le serveur garde seulement les identifiants connus **de même unité** et pré-remplit les cases vides (`entries[ligne].service_id`), jamais celles déjà saisies.
  - **Rubriques mises de côté** (`price_sheets.excluded_sections`) : dans une consultation, toute rubrique sans ligne rapprochée l'est d'office (aucune si rien n'est rapproché) ; ses lignes ne sont ni remplies, ni comptées, ni manquantes. Un appel d'offres ne met rien de côté d'office. Complément du 2026-11-18 (essai d'Abdraouf sur la DPGF Récamier, 13 rubriques) : une liste déroulante à choix multiples « Rubriques que vous chiffrez » remplace la case de chaque rubrique, et seules les rubriques cochées s'affichent.
  - **Le devis** (`quotes`, un par dossier, `D-AAAA-NNNN` par entreprise et par année, numéro tiré sous le verrou de l'entreprise) : le tableau vient de l'onglet Prix (le fichier prêt au plus grand total), il attend tous les prix ; « Prestations comprises » : les pages du CCTP qui nomment les rubriques chiffrées (mots des rubriques et désignations, 10 pages et 30 000 caractères au plus) sont envoyées à l'IA (`devis_prestations`), chaque puce doit citer une page envoyée, sinon elle est écartée. Action payante `quote_draft` (1 crédit, remboursé en cas d'échec, travail bloqué fermé par le balayage) **seulement quand un CCTP est lu** ; refaire les fichiers (validité, TVA, puces, nouveaux prix) est gratuit. Word (`exports/quote_docx.py`, style du mémoire), PDF par LibreOffice, ZIP avec le fichier du client rempli, faits ensemble par le worker.
- **Alternatives écartées** : une rubrique « Consultations » à part (refait le dépôt, les prix et les exports) ; rapprochement par mots-clés seuls (« Nettoyage général avant OPR » / « Nettoyage de fin de chantier » : synonymes que seule l'IA rapproche) ; un prix d'une autre unité converti (m² ↔ heure : aucune base sûre) ; numéroter avec une séquence PostgreSQL (une par entreprise et par année : le verrou de l'entreprise suffit).
- **Hors lot** : le CRM (suivi des devis envoyés, relances), l'envoi du devis par e-mail depuis Pilao, un devis sans fichier de prix (lignes saisies à la main), l'import Excel de la liste de prix.
- **Statut** : construit ; à essayer avec Abdraouf sur la consultation Récamier.

## ADR-053 — Le dossier guidé : une étape à la fois, l'analyse en notes

- **Date** : 2026-11-23
- **Contexte** : Faycal trouve la plateforme compliquée (« looks so complicated ») : sept onglets, un Aperçu chargé, une analyse en huit blocs. Il retient la maquette du dossier guidé (artefact « Maquette du dossier guidé », « oui srrt ça dans le dossier ») et ajoute : « ce qui est trop, c'est l'analyse, si on peut la réduire à juste des notes ».
- **Décision** :
  - La page du dossier montre les **chiffres clés**, la **barre des étapes** et la carte **« Prochaine étape »** ; l'onglet Aperçu disparaît. Les étapes et la prochaine chose à faire sont des fonctions pures (`apps/web/lib/guide.ts`) lues dans l'avancement calculé par le serveur.
  - **Aucune étape ouverte par défaut** : le détail s'ouvre au clic (les étapes restent des onglets ARIA, `?onglet=` garde ses noms : `export` pour « Envoi »). Une étape déjà ouverte reste ouverte au clic.
  - **« Prix » seulement si le DCE a un bordereau** : l'avancement du dossier porte `price_files` (fichiers de prix affichés : un Excel cache son jumeau PDF, `pricing.shown_price_files`) et `prices_ready` (chaque fichier lu et sans ligne sans prix).
  - **L'analyse en notes** (`apps/web/lib/notes.ts`) : une ligne par chose à savoir, chacune avec sa source (règle 2) ; les points « à noter » sont seulement comptés ; « Voir l'analyse complète » ouvre les blocs de l'ADR-047, qu'un rappel ouvre aussi directement.
  - Dernière étape « Envoi » : le dossier complet, puis « J'ai déposé mon offre » (statut « déposé ») ; le résultat et le temps passé y sont. Pilao ne dépose jamais à la place de l'entreprise (règle absolue).
  - Consultation : la carte « La consultation » en haut, les étapes Documents reçus · Prix · Devis, « J'ai envoyé le devis ».
- **Alternatives écartées** : un assistant pas à pas qui bloque l'étape suivante (Abdraouf saute souvent des étapes : prix avant le mémoire) ; ouvrir l'étape en cours par défaut (c'est ce qui rendait la page chargée) ; résumer l'analyse par l'IA (une étape payante de plus, et des notes sans source).
- **Statut** : construit ; à faire essayer à Abdraouf.

## ADR-054 — Le DCE déposé en plusieurs fois, l'analyse au feu vert

- **Date** : 2026-11-23
- **Contexte** : sur un DCE d'AWS (Loire, CG42), Faycal télécharge plusieurs ZIP et un dossier « Pièces communes ». Glisser le dossier ne déposait rien (Pilao ne recevait que des fichiers) ; un fichier d'un format non lu faisait refuser tout le dépôt ; ajouter le RC oublié créait une version 5 d'une seule pièce, « 6 supprimées » ; et l'analyse partait dès le premier dépôt, avant les pièces manquantes. « Je veux pouvoir ajouter des fichiers avant de commencer l'analyse, même un par un ; et choisir : nouvelle version, ou document manquant de la version précédente. »
- **Décision** :
  - Dépôt : les dossiers glissés sont parcourus (`collectFiles`), les fichiers choisis un par un s'additionnent (`mergeFiles`), 200 fichiers par dépôt ; un fichier non lu est listé (« format non lu par Pilao ») au lieu de refuser le lot, seul un lot sans rien de lisible est refusé.
  - `POST /bids/{id}/dce?mode=add` : les fichiers complètent la dernière version lue (`add_files`, `app/services/dce.py`) ; le traitement ne lit que les fichiers déposés pas encore lus (`dce_versions.read_file_ids`), retrouve ce qui vient de chacun (`dce_files.source_file_id`) pour qu'une reprise après coupure ne double rien, signale les doublons, et une archive illisible est listée sans abîmer la version ; `completed_at` date le dernier ajout. `mode=new` (par défaut) reste une nouvelle version comparée à la précédente.
  - `analyse=false` (`dce_versions.auto_analysis`) : le dépôt à la main attend « Lancer l'analyse » (carte du DCE, étape Analyse, « Prochaine étape ») ; le robot garde l'analyse automatique. Des pièces ajoutées après l'analyse proposent « Mettre à jour l'analyse » (`analysisCall`). Une nouvelle analyse est une action payante comme avant.
- **Alternatives écartées** : relire toute la version à chaque ajout (les pièces changeraient d'identité : sources de l'analyse et fichiers de prix perdus) ; garder les fichiers d'un format inconnu (stockage de n'importe quel fichier, sans pouvoir les lire) ; fusionner d'office toute version d'une seule pièce dans la précédente (l'acheteur publie parfois un seul fichier modifié).
- **Statut** : construit ; à essayer par Faycal sur le DCE d'AWS (redéposer les 6 pièces de la version 4 en « pièces oubliées » dans la version 5).

## ADR-055 — Une adresse e-mail pour recevoir les DCE

- **Date** : 2026-11-24
- **Contexte** : le DCE arrive souvent par e-mail (plateforme qui envoie un lien ou les pièces, acheteur ou entreprise générale qui écrit, avis de modification). Le télécharger puis le redéposer à la main dans Pilao est la tâche qui décourage le plus (Faycal, ENG PRO). « Le plus facile possible pour avoir les DCE. »
- **Décision** :
  - Chaque entreprise a son adresse `dce+CODE@pilao.pro` (code de 6 caractères sans 0/o/1/i/l, donné à la première lecture, `organizations.dce_mail_code`), montrée dans le Profil et sous la zone de dépôt du DCE. Une seule boîte Plesk, `dce@pilao.pro`, relue en IMAP toutes les 2 minutes par le worker (`poll_dce_mail_job`, verrou consultatif : une passe à la fois) ; chaque message est effacé de la boîte une fois lu.
  - Rangement (`app/services/inbound_mail.py`) : les pièces jointes passent par l'antivirus et les mêmes formats qu'un dépôt (logos de signature écartés, formats non lus listés) ; le dossier ouvert est reconnu par sa référence (5 caractères au moins, tirets ignorés) ou par tous les mots de son intitulé, jamais au hasard entre deux. Dossier reconnu **sans DCE** : les pièces deviennent sa version 1 (« Reçu par e-mail », `dce_versions.origin = 'mail'`), l'analyse attend le feu vert. Sinon, l'e-mail attend **« À classer »** sur la page Dossiers : « Ranger dans… » (pièces du DCE ou nouvelle version), « Créer le dossier » (nommé d'après l'objet), « Ignorer ». Un e-mail sans pièce jointe : un avis de modification d'un dossier reconnu s'affiche dans l'étape DCE (« C'est noté ») ; un lien seul attend « À classer ».
  - Sécurité : une adresse sans code n'est acceptée que d'un utilisateur de l'entreprise dont le domaine a été vérifié par notre serveur (en-tête `Authentication-Results` le plus haut : DMARC, DKIM ou SPF du domaine de l'expéditeur), et jamais rangée toute seule ; un code inconnu, un inconnu, une entreprise suspendue ou sans le module « Réponse » : message effacé. Message de plus de 60 Mo : seul l'en-tête est lu (« message trop volumineux »). Antivirus indisponible : la passe s'arrête et tout est relu ensuite ; un message illisible est marqué d'un drapeau et laissé dans la boîte. « À classer » est gardé 30 jours, la trace d'un e-mail (contre la double lecture) 180 jours.
  - Administration : « Adresse e-mail des DCE » dans Réglages (interrupteur, refusé sans mot de passe ; mot de passe essayé sur la boîte puis chiffré, code d'authentification redemandé, jamais réaffiché ; « Tester la connexion »). L'adresse n'est montrée aux clients que boîte active et mot de passe enregistré. `python -m app.cli receive-dce-mail message.eml` lit un e-mail comme la boîte.
- **Alternatives écartées** : une boîte par entreprise (création à la main dans Plesk) ; un service d'e-mails entrants (Mailgun…) : un sous-traitant de plus hors du serveur ; identifier l'entreprise par l'expéditeur seul (falsifiable) ; ranger tout seul dans un dossier qui a déjà un DCE (pièce oubliée ou nouvelle version : seule l'entreprise le sait).
- **Statut** : construit ; à mettre en service (boîte `dce@pilao.pro` dans Plesk, mot de passe dans l'admin, essai d'une adresse `dce+…`, `docs/14-deploiement.md` étape 15).

## ADR-056 — Une consultation lue dans ses documents

- **Date** : 2026-11-25
- **Contexte** : sur les deux premières consultations d'ENG PRO (fiches d'intervention de CCTB en PDF), il a fallu recopier le client, le chantier et la référence, puis refaire un DPGF Excel à la main : Pilao ne lisait que les bordereaux Excel, et le texte des postes, dessiné en image dans la fiche, n'était pas lu. Le numéro de devis devait suivre celui du logiciel de l'entreprise, et la ligne de signature répétait « Pour ENG-PRO (E.P.) : ENG-PRO, ENG-PRO ».
- **Décision** :
  - **Les documents d'abord.** « Nouvelle consultation » s'ouvre sur une zone de dépôt (« Créer et lire les documents ») ; le dossier prend le titre « Consultation du JJ/MM/AAAA » (`facts_sources.title = {auto}`) jusqu'à la lecture. Le dépôt d'une nouvelle version d'une consultation lance la lecture ; des pièces ajoutées à la version (« pièces oubliées ») non : « Relire les documents ».
  - **La fiche lue** (`prompts/lecture_consultation.md`, tâche `price_read`) : objet, client (celui qui demande le devis, pas le propriétaire des lieux), son adresse, l'adresse du chantier, contact, e-mail, téléphone, référence du client. Chaque information cite son fichier et sa page ; le serveur (`app/domain/consultation.py`) ne garde que ce que la page porte : l'e-mail tel qu'écrit, le téléphone chiffre pour chiffre, un nom ou une adresse par 70 % de ses mots. Elle remplit un champ vide ou rempli par Pilao, jamais un champ saisi (`bids.facts_sources` : la source de chaque champ, retirée quand l'utilisateur le modifie). Ce que les documents ne disent pas reste vide, en jaune.
  - **Le fichier de prix trouvé par son contenu** : les documents qui portent les lignes et les quantités (DPGF, bordereau, métré, fiche d'intervention) deviennent « DPGF » (`kind_source = 'ai'`, jamais sur un type choisi par l'utilisateur) ; un seul : sa lecture part aussitôt ; plusieurs : l'utilisateur lit celui qu'il veut ; aucun ou un mauvais : « C'est le fichier de prix » / « Ce n'est pas le fichier de prix » dans l'étape Prix.
  - **Un PDF ou un Word se lit** (`prompts/lecture_prix_document.md`) page par page, l'OCR compris, y compris les lignes dessinées en image sur une page qui a du texte (bandes d'image d'une ligne de haut, `app/documents/pages.py`) ; une ligne n'est gardée que si sa page porte ses mots, sa quantité que si elle y est écrite. Les prix vont dans un **DPGF Excel écrit par Pilao** (`app/exports/dpgf_xlsx.py`) : rubriques et sous-totaux, montants en formules, TVA à choisir, options à part, cases jaunes pour les prix manquants (`price_sheets.mode = 'document'`).
  - **Crédits** : la lecture des documents coûte le prix de la lecture d'un fichier de prix et comprend la lecture d'un fichier de prix (`price_sheets.included`) ; si cette lecture échoue, la suivante reste comprise. Crédits épuisés : la lecture attend (`waiting_credits`) ; échec ou interruption : crédit rendu.
  - **Le numéro du devis** se modifie (`quotes.custom_number`) ; vide, c'est celui de Pilao (D-AAAA-NNNN) ; un numéro déjà pris par un autre devis de l'entreprise est refusé. Quand le signataire du profil est le nom de l'entreprise, le devis laisse « Pour ENG-PRO — nom et qualité du signataire : » à remplir à la main.
- **Alternatives écartées** : un formulaire à remplir avant le dépôt (c'était la recopie à faire disparaître) ; reconnaître le fichier de prix par son nom (« FICHE.pdf ») ; garder le PDF du client et y écrire les prix (mise en page imprévisible, rien à calculer) ; une lecture de la fiche gratuite (un appel d'IA de plus à chaque dépôt, sans plafond).
- **Statut** : construit le 25/11 ; à mettre en ligne.

## ADR-057 — Lignes ajoutées au devis, devis forfaitaire, numéro qui suit

- **Date** : 2026-11-30
- **Contexte** : une entreprise consultée doit parfois ajouter au devis une prestation que le fichier du client n'a pas (évacuation des déchets, vitres hautes), ou chiffrer au forfait sans aucun fichier de prix ; Pilao refusait alors le devis (« Lisez d'abord le fichier de prix »). Et la plupart des entreprises numérotent leurs devis à leur façon : le numéro proposé doit suivre le leur.
- **Décision** :
  - **Lignes ajoutées** (`quotes.added_lines`) : désignation, unité (celles de « Ma liste de prix »), quantité, prix unitaire HT, option ; saisies dans l'étape Devis, avant la préparation ou dans le devis prêt, ou reprises de « Ma liste de prix ». Elles suivent les lignes du fichier de prix sous « Prestations complémentaires » et comptent dans le HT, la TVA et le TTC ; le fichier du client n'est pas modifié.
  - **Devis forfaitaire** : sans fichier de prix, les lignes saisies font tout le devis (plus de blocage ; le ZIP ne contient que le devis). Le guide du dossier passe alors les étapes « Documents reçus » (« aucun (forfait) ») et « Prix ».
  - **« Garder dans ma liste de prix »** : la ligne cochée rejoint « Ma liste de prix » (une prestation du même nom et de la même unité prend le nouveau prix ; 100 prestations au plus).
  - **« Afficher seulement le prix global »** (`quotes.global_price`, décoché par défaut) : le Word et le PDF listent les prestations sans prix unitaires et donnent un « Prix global et forfaitaire HT ».
  - **Numéro** : le numéro proposé suit le dernier numéro saisi par l'entreprise (`EG-2026-118` → `EG-2026-119`, zéros gardés, un numéro déjà pris sauté) ; dans une nouvelle année, l'année écrite dans le numéro change et le compteur repart à 1. Sans numéro saisi, celui de Pilao (D-AAAA-NNNN). Le champ reste modifiable ; vide, il revient au numéro de Pilao.
  - Aucun crédit : seule la lecture du CCTP en coûte un, comme avant.
- **Alternatives écartées** : un état « brouillon » du devis pour garder les lignes avant la préparation (un état de plus partout, pour quelques lignes) ; ajouter les lignes au fichier de prix du client (on ne touche pas à son fichier) ; un compteur propre à chaque format de numéro (le dernier numéro saisi suffit).
- **Statut** : construit le 30/11 ; à mettre en ligne.

## ADR-058 — Le CRM, un module de Pilao (lot 1 : ventes)

- **Date** : 2026-12-16
- **Contexte** : les entreprises clientes de Pilao gèrent leurs clients, leurs devis et leurs contrats d'entretien ailleurs (tableur, logiciel de devis, carnet). Une offre reçue le 15/12 (une démonstration d'outil de gestion pour les entreprises de services, menu Aperçu · Ventes · Exécution · Logistique · Chiffres) en donne l'idée ; on n'en reprend ni le code, ni les textes, ni le dessin, et on fait mieux sur ce qu'elle ne peut pas offrir : le lien avec les appels d'offres. Conception : `docs/superpowers/specs/2026-12-16-module-crm-lot1-ventes-design.md`.
- **Décision** :
  - **Un module de Pilao** : `crm` (« CRM ») dans le registre `app/modules.py` (ADR-041), même compte, même base, mêmes formules ; jamais dans les modules par défaut (activé par formule ou entreprise par entreprise dans l'admin) ; aucun appel d'IA, aucun crédit au lot 1. Routes sous `/crm/...` gardées par `require_module("crm")`, tables `crm_*` sous `org_id`.
  - **Un espace par groupe de modules dans le menu** : « Appels d'offres » (veille + réponse) et « CRM ». Un seul bloc ouvert à la fois, celui de la page affichée ; un clic sur l'autre l'ouvre, replie le premier et mène à son accueil (`/tableau-de-bord` ou `/crm`). Le dernier espace utilisé est retenu sur l'appareil (`pilao.espace`) ; après la connexion, `/accueil` mène à l'accueil du bon espace. Une entreprise qui n'a qu'un espace garde le menu à plat. L'espace ne sert qu'à l'affichage : les droits restent ceux des modules.
  - **Un seul registre de devis** : un devis du CRM est un `Quote`, comme celui d'une consultation (ADR-052, 056, 057) : même numérotation (D-AAAA-NNNN, ou celle de l'entreprise qui suit son dernier numéro), même Word et PDF, même tâche `draft_quote`. `quotes.bid_id` devient facultatif ; un devis sans dossier a ses lignes dans `added_lines`, son client (`client_id`), son adresse d'intervention et son objet. L'étape commerciale (`stage` : brouillon, envoyé, accepté, perdu avec sa raison) est distincte de l'état du document (`status`). Les devis des consultations sont dans la liste du CRM (« Consultation ») et se modifient dans leur dossier.
  - **La marge seulement avec tous les coûts** : un coût de revient par ligne, par prestation de « Ma liste de prix » (facultatif), et le coût horaire chargé du profil pour une ligne en heures (`pricing_rates.labour_cost_cents`, envoyé seulement par l'écran du CRM). Une ligne sans coût : « coûts à compléter », jamais un chiffre inventé. La marge n'apparaît jamais sur un document ; un devis avec un fichier de prix n'en a pas.
  - **Contrats d'entretien** (C-AAAA-NNNN) : fréquence, prix par an, facturation, dates, reconduction tacite et préavis ; Pilao calcule l'échéance en cours (un terme dépassé avance d'un an, un 29 février devient le 28) et la date limite de résiliation (échéance − préavis).
  - **Seuils** : un devis envoyé est « À relancer » après **7** jours sans réponse, « Expire bientôt » dans les **7** jours de sa validité ; un contrat est « à renouveler » quand son échéance tombe dans les **90** jours ; le tableau de bord prévient **30** jours avant la date limite de résiliation.
  - **Le lien avec les appels d'offres** (avec les deux modules) : un dossier gagné propose « Créer le contrat dans le CRM » (acheteur devenu client, objet, montant déposé, lieu d'exécution) ; l'acheteur d'un dossier gagné ou d'une consultation chiffrée est retrouvé ou créé comme client (même SIRET, sinon même nom) et le dossier rejoint son historique. Rien ne passe d'une entreprise à l'autre.
  - **Profil d'une entreprise qui n'a que le CRM** : identité, logo, taux et « Ma liste de prix » (routes ouvertes à `reponse` ou `crm`) ; les tiroirs du mémoire (moyens, matériel, références, certifications) restent cachés.
- **Alternatives écartées** : une copie d'un autre CRM installée à côté de Pilao (deux comptes, deux bases, aucun lien avec les dossiers) ; un CRM externe relié par une API (un sous-traitant de plus pour des données commerciales, et le marché gagné ne devient pas un contrat) ; deux registres de devis (deux numérotations à tenir) ; une marge estimée quand un coût manque.
- **Statut** : lot 1 construit le 16/12 ; à mettre en ligne. Lots suivants : 2. Exécution (chantiers, passages, agenda, heures sur téléphone), 3. Chiffres (factures, encaissements, statistiques ; facture électronique par une plateforme agréée), 4. Logistique (commandes, listes à emporter, dépôt).

## ADR-059 — CRM, lot 2 : exécution (équipe, passages, planning, page de l'agent)

- **Date** : 2026-12-16 (construit du 16 au 20/12)
- **Contexte** : après les ventes (ADR-058), une PME de nettoyage doit organiser le travail : qui va où et quand, qui est venu, combien d'heures et de produits, et ce que rapporte vraiment un contrat. Ses agents n'ont pas de compte Pilao et travaillent sur leur téléphone. Conception : `docs/superpowers/specs/2026-12-16-module-crm-lot2-execution-design.md`.
- **Décision** :
  - **Équipe** (`/crm/equipe`) : des agents sans compte (nom, qualification, téléphone, coût horaire chargé facultatif, sinon celui du profil) et des produits (nom, unité, coût unitaire HT), archivés, jamais supprimés. Limites : **500** agents et **500** produits par entreprise.
  - **Le lien personnel de l'agent** : un jeton aléatoire dont seule l'empreinte est gardée (`link_token_hash`) ; montré une seule fois, envoyé par SMS ou WhatsApp, remplacé s'il est perdu (l'ancien ne marche plus), coupé quand l'agent part. Archiver un agent coupe son lien, le retire des plages des contrats et des passages à venir non pointés (ils deviennent « sans agent », donc « À traiter »).
  - **Les passages sont enregistrés à l'avance** sur **8** semaines glissantes (tâche planifiée chaque nuit à 00:35, `plan_visits_job`), plutôt que calculés à la volée : chaque exception (déplacement, remplacement, pointage) se rattache à une ligne. Le rythme d'un contrat est hebdomadaire (**14** plages au plus : jour, heure, durée de **15** à **1440** minutes, agents) avec « toutes les N semaines » (**1** à **52**) ; pas de « le 15 du mois ». Jours fériés : « pas de passage » ou « maintenu » ; « décaler » se fait à la main. Changer le rythme, les dates ou l'état du contrat recrée les passages futurs intacts ; ceux déplacés à la main, pointés, annotés ou avec des produits restent. Sans reconduction tacite, rien après la fin du contrat.
  - **Chantiers** (`/crm/chantiers`) : un travail ponctuel avec une ou plusieurs dates ; « Planifier le chantier » sur un devis accepté (un second clic ouvre le même) ; le premier pointage le met « En cours » ; « Terminer » marque faites les dates pointées et annule les autres.
  - **Planning** (`/crm/planning`) : « Aujourd'hui » (passages, faits, en cours, en retard après **15** minutes sans arrivée, à l'heure de Paris) et « Semaine » (agents × 7 jours, ligne « Sans agent », liste par jour sur téléphone) ; un passage s'ouvre dans un panneau : le déplacer ou le réaffecter, l'annuler, le rétablir, le marquer fait, corriger un pointage (« corrigé » affiché), noter des produits (**30** lignes au plus). Un agent qui a pointé reste sur un passage déplacé.
  - **La page de l'agent** (`/a/{jeton}`, routes publiques `/agent/{jeton}/...`) : sans compte ni mot de passe, sans cookie, jamais indexée, adresse jamais transmise à un autre site (`no-referrer`) ; aujourd'hui et les **6** jours suivants (et la veille tant que le départ manque) ; « J'arrive » puis « Je pars » (un double appui garde le premier), une note et les produits utilisés après l'arrivée, le jour du passage ou le lendemain. Jamais un prix, un coût, une marge, ni le téléphone ou l'e-mail du client. Un lien inconnu, coupé, d'un agent archivé, d'une entreprise suspendue ou sans CRM reçoit la même réponse (« Ce lien ne fonctionne plus… »).
  - **Hors ligne** : un appui sans réseau est gardé sur le téléphone avec son heure et renvoyé au retour du réseau (et toutes les 30 secondes) ; l'API garde l'heure de l'appui si elle tombe le jour du passage (ou le lendemain pour un départ après minuit), n'est pas dans le futur et date de moins de 24 h, sinon l'heure de réception.
  - **Marge réelle** (fiche contrat « Suivi », chiffres d'un chantier) : heures pointées × coût horaire de l'agent (sinon le coût chargé du profil) + produits × leur coût ; sur la période (les 365 derniers jours jusqu'à hier, jamais avant le début du contrat) face au prix par an au prorata. Un coût manquant : « coûts à compléter », jamais un chiffre deviné ; sans heure pointée sur la période (contrat commencé aujourd'hui, rien pointé), pas de marge (« — ») plutôt qu'un 100 % trompeur. À côté : la marge prévue au devis et les heures du chiffrage d'un marché gagné.
  - **Tableau de bord** : carte « Aujourd'hui » ; « À traiter » ajoute les passages non pointés des **7** derniers jours et les passages sans agent des **7** prochains jours.
  - Pas de géolocalisation ni de photo ; tous les utilisateurs de l'entreprise gèrent l'équipe et le planning ; aucun appel d'IA, aucun crédit. Tables `crm_agents`, `crm_products`, `crm_slots`, `crm_projects`, `crm_visits`, `crm_visit_agents`, `crm_usages` sous `org_id` (migration `0039`).
- **Alternatives écartées** : une application mobile à installer (un agent change souvent de téléphone, et les magasins d'applications ajoutent des semaines) ; un compte par agent (mot de passe oublié chaque semaine) ; des passages calculés à la volée (un déplacement ou un pointage n'aurait pas de ligne où s'accrocher) ; la géolocalisation (données personnelles des salariés, déclaration et information à prévoir, pour peu de gain).
- **Statut** : construit ; à mettre en ligne. Lots suivants : 3. Chiffres, 4. Logistique.

## ADR-060 — CRM, lot 3 : chiffres (factures en Factur-X, encaissements, statistiques, heures pour la paie)

- **Date** : 2026-12-20
- **Contexte** : après les ventes (ADR-058) et l'exécution (ADR-059), une PME de nettoyage doit facturer ce qu'elle a vendu et fait, encaisser, relancer, savoir ce qu'elle gagne et donner les heures à son gestionnaire de paie, sans un second logiciel. La démo d'un concurrent (Paperfix) a servi d'inspiration, sans copie. La facture électronique devient obligatoire à la réception (septembre 2026) puis à l'émission pour les PME (septembre 2027). Conception : `docs/superpowers/specs/2026-12-20-module-crm-lot3-chiffres-design.md`.
- **Décision** :
  - **Approche A** : les factures sont faites dans Pilao, au format **Factur-X** (PDF/A-3 avec le XML EN 16931 joint, profil `en16931`, XML validé par le schéma) ; le raccordement à une plateforme agréée vient plus tard (`docs/13`). Approches écartées ci-dessous.
  - **Sources** : un contrat (une période : mois, trimestre, année, en fin de période par défaut ou en début, au prorata d'une période commencée), un devis accepté (acompte en pourcentage ou en montant, situation selon l'avancement global, solde ; acompte + situations + solde = le convenu), un chantier au temps passé (heures pointées × prix de l'heure du devis, sinon le taux du profil ; produits au prix de vente, sinon coût + majoration du profil ; une ligne sans prix est signalée sans bloquer), une facture libre. **100** lignes au plus, un taux de TVA par ligne (**20 ; 10 ; 5,5 ; 2,1 ; 0 %**), totaux ventilés par taux ; franchise en base et autoliquidation (sous-traitance du BTP) : pas de TVA.
  - **Brouillons de la nuit** : chaque nuit (00:50 UTC), un brouillon pour chaque période de contrat due depuis **31** jours au plus, contrats actifs seulement ; `invoiced_through` ne recule jamais : un brouillon supprimé n'est pas recréé, l'utilisateur le refait à la main (« Facturer une période »). Jamais émis ni envoyé seul.
  - **Numéro à l'émission**, pas à la création : `{préfixe}-{AAAA}-{NNNN}` (préfixe `F` par défaut, 1 à 10 lettres ou chiffres, jamais `AV`), avoirs `AV-{AAAA}-{NNNN}` ; suite sans trou sous le verrou de l'entreprise ; un numéro de départ plus bas que le dernier émis est refusé. Les mentions obligatoires (identité, SIREN, TVA, capital, RCS, IBAN, pénalités, indemnité de **40 €** pour un client entreprise ou public, médiateur pour un particulier) sont copiées à l'émission ; une mention manquante bloque l'émission (« À compléter avant d'émettre »), jamais inventée.
  - **Une facture émise ne change plus** (409 `invoice_issued`) ; seul un brouillon se supprime. Correction : **avoir total** (« Annuler par un avoir »), refusé tant que des paiements existent (pas d'avoir partiel), puis « Copier en brouillon ».
  - **Fichier** fait dans le worker (Word, puis LibreOffice en PDF/A-3, puis Factur-X), « Refaire le fichier » en cas d'erreur ; Word et PDF téléchargeables.
  - **Envoi** par e-mail depuis Pilao, sur clic seulement : texte proposé et modifiable, PDF joint, copie à l'utilisateur, « répondre à » l'entreprise ; ou « Marquer comme envoyée » ; acheteur public : « Déposer sur Chorus Pro » (trois étapes à faire soi-même, puis « marquer comme déposée »), n° d'engagement et code service portés par le contrat ou la facture.
  - **Encaisser et relancer** : paiements (date jamais dans le futur, jamais plus que le reste) ; états Émise, Envoyée, Payée en partie, Payée, Annulée, et « En retard » après l'échéance (délai de **30** jours par défaut, 0 à 60) ; relance proposée à échéance **+7** puis **+21** jours, dans « À traiter » ; historique des relances.
  - **Exports** : la liste en Excel ; « Export comptable » d'une période (un an au plus) : Excel, ventes par taux (CSV), encaissements (CSV).
  - **Statistiques** (`/crm/statistiques`) : **le CA est celui des factures émises** (avoirs déduits), jamais un prix de contrat étalé ; le récurrent des contrats est montré à part ; coût réel et marge réelle (un coût manquant : « à compléter »), CA par mois en barres empilées (contrats, devis et chantiers, factures libres), sources, 10 premiers clients, rentabilité par contrat et chantier, heures par agent, devis, contrats ; export Excel.
  - **Heures pour la paie** (Équipe → « Heures ») : par agent et par mois, heures dont **nuit (21 h – 6 h)**, dimanche et jours fériés, lues minute par minute à l'heure de Paris ; un pointage sans départ est « à corriger » ; aucun montant de paie ni majoration ; export Excel.
  - **Ailleurs** : copie d'un devis (client au choix), marge moyenne pondérée par le montant, budget consommé d'un chantier (coût réel face au coût prévu du devis), indicateurs des contrats (passages faits / prévus), « Facturé sur 12 mois » et « À encaisser » des clients, médiateur sur le devis d'un particulier, vue « Mois » du planning, tableau de bord (À facturer, À encaisser dont en retard, Encaissé ce mois, CA de l'année face à l'an dernier à la même date, chantiers en cours).
  - Aucun appel d'IA, aucun crédit ; l'agent n'a aucune route vers les factures. Tables `crm_invoices`, `crm_invoice_payments`, `crm_invoice_reminders`, `org_billing_settings` sous `org_id` (migration `0040`).
- **Alternatives écartées** : un logiciel de facturation externe qui émet (abonnement de plus, ressaisie, plus de lien facture ↔ chantier) ; raccorder dès maintenant une plateforme agréée (aucun partenaire ni contrat aujourd'hui, l'émission n'est obligatoire qu'en 2027) ; un numéro dès le brouillon (trous dans la suite à chaque brouillon supprimé) ; un CA calculé sur les prix des contrats (ne correspond à aucune facture, le comptable ne le retrouve pas).
- **Statut** : en ligne le 20/12. Lot suivant : 4. Logistique (ADR-061).

## ADR-061 — CRM, lot 4 : logistique (stock du dépôt, commandes aux fournisseurs, listes « à emporter »)

- **Date** : 2026-12-21
- **Contexte** : une PME de nettoyage perd du temps et de l'argent quand elle tombe à court (sacs, papier), commande trop tard ou deux fois, et quand un agent revient au dépôt pour un oubli. Les produits du lot 2 n'avaient ni stock, ni fournisseur. La démo d'un concurrent (Paperfix : écrans Commandes, À emporter, Dépôt) a servi d'inspiration, sans copie ; chez lui la liste « à emporter » se crée à la main chaque jour. Conception : `docs/superpowers/specs/2026-12-21-module-crm-lot4-logistique-design.md`.
- **Décision** :
  - **Approche A** : les listes « à emporter » se font **depuis le planning**, un seul stock (le dépôt). Chaque contrat et chaque chantier a une **liste type** (article, quantité, rythme : à chaque passage, au 1er passage de la semaine ISO, au 1er passage du mois ; **50** lignes au plus ; « Reprendre la liste d'un autre contrat »). La liste d'un passage = les lignes de sa liste type qui tombent sur lui + les lignes ajoutées par le bureau (**30** au plus) + les **manques signalés** de son contrat ou chantier pas encore chargés (au premier passage prévu après celui où ils sont signalés, jamais ce passage-là) ; calculée à la lecture, un même article se lit sur une ligne.
  - **Stock** (`/crm/stock`, l'onglet Produits d'Équipe y passe) : un article a une sorte (**produit** qui se consomme, **matériel** qui part et revient, jamais décompté ni noté dans les produits utilisés d'un passage, sa valeur fausserait la marge), un fournisseur et sa référence, un rangement en texte libre trié dans l'ordre naturel (A1, A2, A10, B1), la quantité au dépôt, un seuil et une quantité habituelle à commander. Besoin sur **7** jours (aujourd'hui à J+6) tiré des listes des passages prévus ; « à commander » quand au dépôt − besoin + en commande < seuil (< 0 sans seuil) ; quantité proposée = besoin + seuil − au dépôt − en commande, arrondie, au moins la quantité habituelle. Le stock **peut passer sous zéro** (« à compter »), il ne bloque jamais un agent. Compter, faire l'inventaire (seules les cases remplies comptent), corriger avec un motif ; chaque changement est un mouvement (Reçu, Chargé, Rapporté, Inventaire, Correction), lus par **50**.
  - **Commandes** (`/crm/commandes`) : fournisseurs (contact, e-mail, téléphone, délai, **200** au plus, archivés jamais supprimés s'ils ont des commandes) ; brouillon sans numéro (dépôt ou chantier, adresse et date proposées, lignes d'article ou libres, **100** au plus, HT seulement) ; « Préparer les commandes » fait un brouillon par fournisseur avec les articles à commander (un brouillon ouvert est complété, jamais commandé deux fois ; « sans fournisseur » listé à part) ; « Passer la commande » donne **BC-AAAA-NNNN** sous le verrou de l'entreprise (C- est aux contrats) et le worker fait le bon de commande (Word, PDF) ; « Envoyer par e-mail » sur **clic seulement** (chemin des factures du lot 3) ou « Commandée autrement » ; réception partielle ligne par ligne ou « Tout reçu », jamais plus que le reste ; un prix différent propose de mettre à jour le coût de l'article (coché par défaut) ; « Corriger la quantité reçue », « Clore » (reste non livré), « Annuler » (rien de reçu) ; « En retard » après la date souhaitée.
  - **Chantier** : une commande livrée sur un chantier ne touche pas le stock ; ses lignes reçues × prix entrent dans le coût réel et la marge du chantier (fiche et Statistiques) ; la fiche liste ses commandes.
  - **Charger** : cocher « chargé » note la quantité, l'heure et qui, et sort un **produit** du dépôt ; décocher le défait ; « Rapporté au dépôt » rend une quantité ; un manque chargé est soldé. `/crm/a-emporter` : 7 jours, une liste par agent (plus « Sans agent »), Matériel puis Produits dans l'ordre des rangements, « 2 pour Les Pins, 1 pour Mairie », « Imprimer ». Deux agents d'un même passage voient les mêmes lignes.
  - **Téléphone de l'agent** (`/a/{jeton}`) : « À emporter » d'aujourd'hui et de demain, une case par article (le réseau est demandé, pas de file hors ligne pour ce geste) ; « Il manque… » sur un passage une fois arrivé (le jour même ou le lendemain, **20** au plus par passage), retirable tant que non chargé. Jamais un prix, un fournisseur ni une commande.
  - **Chargé ≠ utilisé** : le stock suit ce qui sort du dépôt, la marge suit ce qui est noté « utilisé » (lot 2) ; jamais additionnés.
  - **À traiter** : « N articles à commander », « N articles à compter », chaque commande en retard, chaque manque sans passage prévu.
  - Aucun appel d'IA, aucun crédit. Tables `crm_suppliers`, `crm_stock_moves`, `crm_orders`, `crm_order_lines`, `crm_pick_items`, `crm_pick_extras`, `crm_pick_loads` et colonnes de stock sur `crm_products`, toutes sous `org_id` (migration `0041`) ; quantités au dépôt changées sous verrou de la ligne ; journal : commande passée, envoyée, reçue, close, annulée, inventaire, correction.
- **Alternatives écartées** : des listes créées à la main chaque jour (du travail tous les matins, oublis, rien de relié au planning) ; un stock en plusieurs lieux, véhicules et locaux des clients (chaque agent compterait partout, trop lourd pour une PME ; « Il manque… » donne l'essentiel) ; une file hors ligne pour « chargé » (un double chargement au retour du réseau fausserait le stock) ; une alerte « liste du lendemain pas prête » (sonnerait tous les jours ; le manque sans passage la remplace).
- **Statut** : en ligne le 21/12. Suite possible (`docs/13`) : refacturer les consommables au client, factures fournisseurs, stock par véhicule.

## ADR-062 — Heures estimées : les surfaces du DCE et les cadences de l'entreprise

- **Date** : 2026-12-21
- **Contexte** : le chiffrage (ADR-049) attend des heures que l'entreprise calcule à la main : relever les surfaces du CCTP et de ses annexes, les fréquences, diviser par ses cadences, ramener au jour ou au mois de la ligne. C'est le plus long d'un dossier de nettoyage. Conception : `docs/superpowers/specs/2026-12-21-heures-estimees-design.md`.
- **Décision** :
  - **L'IA lit, l'entreprise décide, le serveur calcule.** L'IA relève les zones (local, surface, fréquence, page) ; les cadences sont celles de l'entreprise ; l'heure est une division faite par le serveur, montrée avec son calcul. Aucune cadence n'est proposée, même « moyenne » : c'est une donnée de l'entreprise (règle 1).
  - **« Mes cadences »** (Profil, onglet Chiffre d'affaires) : type de local et m² par heure, **60** au plus ; les types sans cadence d'un dossier se saisissent aussi dans la carte et rejoignent le Profil.
  - **« Lire les surfaces »** (action payante `surface_read`, **1** crédit, réglable dans l'admin) : un seul appel sur les pages du dernier DCE prêt où une surface ou une fréquence est écrite, sauf RC, CCAP et acte d'engagement (tous les documents si les autres n'ont aucune surface : petit marché en un seul document) ; **120 000** caractères au plus, les surfaces d'abord, et la carte dit si le DCE a été coupé. Aucune surface écrite : refusé avant de prendre le crédit. Échec : crédit rendu.
  - **Vérifié par le serveur** : une zone reste si sa page porte le local et la surface ; totaux et sous-totaux écartés ; la même zone dans deux fichiers comptée une fois ; **400** zones au plus.
  - **Une zone se rattache à une ligne de prix** par sa rubrique et sa désignation, donc la même dans le BPU et le DQE ; une désignation répétée dans un fichier est numérotée (`…#2`) et chaque ligne suit la sienne.
  - **Tout ou rien** : une ligne n'a de proposition que si toutes ses zones sont complètes, et l'unité comprise est toujours écrite (« par jour », « par mois »). Une unité non reconnue montre les deux chiffres sans proposer.
  - **Rien sans un clic** : « Reprendre » sur une ligne, « Reprendre toutes les heures » sur les seules lignes vides. Une heure reprise devient une heure tapée : une cadence changée ensuite ne la touche pas. Le mémoire reçoit les heures reprises, jamais un prix.
  - Les heures proposées ne sont pas enregistrées, elles se calculent à la lecture. Tables `productivity_rates` et `surface_reads` sous `org_id` (migration `0042`).
- **Alternatives écartées** : laisser l'IA estimer les heures (elle inventerait) ; des cadences « du métier » proposées par défaut (un prix faux qui a l'air juste) ; la saisie à la main seule (le relevé des surfaces, le plus long, resterait) ; les cadences sur les seules lignes au m² (la plupart des DQE se chiffrent au jour, au mois ou au forfait).
- **Statut** : en ligne le 22/12. Suite possible (`docs/13`) : cadences lues dans un fichier de l'entreprise, temps de trajet et d'installation, heures reprises dans le planning du contrat gagné.

## ADR-063 — « Tous les DCE » : la bibliothèque des DCE dans l'administration

- **Date** : 2026-12-22
- **Contexte** : le DCE n'arrivait que dans le dossier d'une entreprise cliente (ADR-045). L'exploitant veut le DCE de toutes les annonces, pour les télécharger et les analyser à la main. Mesuré ce jour-là sur 31 jours de BOAMP, avis encore ouverts : 136 en nettoyage (52 sur AWS, 44 sur PLACE et Atexo), 1 343 en BTP ; recompté ensuite avec la règle de Pilao : 194 en nettoyage au BOAMP (54 pour le robot, 66 sur AWS), et 31 seulement au TED. Conception : `docs/superpowers/specs/2026-12-22-tous-les-dce-design.md`.
- **Décision** :
  - **Une page de l'administration**, `/admin/dce` : par métier (Nettoyage, BTP, Autres métiers) et par période, ce que le robot a pris, ce qu'il va prendre, et ce qui se prend à la main ; tout se télécharge en un ZIP (un dossier par annonce, une liste Excel).
  - **Le robot prend chaque soir**, à 20 h 10 UTC et jusqu'à 5 h au plus, les avis ouverts des métiers activés, sur PLACE et les sites Atexo connus, **anonymement** et avec les règles de l'ADR-045 (robots.txt, 10 s entre deux pages, jamais de captcha). Nettoyage activé au départ, le reste d'un clic.
  - **Consultation cherchée par sa référence** quand l'avis ne donne que l'accueil d'un site Atexo (plus d'un avis sur trois sur ces sites). `tenders.buyer_reference` est lue à l'import, et demandée une fois à BOAMP pour les avis déjà enregistrés. Jamais au hasard : même référence, même objet, une seule réponse ; sinon l'avis passe à la main, sa page ouverte sur la recherche.
  - Essai du 22/12 sur de vraies annonces ne donnant que l'accueil : en nettoyage 7 sur 7 retrouvées ; tous métiers, 42 sur 49. Les 7 autres (référence absente du site, ou deux consultations du même objet) passent à la main.
  - **Taille d'un DCE** : 256 Mo partout (dossier, « Tous les DCE », robot, e-mail ; 250 avant), sous les 260 Mo de nginx et de ClamAV. Le premier jour, un dépôt de plus de 50 Mo était refusé : la page n'avait pas la limite des DCE. Puis un DCE de 177 Mo : l'antivirus demandait plus de 30 s, délai après lequel Pilao le croyait en panne ; il a maintenant 4 min 30 (ClamAV s'arrête de lui-même à 4 min, nginx à 5).
  - **Quatorze sites Atexo de plus** (`docs/07` § 8), chacun ajouté après un vrai DCE récupéré ; ils servent aussi aux entreprises (« Récupérer le DCE »).
  - **Un DCE par tâche** : la tâche se remet dans la file après chacun, parce que le serveur n'a qu'un travailleur ; l'analyse d'un client attend au plus un téléchargement. Une seule chaîne à la fois, un avis réservé avant d'être visité. Trois échecs sur un site : il se repose une heure. Trois soirs au plus pour un avis, puis il passe à la main avec sa raison.
  - **À la main, une file** : la première annonce est ouverte avec sa page, sa référence et l'aide-mémoire du site ; le fichier déposé part aussitôt et la suivante s'ouvre. Le captcha est tapé par une personne.
  - **Des pièces publiques, d'aucune entreprise** : `tender_dces` (migration `0043`) est une table globale sans `org_id`, comme `tenders` ; les entreprises la lisent depuis l'ADR-064. Fichiers sous `library/dce/`, passés à l'antivirus, jamais dépliés ; effacés 30 jours après la date limite, ou 90 jours après la récupération sans date limite.
  - **La place est comptée** : la base et les fichiers sont sur le même disque. Le robot s'arrête à **20 Go** de DCE, ou quand il reste moins de **5 Go** sur le disque ; « Libérer la place » efface du serveur, sur un clic, ceux déjà téléchargés. La bibliothèque ne va pas dans la sauvegarde de nuit (14 copies) : elle se reprend.
  - **« Seulement les nouveaux »** : un DCE n'est marqué téléchargé qu'une fois le dernier octet du ZIP envoyé.
  - Dépôts, annonces passées ou remises, lancements et réglages sont au journal de l'administration.
- **Alternatives écartées** : un programme sur l'ordinateur de l'exploitant (à installer, ordinateur allumé ; **fait depuis** à sa demande, ADR-105) ; un service qui résout les captchas (contraire à la règle 5) ; donner ces DCE aux clients (Q17, avis d'un juriste d'abord ; **décidé depuis** pour la phase de test, ADR-064) ; acheter les DCE à un agrégateur (à revoir si la part à la main gêne).
- **Statut** : en ligne le 22/12. Limite connue : un DCE modifié par l'acheteur après sa récupération n'est pas repris (« Retirer » le remet dans la liste).

## ADR-064 — Quel DCE prendre d'abord, qui l'attend, et le DCE donné à toutes les entreprises

- **Date** : 2026-12-22
- **Contexte** : « Tous les DCE » (ADR-063) donne la liste, triée par date limite, sans dire ce qui sert à un client. L'exploitant demande : les annonces déjà dans un dossier client d'abord, puis les plus consultées ; une notification quand un dossier client n'a pas son DCE ; et « si je mets le DCE sur cette annonce, il sera disponible pour tout le monde ». Conception : `docs/superpowers/specs/2026-12-22-classement-partage-dce-design.md`.
- **Décision** :
  - **Les DCE de la bibliothèque sont donnés à toutes les entreprises.** Décision de l'exploitant pour la **phase de test** ; l'avis d'un juriste reste à prendre avant l'ouverture commerciale (Q17). Les règles de récupération ne changent pas (règle 5 : jamais de captcha contourné, robots.txt).
  - **Où l'entreprise le trouve** : « DCE disponible » et « Télécharger le DCE » sur l'annonce ; tout seul dans ses dossiers ouverts qui n'ont aucun DCE, et dans chaque nouveau dossier (« Fourni par Pilao le 22/12 », origine `library`). Jamais dans un dossier qui a déjà un DCE.
  - **L'analyse attend un clic** : elle prend des crédits. Le DCE, lui, ne coûte rien à l'entreprise.
  - **Une copie par dossier**, par le chemin d'un dépôt (type, antivirus, quota) : l'entreprise supprime la sienne sans toucher les autres, et rien d'une entreprise n'en rejoint une autre. Un travail `share_dce` par dossier ; un échec ne bloque ni le dépôt de l'administrateur ni « Suivre » : la raison et « Mettre dans le dossier » sont dans l'étape DCE. Un `.rar` ou `.7z` se télécharge seulement. Toutes les 30 minutes, un rattrapage sert les dossiers qu'aucun événement n'a servis (DCE déposé avant ce partage, entreprise réactivée, annonce BOAMP rapprochée du TED plus tard), une seule fois par DCE.
  - **Cinq rangs**, calculés à la lecture : Urgent (dans un dossier client ouvert sans DCE), Demandé (ouverte ou suivie, les plus demandées d'abord), Proposé (score au moins égal au seuil d'alerte de l'entreprise), Avec le temps, Trop tard (moins de 3 jours, sauf Urgent). Dans un rang, la date limite la plus proche. Le robot du soir suit le même ordre.
  - **« Consultée »** : la première fois où une entreprise ouvre l'annonce, son dossier de consultation ou son DCE, ou la suit (`tender_matches.viewed_at`, migration `0044`). Une annonce écartée ou une entreprise suspendue ne compte pas.
  - **L'administration ne voit que des nombres**, jamais quelle entreprise travaille sur quelle annonce : c'est une information commerciale.
  - **La cloche** : une ligne par annonce Urgente, tous métiers, relue chaque minute. Rien n'est enregistré : la ligne part quand le DCE est là ou quand l'annonce est passée ; une annonce passée revient si un client la suit ensuite.
  - Le même contrat au BOAMP et au TED partage son DCE et ses nombres.
- **Alternatives écartées** : lire les dossiers directement dans la bibliothèque, sans copie (un fichier retiré ou périmé disparaîtrait d'un dossier en cours) ; une analyse faite une fois et partagée (la règle 3 et les crédits sont par entreprise ; à revoir) ; une table de notifications avec « lu / non lu » (elle dirait encore d'agir quand le DCE est déjà là) ; compter les affichages de la liste comme des consultations (toutes les annonces seraient « consultées »).
- **Statut** : en ligne le 22/12. Limites connues : un DCE modifié par l'acheteur n'est pas suivi dans la bibliothèque ; pas d'e-mail à l'entreprise quand son DCE arrive.

## ADR-065 — DCE volumineux : envoi par morceaux, vérification en arrière-plan, plans lus par leur texte

- **Date** : 2026-12-22
- **Contexte** : la plupart des DCE contiennent des plans et dépassent les limites. Un DCE de 177 Mo a été refusé trois fois : la page (50 Mo), l'antivirus (180 s), puis nginx (260 Mo par envoi, réglé à la main dans Plesk). Conception : `docs/superpowers/specs/2026-12-22-dce-volumineux-design.md`.
- **Décision** :
  - **Un DCE part en morceaux de 8 Mo** : la page annonce les fichiers (refus immédiat s'ils sont trop lourds, vides ou si la place manque), envoie chaque morceau, renvoie seulement celui qui a été coupé (5 essais), puis « terminé ». Rien à changer dans Plesk. Trois endroits : « Tous les DCE », l'étape DCE du dossier, « Nouvelle consultation ».
  - **La vérification passe dans un worker à part** (`worker-dce`, files `dce` puis `dce-library`) : plusieurs minutes d'antivirus ne font jamais attendre les analyses et les rédactions, et un DCE d'entreprise passe avant ceux de l'administration. Elle suit ce que faisait la page : type, antivirus, quota et enregistrement par le même chemin qu'un dépôt ordinaire. La page montre « 45 % de 177 Mo », puis « vérification en cours » ; elle peut être fermée. Un refus reste affiché jusqu'à « Fermer » ou un nouvel envoi (7 jours au plus).
  - **Limites** : 1 Go par dépôt ; 3 Go une fois décompressé, 1 Go par fichier du ZIP ; ClamAV 1 100 Mo et 14 minutes, Pilao 15 minutes. Le quota de l'entreprise ne change pas (5 Go).
  - **Un plan se lit par son texte** : une page de PDF plus grande que l'A3 n'est plus passée à l'OCR ni découpée trait par trait. Mesuré sur un A0 de 150 000 traits : 13 s et 532 Mo de mémoire avant, 0,2 s et 117 Mo après.
  - Table `dce_uploads` (migration `0045`) : un dépôt au plus par annonce et par dossier. Les morceaux vont dans `uploads/`, hors de la sauvegarde ; un envoi abandonné est effacé après 6 heures. Les anciennes routes en un seul envoi restent, à 256 Mo.
- **Mesuré** (machine de développement, à revoir sur le serveur) : un DCE de 176 Mo déposé depuis la page, 12 plans et 4 pièces, 23 morceaux, vérifié par ClamAV en 28 s, lu en 6 s ; 757 Mo vérifiés en 233 s.
- **Alternatives écartées** : monter la limite de nginx (réglage à la main dans Plesk, un envoi de 15 minutes recommencé à la moindre coupure) ; envoyer directement vers un stockage S3 (le pilote range les fichiers sur le disque) ; ne pas vérifier les gros fichiers (ces DCE sont donnés à toutes les entreprises).
- **Statut** : fait. Limites connues : un plan scanné sans texte n'est pas lu ; un DCE prend environ deux fois sa taille dans un dossier (le ZIP et ses pièces) et la sauvegarde de nuit en garde 14 copies (Q30).

## ADR-066 — Le droit « Voit les prix », la recherche du CRM et les filtres dans l'adresse

- **Date** : 2026-12-22
- **Contexte** : premier des quatre lots de l'assistant vocal (maquette et plan approuvés le 22/12). L'assistant répondra selon les droits du compte : il faut donc un droit sur les prix, décidé par le serveur, une recherche par nom et par date, et une adresse pour chaque liste filtrée. Les trois servent aussi sans l'assistant. Conception : `docs/superpowers/specs/2026-12-22-droit-prix-recherche-design.md`.
- **Décision** :
  - **Une seule case, « Voit les prix »**, par collaborateur et sur l'invitation (`users.sees_prices`, vraie au départ, migration `0046`). Un administrateur voit toujours les prix. Un changement s'applique à la requête suivante et est noté dans le journal (`set_sees_prices`).
  - **Le serveur décide, en deux temps.** Les écrans faits de prix sont fermés (403 `prices_hidden`) : devis, factures, commandes et fournisseurs, statistiques, chiffrage, taux, liste de prix, création et modification d'un contrat. Partout ailleurs, un **masque à la sortie de l'API** vide toute clé en `_cents` ou `_bp` : une route ajoutée demain est masquée sans y penser. Un fichier fait de prix (devis, facture, bon de commande, bordereau rempli) ne se télécharge pas, même par son identifiant.
  - **Modifier sans voir ne perd rien** : un agent ou un article modifié par ce compte garde son coût, son prix et son fournisseur.
  - **Ce que le droit ne couvre pas** : les montants publiés par un acheteur (annonces, DCE) et ceux que l'entreprise déclare aux acheteurs (références, chiffre d'affaires du DC2). L'écran des utilisateurs le dit.
  - **Les écrans n'affichent jamais « 0 € » ni une case vide** à la place d'un montant caché : la colonne, la tuile ou l'étape disparaît. Le dossier d'appel d'offres n'a plus d'étape « Prix » ; sa dernière étape dit que le bordereau n'est pas rempli. Une consultation s'arrête aux documents reçus.
  - **Recherche** : chaque mot suffit, dans n'importe quel ordre, sans accent ni majuscule. `GET /crm/search` cherche partout à la fois (barre « Rechercher » du tableau de bord du CRM) ; `q`, `from` et `to` sur les listes.
  - **Filtres dans l'adresse** (`?filtre=`, `?q=`, `?du=`, `?au=`, `?annee=`) : un rechargement, « Précédent » ou un lien gardent la liste ; l'assistant ouvrira ces adresses.
- **Alternatives écartées** : masquer dans chaque service (un oubli montre un prix) ; fermer tout le CRM à ces comptes (la personne au planning n'aurait plus rien) ; un tableau de droits par module (à revoir si un client le demande).
- **Statut** : fait. Limites connues : un montant écrit à la main dans un texte (une note, l'objet d'un chantier) n'est pas masqué ; les compteurs en tête de liste ne suivent ni la recherche ni les dates ; la recherche ne lit pas le texte des documents.

## ADR-067 — Le DCE d'une annonce, fichier par fichier, et un envoi qui ne repart jamais de zéro

- **Date** : 2026-12-22
- **Contexte** : en « Tous les DCE », un DCE de 77 Mo déposé à la main « n'a pas complété », et l'exploitant ne voyait ni quels fichiers partaient, ni ce qui était arrivé. Reproduit en local, trois causes : (1) après un premier fichier, la page ouvrait l'annonce suivante, et le deuxième fichier du même DCE tombait sur **la mauvaise annonce**, les deux affichées « récupérées » ; (2) l'avancement ne bougeait qu'après un morceau entier de 8 Mo : à 1 Mb/s, « 0 % » pendant plus d'une minute ; (3) une coupure de 45 s faisait abandonner l'envoi et **effacer** ce qui était arrivé.
- **Décision** :
  - **Un DCE est une liste de fichiers**, plus un ZIP fermé. Les ZIP sont ouverts à l'arrivée, chaque fichier gardé séparément avec son dossier, sa taille et son type (`tender_dce_files`, migration `0047`). Le type vient du nom, sinon du texte de la première page. Aucun appel d'IA.
  - **« DCE complet » est un geste.** Tant qu'il n'est pas fait, le DCE est un brouillon (`draft`) : rien n'est donné aux entreprises, et le robot n'y touche pas. L'annonce reste ouverte pendant tout le dépôt ; la suivante s'ouvre après ce clic. Un DCE pris par le robot est complet d'office.
  - **Un envoi par fichier**, deux à la fois, dans une file qui vit au-dessus des écrans de l'administration : un refus n'arrête pas les autres, et on peut changer de page.
  - **Une coupure n'est pas un échec** : le morceau est redemandé (1, 3, 8 puis toutes les 20 s, et dès que le réseau revient) sans limite ; seul un refus de l'API efface les morceaux. Une erreur du serveur est réessayée environ trois minutes, puis « Réessayer ». Page fermée : les mêmes fichiers (nom, taille, date) redéposés dans les 24 heures repartent des morceaux déjà reçus. Les dossiers des entreprises et « Nouvelle consultation » ont la même reprise, avec « Annuler ».
  - **Morceaux de 2 Mo** au lieu de 8, et l'avancement compté octet par octet : l'écran bouge tout de suite, même à 1 Mb/s, et une coupure coûte 2 Mo au plus.
  - **Ajouter après coup** : un fichier ajouté à un DCE déjà donné rejoint les dossiers clients qui ont reçu ce DCE de Pilao ; un fichier supprimé y reste (l'entreprise a pu travailler dessus).
  - **Téléchargement** : un fichier seul par son lien, plusieurs en un ZIP fabriqué à la volée derrière un lien signé de quelques minutes.
  - **Les DCE déjà gardés** (ZIP fermés) sont ouverts par `open_dces_job`, toutes les 5 minutes sur le worker des gros fichiers ; en attendant, ils restent téléchargeables et donnés comme avant. Les anciennes colonnes restent remplies pour ces lignes, donc un retour à la version précédente les retrouve.
  - **Le déploiement vérifie** qu'un morceau traverse nginx et le pare-feu de Plesk jusqu'à l'API.
- **Mesuré** (machine de développement) : un ZIP de 73 Mo à 1 Mb/s puis 20 Mb/s, coupé 20 s, page rechargée à 51 %, redéposé : seuls 18 morceaux sur 39 renvoyés, 14 fichiers rangés par type.
- **Alternatives écartées** : garder le ZIP et lire sa table des matières à chaque affichage (ni ajout ni suppression sans le refaire) ; un envoi unique pour tous les fichiers (un refus les perdait tous, et rien ne s'affichait avant la fin) ; une bibliothèque d'envoi toute faite (tus, Uppy : un protocole et un serveur de plus pour ce que `dce_uploads` fait déjà) ; retirer un fichier supprimé des dossiers clients (il a pu servir à leur analyse).
- **Statut** : fait. Limites connues : le type d'un fichier ne se corrige pas à la main ; un DCE modifié par l'acheteur n'est pas suivi.

## ADR-068 — Commenter l'analyse : un point repart à l'IA et se corrige sur place

- **Date** : 2026-12-22
- **Contexte** : l'IA relève parfois un point qui ne concerne pas l'entreprise (la visite d'un autre lot, une exigence de toiture dans un marché découpé en petits lots) ou se trompe. L'utilisateur ne pouvait que relancer toute l'analyse, qui refaisait la même erreur. Demande de l'exploitant : écrire un commentaire sous le point, le valider, et que l'IA relise ce point. Conception : `docs/superpowers/specs/2026-12-23-commenter-analyse-design.md`.
- **Décision** :
  - **Un point à la fois** : « Commenter » sous chaque point. Un seul appel (`point_review`, `prompts/relecture_point.md`), 1 crédit, en arrière-plan ; 120 000 caractères au plus, les pages citées et leurs voisines d'abord, puis celles qui portent les mots du point. Le reste de l'analyse ne bouge pas.
  - **Le serveur décide de ce qui change**, pas le modèle. Le DCE le confirme, avec une page vérifiée : le point est corrigé avec sa page. Le DCE n'en dit rien : corrigé sur la parole de l'entreprise, sans page, « D'après votre commentaire ». Le DCE dit le contraire : rien ne change tant que l'entreprise n'a pas cliqué « Garder ma version ». Un « confirmé » ou un « contraire » sans page vérifiable ne vaut que la parole de l'entreprise, et c'est écrit.
  - **Mettre de côté** : seulement la visite, ou un élément d'une liste (exigence, pièce, point de vigilance) ; jamais une rubrique entière.
  - **« Signaler un oubli »** n'ajoute un point de vigilance que si le DCE le porte ; sinon l'entreprise peut le garder quand même.
  - **« Annuler »** remet le point comme avant et oublie le commentaire. Si le même point a été corrigé depuis, il faut annuler la correction la plus récente d'abord.
  - **Toute l'analyse** : « nous répondons seulement au lot 2 » relance l'analyse avec ce commentaire (2 crédits), un bouton par lot quand il y en a plusieurs.
  - **Rien n'est oublié** : les commentaires sont donnés à chaque analyse suivante du dossier (`extraction_dce` 0.6.0), et une rubrique gardée sur la parole de l'entreprise, ou une visite mise de côté, est remise après la lecture. Une exigence mise de côté quitte aussi le plan du mémoire.
  - L'avis Go / No-Go est recalculé ; la date limite et l'acheteur du dossier suivent s'ils venaient de l'analyse, jamais sur ce que l'utilisateur a saisi. Les chapitres déjà rédigés ne changent pas tout seuls : l'écran le dit.
  - Table `analysis_comments` (migration `0048`), avec le point avant et après.
- **Alternatives écartées** : relancer toute l'analyse à chaque commentaire (plus cher, plusieurs minutes, et les autres points changent) ; laisser modifier chaque case à la main (rien ne vérifierait le DCE) ; une discussion libre avec l'IA (c'est le rôle de l'assistant).
- **Statut** : fait, complété par l'ADR-074 (ce que deviennent les commentaires à l'analyse suivante). Limites connues : sur un très gros DCE, « le DCE n'en dit rien » vaut pour les pages relues ; le prompt n'a pas encore été essayé avec un vrai modèle (phase 0).

## ADR-069 — L'assistant : des outils côté serveur, les mêmes à l'écrit et à la voix

- **Date** : 2026-12-23
- **Contexte** : deuxième des quatre lots de l'assistant vocal (maquette et plan approuvés le 22/12). Un modèle qui lit la base ou les adresses de l'API voit des identifiants et des centimes, et se trompe ; un modèle à qui l'on dit « ne donne pas les prix » finit par les donner. Conception : `docs/superpowers/specs/2026-12-23-assistant-outils-design.md`.
- **Décision** :
  - **Douze outils, exécutés par Pilao** (`app/services/assistant/`) : retrouver, lire, lister, planning, à traiter, chiffres, heures, stock, liste de prix, ouvrir un écran, devis et facture en brouillon. Le modèle choisit l'outil et les mots, Pilao fait le reste avec ses services existants. La voix (lot 3) appellera les mêmes outils par `POST /assistant/conversations/{id}/tools`, avec la session de l'utilisateur.
  - **Les droits sont dans l'outil, pas dans la consigne** : un outil interdit au compte n'est pas proposé au modèle, et il est refusé s'il est appelé quand même ; les montants d'une fiche permise (contrat, chantier, article) sont retirés avant de partir au modèle.
  - **Jamais de donnée brute** : « 936,00 € », « mardi 22 décembre 2026 », les totaux comptés par Pilao. Une fiche a une référence courte (`r-1a2b3c4d`), jamais lue à la personne.
  - **Une fiche, ou une question** : une seule correspondance s'ouvre ; plusieurs, ou aucune, et l'assistant demande.
  - **Garde des chiffres** : un montant ou un pourcentage de la réponse, absent de ce que Pilao a rendu et de ce que la personne a écrit, fait refaire la réponse une fois ; ensuite une phrase simple la remplace. De même, un prix, un pourcentage ou un montant que la personne n'a pas écrit n'entre pas dans un brouillon : il est redemandé.
  - **Brouillons seulement**, marqués `by_assistant` (dit sur la page tant que c'est un brouillon) et notés dans le journal de l'entreprise. Rien n'est créé tant qu'il manque quelque chose. La même demande de la même personne en deux minutes ne fait qu'un devis ; un brouillon de facture qui existe s'ouvre.
  - **Journal** par conversation (question, outil et ce qu'il a rendu, réponse), lu par la seule personne, effacé après 90 jours.
  - **Module « Assistant »**, éteint au départ, activé par entreprise ; tâche d'IA « Assistant » dans les réglages ; aucun crédit compté pour l'instant (le budget d'IA mensuel de l'entreprise le borne).
- **Alternatives écartées** : donner l'API au modèle (identifiants, centimes, droits à refaire) ; tout faire dans le moteur vocal d'un fournisseur (rien à l'écrit, et rien sans lui) ; laisser l'assistant créer un client (un nom mal entendu ferait un mauvais client).
- **Statut** : fait côté serveur ; la fenêtre est faite (ADR-070), la voix aussi (ADR-071). Limites connues : la garde des chiffres lit les montants en euros et les pourcentages, pas les nombres ni les dates ; le prompt n'a pas encore été essayé avec un vrai modèle.

## ADR-070 — La fenêtre de l'assistant : à côté de la page, et les tableaux selon la place de la page

- **Date** : 2026-12-23
- **Contexte** : l'exploitant veut une fenêtre « presque comme celle de ChatGPT » (22/12). L'assistant ouvre des fiches : une fenêtre posée sur la page cacherait justement ce qu'il vient d'ouvrir. Conception : `docs/superpowers/specs/2026-12-23-assistant-fenetre-design.md`.
- **Décision** :
  - **Une colonne à côté de la page** à partir de 1 280 px, « Agrandir » pour toute la place ; un panneau sur tablette, tout l'écran sur téléphone, où la réponse reste en note au-dessus de la bulle quand une fiche s'ouvre.
  - **Les tableaux et les grilles suivent la largeur de la page, pas celle de l'écran** (`@container/page` dans `components/app-shell.tsx`, classes `@2xl/page:`, `@[58rem]/page:`…). Une liste qui n'a plus la place passe sur trois colonnes, puis une. Une page nouvelle doit faire de même : `md:` et `lg:` mesurent l'écran, dont l'assistant peut prendre une part.
  - **Aucune page ne s'ouvre dans le dos de la personne** : fenêtre fermée ou page changée pendant la recherche, l'assistant répond sans ouvrir.
  - **Jamais deux fois la même demande** : connexion coupée, la réponse est cherchée dans le journal du serveur avant toute nouvelle demande ; « Réessayer » reprend la question déjà écrite.
  - **La carte d'un brouillon a « Relire » et « Supprimer »** : envoyer, émettre et modifier restent sur la page du devis ou de la facture, là où tout se voit. Un devis en brouillon se supprime désormais (`DELETE /crm/quotes/{id}`), sauf dans un dossier ou si une pièce en vient.
  - **L'onglet ne retient que le numéro de la conversation** (`sessionStorage`), oublié à la déconnexion ; les échanges restent sur le serveur.
- **Alternatives écartées** : une petite fenêtre flottante (elle cache la fiche ouverte, illisible sur téléphone) ; une page « Assistant » à part (on perd la fiche dont on parle) ; replier le menu quand l'assistant est ouvert (les listes restaient trop serrées à 1 280 px) ; des boutons « Valider » ou « Envoyer » dans la conversation (rien ne part sans relecture).
- **Statut** : fait, module éteint au départ. Limites connues : quand l'assistant demande « quel client ? », toucher une fiche l'ouvre au lieu de répondre à la question ; pas encore de liste des anciennes conversations (VOC-4) ; la fenêtre n'a pas encore servi avec un vrai modèle.

## ADR-071 — La voix de l'assistant : écouter, puis lire

- **Date** : 2026-12-23
- **Contexte** : le cahier des charges du 22/12 retenait Gemini Live de Google (une conversation parlée, directe). Vérification faite : il demande une nouvelle clé payante, Google garde les échanges 55 jours, contre notre politique de confidentialité, et le modèle parle seul : la garde des chiffres (ADR-069) ne lit pas ce qu'il dit. Conception : `docs/superpowers/specs/2026-12-23-assistant-voix-design.md`.
- **Décision** :
  - **Deux appels autour de l'assistant écrit** : la question dite devient du texte, l'assistant répond comme à l'écrit (mêmes outils, mêmes droits, mêmes chiffres vérifiés), la réponse devient un son. Par OpenRouter (`app/ai/speech.py`), avec la clé, le budget et l'option « aucune conservation » de tous nos appels ; Voxtral, de Mistral, d'abord.
  - **On touche pour parler**, jamais d'écoute permanente (une fois par conversation depuis l'ADR-072). 60 secondes au plus. Le son est préparé dans le navigateur (WAV 16 kHz) ; un silence n'est pas envoyé (une transcription de silence invente des phrases).
  - **Une réponse n'est lue que si la question a été dite** ; « Écouter » sous chaque réponse ; « Couper la voix » est retenu sur l'appareil.
  - **Le son n'est gardé nulle part.** Il reste dans la page le temps d'être écrit : « Réessayer » ne fait pas répéter.
  - **Essayer avant d'activer** : l'administration fait dire une phrase, la fait réécrire et compare. Le nom exact des modèles et des voix chez OpenRouter n'a pas pu être vérifié d'ici : l'essai prend le premier qui marche parmi ceux du serveur, et l'interrupteur ne s'allume qu'après.
  - **Les nombres dits en lettres** (« quinze euros ») valent ceux écrits en chiffres, dans la garde des chiffres et dans un brouillon.
- **Alternatives écartées** : Gemini Live (ci-dessus ; reste possible, `POST /assistant/conversations/{id}/tools` ne change pas) ; la dictée du navigateur (absente ou inégale selon l'appareil, et le son part chez Google ou Apple hors de notre contrat) ; un modèle sur notre serveur (trop lent sans carte graphique).
- **Coût** : environ 0,004 $ par question (10 secondes dites, 200 signes lus), en plus de la réponse elle-même.
- **Statut** : fait, éteint au départ. Limites connues : 2 à 4 secondes avant d'entendre la réponse ; voix françaises de femme seulement ; pas encore essayé avec un vrai fournisseur, ni sur un iPhone ou un Android réels ; la politique de confidentialité a été complétée sans nouvelle version des conditions (même sous-traitant, mêmes règles), comme pour l'ADR-055.

## ADR-072 — La conversation directe : un seul toucher

- **Date** : 2026-12-23
- **Contexte** : premier essai réel de la voix (ADR-071) par l'exploitant : elle marche, mais il faut toucher le micro puis envoyer à chaque phrase. « Je veux une voix directe. »
- **Décision** :
  - **Un toucher ouvre la conversation**, puis chacun parle à son tour : la page trouve la fin de la phrase, la question est écrite, la réponse lue, et le micro réécoute. Rien ne change sur le serveur.
  - **La fin de la phrase est trouvée dans le navigateur** (`lib/voice.ts`, `hears` et `ending`) : un quart de seconde de voix au moins, puis 1,2 seconde de silence. Le seuil suit le bruit de la pièce (le moment le plus calme des 3 dernières secondes). La flèche d'envoi reste, pour un lieu trop bruyant.
  - **Le micro est coupé pendant que Pilao cherche et répond** : il ne s'entend pas lui-même, et rien n'est écouté. On l'interrompt en touchant, pas en parlant.
  - **La conversation se termine seule** : « merci », « stop », « au revoir », « c'est tout » (reconnus dans la page, sans appel à l'assistant), 8 secondes sans personne, deux tours mal entendus, page quittée, ou 15 minutes.
  - **Elle suit la personne sur téléphone** : quand une fiche s'ouvre, la même barre est dans la note au-dessus de la bulle. L'écran reste allumé pendant la conversation.
- **Alternatives écartées** : Gemini Live, qu'on coupe en parlant (Google garde les échanges 55 jours, et la garde des chiffres ne lit pas ce qu'il dit, ADR-071) ; laisser le micro ouvert pendant la réponse (sur un téléphone, Pilao se répondrait à lui-même) ; un détecteur de voix par modèle dans la page (plusieurs mégaoctets à charger pour un gain faible dans un bureau).
- **Statut** : fait. Limites connues : 2 à 4 secondes entre la fin de la phrase et la réponse ; une télévision ou des voix proches empêchent de trouver la fin de la phrase (la flèche envoie) ; essayé dans Chromium avec un micro simulé, pas encore sur un iPhone ou un Android réels.

## ADR-073 — La conversation en temps réel : ElevenLabs écoute et parle, Pilao répond

- **Date** : 2026-12-23
- **Contexte** : la voix directe (ADR-072) prend 2 à 4 secondes par tour, et on ne coupe Pilao qu'en touchant. L'exploitant compare avec les conversations d'ElevenLabs : « construis le temps réel avec elevenlabs ». Conception : `docs/superpowers/specs/2026-12-23-assistant-temps-reel-design.md`.
- **Décision** :
  - **ElevenLabs n'est que l'oreille et la voix.** Son agent n'a pas de modèle à lui : à chaque phrase, il appelle Pilao (`POST /voice/chat/completions`, format Chat Completions), qui répond avec les mêmes outils, droits, chiffres vérifiés et journal qu'à l'écrit (ADR-069). Aucun modèle de secours ne répond à sa place.
  - **Deux preuves à chaque question** : une clé faite par Pilao, et le numéro d'une conversation que Pilao a ouverte lui-même. La table `assistant_calls` dit à qui elle est ; la session, l'entreprise, le module et « Voit les prix » sont relus à chaque fois.
  - **L'écran montre ce que Pilao a écrit** (`GET /assistant/live/{id}`), jamais ce qu'ElevenLabs a compris ou dit : texte exact, cartes, écran à ouvrir.
  - **Rien deux fois** : une question redemandée rend la même réponse ; une phrase complétée pendant la recherche remplace la question ; une seule réponse à la fois par conversation.
  - **La voix directe reste le secours**, dans le même geste : ElevenLabs en panne, réseau fermé, budget atteint. Après un échec, elle répond seule pendant 5 minutes.
  - **Essayer avant d'activer** : l'administration ouvre une vraie conversation d'une phrase, qui doit revenir à Pilao puis être dite. Un changement de réglages dans une nouvelle version demande un nouvel essai (la carte le dit).
  - **La bibliothèque du navigateur** (`@elevenlabs/client`, licence MIT) n'est connue que d'un fichier, `components/assistant/elevenlabs.ts`, chargée seulement quand la fenêtre s'ouvre et que le temps réel est actif.
- **Vie privée** : pas d'enregistrement, conservation de 0 jour, texte et son effacés à la fin ; ni nom, ni e-mail, ni entreprise joints. Chez ElevenLabs, l'entraînement des modèles se coupe à la main dans le compte : la carte de l'administration demande de le confirmer avec la clé. L'hébergement en Europe est réservé à leur offre Enterprise. ElevenLabs devient un sous-traitant : pages « Confidentialité » et « Accord de traitement » complétées, conditions en version 2026-12-23 (acceptées à nouveau à la prochaine connexion).
- **Coût** : environ 0,08 $ la minute, silences compris (`LIVE_USD_PER_MINUTE`), compté dans le budget d'IA de l'entreprise, plus la réponse elle-même. La page ferme après 20 secondes sans personne et avant 15 minutes.
- **Alternatives écartées** : un agent ElevenLabs avec son propre modèle et nos outils (la garde des chiffres et les droits seraient hors de Pilao, et le contenu des fiches resterait chez lui) ; leur « Speech Engine » (une WebSocket vers notre serveur : réglages Plesk à changer à la main, même prix) ; Gemini Live (ADR-071).
- **Statut** : fait, éteint au départ. Essayé dans Chromium contre un faux ElevenLabs écrit d'après leurs bibliothèques officielles ; **pas encore avec une vraie clé**, ni sur un iPhone ou un Android réels (naturel de la voix, délai, écho).

## ADR-074 — Une nouvelle analyse reprend chaque commentaire, et dit ce qu'il est devenu

- **Date** : 2026-12-23
- **Contexte** : l'ADR-068 donnait les commentaires à l'analyse suivante, sans garantie. Des tests l'ont montré : une exigence mise de côté revenait, un oubli ajouté disparaissait, un commentaire contredit ou en échec n'était jamais redonné, et rien ne le disait. Demande de l'exploitant : les commentaires doivent être pris en compte à chaque relance, « au maximum ». Conception : `docs/superpowers/specs/2026-12-23-commentaires-repris-design.md`.
- **Décision** :
  - **Tous les commentaires partent à l'IA**, numérotés, avec ce qui est déjà réglé (`extraction_dce` 0.7.0). Elle doit répondre à chacun : pris en compte, contredit (avec la page, sinon « pas trouvé »), pas trouvé, remplacé. Un commentaire sans réponse est « À vérifier », jamais passé sous silence.
  - **Ce que l'entreprise a corrigé est remis par le serveur**, pas par la bonne volonté du modèle (`app/services/comment_carry.py`). La ligne est retrouvée par ce que l'IA en dit, sinon par son texte ; dans le doute, une ligne est ajoutée, jamais une autre remplacée. « Annuler » marche encore après la nouvelle analyse.
  - **Une page plus récente que le commentaire** l'emporte sur une correction lue dans l'ancien DCE ; « Garder ma version » reste proposé. La parole de l'entreprise reste, avec un avertissement. Une page se reconnaît à son texte : le même DCE redéposé ne change rien.
  - **Le dernier commentaire l'emporte** (« pas notre lot », puis « finalement nous répondons au lot 1 »). L'IA peut le dire, mais seulement s'il existe un commentaire plus récent sur ce point ou sur toute l'analyse.
  - **« Noter pour plus tard »** : gratuit, pour la prochaine analyse, sur un point ou sur toute l'analyse.
  - **Les pages citées par les commentaires sont relues d'abord** quand le DCE est trop long pour tout lire.
  - Migration `0051` : `subject`, `confirmed_at`, `follow_up` sur `analysis_comments`.
- **Alternatives écartées** : relancer une relecture payante par commentaire après chaque analyse (coût et durée multipliés, et la même ligne à retrouver) ; faire confiance à la consigne seule (c'est ce qui perdait les corrections) ; retrouver les lignes par embeddings (un appel de plus, un seuil opaque, pour quelques dizaines de lignes).
- **Statut** : fait. Limites connues : une ligne réécrite avec d'autres mots, et que l'IA ne désigne pas, peut rester à côté de la correction (doublon visible, à mettre de côté) ; le prompt n'a pas encore été essayé avec un vrai modèle (phase 0).

## ADR-075 — Le dossier suit ce que le DCE et l'entreprise disent, et l'assistant lit tout le dossier

- **Date** : 2026-12-23
- **Contexte** : un marché d'hôpital, limite au 24 décembre, reportée au 15 janvier par une pièce du DCE : l'analyse le disait, le dossier affichait toujours le 24. Un commentaire sur la date corrigeait l'analyse, pas le dossier. Et l'assistant, interrogé dans un dossier, ne savait dire que son titre et sa date. Demande de l'exploitant : « ce qui change doit être appliqué dans le projet », et l'agent « doit tout toucher ». Conception : `docs/superpowers/specs/2026-12-23-dossier-a-jour-et-voix-design.md`.
- **Décision** :
  - **La date, l'acheteur et l'objet du dossier suivent** (`app/services/bid_facts.py`, règles dans `app/domain/deadlines.py`). Un report lu dans le DCE est appliqué, avec sa page, l'ancienne date et un clic pour la reprendre. Une date **plus proche** n'est que proposée : se tromper là ferait courir pour rien, ou douter d'une bonne date.
  - **Qui l'emporte** : un commentaire de l'entreprise (le mot le plus récent) toujours ; la date saisie à la main et celle de la plateforme de l'acheteur ne sont jamais changées par une lecture du DCE ; la plateforme décide dans les deux sens, sauf contre une date saisie à la main depuis.
  - **Le report est lu d'abord** : une lettre de report, un additif ou un avis rectificatif passe en tête du DCE donné à l'IA, et l'emporte sur une pièce plus ancienne (`extraction_dce` 0.8.0, `relecture_point` 0.2.0).
  - **Le mémoire connaît les commentaires** (`generation_memoire_chapitre` 0.7.0).
  - **Les dossiers déjà analysés sont corrigés** par la migration `0052` (données seulement), sans nouvelle analyse ni crédit.
  - **L'assistant lit tout ce que la page montre** : l'analyse par parties, les commentaires, le mémoire et ses chapitres, les manques, le chiffrage, les pièces du dossier, les annonces, le coffre-fort, le profil. Quand l'analyse ne répond pas, il cherche les mots dans les pièces du DCE et cite la pièce et la page.
  - **Il peut noter un commentaire** (« Noter pour plus tard », gratuit, effaçable), jamais lancer une analyse, une rédaction ou une relecture : ce sont des crédits, donc un clic de l'utilisateur.
- **Alternatives écartées** : avertir sans changer (c'était le cas, et la date fausse restait) ; appliquer aussi une date plus proche sans demander ; une recherche par embeddings dans le DCE (un appel de plus à chaque question, pour des pages déjà lues) ; donner tout le DCE au modèle à chaque question (lent et cher à la voix).
- **Statut** : fait. À essayer avec un vrai modèle sur le dossier de l'hôpital.

## ADR-076 — La voix en temps réel se choisit, et l'écran dit laquelle parle

- **Date** : 2026-12-23
- **Contexte** : premier essai de l'exploitant avec sa clé : « j'ai la sensation que c'est l'ancien système qui parle ». L'ADR-073 passait à la voix de secours **sans rien dire** : ni l'utilisateur ni l'exploitant ne pouvaient savoir si le temps réel avait parlé, ni pourquoi il ne s'était pas ouvert. Et la voix était prise d'office. Demande : choisir la voix, « la langue et tout », dans l'administration.
- **Décision** :
  - **L'écran dit quelle voix parle** : « En temps réel » ou « Voix de secours », et que la conversation ne s'est pas ouverte. La raison technique va dans l'administration (dernière conversation, ouverte ou non, et pourquoi), jamais le nom de l'entreprise.
  - **Un second chemin** : si le son WebRTC est bloqué par un réseau (8 secondes), la page essaie une simple WebSocket, dans le même geste, avant la voix de secours. Une conversation raccrochée avant le premier mot compte comme une panne.
  - **Sans recharger la page** : l'interrupteur est relu quand la fenêtre de l'assistant s'ouvre ou qu'on y revient.
  - **La voix, la langue, la vitesse et la réactivité** se règlent dans l'administration : voix du compte et bibliothèque d'ElevenLabs, écoutées avant de choisir. Les réglages ne sont gardés que si l'essai réussit ; sinon l'ancienne voix est remise.
  - **Une langue pour toute la plateforme** (français, arabe du Maghreb, anglais, espagnol, portugais, turc) : on parle et Pilao répond dans cette langue à la voix ; par écrit, il reste en français, comme les écrans et les documents.
  - **Jamais une voix clonée** du compte : elle peut être celle de quelqu'un. Les voix de la bibliothèque à tarif majoré ne sont pas proposées.
- **Alternatives écartées** : la langue détectée à chaque phrase (une phrase courte bascule par erreur) ; un choix par entreprise ou par utilisateur (un agent ElevenLabs par choix ; à voir si des clients le demandent) ; passer l'extrait sonore par notre serveur (une adresse donnée par un tiers à aller chercher).
- **Statut** : fait. Essayé contre le faux ElevenLabs, second chemin compris ; la bibliothèque de voix réelle reste à essayer avec la clé de l'exploitant.

## ADR-077 — L'assistant agit : un ordre se fait, un « oui » pour ce qui part ou ne se rattrape pas

- **Date** : 2026-12-23
- **Contexte** : l'exploitant à l'usage : l'assistant comprend et explique, puis répond que cela « se fait à l'écran ». Demandes : écrire un commentaire sur un point précis et le valider, relancer l'analyse et dire ce qui a changé, créer un client à partir d'un nom ou d'un SIRET (un consulat sans SIRET compris), envoyer un devis ou une facture, ouvrir le CCTP ou un PDF, et « toutes les actions que je lui dis de faire ». Cela remplace, dans les ADR-069, 070 et 075, « n'envoie rien, ne crée pas de client » et « jamais un crédit ».
- **Décision** :
  - **Une action de l'écran, un outil** (quarante en tout, `app/services/assistant/`), qui passe par les mêmes services que l'écran : mêmes règles, mêmes droits, même journal. Un outil n'est proposé au modèle que si le compte a le module et, pour l'argent, « Voit les prix ».
  - **Un « oui » de la personne** avant ce qui sort de l'entreprise (devis, facture, commande, relance envoyés), ce qui ne se rattrape pas (émettre ou annuler une facture, supprimer un brouillon, annuler un chantier, terminer un chantier qui a encore des dates, arrêter un contrat, archiver un client) et ce qui dépense sans être sûr d'être voulu (rédiger un mémoire avec un profil vide). La question est écrite par Pilao, mot pour mot, avec le document, le montant et l'adresse ; le « oui » est lu par Pilao dans les mots de la personne (`app/domain/consent.py`), jamais par le modèle, et vaut pour cette action-là, un quart d'heure au plus. Un « oui » qui ajoute quelque chose (une autre adresse, un autre jour, un autre ordre) n'en est pas un : la question est reposée. Dès ce « oui », Pilao fait l'action lui-même.
  - **Les crédits** : l'ordre de la personne suffit (« valide », « relance l'analyse »), le prix est dit après.
  - **Ce qui dure est raconté** : analyse, relecture, rédaction, export, e-mail qui attend son PDF. Le travail fini s'écrit tout seul dans la conversation (`follow.py`), avec ce qui a changé pour une analyse (`app/domain/analysis_diff.py`, sans IA : dates, montants, exigences nouvelles ou parties).
  - **La page à côté se relit** dès que l'assistant a écrit ou qu'un travail finit (`lib/written.ts`), sans recharger.
  - **« Ce dossier », « ce devis », « l'analyse »**, sans nom : la fiche de l'écran ouvert ; sur un autre écran (le CCTP qu'on vient d'ouvrir), la dernière fiche montrée dans la conversation quand il n'y en a qu'une ; sinon l'assistant demande (`records.py`, sans compter sur le modèle).
  - **Les fichiers s'ouvrent dans Pilao** : `/fichier/{id}?page=12`. Le serveur dessine chaque page du PDF ; une image s'affiche ; un Word ou un Excel du DCE se lit par son texte ; le reste se télécharge.
  - **Un client** : le nom ou le SIRET est cherché dans le registre officiel ; plusieurs réponses, ou un client du même nom : l'assistant demande. Un client public ou un particulier se crée sans SIRET.
- **Ce qui ne change pas** : rien d'inventé, chiffres vérifiés, aucune offre signée ni déposée, aucune action qu'on n'a pas demandée. Restent à l'écran : le profil, les réglages, les utilisateurs, la suppression d'un dossier, le rythme d'un contrat.
- **Alternatives écartées** : laisser le modèle décider que la personne est d'accord (une phrase mal entendue enverrait une facture) ; une fenêtre « Confirmer » à l'écran (impossible à la voix) ; confirmer chaque action (lassant, et l'on finit par dire oui sans lire) ; une bibliothèque PDF dans le navigateur (lourde pour un téléphone ; un DCE a des plans énormes).
- **Statut** : fait, essayé contre la fausse IA ; à essayer avec un vrai modèle par l'exploitant.

## ADR-078 — Ce qui manque se dit sur place : documents et mémoire

- **Date** : 2026-12-24
- **Contexte** : l'exploitant à l'usage : un DC1 généré dit « trois informations manquent », sans dire où les écrire ; il fallait ouvrir le Word. Il veut « comme avec l'analyse » : répondre à la main ou avec l'assistant, et que la réponse aille directement dans les fichiers ; puis la même chose avec le mémoire, pour un passage à changer ou à remplir.
- **Décision, les documents** :
  - Chaque ligne d'un document (DC1, DC2, moyens humains, matériel, références, planning) a une clé, un libellé et, pour une case à cocher, ses choix (`Line`, `app/exports/docx_builder.py`). Le document fait garde ses lignes dans `meta.lines` : l'écran montre ce qui manque et ce qui est rempli, avec une explication et un exemple (`app/domain/form_lines.py`).
  - La réponse est **gardée avec le dossier** (`bids.document_answers`) et relue à chaque génération et par le ZIP : régénérer ne perd rien. Tous les documents qui demandent la même ligne sont refaits aussitôt, et le mémoire reçoit la réponse s'il demande la même chose. Sans IA, donc gratuit.
  - Une information stable de l'entreprise peut être gardée dans le **profil** à la place, pour tous les dossiers.
  - La **déclaration sur l'honneur et la signature** ne sont jamais proposées (ADR-021). Une case se coche seulement quand la personne dit laquelle.
- **Décision, le mémoire** :
  - On touche un passage et on dit quoi changer. Le chapitre est découpé en passages (`app/domain/passages.py`) ; l'IA reçoit les passages numérotés et rend ceux qu'elle change ; le **serveur** recolle, et n'écrit que le passage visé (ou, pour un commentaire de chapitre, ceux qu'elle désigne). Le reste ne bouge pas d'une lettre.
  - `memoir_comments` garde la demande, la réponse et l'avant : « Annuler la correction » remet le passage, même si autre chose a changé depuis dans le chapitre. Un passage modifié entre-temps n'est pas écrasé.
  - Un chapitre rédigé de nouveau reçoit les demandes passées : elles ne se perdent pas.
  - Un nombre ou un nom venu de nulle part est surligné « à vérifier ». Un prix n'est jamais écrit.
  - Action `passage_change`, réglable dans l'administration, 0 crédit au départ : on corrige sans compter.
- **Avec l'assistant** : `fill_missing` (plusieurs réponses en une phrase, pour les documents et le mémoire) et `change_memoir` (un passage, un chapitre, partout, ou annuler). Il demande quand deux passages correspondent ; il n'écrit que ce que la personne a dit. La page à côté s'ouvre au chapitre lu ou corrigé (`?onglet=memoire&chapitre={id}`).
- **Alternatives écartées** : modifier le Word dans le navigateur (lourd, et la réponse se perd à la génération suivante) ; faire récrire tout le chapitre pour une phrase (lent, cher, et le reste change) ; laisser l'IA remplir les cases du DC1 (elle engagerait l'entreprise à sa place).
- **Statut** : fait, essayé contre la fausse IA.

## ADR-079 — L'assistant répond plus vite : moins d'allers-retours, moins à relire

- **Date** : 2026-12-24
- **Contexte** : « si tu peux l'optimiser beaucoup, ça sera mieux ». Mesure faite sur le code : à **chaque** tour, le modèle relisait 37 000 caractères de règles et d'outils ; il n'appelait qu'un outil par tour ; et il fallait un tour de plus seulement pour dire « c'est fait ».
- **Décision** :
  - **Un ordre simple : un tour au lieu de deux.** Le modèle marque son dernier appel (`last`) ; si tout a marché, Pilao dit lui-même ce qui est fait, avec la phrase de l'outil (`fait`). S'il reste quelque chose à demander ou à vérifier, si quelque chose a été lu avant d'ouvrir un écran, si c'était une question, ou dans une autre langue que le français, le modèle répond comme avant.
  - **Plusieurs outils en un tour** (`tools`), exécutés dans l'ordre, arrêtés au premier qui ne marche pas ; huit au plus par question, comme avant. Une question qui demande deux lectures prend deux tours au lieu de trois.
  - **La fiche de l'écran ouvert** est donnée avec la question, avec ce que Pilao en sait (4 000 caractères au plus, avec les droits de la personne) : une question sur elle a sa réponse en un tour.
  - **Consignes plus courtes** : chaque outil écrit en lignes (`tools.written`) au lieu de son schéma JSON : 16 000 caractères au lieu de 30 000, sans perdre un argument ni un choix (test).
  - **Un début qui ne change jamais** : règles et outils d'abord, puis le jour, la personne, l'écran et la conversation. Ce début est marqué pour que le fournisseur le garde quelques minutes (`cache_control`, posé par `app/ai/llm.py`) : il n'est relu en entier qu'à la première question. **Seulement lui** : ce que dit l'entreprise vient après, sans marque, et n'est jamais gardé (politique de confidentialité).
  - **« Réponses rapides »** dans l'administration (Réglages généraux, allumé au départ) : le modèle réfléchit moins avant de répondre. Envoyé (`reasoning.effort`) seulement aux modèles nommés dans `LLM_EFFORT_MODELS`, ceux qui raisonnent toujours (mesuré à l'ADR-028 : près de la moitié des jetons d'un chapitre) ; à un autre, cela allumerait le raisonnement. Un fournisseur qui le refuse est rappelé sans.
- **Ce qui ne change pas** : les droits, les chiffres vérifiés, le « oui » avant ce qui part, le journal.
- **Pas mesuré** : le temps gagné avec le vrai modèle (aucune clé dans l'environnement de développement). Il se lit dans l'administration, « Coûts IA » : durée et coût moyens de la tâche « assistant », avant et après la mise en ligne.
- **Alternatives écartées** : un modèle plus petit pour choisir l'outil (deux modèles à régler, deux mémoires, plus d'erreurs sur quarante outils) ; ne donner que les outils devinés utiles (le début changerait à chaque question et ne serait plus gardé) ; répondre au fil de l'eau (un chiffre serait lu avant d'être vérifié).
- **Statut** : fait ; à confirmer sur les chiffres de production.

## ADR-080 — Importer un devis fait avant Pilao

- **Date** : 2026-12-24
- **Contexte** : une entreprise a ses anciens devis dans Excel ou sur papier. Elle veut les retrouver dans Pilao, client compris, sans les retaper ; dans la fenêtre des devis d'abord, en les donnant à l'assistant ensuite.
- **Décision** :
  - **Lu, montré à côté du fichier, enregistré d'un clic.** Rien n'entre dans « Devis » ni dans « Clients » avant « Enregistrer le devis ». Un chiffre mal lu sur une photo irait sinon dans les statistiques et sur une facture.
  - **Le modèle recopie, Pilao vérifie.** Quand le fichier a du texte, un numéro, un SIRET, un e-mail ou un montant qui n'y est pas écrit est retiré. Pilao refait quantité × prix, la somme des lignes et le total écrit ; l'écart est dit. Sur une photo, ce que le calcul ne confirme pas est en jaune.
  - **Son numéro, sa date, son fichier.** `quotes.dated_on` remplace le jour de préparation sur le document ; envoyé ou accepté, il compte à cette date ; l'original reste joint. Le numéro proposé ensuite suit le devis le plus récent par sa date.
  - **Le client retrouvé** par son SIRET, sinon son nom, sinon son e-mail ; une fiche existante n'est complétée que dans ses cases vides.
  - **Une remise est une ligne à prix négatif**, pour tout devis de Pilao : elle ne dépasse pas le devis, n'est ni une option ni une prestation de la liste de prix, et n'a pas de coût.
  - **Deux taux de TVA** : Pilao n'en gère qu'un par devis ; le HT est juste, l'écart est dit, le fichier d'origine fait foi.
  - **1 crédit par devis lu**, réglable dans l'administration, rendu si la lecture échoue. C'est la première action payante du module CRM : une entreprise qui n'a que le CRM voit donc ses crédits.
- **Alternatives écartées** : ranger seulement le fichier (ni montant, ni relance, ni copie) ; enregistrer sans relecture ; un modèle d'Excel à remplir (c'est retaper).
- **Pas essayé** : un vrai devis lu par le vrai modèle (aucune clé dans l'environnement de développement). À faire à la mise en ligne, avec un Excel et une photo.
- **Statut** : fait.

## ADR-081 — Donner un devis à l'assistant, en fichier ou en photo

- **Date** : 2026-12-24
- **Contexte** : suite de l'ADR-080. Au téléphone ou sur un chantier, personne n'ouvre la page Devis : on parle à l'assistant, on lui montre le papier, on lui dit « enregistre ce devis et envoie-le au client ».
- **Décision** :
  - **Le même import, par un autre chemin.** Le fichier passe par « Importer un devis » (antivirus, lecture, 1 crédit, « À relire ») ; la question porte ses identifiants (`files`), gardés sur elle dans le journal. L'outil `import_quote` fait la suite ; aucun texte du fichier n'est donné au modèle qui parle, seulement ce que Pilao a lu et vérifié.
  - **L'ordre survit à la lecture.** L'assistant dit tout de suite « Je lis… ». À la fin, la tâche reprend l'outil avec ce qui a été demandé pour ce fichier dans la conversation (`talk.resume`), avec les droits du moment, et Pilao écrit la suite. Ce que la personne ajoute (« c'est pour Dupont », « le 12 mars ») complète l'ordre sans le remplacer.
  - **Enregistré sans question seulement si tout est sûr** : tout est écrit dans le fichier et les calculs tombent juste. Une photo, un nom proche d'un client connu, un numéro déjà pris ou un taux de TVA pas lu : une question, avec ce qui a été lu. Un montant qui ne tombe pas juste (`serious`) : jamais enregistré depuis la conversation, même sur un « oui » ; la relecture s'ouvre, le fichier à côté.
  - **Rien ne part sans « oui »** (ADR-077), même demandé d'avance. Quand il faut confirmer la lecture, une seule question vaut pour enregistrer et envoyer, avec le montant et l'adresse. Un devis dont la validité est passée le dit avant de partir, et l'e-mail n'annonce plus une date passée.
  - **« + » dans la barre** : fichier, photo sur téléphone, glisser, coller. Rien n'est envoyé ni payé avant « Envoyer » ; une coupure ne fait ni perdre la question, ni payer deux fois un devis arrivé. Avec un fichier joint, la question dite passe par la voix qui prend son tour : le temps réel ne porte pas de fichier.
- **Alternatives écartées** : attendre la lecture dans la réponse (20 à 60 secondes d'attente, perdues à la première coupure) ; attendre que la personne redemande ; donner l'image au modèle qui parle (il recopierait lui-même les montants, sans contrôle).
- **Pas essayé** : le vrai modèle, comme pour l'ADR-080.
- **Statut** : fait.

## ADR-082 — Un lecteur de fichiers dans Pilao : PDF, Excel, Word, photos

- **Date** : 2026-12-24
- **Contexte** : `/fichier/{id}` montrait des images de pages, sans zoom ni recherche, et le texte brut d'un Excel. Les devis et les factures se téléchargeaient pour être lus.
- **Décision** :
  - **PDF : PDF.js** (Mozilla, licence Apache 2.0), sa partie sans interface, avec nos boutons. Servi par Pilao : `scripts/pdfjs.mjs` copie ses fichiers dans `public/pdfjs/{version}/` avant chaque construction (non versionnés, gardés un an par le navigateur). Le fichier arrive par morceaux (`Range`) : un CCTP de 80 pages s'ouvre avant d'être entier.
  - **Excel : lu par le serveur** (`app/documents/workbook.py`), qui envoie ce que chaque case montre, ses couleurs, ses bordures et ses tailles en JSON ; l'écran ne dessine que les cases visibles. Le format français des nombres et des dates est le nôtre (`app/domain/cell_text.py`). Une formule sans résultat enregistré est calculée par LibreOffice, sur une copie.
  - **Word : montré par son PDF** (LibreOffice, un fichier à la fois), comme à l'export.
  - **Des limites dites à l'écran** : 3 000 lignes et 150 colonnes par feuille, 60 000 cases par classeur, avec une part gardée pour chaque feuille : une première feuille très longue ne vide pas les suivantes.
  - **Le numéro d'une feuille compte les feuilles cachées** : c'est la « page » que cite l'analyse.
  - **Toujours une sortie** : pages dessinées par le serveur, sinon le texte, sinon « Télécharger ».
- **Alternatives écartées** : le lecteur du navigateur (absent ou limité sur téléphone, pas d'ouverture sûre à une page, rien pour Excel) ; Google ou Microsoft en ligne (le DCE et les prix sortiraient de Pilao) ; OnlyOffice ou Collabora (un serveur de plus, et modifier n'est pas demandé) ; lire l'Excel dans le navigateur (bibliothèque lourde, un fichier de l'extérieur ouvert chez la personne).
- **Ce que le lecteur ne montre pas** : images, graphiques et couleurs conditionnelles d'un Excel ; annotations d'un PDF.
- **Statut** : fait.

## ADR-083 — L'assistant change les lignes d'un devis ou d'une facture en brouillon

- **Date** : 2026-12-24
- **Contexte** : l'assistant préparait un brouillon, puis renvoyait à l'écran pour la moindre correction (« mets 150 m² », « enlève la dernière ligne », « 5 % de remise »).
- **Décision** :
  - **Un seul outil, `change_lines`, un seul appel** pour tout ce qui est dit : lignes ajoutées, changées, retirées, remise, total voulu, TVA, client.
  - **Tout ou rien.** Un doute sur une ligne (deux « vitres ») est demandé et rien n'est écrit.
  - **Pilao compte.** Le modèle ne donne ni remise ni total calculé : « fais-lui un total de 1 200 € » devient une remise calculée par Pilao, une par taux de TVA. Un prix vient de la personne ou de « Ma liste de prix ».
  - **« Annule » remet l'état d'avant**, gardé dans le journal de l'entreprise.
  - **Un devis déjà envoyé ou accepté ne change qu'après un « oui »**, avec son nouveau total ; l'assistant rappelle que le client a encore l'ancienne version. Une facture émise ne change jamais (avoir).
- **Alternatives écartées** : un outil par geste (plusieurs allers-retours pour une phrase, un devis à moitié changé en cas de doute) ; laisser le modèle calculer.
- **Statut** : fait.

## ADR-084 — L'assistant remplit l'étape Prix

- **Date** : 2026-12-24
- **Contexte** : chiffrer un marché demande une valeur par ligne ; à l'oral, c'est une phrase (« 2 h 30 par jour au gymnase B, 3 € le m² pour les vitres »).
- **Décision** :
  - **`price_tender`** écrit heures, prix, taux, heures proposées (ADR-062), remplit le fichier de l'acheteur et prépare le devis d'une consultation, par les mêmes services que l'écran.
  - **Jamais un prix proposé par l'IA.** Un prix ou une durée vient de la personne, de son profil ou de la proposition calculée depuis ses cadences. Une durée dite pour une autre période que l'unité de la ligne est demandée, pas convertie.
  - **Une lecture payante que personne n'a commandée est demandée d'abord**, avec son prix en crédits ; à la fin, `talk.resume` reprend l'ordre donné.
  - Un compte sans « Voit les prix » n'a pas l'outil.
- **Statut** : fait.

## ADR-085 — L'assistant reçoit tous les fichiers et les range

- **Date** : 2026-12-24
- **Contexte** : suite de l'ADR-081. Le « + » ne prenait que des devis ; un Kbis, une attestation ou les pièces d'un marché devaient passer par leur écran.
- **Décision** :
  - **Le fichier est gardé d'abord, rangé ensuite** (`assistant_files`). Pilao regarde son nom et ses premières lignes, sans IA et sans crédit, et dit de quoi il a l'air. Ce que la personne en dit passe avant.
  - **`place_files`** range tout en un appel : coffre-fort (dates lues par Pilao, confirmées par la personne), dossier (nouvelle pièce du DCE), base documentaire, devis (`import_quote`, 1 crédit). **`read_file`** répond à une question sans rien ranger.
  - **Chacun ne retrouve que les fichiers qu'il a donnés.** Un fichier jamais rangé est effacé après 30 jours.
  - Seul le début d'un fichier part avec la question, comme une donnée, dans la partie propre à la personne.
- **Alternatives écartées** : demander à chaque fois où ranger ; envoyer le fichier entier au modèle (cher, lent, et un ordre écrit dans un document serait lu comme un ordre).
- **Statut** : fait.

## ADR-086 — « Le point du jour » à l'ouverture de l'assistant

- **Date** : 2026-12-24
- **Contexte** : la fenêtre s'ouvrait sur « Que puis-je faire pour vous ? » et quatre idées. Le matin, la question est toujours la même : qu'est-ce qui m'attend ?
- **Décision** :
  - **Pilao le dit sans qu'on demande** : rappels du jour, dates limites proches, passages d'aujourd'hui, passage sans agent, factures en retard, puis le reste ; cinq lignes, et « Encore 8 choses à voir ».
  - **Sans IA et sans crédit.** Tout vient de ce que les écrans savent déjà (tableau de bord, CRM, planning, veille), avec les droits de la personne. L'ordre est une règle (`app/domain/brief.py`), le même pour l'outil `to_do`.
  - **Une conversation par jour.** Un nouveau jour s'ouvre sur le point du jour ; celle d'hier est dans l'historique.
- **Alternatives écartées** : un texte rédigé par le modèle à chaque ouverture (payant, plus lent, et des chiffres à revérifier) ; un e-mail chaque matin (non demandé).
- **Statut** : fait.

## ADR-087 — Rappels, « Retiens que… » et anciennes conversations

- **Date** : 2026-12-24
- **Contexte** : l'assistant oubliait tout d'une conversation à l'autre, et ne pouvait rien dire plus tard.
- **Décision** :
  - **Rappels** (`assistant_reminders`) : « rappelle-moi lundi à 9 h d'appeler Dupont ». À l'heure dite, un point rouge sur la bulle, une carte « C'est fait » / « Plus tard », et un e-mail, **à la personne seule, jamais à un client**. Sans heure dite : 8 h 30. Le worker regarde toutes les cinq minutes ; après deux jours de panne, l'e-mail ne part plus, la carte reste.
  - **Mémoire** (`assistant_notes`) : « retiens que Dupont veut ses factures le 25 ». Seulement quand la personne le demande, 50 choses au plus, jamais un mot de passe ni un numéro de carte. Donnée au modèle dans la partie propre à la personne, comme une donnée : ni un ordre, ni un « oui » (ADR-077).
  - **Ce qui a déjà sa place dans Pilao y va** (adresse d'un client, prix de la liste) : la mémoire n'est pas une seconde base.
  - **Anciennes conversations** : les 50 dernières, par jour ; rouvrir, supprimer. Toujours 90 jours.
  - **Tout se voit et se retire** dans « Rappels et historique », par la personne seule ; ses collègues n'y ont pas accès.
- **Alternatives écartées** : une mémoire que l'IA remplit d'elle-même (personne ne saurait ce qu'elle retient) ; une mémoire commune à l'entreprise (les conversations sont personnelles) ; rappels qui se répètent (non demandé ; un contrat a déjà ses passages).
- **Statut** : fait.

## ADR-088 — L'assistant cherche sur Internet

- **Date** : 2026-12-25
- **Contexte** : Abdraouf a demandé à l'assistant l'adresse du consulat d'Algérie à Saint-Étienne pour en faire un client. L'assistant ne connaissait que Pilao et le registre des entreprises : il a répondu qu'il ne pouvait pas.
- **Décision** :
  - **Un outil de plus, `search_web`**, que l'assistant prend seul quand Pilao n'a pas la réponse : coordonnées d'un organisme, horaires, règle, prix public. La réponse montre ses sites (quatre au plus), qui s'ouvrent à côté de Pilao, et la suite se fait d'un trait : « ajoute-le comme client ».
  - **Son propre modèle, le meilleur pour son prix.** OpenRouter donne un outil de recherche à n'importe quel modèle ; « Recherche sur Internet » a sa ligne dans les modèles de l'administration, et un modèle n'y est enregistré que s'il a vraiment trouvé une page. Sur le serveur : `LLM_MODEL_SEARCH` (vide : le modèle de rédaction). Le choix se fait en mesurant : `app.cli compare-search` pose les mêmes questions à chaque modèle et compte les réponses justes, le prix et le temps (`docs/11`). Avec un petit modèle, c'est la recherche elle-même qui coûte (environ un centime), pas le modèle. Mesuré le 2026-12-25 : cinq modèles à égalité, le moins cher retenu (Gemini 3.5 Flash-Lite), le reste de l'assistant garde son modèle. Un site ne donne qu'une page sous la réponse.
  - **Aussi hors de Pilao** : un trajet, un résultat, un mot à expliquer. Restent refusés la vie privée des gens et les avis politiques.
  - **Un appel à part, qui ne reçoit que la question** : ni la conversation, ni le nom de l'entreprise, ni son profil. Les pages sont écrites par n'importe qui : elles n'atteignent pas la boucle qui agit, il n'en revient qu'un texte court et des liens. Il est marqué comme une donnée, et ce qui part attend toujours un « oui » (ADR-077).
  - **Une réponse sans page est jetée** : ce serait la mémoire du modèle. Un numéro de téléphone que l'assistant dirait sans l'avoir reçu est refusé, comme un chiffre.
  - **Moteur Exa**, le même avec tous les modèles et au prix connu ; la recherche propre à chaque fournisseur n'a ni le même prix ni la même limite. `WEB_SEARCH_ENGINE` le change.
  - **Ce qui vient d'Internet n'est jamais une donnée de l'entreprise** : ni dans le mémoire, ni dans les documents, ni dans les prix. Dans la fiche d'un client, seulement sur l'ordre de la personne. Pas de recherche sur un particulier.
  - **50 recherches par jour et par entreprise**, dans le budget d'IA du mois, journalisées dans `ai_calls`. Aucun crédit pour le client.
  - **Allumée au départ, avec « Essayer la recherche » dans l'administration** (la question, la réponse, les sites, le prix) et un interrupteur.
- **Alternatives écartées** : passer tout l'assistant à un autre modèle (inutile, et la recherche Google de Gemini ne se limite pas) ; donner la recherche au modèle qui agit (une page pourrait lui donner des ordres) ; un moteur de recherche à part (une clé et un sous-traitant de plus à gérer).
- **Reste ouvert** : l'information des clients (Q32). Essayé avec le vrai service le 2026-12-25 (`docs/11`).
- **Statut** : fait, à essayer.

## ADR-089 — Tout le système répond plus vite

- **Date** : 2026-12-25
- **Contexte** : l'exploitant demande que tout Pilao soit plus rapide, l'assistant compris. Mesuré sur une copie de la base grossie à la taille d'une grande entreprise (700 devis, 600 clients, 1 800 passages, 20 000 annonces) : des pages à 2 et 7 secondes, « Le point du jour » à presque 10 ; chaque travail en arrière-plan attendait 2 secondes avant de commencer et un seul passait à la fois.
- **Décision** :
  - **Une page lit tout en une fois.** Les listes ne posent plus une question à la base par ligne (`app/db/lookup.py`), et le filtre par entreprise (`org_id`) n'est construit qu'une fois par session, avec trois règles au lieu d'une par table (`app/core/tenancy.py`). `tests/api/test_page_questions.py` compte les questions : dix lignes de plus n'en ajoutent aucune.
  - **Plusieurs travaux à la fois** (`app/workers/run.py`). Un processus charge le code une fois et se copie : trois ouvriers pour ce qu'une personne attend, un pour ce que Pilao fait seul (file `background` : annonces, notes, robot du soir), un pour les gros fichiers. Selon la mémoire libre du serveur, il en part moins, jamais zéro par file. Les pages passent avant les travaux (`cpu_shares`).
  - **Les questions d'un même travail partent ensemble** (`llm.together`, trois au plus) : l'analyse d'un long DCE, un fichier de prix à plusieurs feuilles.
  - **Les pages scannées d'un fichier se lisent à trois** (`app/documents/pages.py`, une de moins que les processeurs), un processeur chacune : laissé à lui-même, Tesseract les prend tous, et quatre lectures à la fois se gênent au point de passer de 4 s à plus de 100 (`OMP_THREAD_LIMIT=1` dans `app/documents/ocr.py`). Le texte lu est le même.
  - **L'API n'a plus de demi-seconde d'arrêt.** Python reparcourait tout ce qu'il garde, bibliothèque d'IA comprise, chaque fois qu'il libérait sa mémoire, et personne n'était servi pendant ce temps : ce qui est chargé au démarrage est mis à part (`app/core/warm.py`). La bibliothèque d'IA est chargée au démarrage, pas par la première question.
  - **Les réponses partent compressées** (`app/core/compress.py`), le JSON seulement : un fichier est demandé par morceaux.
  - **L'assistant** : une question qui ne demande qu'une recherche sur Internet est répondue par Pilao, avec le site, sans second tour du modèle. Quand la réponse prend du temps, la fenêtre dit ce qu'il fait (« Je cherche sur Internet… », « Je lis ce que j'ai trouvé… »).
  - **Une page ne demande qu'une fois la même chose** (`lib/api.ts`) : les parties d'une page qui s'ouvrent ensemble partagent la même lecture, oubliée dès qu'on écrit.
- **Mesuré** (même machine, avant → après) : devis 6,1 s → 0,13 s ; tableau de bord du CRM 7 s → 0,4 s ; point du jour 9,6 s → 0,6 s ; tableau de bord 2,4 s → 0,11 s ; un travail court 1,9 s → 0,25 s ; trois travaux de 2 s, 6 s → 2 s ; un scan de 12 pages 66 s → 26 s ; liste des devis 726 Ko → 55 Ko ; six personnes à la fois, l'attente la plus longue 1,2 s → 0,8 s.
- **Alternatives écartées** : garder les pages en mémoire (un chiffre périmé vaut moins qu'un chiffre lu en 0,1 s) ; plusieurs processus d'API (les limites par minute et « Je cherche sur Internet… » vivent dans un seul ; à revoir quand il y aura du monde) ; un modèle plus petit pour choisir les outils (déjà écarté, ADR-079) ; couper une analyse moyenne en deux questions (à comparer d'abord avec un vrai modèle : la qualité passe avant).
- **Reste** : le temps du modèle lui-même (1 à 1,5 s par tour) ne dépend pas de Pilao.
- **Statut** : fait.

## ADR-090 — Devis et factures : un modèle et des numéros au choix de l'entreprise

- **Date** : 2026-12-25
- **Contexte** : l'exploitant juge que les devis et factures de Pilao ne ressemblent pas à ceux qu'on voit en France, et veut choisir le modèle, le préfixe et le premier numéro. Une entreprise qui arrive d'un autre logiciel doit continuer sa numérotation.
- **Décision** :
  - **Trois modèles**, pour les devis, factures, avoirs et bons de commande : « Classique » (tableau quadrillé, celui du bâtiment et du nettoyage, au départ), « Moderne » (bandeau à la couleur de l'entreprise) et « Épuré ». Même mise en page que les devis français courants : l'entreprise en haut à gauche, le titre et le numéro à droite, le client dans son cadre, l'objet, le tableau N° / Désignation / Qté / Unité / PU HT / Total HT avec les sous-totaux, les totaux à droite, « Bon pour accord », les mentions en bas de page. Une seule page commune (`app/exports/commercial_docx.py`) : le Word et le PDF sont les mêmes.
  - **Réglages** : page « Réglages » du CRM, et onglet « Devis et factures » du Profil (`/document-settings`). Le modèle se voit avec les données de l'entreprise avant d'être gardé. Changer de modèle refait les devis encore en brouillon ; ce qui est envoyé ou émis ne change pas.
  - **Numéros** (`app/domain/numbering.py`, `app/services/numbers.py`) : un préfixe et un premier numéro par sorte de document, une écriture pour tous (`F-2026-0001`, `F-26-0001`, `F20260001`, `F-0001`, de 3 à 8 chiffres). Un numéro déjà pris est sauté. Les factures ne reviennent jamais en arrière et se suivent sans trou (exigence légale) : un premier numéro plus petit que le dernier émis est refusé.
  - **Un devis au numéro saisi à la main** (« EG-2026-118 ») ne consomme plus de numéro de la série, et le suivant le suit, jusqu'à ce qu'un préfixe ou un premier numéro soit choisi dans les réglages.
  - **Un nouveau devis commence avec** la validité, la TVA, l'acompte et les conditions de règlement de l'entreprise. L'acompte d'un devis accepté est proposé à la facturation.
- **Alternatives écartées** : un éditeur de modèle (trop long à prendre en main, et chaque entreprise pourrait retirer une mention obligatoire) ; copier le modèle d'un logiciel du marché (nous reprenons la disposition commune, pas un dessin).
- **Contrats** : même préfixe et même premier numéro réglables que les autres (migration 0061). Un contrat garde le numéro que sa série lui a donné (`crm_contracts.base_number`), quels que soient les réglages ensuite ; un numéro saisi à la main est sauté.
- **Statut** : fait.

## ADR-091 — Envoi des e-mails : le serveur réglé dans l'administration, la boîte de chaque entreprise

- **Date** : 2026-12-25
- **Contexte** : les e-mails partaient déjà par un serveur SMTP (la messagerie du serveur, ADR-032), mais réglé seulement sur le serveur : l'exploitant ne pouvait ni le voir, ni le changer, ni savoir pourquoi un e-mail ne partait pas. Et tous les devis partaient de l'adresse de Pilao.
- **Décision** :
  - **Dans l'administration** (Réglages, « Envoi des e-mails (SMTP) ») : le serveur en service, un formulaire, un e-mail d'essai. Le nouveau serveur n'est gardé qu'après un vrai e-mail à l'administrateur et le code de son application (qui règle ce serveur lit tous les liens de connexion) ; mot de passe chiffré, jamais remontré. La valeur de l'administration passe avant celle du serveur, sans redémarrage ; « Revenir au serveur d'origine ». Si le mot de passe ne peut plus être lu, Pilao repasse par le serveur d'origine et le dit.
  - **Chaque entreprise relie sa boîte** (« Envoi des e-mails », dans les Réglages du CRM) : devis, factures, relances et bons de commande partent alors de son adresse, à son nom. L'entreprise écrit son adresse, Pilao trouve le serveur (son domaine, sinon les serveurs qui reçoivent son courrier, `app/domain/mail_providers.py`), il reste le mot de passe à écrire. Un vrai e-mail à la personne qui règle, puis c'est gardé (`app/services/mailbox.py`, table `org_mailboxes`).
  - **Jamais de repli en silence** : une boîte reliée qui refuse, et rien ne part ; l'écran dit pourquoi et où corriger. Un client doit toujours recevoir l'e-mail de l'adresse annoncée.
  - **Sans boîte reliée**, rien ne change : « Entreprise via Pilao », les réponses vont à l'entreprise. Les e-mails de compte (inscription, mot de passe, alertes) restent toujours ceux de Pilao.
  - **La raison d'un refus en français** (`why`, `app/core/email.py`) : identifiant, certificat, port, nom du serveur, destinataire.
  - **Un client refusé n'est plus dit « envoyé »** : quand le serveur prenait la copie cachée mais refusait l'adresse du client, Pilao notait l'envoi. Trouvé avec le petit serveur d'essai des tests (`tests/smtp_server.py`).
- **Sécurité** : adresse publique vérifiée puis utilisée pour la connexion (le nom ne peut pas changer entre les deux), certificat toujours vérifié, ports 465, 587 et 2525, dix essais par heure, administrateurs seulement, mot de passe absent de l'export.
- **À savoir** : Microsoft ferme l'envoi par mot de passe de Microsoft 365 (fin décembre 2026 pour les comptes existants) ; l'écran le dit. Google demande un mot de passe d'application. Une connexion « Se connecter avec Microsoft / Google » (OAuth) viendra si des clients en ont besoin.
- **Alternatives écartées** : envoyer au nom de l'entreprise depuis le serveur de Pilao (les messageries le rejettent ou le classent en indésirable, SPF et DMARC) ; un service d'envoi pour tous (chaque client devrait changer ses réglages DNS).
- **Statut** : fait.

## ADR-092 — « Ouvre le devis » ouvre son PDF

- **Date** : 2026-12-25
- **Contexte** : « ouvre le devis » avait deux sens pour l'assistant, la page du devis ou son PDF ; il choisissait tantôt l'un, tantôt l'autre. Or presque tout le monde veut voir le document, pas l'écran où on le modifie.
- **Décision** :
  - **Ouvrir, montrer, voir** un devis, une facture ou une commande : son PDF. **Modifier, mettre à jour, changer**, ou « la page » : sa page.
  - **La règle est dans Pilao, pas seulement dans le prompt** : les deux outils qui ouvrent (`find`, `open_file`) donnent le PDF ; seul `page: true` donne la page. Un modèle qui prend l'un ou l'autre arrive au même endroit.
  - **Quelque chose s'ouvre toujours** : sans PDF (facture en brouillon, PDF en préparation), la page, avec la raison. Avant, rien ne s'ouvrait.
  - **Devant le PDF, on reste sur le devis** : `record_of` (`app/services/files.py`) dit de quoi un fichier est le document ; « ce devis » marche depuis le lecteur, qui a un bouton « Page du devis ».
- **Alternatives écartées** : demander à chaque fois « le PDF ou la page ? » (une question de trop pour l'ordre le plus courant).
- **Statut** : fait.

## ADR-093 — Le client accepte et signe le devis en ligne

- **Date** : 2026-12-26
- **Contexte** : un devis envoyé devait être imprimé, signé, scanné et renvoyé. L'exploitant veut que le client l'accepte depuis son téléphone, sans compte. La même page servira à la place de marché (SUI-5).
- **Décision** :
  - **Un lien par version du devis** (`/d/{jeton}`, table `quote_links`), dans l'e-mail du devis (à la place de `[lien du devis]`) ou envoyé par SMS ou WhatsApp. Le client lit les pages du PDF, l'accepte (nom, case « Bon pour accord », signature au doigt), le refuse (raison, un mot) ou pose une question.
  - **Jamais un ancien prix** : le lien est attaché au PDF exact qui a été envoyé (`quotes.file_id`). Devis modifié, remis en brouillon, perdu, prix du dossier changés ou validité passée : la page le dit et ne prend plus d'accord. Tant que rien ne change, renvoyer l'e-mail redonne le même lien.
  - **Le devis passe seul à « Accepté » ou « Perdu »** ; l'entreprise reçoit un e-mail et une ligne dans « À traiter ». Un devis signé ne se modifie plus : on le remet en brouillon (la copie signée est gardée) ou on le copie.
  - **La copie signée** (`app/exports/signed_quote.py`) : le PDF lu par le client, sa signature dans le cadre « Le client », et une page « Accord du client » (montant, nom, fonction, date et heure, adresse IP, appareil, empreinte SHA-256 du devis). Faite dans le worker (`app/services/quote_answers.py`), envoyée au client de l'adresse de l'entreprise, puis à l'entreprise.
  - **L'accord est gardé d'abord, les e-mails ensuite** : un serveur d'envoi en panne ne perd rien ; Pilao réessaie toutes les dix minutes pendant six heures, et la page du devis dit si la copie du client est partie.
  - **La signature est un tracé**, pas une image : des points entre 0 et 1, vérifiés par le serveur, aussi nets sur le PDF que sur l'écran.
  - Bibliothèques : `reportlab` et `pypdf` passent dans les dépendances de production.
- **Sécurité** : jeton de 256 bits, retrouvé par son empreinte, gardé chiffré pour pouvoir être recopié ; même réponse pour un lien inconnu, une entreprise suspendue ou sans CRM ; ni coût, ni marge, ni autre devis ; page jamais indexée ni gardée en cache ; limites par adresse IP.
- **Valeur** : signature électronique simple (règlement eIDAS), suffisante pour un devis courant ; sa force vient des preuves gardées. Pas une signature avancée ou qualifiée.
- **Alternatives écartées** : un service de signature (Yousign, DocuSign : payant à chaque signature, trop lourd pour un devis courant ; possible plus tard) ; répondre au client dans la page (l'e-mail et le téléphone suffisent ; à revoir avec la place de marché) ; « vu par le client » (les messageries ouvrent les liens toutes seules : l'information serait fausse).
- **À vérifier** : Q33 (client particulier).
- **Statut** : fait.

## ADR-094 — LiveKit, second choix de la conversation en temps réel

- **Date** : 2026-12-26
- **Contexte** : la conversation passe par ElevenLabs (ADR-073), environ 0,08 $ la minute. L'exploitant veut essayer LiveKit (d'abord leur service en ligne, plus tard sur notre serveur) sans perdre ElevenLabs : « si LiveKit échoue, on revient à ElevenLabs ». Conception : `docs/superpowers/specs/2026-12-26-livekit-second-choix-design.md`.
- **Décision** :
  - **Un choix dans l'administration** (Réglages, « LiveKit (second choix) ») : adresse, clé et secret du projet vérifiés chez LiveKit, secret chiffré, code redemandé. « Essayer LiveKit » tient une vraie conversation d'une phrase dans une salle ; le choix ne s'ouvre qu'après un essai réussi. Une autre clé (LiveKit ou ElevenLabs) : essai à refaire, retour à ElevenLabs.
  - **LiveKit ne fait que transporter le son.** Un nouveau service, `python -m app.workers.voice`, entre dans chaque salle, écoute et parle avec ElevenLabs (même voix, même vitesse), trouve la fin des phrases sur notre serveur, et pose les questions à la même adresse qu'ElevenLabs (`POST /voice/chat/completions`) : mêmes outils, mêmes droits, mêmes chiffres vérifiés.
  - **Le repli se fait dans la page, dans le même geste** (`wayAfter`, `apps/web/lib/live.ts`) : LiveKit, puis ElevenLabs, puis sa ligne simple, puis la voix de secours. Une coupure en pleine conversation reprend la même conversation avec ElevenLabs. Le service donne signe de vie toutes les 4 secondes (`pilao:voice` dans Redis) : arrêté, la conversation part tout de suite chez ElevenLabs.
  - **Passer à notre propre serveur LiveKit** ne demande que d'autres valeurs dans la même carte.
  - Un fichier par bibliothèque : `components/assistant/livekit.ts` dans la page ; `app/ai/rooms.py`, `room_agent.py` et `room_trial.py` sur le serveur.
- **Sécurité** : jeton pour une seule salle, deux minutes pour entrer, micro seulement ; le projet, la clé et la voix ne sortent pas du serveur ; aucun nom donné à LiveKit ; l'enregistrement et les relevés de leur bibliothèque sont coupés (`record=False`).
- **Limite** : hors de leur agent, ElevenLabs peut garder ce qui est dit dans l'historique du compte (« aucune conservation » : offre Enterprise seulement). La carte et les pages légales le disent. À garder pour des essais avant la réponse à Q31.
- **Coût** : environ 0,03 $ la minute (`LIVEKIT_USD_PER_MINUTE`), estimé avec leurs prix publics du 26/12/2026 ; à comparer à la première facture.
- **Alternatives écartées** : les modèles de LiveKit (« Inference » : ElevenLabs n'y est plus), un agent hébergé chez eux (payé à la minute, notre code chez eux), une salle sans leur bibliothèque (fin de phrase et coupures à réécrire).
- **Vérifié** : avec le vrai serveur LiveKit (libre, v1.14.1) sur cette machine et un faux ElevenLabs, y compris le service tué en pleine phrase. **Pas encore avec LiveKit Cloud ni la vraie voix** : c'est ce que fait « Essayer LiveKit ».
- **Statut** : fait ; éteint au départ.

## ADR-095 — Demandes de clients : le client écrit son besoin, les entreprises répondent

- **Date** : 2026-12-27
- **Contexte** : l'exploitant veut une place de marché où le client ne cherche pas une entreprise : il écrit sa demande, elle va à celles qui conviennent, chacune valide un devis préparé avec ses propres prix, et le client les compare. Le nettoyage d'abord, puis la plomberie, l'électricité et la peinture. Conception : `docs/superpowers/specs/2026-12-27-place-de-marche-design.md`.
- **Décision** :
  - **Le client, sans compte** (`/demande`) : son texte, cinq photos ou fichiers au plus ; Pilao montre ce qu'il a compris, le client corrige et touche dans l'ordre ce qui compte pour lui (trois choix au plus) ; un code à six chiffres envoyé à son e-mail, et la demande part. Sa page (`/demande/{jeton}`) montre les devis classés ; il les ouvre, signe, refuse ou questionne sur la page de l'ADR-093.
  - **Cinq devis au plus** : cinq entreprises à la fois, choisies par le métier, la distance (30 km au départ, réglée par l'entreprise) et les travaux déjà faits ; trois jours pour répondre ; celle qui refuse ou se tait laisse sa place (quinze invitées au plus). Un tour toutes les quinze minutes (`sweep_requests_job`).
  - **Le devis préparé** : l'IA lit la demande et rapproche ses travaux de ce que l'entreprise a déjà (cadences, liste de prix, anciens devis) ; **les prix sont calculés par Pilao**, chacun avec sa source écrite dessous ; sans prix connu, la case est vide (« Donnez votre prix. »). Rien ne part sans « Valider et envoyer », et le devis devient un devis normal du CRM.
  - **Le classement est un calcul** (`app/domain/request_ranking.py`) : prix, travaux semblables, date, distance, attestations, pesés par les choix du client ; la raison est écrite sous chaque devis. L'abonnement ne change aucun rang ; une entreprise sans travaux dans Pilao est dite « Nouvelle », jamais mise de côté.
  - **Un seul devis accepté** : la demande est tenue pendant l'accord ; les autres devis passent à « Perdu », leurs entreprises voient leur place sur chaque critère, jamais le nom ni le prix des autres.
  - **Les coordonnées du client** ne vont qu'à l'entreprise dont il accepte le devis (un téléphone ou un e-mail écrit dans le texte est masqué). S'il pose une question, il choisit où on lui répond.
  - **Fermé au départ** : la page du public et les demandes des particuliers sont deux interrupteurs de l'administration ; une adresse d'essai permet de tout essayer. Module « Demandes de clients », jamais donné par défaut ; il lui faut le CRM. Aucun crédit pour l'entreprise pendant les essais (Q34).
- **Données** : tables sans entreprise pour la demande (`client_requests`, `client_request_files`), tables de l'entreprise pour sa réponse (`request_offers`, `request_settings`), migration 0063. Distances calculées dans Pilao avec la liste des communes (`app/data/towns.csv`, Etalab et IGN, Licence Ouverte) : aucun service appelé.
- **Alternatives écartées** : un annuaire à parcourir (l'exploitant n'en veut pas) ; envoyer la demande à tout le monde (du travail pour rien, trop de devis) ; laisser l'IA noter les devis (une note sans calcul ne s'explique pas).
- **Pas dans ce lot** : avis des clients, paiement en ligne, prix d'une demande ou commission (Q34), messagerie, autres métiers, l'assistant sur les demandes.
- **À vérifier avant d'ouvrir** : un juriste (particuliers, Q33 ; règles des places de marché en ligne et de leur classement, Q34), et la lecture d'une vraie demande par un vrai modèle : pour l'instant, seulement essayée avec un faux.
- **Statut** : fait ; fermé au public au départ.

## ADR-096 — « Qui a gagné avant » : le marché précédent, dans les données publiques

- **Date** : 2026-12-27
- **Contexte** : avant de répondre, une entreprise veut savoir qui tient le marché aujourd'hui, à quel montant et jusqu'à quand. Tout est public, mais réparti dans deux listes, sans lien avec l'annonce : il faut retrouver l'acheteur, puis le bon marché parmi les siens.
- **Décision** :
  - **Deux listes, lues ensemble** : les marchés signés publiés par le ministère de l'Économie (DECP : montant, durée, nombre d'offres, titulaire par son numéro) et les avis d'attribution du BOAMP (titulaire par son nom, montant quand l'acheteur l'écrit). Un marché présent dans les deux n'est montré qu'une fois.
  - **L'acheteur d'abord** : son numéro vient de l'avis, sinon de ses derniers avis au BOAMP, sinon de l'annuaire des entreprises. Au moindre doute, il est dit « pas reconnu avec certitude » et seuls les avis à son nom sont lus.
  - **Le bon marché est trouvé par des règles** (`app/domain/past_awards.py`), pas par l'IA : mêmes prestations, même lieu ou même objet, travaux et fournitures écartés. Ce qui ressemble est « Sans doute le marché d'avant » ; le reste va dans « Autres marchés de cet acheteur ».
  - **Rien d'inventé** : montant, durée ou nombre d'offres absents sont dits « non publiés » ; un montant sous 500 € est une valeur de remplissage, ignorée ; un accord-cadre donne un maximum, écrit « Jusqu'à » ; un résultat écrit en phrases est montré tel quel ; chaque ligne a un lien vers sa source.
  - **À la demande** : la recherche part au premier clic, en arrière-plan, et reste sept jours (une heure si une liste n'a pas répondu). Une annonce est cherchée une fois pour toutes les entreprises (`tender_past_awards`, données publiques) ; un dossier sans annonce a sa propre recherche (`bid_past_awards`, avec `org_id`).
  - **Ni IA, ni crédit.** Visible aussi sans « Voit les prix » : ce ne sont pas les prix de l'entreprise.
  - **L'assistant** répond à « qui a gagné la dernière fois ? » (`who_won`), pour un dossier ou une annonce ; il dit que c'est le marché le plus proche trouvé et n'en tire pas un prix à proposer.
- **Mesuré** sur 100 vraies annonces de nettoyage ouvertes (27/12/2026) : acheteur reconnu 100 fois, marché d'avant trouvé 79 fois, d'autres marchés seulement 9 fois, rien 12 fois ; environ 2 secondes, 12 au plus. Les erreurs vues (toitures, démolition, achat de produits, fontaines, aires d'accueil) ont chacune un test.
- **Vie privée** : seuls partent le nom et le numéro de l'acheteur public, et des mots de l'objet. Rien de l'entreprise cliente.
- **Alternatives écartées** : demander à l'IA de choisir (payant, et une erreur ne s'explique pas) ; copier les deux listes chez nous (1,5 million de lignes à tenir à jour pour quelques recherches par jour) ; chercher à l'avance pour toutes les annonces (des milliers d'appels pour des annonces jamais ouvertes).
- **Limites** : les petits marchés ne sont pas toujours publiés ; en 2024, le BOAMP ne donne presque jamais le titulaire dans ses avis ; la date de fin est calculée (signature + durée), sans les avenants non publiés.
- **Statut** : fait.

## ADR-097 — L'assistant fait tout ce qu'une personne fait à l'écran

- **Date** : 2026-12-27
- **Contexte** : l'exploitant a demandé le devis signé, puis la création d'un fournisseur : l'assistant ne savait pas. Demande : « qu'il ait accès à toutes les fonctionnalités », avec une validation. L'ADR-077 laissait à l'écran le profil, les réglages, les utilisateurs et la suppression d'un dossier.
- **Décision** :
  - **Tout ce qui se change à l'écran a son outil.** Un test compare chaque route qui écrit avec la liste des outils (`tests/api/test_assistant_covers_the_site.py`) : une nouvelle route le fait échouer tant qu'un outil ne la fait pas, ou que la raison de la laisser à l'écran n'est pas écrite.
  - **Restent à l'écran**, avec leur raison : les mots de passe (jamais dits dans une conversation), la fermeture du compte et l'export de toutes les données, les imports de grands tableaux (relus ligne à ligne), l'envoi d'un gros DCE en morceaux.
  - **Le « oui » d'abord** (`app/domain/consent.py`, ADR-077) pour ce qui part, ne se rattrape pas ou engage l'entreprise : envoyer, supprimer, passer une commande, inviter ou retirer une personne, changer l'identité de l'entreprise ou un réglage, dépenser des crédits qui n'ont pas été demandés. Le reste se fait tout de suite.
  - **Les mêmes services que les écrans**, donc les mêmes contrôles, les mêmes droits et le même journal. Un compte sans « Voit les prix » n'a ni fournisseurs, ni commandes, ni prix ; les utilisateurs se gèrent seulement par un administrateur.
  - **Deux sortes d'outils** : les courants, donnés avec leurs arguments ; les autres (`rare`) en une ligne. Appelé sans rien, un outil rare dit ce qu'il prend (`a_lui_donner`), puis fait. La question envoyée au modèle reste courte, et les ordres de tous les jours aussi rapides qu'avant.
  - **Jamais un prix inventé** : un prix écrit dans la liste de prix, une commande ou une facture doit avoir été dit par la personne (`ask.told`).
  - **Le devis signé** s'ouvre en PDF (la copie signée par le client). Le lien du client s'affiche à l'écran, jamais dans le journal de l'assistant.
- **Toujours non** : signer, remplir la déclaration sur l'honneur, déposer une offre.
- **Alternatives écartées** : un outil général « appelle cette page » (le modèle choisirait lui-même quoi écrire, sans question ni contrôle propres à l'action) ; donner les arguments de tous les outils à chaque question (réponse plus lente et plus chère).
- **Limites** : un outil rare demande un tour de plus. Le choix du bon outil dépend du modèle : à essayer avec le vrai modèle.
- **Statut** : fait.

## ADR-098 — L'acte d'engagement de l'acheteur rempli, et l'état de chaque pièce demandée

- **Date** : 2026-12-27
- **Contexte** : premier lot de « Informations réutilisables pour chaque appel d'offres ». L'entreprise recopie à la main son identité, son lot et son prix dans l'acte d'engagement, et ne sait pas d'un coup d'œil ce qui est prêt. Conception : `docs/superpowers/specs/2026-12-27-acte-engagement-design.md`, écrite après la lecture de vrais actes publics.
- **Décision** :
  - **Le document de l'acheteur est rempli, jamais réécrit.** Word et RTF : les valeurs vont dans les cases vides, à la place des points, dans les champs. PDF : elles sont écrites par-dessus la page. Rien d'autre ne bouge.
  - **Des règles, pas d'IA** (`app/domain/commitment.py`) : l'intitulé et la partie du document disent ce qui est demandé. Un intitulé inconnu devient une question (ADR-078). Seules les parties de l'entreprise sont remplies : ni groupement, ni sous-traitants, ni acheteur, ni nantissement.
  - **Restent à l'entreprise** : RIB, lieu, date, signature. Pilao les liste, ne les demande pas, ne les écrit pas. Une case ne se coche que sur une réponse.
  - **Le montant est celui du fichier de prix** du même lot, une fois toutes les lignes chiffrées ; un écart est signalé et se corrige d'un clic.
  - **Un acte par lot**, gardé comme document du dossier (`commitment`, `dce_file_id`, migration 0065), refait quand une réponse change, mis dans le ZIP. Il suit les droits des fichiers de prix (ADR-066).
  - **L'état de chaque pièce** (`app/domain/required_pieces.py`, `app/services/required_pieces.py`, `GET /bids/{id}/pieces`) est calculé à la lecture, depuis le profil, le coffre-fort, le fichier de prix et les documents. Une pièce que Pilao ne reconnaît pas est « à joindre », jamais « prête ». L'étape Documents, l'analyse et l'assistant disent la même chose.
- **Vérifié** sur 36 vrais actes Word publics, et sur leurs versions PDF. Ces fichiers ne sont pas dans le dépôt ; les tests ont des actes inventés de la même forme.
- **Alternatives écartées** : un acte d'engagement écrit par Pilao (l'acheteur attend le sien) ; demander à l'IA de désigner les blancs (payant, erreurs invisibles) ; écrire l'IBAN (une erreur envoie l'argent ailleurs : l'entreprise le fait elle-même).
- **Limites** : PDF à champs de formulaire, scanné ou de plus de 60 pages laissé à l'entreprise ; réponse en groupement non remplie ; sur certains formulaires ATTRI1 en PDF, le signataire reste à écrire.
- **Statut** : fait.

## ADR-099 — Une information donnée une fois : le profil complété, relié au CRM

- **Date** : 2026-12-27
- **Contexte** : deuxième lot de « Informations réutilisables pour chaque appel d'offres ». Les cadres de mémoire demandent toujours les mêmes choses (qui dirige le chantier, quelles machines, quels produits, quels délais) ; l'entreprise les retapait dans chaque dossier, alors que son CRM en connaît une partie. Conception : `docs/superpowers/specs/2026-12-27-profil-relie-au-crm-design.md`.
- **Décision** :
  - **Chaque information a une place** : encadrement, produits, engagements, références, chiffre d'affaires dans le Profil ; attestations d'une personne dans le Coffre-fort ; stock, équipe, contrats et chantiers dans le CRM quand l'entreprise l'a.
  - **Le profil reste la seule table lue** par le mémoire, les listes et les formulaires. Une ligne venue du CRM garde un lien, dit son origine, suit chaque changement du CRM et ne se corrige que là. Sans le module, elle redevient modifiable dans le profil.
  - **Rien n'entre sans un clic** : le CRM propose, l'entreprise coche ; « Ne pas reprendre » est retenu. Une ligne du même nom est reliée, pas doublée. Le stock peut reprendre le profil de la même façon.
  - **Les huit informations les plus demandées** sont en haut du profil, dans l'ordre utile ; la carte se replie.
  - **Un engagement du profil est déjà accepté** : le mémoire l'écrit tel quel et ne le redemande pas (`app/domain/promises.py`).
  - **Les personnes** : nommées, et leur CV joint, seulement avec leur accord ; les formations sont données en nombres, depuis les attestations valides ; ces pièces ne partent que si le règlement les demande.
  - **« Voit les prix »** (change l'ADR-066) : le chiffre d'affaires et les montants des références sont cachés aussi, ainsi que le DC2, la liste des références et le ZIP qui les contiennent. Le texte du mémoire reste lisible : c'est le travail de la personne qui le rédige.
- **Données** : migration 0066 (quatre tables, colonnes ajoutées, toutes avec `org_id`).
- **Alternatives écartées** : faire lire le CRM directement par le mémoire (deux sources à comparer, et rien pour une entreprise sans CRM) ; copier sans lien (les deux finissent par se contredire) ; tout reprendre d'office (un sac poubelle n'a rien à faire dans un mémoire).
- **Limites** : le choix entre produit et consommable reste à l'entreprise ; une fiche de sécurité ou un CV est joint, pas encore lu (lot 4) ; ce qu'on tape dans un dossier ne revient pas encore au profil (lot 3).
- **Statut** : fait.

## ADR-100 — L'étape « À remplir » : répondre une fois, garder ou non

- **Date** : 2026-12-27
- **Contexte** : troisième lot de « Informations réutilisables pour chaque appel d'offres ». Ce qui manquait à un dossier était demandé à plusieurs endroits (mémoire, documents, profil), souvent après la rédaction, et une réponse donnée dans un dossier se perdait. Conception : `docs/superpowers/specs/2026-12-27-etape-a-remplir-design.md`, maquette validée par l'utilisateur.
- **Décision** :
  - **Un seul tableau, dans une étape à part**, entre l'analyse et le mémoire : ce que Pilao a, ce qui manque, ce qui est à confirmer. Le bloc « Ce qu'il manque » de l'onglet Mémoire et la carte « Avant la rédaction » (ADR-048) disparaissent.
  - **Des règles, pas d'IA** (`app/domain/to_fill.py`) : ce qui revient dans presque tous les dossiers, plus ce que ce DCE demande, reconnu dans les exigences de l'analyse. Aucun crédit.
  - **Jamais deux fois la même question** : un `[À COMPLÉTER]` du mémoire et une ligne d'un document qui parlent d'une même chose se rangent sur la même ligne.
  - **L'état est calculé à la lecture** (`app/services/to_fill.py`) ; seules les réponses sont gardées (`bid_answers`, migration 0067). Une réponse du dossier l'emporte sur le profil pour ce marché, et la rédaction la reçoit (`dossier_answers`).
  - **« Garder pour les prochains dossiers ? »** est toujours demandé, jamais supposé. Oui écrit dans le profil (encadrement, engagements, autres informations) ou sur la ligne d'origine (contact d'une référence, bruit d'une machine). Une personne n'est nommée ailleurs qu'avec son accord.
  - **Une promesse chiffrée du mémoire est acceptée ici**, par l'entreprise. Le texte accepté ne revient plus ; changé, il remplace l'ancien.
  - **Rien ne bloque** : on peut rédiger sans attendre.
- **Alternatives écartées** : demander à l'IA les questions du DCE (payant, et des questions différentes d'une fois à l'autre) ; écrire d'office chaque réponse dans le profil (« 6 agents le matin » n'est vrai que pour un marché) ; bloquer la rédaction tant que tout n'est pas rempli.
- **Complément (2026-12-29)** : sur un vrai dossier (42 lignes), le tableau d'un seul tenant était trop long. Un onglet par thème, un seul ouvert, avec son avancement en petit sous son nom (`components/dossier/to-fill-tabs.tsx`, `openTheme` et `nextTheme` dans `lib/to-fill.ts`) ; les trois nombres du haut restent ceux de tout le dossier et filtrent les onglets.
- **Limites** : une demande rare du DCE n'est vue que si le mémoire la laisse `[À COMPLÉTER]` ; ce que DC1 et DC2 demandent d'autre (cases, dates) reste dans l'étape Documents ; un chapitre retouché à la main garde l'ancienne réponse, et Pilao le nomme.
- **Statut** : fait.

## ADR-101 — Le remplissage rapide : une photo, un fichier, ou un Word donné à quelqu'un

- **Date** : 2026-12-27
- **Contexte** : quatrième et dernier lot de « Informations réutilisables pour chaque appel d'offres ». Le profil sert à tous les dossiers (ADR-099, ADR-100), mais le remplir demandait de tout taper : la marque et le bruit de chaque machine, la norme de chaque produit, l'expérience de chaque responsable. Et celui qui connaît la réponse n'est souvent pas celui qui a le compte. Conception : `docs/superpowers/specs/2026-12-27-remplissage-rapide-design.md`.
- **Décision** :
  - **Une photo ou un fichier par machine, par produit ou par personne** (plaque, notice, étiquette, fiche de sécurité, CV), lu en arrière-plan (`profile_reads`, migration 0068, prompt `lecture_fiche.md`). Le formulaire habituel s'ouvre rempli ; rien n'entre dans le profil ou le stock sans « Enregistrer ».
  - **Contrôlé par le serveur** (`app/domain/quick_read.py`) : dans un fichier qui a du texte, une marque, un modèle, un bruit, une norme, une date ou un nom qui n'y est pas est jeté ; sur une photo, tout est à vérifier. L'expérience est comptée par Pilao depuis la première année du CV, et il le dit.
  - **Une ligne qui existe est complétée, pas doublée** : seuls ses vides sont remplis, ce que l'entreprise avait écrit reste, et la différence est montrée. Une ligne qui vient du stock est complétée dans le stock.
  - **Une personne** : seulement l'utile. Adresse, téléphone, e-mail et date de naissance ne sont jamais proposés ; un CV qui en montre est signalé. L'accord d'être nommé n'est jamais coché par Pilao.
  - **« Faire remplir par quelqu'un »** : un Word à cases jaunes avec seulement ce qui manque, au dossier ou au profil. Il est relu **par des règles, sans IA** (la question à gauche, la case à droite) ; chaque réponse est montrée avant d'être enregistrée, et ce qui n'est pas compris est dit.
  - **0 crédit** pour une lecture (réglable dans l'administration) ; le Word ne coûte rien.
  - **L'assistant fait pareil** (`line_from_file`, `word_to_fill`, fichiers rangés par `place_files`) et n'enregistre qu'après un « oui ».
- **Alternatives écartées** : enregistrer d'office ce qui est lu (une plaque abîmée donnerait un faux modèle à un acheteur) ; un lien public à remplir sans compte (une page ouverte de plus à protéger, alors que le Word suffit) ; envoyer le Word depuis Pilao (il part de la boîte habituelle de l'entreprise) ; lire le Word rempli par l'IA (payant, et une réponse pourrait être réécrite).
- **Limites** : un Word rempli à la main puis photographié n'est pas lu ; une question réécrite dans le Word n'est plus reconnue (Pilao la montre) ; essayé avec une fausse IA seulement, pas encore avec un vrai modèle sur de vraies plaques.
- **Statut** : fait.

## ADR-102 — Archiver n'est pas supprimer : les dossiers rangés depuis leur liste

- **Date** : 2026-12-28
- **Contexte** : demande de l'exploitant (« on ne peut pas retirer un dossier, on ne peut pas chercher un dossier »). La liste n'avait ni recherche ni action ; un dossier perdu de vue restait en haut avec sa date passée ; « Supprimer », caché dans le dossier, emportait aussi un devis déjà envoyé au client. Ailleurs, une attestation ou une ligne du profil s'effaçait d'un clic, et ce qu'on archivait dans le CRM ne revenait pas.
- **Décision** :
  - **L'archive est une date, pas un statut** (`bids.archived_at`, migration 0069). Un marché perdu puis archivé reste perdu : les résultats et les statistiques ne changent pas, et « Remettre » le ramène exactement où il était.
  - **Un dossier archivé ne travaille plus** : ni tableau de bord, ni rappel, ni surveillance chaque matin, ni DCE partagé ou reçu par e-mail. Suivre de nouveau son annonce le remet.
  - **Ce qu'un client a reçu ne s'efface pas** : un dossier dont le devis est envoyé, signé, ou à l'origine d'un contrat, d'un chantier ou d'une facture refuse la suppression (`quote_sent`, `quote_used`) et propose l'archive. La règle est sur le serveur : l'écran et l'assistant la suivent.
  - **Le statut suit le travail** (`bid_facts.begun`) : « À étudier » devient « En cours » au premier vrai travail, sauf si l'entreprise a choisi autre chose.
  - **Une seule façon de faire** pour tout le site : le menu « ⋯ » (`components/row-menu.tsx`), la fenêtre de confirmation (`components/dialog.tsx`), la note avec « Annuler » (`components/notice.tsx`), « Archivés » et « Remettre » (`components/crm/archives.tsx`).
  - **La liste se cherche dans le navigateur** : une entreprise a au plus quelques centaines de dossiers, déjà lus en une fois.
- **Alternatives écartées** : un statut « archivé » (on perdrait gagné ou perdu) ; une corbeille vidée après 30 jours (une seconde sorte de suppression à expliquer, alors que l'archive suffit) ; effacer le dossier en gardant son devis seul (le devis renvoie à des lignes et des fichiers du dossier).
- **Limites** : le menu « ⋯ » arrive dans les listes du CRM avec l'ADR-103 ; un agent remis a besoin d'un nouveau lien, l'ancien reste coupé.
- **Statut** : fait.

## ADR-103 — Le même menu « ⋯ » dans tout le CRM : chaque ligne ne propose que ce que son état permet

- **Date** : 2026-12-28
- **Contexte** : suite de l'ADR-102. Dans le CRM, il fallait ouvrir la fiche pour agir ; un contrat ou un chantier créé par erreur ne s'effaçait pas, un chantier terminé trop vite ne se rouvrait pas ; les listes mélangeaient ce qui est en cours et ce qui est fini ; dix-sept questions s'ouvraient dans la petite fenêtre du navigateur, sans dire ce qui serait perdu.
- **Décision** :
  - **Des règles, pas des boutons grisés** : `quoteActions`, `contractActions` (`lib/crm.ts`), `projectActions` (`lib/crm-execution.ts`), `invoiceActions` (`lib/invoices.ts`), `orderActions` (`lib/logistics.ts`) disent, testées, ce qu'un état permet. Le serveur garde le dernier mot.
  - **Le menu de la ligne et celui de la fiche sont le même composant** pour un client, un contrat et un chantier (`components/crm/*-menu.tsx`). Un devis, une facture et une commande gardent leurs boutons sur leur page : l'étape en cours s'y lit déjà.
  - **Se rattraper plutôt que confirmer** : ce qui s'annule se fait tout de suite, avec « Annuler » pendant 12 secondes (envoyé, pause, archivé). Une question seulement pour ce qui efface, engage ou se voit chez le client.
  - **Supprimer reste pour les erreurs** : un contrat ou un chantier où personne n'a pointé, sans facture émise (ni aucune facture ou commande pour un chantier). Sinon `contract_used`, `project_used` : on arrête, on termine, on annule. Une facture émise s'annule par un avoir ; un devis envoyé ne se supprime pas.
  - **« Rouvrir » rend les dates** : `crm_visits.closed_by_work` (migration 0070) retient les passages annulés par la fin du chantier, et eux seuls reviennent, s'ils sont encore à venir.
  - **Les listes s'ouvrent sur ce qui est en cours** (devis, factures, chantiers, commandes ; « Actifs » pour les contrats). Une recherche sans résultat propose « Chercher partout », et la recherche du CRM ouvre l'onglet complet.
  - **Une ligne commune** (`components/list-row.tsx`) : toute la ligne ouvre la fiche, le menu est sa dernière colonne ; en tableau dès 58rem de page (un portable de 1 280 px), d'où des colonnes regroupées (date et validité, ville et téléphone, fournisseur et destination).
- **Alternatives écartées** : des cases à cocher et des actions groupées (personne ne l'a demandé, et une erreur toucherait dix devis) ; des boutons grisés (il faudrait expliquer chacun) ; le menu du clic droit (invisible, et absent du téléphone).
- **Limites** : sur téléphone, les lignes restaient longues (raccourcies par l'ADR-104) ; « Supprimer » s'affiche aussi sur un contrat ou un chantier qui a servi, et c'est la fenêtre qui dit pourquoi il refuse.
- **Statut** : fait.

## ADR-104 — Le téléphone : une ligne courte qui dit ses chiffres, et un assistant qui ne cache rien

- **Date** : 2026-12-28
- **Contexte** : troisième et dernier lot de « améliorer l'expérience » (ADR-102, ADR-103). Sur un téléphone, une ligne de devis ou de contrat prenait un quart de l'écran avec des montants sans leur nom, il fallait défiler avant de voir la première ligne, les huit filtres des annonces occupaient deux écrans, et la bulle de l'assistant couvrait un bouton sur presque chaque page, y compris sur un ordinateur portable.
- **Décision** :
  - **L'assistant a sa place à lui, jamais sur la page** : dans la barre du haut sur un téléphone ou une tablette, à côté de « Menu » ; en onglet étroit dans la marge de droite sur un ordinateur ; en bulle seulement sur un écran assez large pour qu'elle reste hors de la page (104rem). Un seul bouton est affiché à la fois.
  - **Une ligne de liste se lit en trois temps** sur un téléphone (`RowCell`, `components/list-row.tsx`) : le nom et l'état, à qui, puis les chiffres avec leur nom. Une valeur vide ne prend pas de place ; en tableau elle reste « — ».
  - **Ce qui sert de temps en temps se replie** : les dates des listes derrière « Dates », les sept filtres des annonces derrière « Filtres » (partout, avec leur nombre) ; la recherche des annonces reste visible et s'applique en tapant. Les onglets d'une liste glissent sur une seule ligne.
  - **Une annonce garde un bouton sur téléphone** (suivre, ou ouvrir le dossier) ; le reste est dans « ⋯ ». Sur un ordinateur, tout reste visible.
  - **Un tableau ne se coupe plus** : les lignes d'une facture et la rentabilité disent leurs colonnes secondaires sous le nom.
  - **La phrase qui explique une page** (`intro` de `PageTitle`) ne s'affiche que sur un ordinateur ; celle qui dit de quel dossier ou client il s'agit (`subtitle`) reste partout.
- **Alternatives écartées** : une bulle qu'on déplace ou qu'on ferme (un réglage de plus, et elle cacherait encore quelque chose) ; une barre d'onglets en bas de l'écran (elle prendrait la place des lignes, et les deux espaces ont douze entrées) ; une page à part pour le téléphone (deux écrans à tenir à jour).
- **Mesuré** (téléphone de 390 px, mêmes données) : première ligne des contrats à 468 px au lieu de 953, des devis à 576 au lieu de 889 ; une ligne de devis de 112 px au lieu de 205. Sur 26 pages, 55 défauts relevés (boutons cachés, textes coupés, pages trop larges) au départ, aucun à la fin.
- **Limites** : le tableau des surfaces et le fichier de prix se font encore défiler de côté sur un téléphone, ils se remplissent mieux sur un ordinateur. L'administration de la plateforme n'est pas concernée.
- **Statut** : fait.

## ADR-105 — « Pilao DCE », un programme pour Windows : la personne tape le code, le programme prend les fichiers

- **Date** : 2026-12-28
- **Contexte** : dans « Tous les DCE », les sites à captcha se prennent à la main (AWS : 78 des 100 derniers liens de nettoyage relevés ce jour-là). Seul le code demande une personne ; ouvrir la page, chercher le retrait anonyme, enregistrer chaque fichier, revenir les déposer et passer à la suivante, non. L'exploitant demande : « on ne contourne pas le captcha, je le tape moi-même ; ensuite le programme télécharge directement ». L'ADR-063 avait écarté un programme sur son ordinateur ; cette décision revient dessus à sa demande. Conception : `docs/superpowers/specs/2026-12-28-programme-dce-windows-design.md`.
- **Décision** :
  - **Un seul fichier à ouvrir**, `Pilao-DCE.exe` (`tools/dce-desk/`, Python, Playwright, PyInstaller), avec le navigateur Edge ou Chrome déjà sur le PC. Rien d'autre à installer, aucune donnée d'entreprise dedans.
  - **Le code est tapé par la personne, toujours.** Le programme va jusqu'à la case et y met le curseur. Il ne lit pas l'image, ne remplit rien, n'appelle aucun service, et ne cache pas qu'il est un navigateur piloté.
  - **robots.txt lu en direct** : un site qui refuse les programmes (achatpublic), ou qui ne répond pas, n'est touché par aucun clic du programme ; il garde seulement ce que la personne télécharge.
  - **Il ne clique que sur ce qui ressemble à un fichier du DCE** (`links.py`) : jamais s'identifier, déposer, poser une question, payer. Le ZIP complet passe avant les fichiers séparés.
  - **« DCE complet » tout seul seulement quand c'est sûr** : site connu, fichiers trouvés, tous pris ; et cinq secondes pour dire « Attendre ». Sinon la personne décide, « Garder en brouillon » en premier quand un fichier manque.
  - **Un PDF s'enregistre, il ne s'affiche pas** : l'Edge de Windows affiche les PDF et ignore le réglage prévu pour cela (mesuré sur le Windows de GitHub, le même Edge sous Linux l'écoute). La réponse du site est donc marquée « à enregistrer » en route (`browser.py`, page principale seulement) ; un PDF ouvert dans un onglet est redemandé puis l'onglet fermé.
  - **Un site qui dit non est laissé** : le premier jour d'usage, AWS a montré sa « page d'opposition » à la 22e annonce (trop de pages ouvertes par un programme ; sa limite n'est pas connue). Depuis la version 1.1, cette page, ou une réponse 403 ou 429, arrête le programme : le site est marqué « Accès fermé » et n'est plus ouvert, même après un redémarrage, jusqu'à ce que la personne dise que le site a donné son accord. Jamais un autre ordinateur ni un autre réseau pour passer quand même.
  - **Deux minutes entre deux DCE d'un même site** (choix de l'exploitant), affichées en compte à rebours sur une page vide : un clic pendant l'attente ne peut pas ranger un fichier dans la mauvaise annonce. Un autre site n'attend pas. À revoir avec la réponse d'AWS (Q35).
  - **Dix secondes entre deux pages d'un même site** ouvertes par le programme (`pace.py`), comme le robot de l'ADR-045, et dix secondes après la fin d'un téléchargement avant le suivant.
  - **Un DCE n'est « complet » tout seul que si tout ce que la page nomme est arrivé, RC et CCTP compris** (`pieces.py`, ZIP ouverts). Le programme relève chaque nom de fichier écrit sur la page, lien ou non, et le compare à ce qu'il tient ; ce que le ZIP « tout télécharger » ne contient pas est pris à part ; le reste est dit (« Pas vu : BPU lot 3.xlsx ») et la personne regarde. Un ZIP, un Word ou un Excel arrivé coupé est compté « Pas venu ». Limite : une pièce que le site n'affiche pas ne se devine pas.
  - **Corrigé en 1.1** : sur une page où chaque ligne a le même lien (`javascript:void(0)`, ou le même bouton « Télécharger »), la version 1.0 pouvait ne prendre que le premier fichier et se croire complète. Un fichier envoyé sous le nom « unknown » prend celui de sa ligne.
  - **Tous les lots** (demande de l'exploitant, le DCE est pour toutes les entreprises) : après le code, le programme coche les cases des lots ou des fichiers et valide, quand un seul bouton le fait. Jamais une case qui accepte, atteste ou abonne. Des lots à prendre un par un restent à la personne.
  - **Une notification de Windows** quand c'est à la personne (après l'attente, quand il manque quelque chose, à la fin, si un site ferme la porte). Le panneau a pour cela sa propre adresse, `https://pilao-dce.localhost`, donnée par le programme sans rien demander au réseau ; les sites visités n'ont pas ce droit.
  - **« Pris »** : ce qui a été pris sur ce PC reste affiché après un redémarrage, avec le nombre de documents, leur liste, ce qui manque et l'état de l'envoi. Les sites ont un bouton chacun (dix annonces au moins, et PLACE), les autres ensemble.
  - **Les boutons répondent toujours** : une page se tait tant que son site prépare un fichier ; le programme ne l'attend jamais plus d'une seconde.
  - **Les mêmes règles que la page** : même liste, même ordre (ADR-064), mêmes morceaux de 2 Mo et même antivirus (ADR-065, ADR-067). Les fichiers restent aussi dans `Documents\Pilao DCE`, un dossier par annonce ; une coupure ou une fermeture ne perd rien.
  - **Une clé à part** (`/admin/dce-desk-key`, migration 0071), une par administrateur : elle ne donne que la liste et le dépôt des DCE, sous `/dce-desk`, jamais `/admin`. Montrée une fois, gardée en empreinte, fermée d'un clic ; elle s'éteint avec le compte.
  - **Fait et essayé sur un vrai Windows par GitHub** (`.github/workflows/dce-desk.yml`), puis donné au bouton « Télécharger le programme » depuis la branche par défaut seulement.
- **Alternatives écartées** : une extension de navigateur (magasin d'extensions, gros fichiers difficiles) ; un navigateur sur le serveur montré dans l'administration (le site verrait le serveur, pas la personne) ; un service qui résout les captchas (contraire à la règle 5).
- **Limites** : la page d'AWS après le code n'a pas pu être vue avant le premier vrai essai ; une page non comprise est gardée (`_page.html`) pour corriger les règles. Le captcha de Google sur e-marchespublics peut être plus exigeant dans ce navigateur. Le programme n'est pas signé : Windows avertit à la première ouverture.
- **Statut** : fait, à essayer sur les vrais sites.

## ADR-106 — Un mémoire et une analyse qui ne font pas peur, et l'assistant qui écrit dans le document ouvert

- **Date** : 2026-12-29
- **Contexte** : l'exploitant, sur la page du mémoire : trop de textes, trop de boutons, « ça fait peur ». Mesuré ce jour-là sur un mémoire de 81 mots : 3 100 pixels de haut, dont 750 avant le premier mot. Demande : découper, ouvrir et fermer, et travailler avec l'assistant à côté, en voyant le document changer. Maquette acceptée le 29/12. Conception : `docs/superpowers/specs/2026-12-29-memoire-et-analyse-calmes-design.md`.
- **Décision** :
  - **Une étape ouverte a toute la page** : le haut du dossier tient en une ligne, les étapes en pastilles ; la vue d'ensemble de l'ADR-053 est à une flèche.
  - **Fermé d'abord, un seul ouvert à la fois** : un bandeau dit la seule chose à faire, puis une ligne par chapitre (mémoire) ou par sujet (analyse, cinq lignes). Le chapitre ouvert est dans l'adresse (`?chapitre=`) : un lien, un rechargement et l'assistant disent la même chose.
  - **Une question est posée là où elle sert** : l'information qui manque, la promesse chiffrée, le chiffre ou le nom d'origine inconnue sont surlignés dans le texte, avec leur question dessous. Ils viennent des contrôles existants, par des règles, sans IA ni crédit. « C'est juste » retire le signalement ; un chapitre rédigé de nouveau est contrôlé de nouveau.
  - **« Relu » vaut pour un texte précis** (`memoir_sections.read_revision`) : il tombe quand le texte change.
  - **L'assistant est à côté** : ouvert de lui-même sur un ordinateur pour ces deux étapes, une barre au pied de l'écran sur un téléphone. Il reçoit le chapitre ouvert et le passage touché (`lib/desk.ts`, champ `about`) ; le serveur connaît ce passage mot pour mot, l'IA ne le recopie pas.
  - **Ce qui change se voit dans le texte** : l'ancien barré, le nouveau en vert, « Garder » ou « Annuler » (`memoir_comments.kept`), encore là après avoir quitté la page. « C'est bon » garde tout le chapitre.
  - **Rien n'est retiré** : exigences, sources, historique, régénérer, plan, anciennes versions et analyse complète sont une action plus loin. Relancer l'analyse, qui coûte des crédits, demande maintenant confirmation avec son prix.
- **Alternatives écartées** : un résumé de chaque chapitre par l'IA (coût, erreur possible ; la première phrase du chapitre suffit) ; un éditeur comme Word dans la page ; des changements appliqués sans être montrés ; un second bouton pour ouvrir l'assistant sur ces pages.
- **Limites** : deux personnes sur le même chapitre : le dernier texte enregistré est affiché, et une modification partie d'un texte dépassé est refusée, comme avant. Sans le module « Assistant », toucher un passage ouvre la case de l'ADR-078. Les autres étapes du dossier gardent leur forme.
- **Statut** : fait. Change la page décrite par l'ADR-053 et l'écran de l'ADR-078 ; leurs règles restent.

## ADR-107 — Rien de faux sur un marché à plusieurs lots : le lot, l'effectif, les quantités et toutes les pièces

- **Date** : 2026-12-30
- **Contexte** : un vrai dossier de travaux (beaucoup de lots, l'entreprise répond au nettoyage) relu pièce par pièce. Quatre choses étaient fausses sans que rien ne le dise : un prix au forfait sans quantité donnait une ligne « Prête » et un total à zéro ; le DC2 additionnait des lignes d'équipe qui comptaient deux fois les mêmes personnes ; l'avis jugeait le marché entier et concluait « pas pour vous » ; le plan de sécurité, très long, prenait la place du planning et des réponses aux questions, jamais lus.
- **Décision** :
  - **Une quantité vide se voit.** La lecture relève la case de la quantité même vide. Un forfait compte pour 1, et ce 1 est écrit dans la case de l'acheteur ; pour toute autre unité, Pilao demande. Une ligne sans total n'est jamais « Prête ». Les fichiers déjà lus sont complétés par une tâche, sans IA ni crédit.
  - **L'effectif est un nombre dit par l'entreprise** (`organizations.headcount`, migration 0073), pas une addition. Les lignes d'un même métier sont signalées, jamais fusionnées sans une question. Sans effectif donné et avec des lignes douteuses, la case reste à compléter.
  - **Le lot avant l'avis.** Plusieurs lots et aucun choisi : pas d'avis du tout, une question à sa place. Le choix est gratuit, gardé dans le dossier (`bids.lot_label`), et l'avis se recalcule aussitôt par des règles : titres des lots pour le métier, montant du lot, et ce qui ne nomme que d'autres lots n'est pas compté. Sur un doute, rien n'est écarté. Relire le DCE pour ce lot reste un second clic, avec son prix.
  - **Toutes les pièces sont lues**, en autant d'appels qu'il faut, huit au plus, et les réponses sont réunies avec leurs pages. Les réponses aux questions passent en premier, comme un additif. Ce qui n'a pas pu être lu est nommé, pièce par pièce.
- **Alternatives écartées** : deviner le lot d'après le métier (une entreprise peut répondre à deux lots, ou à un lot voisin) ; relancer l'analyse toute seule après le choix (elle coûte un crédit) ; reprendre la tranche d'effectif du registre comme un nombre ; résumer les longues pièces avant de les lire (un appel de plus, et des pages perdues).
- **Limites** : un gros DCE coûte plus d'IA qu'avant, au même prix pour l'entreprise. Un point qui ne cite aucun lot compte pour tous. Une pièce qui dépasse les huit appels n'est pas lue en entier.
- **Statut** : fait.

## ADR-108 — Le mémoire est préparé avant d'être écrit, relu à part, et mis en page par Pilao

- **Date** : 2026-12-30
- **Contexte** : sur un vrai dossier de travaux, le mémoire de Pilao comparé à d'autres avait de bons tableaux et de vraies références, mais des défauts qui coûtent des points : des doutes sur ce que le DCE écrit pourtant, la même promesse redemandée dans plusieurs chapitres, les références et l'équipe répétées partout, deux effectifs qui se contredisent, pas de planning daté, une présentation simple. Chaque chapitre était écrit seul, sans savoir ce que disaient les autres.
- **Décision** :
  - **Une préparation avant d'écrire** (`memoirs.preparation`, migration 0074 ; `app/domain/memoir_preparation.py`, `prompts/preparation_memoire.md`). Un seul appel croise les faits du DCE, chacun avec son fichier et sa page : une phrase directrice, ce qui ne concorde pas d'une pièce à l'autre, dix engagements au plus, l'angle de chaque chapitre. Un croisement va dans le mémoire (`say`), devient une question à l'acheteur (`ask`) ou un point pour le prix (`price`) ; les deux derniers ne sont montrés qu'à l'entreprise. Sans préparation (panne), le mémoire s'écrit quand même.
  - **Un seul chapitre par tableau, une seule question par promesse.** Équipe, références, matériel, produits, planning, contrôles : le serveur désigne le chapitre qui montre chacun, les autres y renvoient. Une promesse dite dans trois chapitres se confirme une fois.
  - **Le planning est calculé par le code** (`app/domain/zone_planning.py`) avec les zones, dates et surfaces lues dans le DCE : jours ouvrés et m² par jour. Les heures et les effectifs restent à l'étape Prix.
  - **Un relecteur qui n'a pas écrit** (`app/domain/memoir_review.py`, `prompts/correcteur_memoire.md`) : un appel à part, qui reçoit le mémoire comme un texte à noter. Au départ avec le modèle de la rédaction ; l'administration peut lui en donner un autre, ce qui vaut mieux. Une note sur 10 par critère du règlement, et des défauts : le mémoire se contredit, une affirmation sans preuve, une phrase répétée, une phrase trop générale. Une remarque dont la citation n'est pas mot pour mot dans le mémoire est jetée. Les répétitions sont aussi trouvées par une règle, sans IA. Il ne change jamais le texte : « Corriger ici » demande la correction du passage, comme un commentaire (ADR-078). Il lit une fois après la rédaction ; ensuite, seulement au clic. Gratuit pour l'entreprise.
  - **Quatre mises en page faites par Pilao** (`app/domain/memoir_layout.py`, `app/exports/memoir_docx.py`) : Bandeau, Moderne, Sobre, Compact, à la couleur et avec le logo de l'entreprise ; page de garde, sommaire et tableau des exigences au choix (`memoirs.layout`). Le planning se dessine en barres et l'équipe en organigramme, d'après les tableaux du texte : rien n'est dessiné qui n'y soit écrit. Compact est proposé quand le règlement limite les pages ; sinon le dernier choix de l'entreprise est repris.
  - **Les pages sont comptées sur le vrai document** quand elles sont limitées : le Word est converti en PDF, et un dépassement se dit à côté du fichier. L'estimation d'avant suit la mise en page choisie.
- **Alternatives écartées** : laisser le relecteur corriger seul (l'entreprise ne saurait plus ce qui a changé, et une correction peut inventer) ; faire relire après chaque modification (un appel payé pour une virgule) ; un seul appel qui écrit tout le mémoire (trop long, coupé, et moins bon sur chaque critère) ; reprendre la présentation d'un autre produit ; des images faites par une IA dans le mémoire (invérifiables).
- **Limites** : deux appels d'IA de plus par mémoire, au même prix pour l'entreprise. La note est un repère, pas celle de l'acheteur. Un tableau du planning ou de l'équipe trop changé à la main reste un tableau. Le rendu des pages est celui de LibreOffice : Word peut couper une page ailleurs.
- **Statut** : fait ; à essayer sur un vrai dossier avec les vrais modèles.
## ADR-109 — Ce que le DCE dit se dit, avec sa page : la clause du marché, les durées du planning, plus de doute inutile

- **Date** : 2026-12-30
- **Contexte** : le même dossier de travaux relu après l'ADR-107. L'assistant donnait la pénalité du CCAG, que le CCAP rappelle avant de l'écarter plus bas dans la page ; le mémoire demandait à l'entreprise des durées « d'après le planning », alors que l'analyse les citait ; des mots écrits dans le DCE étaient signalés comme inconnus, plusieurs dans chaque chapitre. (L'ADR-108, le mémoire préparé puis relu, est écrite et pas encore en ligne.)
- **Décision** :
  - **La recherche dans les pièces rend la clause du marché** (`app/domain/page_search.py`) : deux passages d'une même page quand il le faut, celui qui déroge en premier et marqué comme tel, la phrase jusqu'à son point. Avec les extraits vient d'abord ce que dit l'analyse sur ces mots : elle a lu toutes les pièces ensemble.
  - **Les durées vont à tous les chapitres** (`app/domain/market_calendar.py`) : durée du marché, phases, délais et dates, dans quelque rubrique que l'analyse les ait mis, avec leur page. Si le modèle pose quand même une question « d'après le planning », Pilao écrit à sa place ce que dit le planning. Une date que le DCE ne fixe pas n'est pas demandée à l'entreprise.
  - **Un mot du DCE n'est jamais un doute** (`app/domain/tender_words.py`), même écrit autrement (« P.U.I. », « SUD-OUEST », « Nombre de chambres : 36 »). Un chiffre n'est connu que pour ce qu'il compte : « 36 mois » ne prouve pas « 36 machines », et l'effectif reste toujours à l'entreprise.
  - **Un même doute se demande une fois**, dans le premier chapitre qui le contient ; « C'est juste » vaut pour les autres et pour leurs anciennes versions.
- **Alternatives écartées** : donner la page entière à l'assistant (plus long, et la règle générale y reste la première) ; relire tout le DCE à chaque question ; relancer l'écriture d'un chapitre quand il pose une mauvaise question (un appel payé pour une phrase que Pilao connaît).
- **Limites** : une clause qui s'écarte du CCAG sans le dire (ni « dérogation », ni « déroge ») n'est pas marquée, mais son passage est rendu avec l'autre. Un mémoire déjà rédigé garde ses doutes jusqu'à la prochaine rédaction de ses chapitres.
- **Statut** : fait ; à essayer avec les vrais modèles.
