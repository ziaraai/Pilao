# 10 — Roadmap et tickets

Durée estimée de la V1 : environ 4 mois (≈ 80 jours de développement). Cocher au fur et à mesure.

## Phase 0 — Test des modèles d'IA (1 à 2 semaines)

Objectif : savoir si la génération est assez bonne, avec quel modèle, à quel coût.

- [ ] P0-01 Recevoir d'Abdraouf 3 DCE réels + les mémoires envoyés + son mémoire modèle + ses références → `samples/` (non versionné)
  - Reçu le 06/11 :
    - son mémoire de 2017 (`.odt`, entreprise ENG PRO) ;
    - le DPGF chiffré du lot 34 « Nettoyage final » de L'Orée du Parc (Villars) ;
    - le CCTP et le DPGF du lot CE16 « Plâtrerie-Peinture-Plafonds » du lycée Récamier (Lyon), qui n'est pas son métier.
  - Manquent : les RC, les mémoires réellement envoyés, et deux DCE de nettoyage complets.
  - Premier essai réel sur le CCTP CE16 (71 pages, modèle bon marché) : analyse juste et sourcée (34 exigences avec leur page, rien d'inventé sans RC), 9 chapitres sur 9, matrice faite, 0,13 € et 6,6 minutes.
- [x] P0-02 Extraction texte + OCR des DCE : le traitement du produit, appelé par `eval-models` (ADR-027)
- [x] P0-03 Analyse du DCE avec `prompts/extraction_dce.md` sur 1 à 6 modèles (`--models`)
- [x] P0-04 Génération d'un mémoire complet par modèle (chapitres, matrice, export Word)
- [x] P0-05 Sorties anonymisées (A, B, C… tirées au hasard par DCE) et grille de notation Excel pour Abdraouf
- [x] P0-06 Coût (en euros) et durée par DCE et par mémoire, métriques d'extraction contre `attendu.json` (`rapport.md`)
- [ ] P0-06b **Lancer** la comparaison : attend P0-01 (les DCE) et l'accès à OpenRouter depuis l'environnement (`docs/11`)
- [ ] P0-07 Décision : modèles par tâche → ADR-005, mise à jour de `.env.example`

## Phase 1 — Socle, profil, coffre-fort, analyse du DCE (4 semaines)

- [x] P1-01 Init monorepo, `infra/docker-compose.yml` (postgres+pgvector, redis, minio), CI (lint + tests)
- [x] P1-02 FastAPI : config, DB, Alembic, modèle `organizations`, `users`, `files`, `jobs`, `ai_calls`, `audit_logs`
- [x] P1-03 Auth (inscription, vérification e-mail, connexion), rôles, `get_current_org()`, tests de tenancy
- [x] P1-04 Intégration Recherche d'entreprises (US-1.1) — code et tests faits, **vérification sur appel réel en attente (Q9)**
- [x] P1-05 Profil : paramètres, moyens, certifications, références + import Excel (US-1.2, 1.3) ; import Excel étendu aux moyens humains et au matériel, zones de dépôt de fichiers visibles partout
- [x] P1-05b Utilisateurs : invitation par e-mail, rôles administrateur / collaborateur, retrait (US-1.5, ADR-030)
- [x] P1-06 Upload fichiers S3 + URL signées + antivirus
- [x] P1-07 Base documentaire : extraction, découpage, embeddings (US-1.4)
- [x] P1-08 Coffre-fort : dépôt, lecture IA, confirmation, statuts (US-5.1)
- [x] P1-09 Dossiers (`bids`) + dépôt du DCE, décompression, typage, OCR (US-3.1)
- [x] P1-10 Analyse du DCE + exigences + fiche d'analyse avec sources cliquables (US-3.2, 3.3)
- [x] P1-11 Front : inscription, profil, coffre-fort, dossier, fiche d'analyse
- [x] P1-INT-01 Vérifier les champs BOAMP (docs/07 §1) — vérifié depuis le serveur avec `import-tenders --source boamp --essai` le 2026-11-08 (ADR-036)

## Dette technique (revue complète du 2026-11-04)

Corrigé pendant la revue : suppression d'un fichier via `/files` qui laissait l'index orphelin (désormais refusée, 409) ; document supprimé pendant son indexation ou sa lecture IA ; environnement par défaut non sécurisé (désormais `production`) ; CORS absent pour le front ; budget IA non appliqué aux embeddings ; lecture d'attestation trop stricte ou relancée à tort.

Reste à faire :
- [x] Job de purge : `login_attempts` (> 30 jours), `user_sessions` expirées, `auth_tokens` utilisés ou expirés (ADR-029).
- [ ] Objets S3 orphelins (fichier stocké dont la ligne `files` a disparu après une erreur).
- [ ] Limiteur de débit public (`/companies/lookup`) en mémoire par processus → Redis quand l'API aura plusieurs instances.
- [ ] Code de suivi des jobs dupliqué entre `services/knowledge.py` et `services/vault.py` ; deux écritures de `ai_calls` (`ai/calls.py`, `ai/llm.py`) → factoriser.
- [ ] « Relire » une attestation pendant qu'une relance automatique RQ est programmée peut lancer deux lectures.
- [x] Mémoire modèle sans styles de titres : les titres numérotés (« 1 – … », « 2.1 - … ») ou courts en gras sont reconnus (ADR-037). Sur le mémoire 2017 d'Abdraouf : ses 11 chapitres, dans son ordre.
- [ ] Détection des titres dans les PDF : une ligne comme « 2 Agents de propreté… » est prise pour un titre (à régler sur de vrais mémoires).
- [ ] `EMBEDDING_DIM` paraît réglable, mais la colonne est fixée à 1024 par la migration : le changer impose une migration et un ré-embedding.
- [ ] Les embeddings appellent LiteLLM depuis `app/ai/embeddings.py` et non `app/ai/llm.py` (reste dans la couche IA, mais deux points d'entrée).
- [ ] `page_count` = dernière page contenant du texte, pas le nombre réel de pages.
- [ ] L'inscription révèle si un e-mail est déjà utilisé (409) : acceptable en V1, à revoir avec un parcours « vérifiez votre e-mail » neutre.

## Phase 2 — Mémoire technique, éditeur, export (4 semaines)

- [x] P2-01 Génération du plan (US-4.1)
- [x] P2-02 Sélection des références
- [x] P2-03 Rédaction par chapitre en parallèle + sources + flags (US-4.2)
- [x] P2-04 Matrice de conformité (US-4.3)
- [x] P2-05 Éditeur + régénération d'un chapitre + versions (US-4.4)
- [x] P2-06 DC1/DC2, listes de moyens et de références, trame de planning (US-4.5)
- [x] P2-06 bis Répondre à ce qui manque dans les documents, depuis le dossier ou l'assistant (US-4.5, ADR-078)
- [x] P2-06 ter L'acte d'engagement de l'acheteur rempli (Word, RTF, PDF), l'état de chaque pièce demandée par le règlement (US-4.12, ADR-098). Premier lot des « informations réutilisables »
- [x] P2-06 quater Le profil complété et relié au CRM : encadrement, produits, engagements, attestations par personne, « 8 informations », chaque ligne avec son origine (US-1.8, ADR-099). Deuxième lot des « informations réutilisables »
- [x] P2-06 quinquies Étape « À remplir » : un seul tableau par dossier, « Garder pour les prochains dossiers ? » (US-4.13, ADR-100)
- [x] P2-06 sexies Remplissage rapide : photo d'une plaque, fiche de sécurité ou CV lus pour le profil et le stock, Word à cases jaunes à faire remplir (US-1.9, US-4.14, ADR-101)
- [x] P2-06 septies Ranger ses dossiers : onglets, recherche, avancement, menu « ⋯ » (reporter, statut, renommer, archiver, supprimer), « Remettre » dans le CRM, une question avant chaque suppression (US-4.15, ADR-102). Première partie de l'amélioration des écrans demandée le 28 décembre 2026
- [x] P2-06 octies Le même menu « ⋯ » dans les devis, factures, clients, contrats, chantiers, stock, commandes, fournisseurs et équipe ; listes ouvertes sur « En cours » ; supprimer un contrat ou un chantier créé par erreur, rouvrir un chantier ; les dernières questions du navigateur remplacées par une fenêtre de Pilao (US-7.26, ADR-103)
- [x] P2-06 nonies Le téléphone : listes plus courtes, montants et dates avec leur nom (factures, planning), filtres des annonces repliés, bulle de l'assistant qui ne cache plus un bouton (ADR-104, US-7.27)
- [x] P2-06 decies Mémoire et analyse plus calmes : chapitres fermés, un seul ouvert, les points à voir posés dans le texte, l'analyse en cinq lignes, l'assistant à côté qui écrit dans le document ouvert (US-4.16, ADR-106)
- [x] P2-06 undecies Un dossier de travaux juste du premier coup : quantité vide au forfait, effectif total dit une fois, lot demandé avant l'avis, toutes les pièces d'un gros DCE lues (US-1.10, US-3.2, US-3.3, US-4.8, ADR-107)
- [x] P2-06 duodecies Un meilleur mémoire : préparé avant d'être écrit, un seul chapitre par tableau, planning calculé, relu à part avec une note par critère, quatre mises en page, pages comptées (US-4.17, ADR-108) ; à essayer sur un vrai dossier avec les vrais modèles
- [x] P2-06 terdecies Ce que le DCE dit se dit : la pénalité du marché et pas la règle générale, les durées du planning écrites dans le mémoire, plus de doute inutile ni répété (ADR-109)
- [x] P2-05 bis Dire quoi changer dans un passage du mémoire, l'IA le corrige sur place (US-4.4 bis, ADR-078)
- [x] P2-07 Export Word avec mise en page de l'entreprise, PDF, ZIP (US-4.6)

## Phase 3 — Veille, score, alertes, tableau de bord (3 semaines)

- [x] P3-01 Import BOAMP planifié + upsert + rectificatifs (US-2.1) — toutes les 2 h, lecture en deux temps (ADR-023, ADR-036) ; première passe sur le serveur : 3 396 avis, 28 rectificatifs appliqués
- [x] P3-02 Import TED filtré France, toutes les 2 h (ADR-036)
- [x] P3-INT-02 Vérifier la syntaxe de requête TED (docs/07 §2, 2026-11-08)
- [x] P3-03 Pré-filtre déterministe + score IA (US-2.2)
- [x] P3-04 Liste des annonces, filtres, actions (US-2.3)
- [x] P3-05 E-mail quotidien (US-2.4) + alertes d'expiration (US-5.2)
- [x] P3-06 Tableau de bord + résultat des dossiers (US-5.3, 5.4)

## Phase 4 — Tests avec 3 à 5 entreprises (4 semaines)

- [ ] P4-01 Onboarding accompagné d'Abdraouf puis des testeurs
- [ ] P4-02 Collecte des retours (formulaire + entretiens), suivi des temps gagnés — formulaire « Votre avis » sur chaque page, temps avec et sans Pilao sur chaque dossier, total au tableau de bord, rapport `python -m app.cli feedback-report` faits (ADR-031) ; restent les entretiens avec les testeurs
- [ ] P4-03 Corrections et ajustements des prompts
- [x] P4-03a Pré-remplissage du profil depuis les documents de la base documentaire, propositions sourcées validées par l'utilisateur (US-1.6, ADR-039)
- [x] P4-03b Pilote en ligne : serveur Plesk (Contabo), déploiement automatique depuis GitHub, e-mails SMTP, fichiers sur disque, sauvegardes (ADR-032, ADR-033) — reste la mise en place unique sur le serveur (docs/14)
- [ ] P4-04 Pages légales (CGU, confidentialité, DPA), mise en production UE — images de production, garde-fous de démarrage et guide faits (ADR-025, `docs/14-deploiement.md`) ; pages légales rédigées, acceptation enregistrée, rétention et non-entraînement appliqués par le code (ADR-029) ; restent les informations de la société (Q5), l'hébergeur (Q7), la relecture juridique (Q16)
- [x] Réacceptation des conditions quand `TERMS_VERSION` change (article 12 des CGU) : écran bloquant « Nos conditions ont changé », `POST /auth/accept-terms` (ADR-029)
- [ ] P4-05 Décision prix et formules
- [ ] P4-06 Administration de la plateforme (back-office du SaaS, US-6.x, ADR-040), en cinq lots :
  - [x] Lot 1 — compte super admin séparé (mot de passe + code TOTP, créé par `admin-access`) et supervision en lecture seule : vue d'ensemble, entreprises et fiche, coûts de l'IA, technique, avis
  - [x] Lot 2 — gestion des comptes : créer une entreprise, suspendre et réactiver, supprimer (tout de suite si jamais utilisée, sinon dans 30 jours), dépanner les utilisateurs, écran du journal ; « Mot de passe oublié ? » pour les clients (ADR-042)
  - [x] Lot 3 — socle des modules (ADR-041) : deux modules, « Veille des annonces » et « Réponse aux appels d'offres », activés par défaut ; carte « Modules » de la fiche, colonne de la liste, écran « Modules » ; menu, pages, tableau de bord, profil et travail de fond qui suivent les modules actifs ; rien n'est effacé (US-6.9, US-6.10)
  - [x] Lot 4 — formules et crédits (ADR-043) : formules réglées dans l'admin (« Découverte » par défaut, « Pilote » pour les entreprises existantes), prix en crédits de 4 actions payantes avec leur coût réel, crédits du mois et supplémentaires, recharges à la main, remboursement automatique des échecs ; le client ne voit que des crédits (US-6.11 à US-6.14) ; Stripe plus tard
  - [x] Lot 5 — réglages de la plateforme : modèle d'IA par tâche (catalogue OpenRouter, essai), clé OpenRouter chiffrée en base, imports TED/BOAMP (actif, « Importer maintenant »), budget d'IA et adresses (ADR-044)
- [x] P4-07 Récupération des DCE (US-3.4, US-3.5, US-6.19, ADR-045) : robot sur PLACE et les plateformes Atexo (au nom de l'entreprise ou anonymement), récupération guidée ailleurs, surveillance quotidienne, interrupteur dans l'admin — reste le premier vrai usage avec Abdraouf (Q18)
- [x] P4-08 DCE des sites à captcha donné aux clients par l'équipe Pilao : fait avec P4-21 pour la phase de test ; l'avis du juriste reste à prendre (Q17)
- [x] P4-09 Page du dossier en onglets (Aperçu, DCE, Analyse, Mémoire, Documents, Export), résumé et « À faire avant de répondre », blocs à déplier et tableaux (ADR-047)
- [ ] P4-10 Les mêmes briques (onglets, blocs à déplier, cases, tableaux) sur les autres pages : annonces, profil, coffre-fort, administration
- [x] P4-11 « Ce qu'il manque » (US-4.7, ADR-048) : la liste des informations à compléter du dossier, chaque manque relié à son tiroir du profil (ajout depuis le dossier puis phrase complétée par l'IA), réponse sur place, phrase retirée, profil vide signalé avant la rédaction
- [x] P4-12 Remplir le cadre de réponse fourni par l'acheteur (Q19, US-4.9, ADR-051) : le Word de l'acheteur rendu rempli, chaque chapitre sous son encadré, le plan qui suit le cadre
- [x] P4-13 Chiffrage (US-4.8, ADR-049) : onglet « Prix », lecture du BPU / DPGF / DQE par l'IA, heures ou prix saisis, taux et majorations du profil, fichier de l'acheteur rempli case par case, heures données au mémoire
- [x] P4-15 Consultations d'entreprises (US-4.10, ADR-052) : type de dossier « Consultation (devis) », « Ma liste de prix » rapprochée des lignes, rubriques des autres corps d'état mises de côté, devis numéroté en Word et PDF avec « Prestations comprises » sourcées du CCTP
- [x] P4-17 Consultation lue dans ses documents (US-4.10 CA9-CA12, ADR-056) : création par le dépôt, fiche du client sourcée (cases jaunes), fichier de prix trouvé par son contenu, PDF/Word lu (OCR des lignes en image) et rendu en DPGF Excel, numéro de devis de l'entreprise, ligne de signature sans répétition
- [x] P4-18 Lignes ajoutées au devis et devis forfaitaire (US-4.10 CA13-CA15, ADR-057) : lignes saisies ou reprises de « Ma liste de prix » (et gardées dedans), devis sans fichier de prix, prix global seul, numéro qui suit celui de l'entreprise
- [ ] P4-16 Consultations, suite : import Excel de la liste de prix (le suivi des devis envoyés est fait par CRM-1)
- [x] P4-14 Heures estimées (US-4.11, ADR-062) : « Mes cadences » dans le Profil, surfaces et fréquences lues dans le DCE avec leur page, zones corrigées ou ajoutées à la main, heures proposées sur chaque ligne de prix et reprises en un clic, jamais imposées
- [x] P4-19 « Tous les DCE » (US-6.21, ADR-063) : page de l'administration, robot du soir sur PLACE et Atexo par métier, file à la main pour les autres sites, tout télécharger en un ZIP avec la liste Excel ; consultation cherchée par sa référence, 14 sites Atexo de plus
- [ ] P4-20 « Récupérer le DCE » dans le dossier d'une entreprise : la même recherche par la référence quand l'annonce ne donne que l'accueil d'un site Atexo (aujourd'hui, récupération guidée)
- [x] P4-21 Quel DCE prendre d'abord (dossiers clients, annonces consultées), cloche de l'administration, et chaque DCE donné à toutes les entreprises (US-6.22, ADR-064)
- [x] P4-22 DCE volumineux avec leurs plans : envoi par morceaux jusqu'à 1 Go, vérification en arrière-plan, plans lus par leur texte (US-3.1, ADR-065)
- [x] P4-23 Le DCE d'une annonce fichier par fichier dans l'administration : avancement de chaque fichier, reprise après une coupure, ZIP ouverts et rangés par type, ajouter, supprimer, « DCE complet » (US-6.23, ADR-067)
- [x] P4-24 Commenter l'analyse : un point relu par l'IA et corrigé sur place, annuler, garder sa version, toute l'analyse relancée avec le commentaire (US-3.2 bis, ADR-068)
- [x] P4-25 Les commentaires repris à chaque nouvelle analyse : corrections remises par Pilao, réponse à chaque commentaire, « Noter pour plus tard », DCE qui change, dernier commentaire qui l'emporte (US-3.2 bis, ADR-074)
- [x] P4-26 Le dossier suit le DCE et les commentaires : date limite reportée appliquée avec sa page et reprise en un clic, acheteur et objet, mémoire rédigé avec les commentaires, dossiers déjà analysés corrigés (US-3.2 ter, ADR-075)
- [x] P4-27 « Pilao DCE », le programme pour Windows des sites à captcha : la personne tape le code, le programme prend les fichiers et les envoie (US-6.28, ADR-105). Reste : le premier essai sur les vrais sites, page d'AWS après le code et captcha d'e-marchespublics

## Module CRM (ADR-058)

Un second espace de Pilao, vendu en module : la gestion commerciale de tous les jours d'une PME de services. Conception : `docs/superpowers/specs/2026-12-16-module-crm-lot1-ventes-design.md`.

- [x] CRM-1 Ventes : choix de l'espace dans le menu (l'espace ouvert replie l'autre), tableau de bord du CRM (quatre chiffres, « À traiter »), clients (annuaire, import Excel ou CSV, contacts, adresses d'intervention, notes, historique), devis sans dossier (étapes, relances, marge avec le coût horaire chargé et le coût des prestations), contrats d'entretien (échéance, date limite de résiliation), marché gagné → contrat (US-7.1 à US-7.5)
- [x] CRM-2 Exécution : équipe (agents, lien personnel, produits), rythme des contrats et passages créés 8 semaines à l'avance, chantiers, planning « Aujourd'hui » et « Semaine », page de l'agent sur téléphone sans compte (pointage hors ligne, note, produits), marge réelle (US-7.6 à US-7.9, ADR-059)
- [x] CRM-3 Chiffres : factures numérotées en PDF Factur-X (contrats, devis en acompte, situation et solde, chantiers au temps passé, libres), avoirs, envoi par e-mail, Chorus Pro guidé, encaissements et relances, statistiques, heures par agent pour la paie, exports Excel et comptables (US-7.10 à US-7.14, ADR-060). Suite : dépôt par une plateforme agréée (2027)
- [x] CRM-4 Logistique : stock du dépôt (articles, matériel, rangements, inventaire, mouvements), fournisseurs et commandes (« Préparer les commandes », BC-AAAA-NNNN en Word et PDF, envoi par e-mail sur un clic, réception partielle, commande livrée sur un chantier dans sa marge), listes « à emporter » faites depuis le planning (liste type des contrats et chantiers, page « À emporter », panneau du passage, téléphone de l'agent), « Il manque… », alertes dans « À traiter » (US-7.15 à US-7.18, ADR-061). Suite : refacturer les consommables, factures fournisseurs, stock par véhicule (`docs/13`)
- [x] CRM-5 Importer un devis fait avant Pilao (Excel, PDF, Word, photo), relu à côté du fichier, avec son client ; remises en ligne à prix négatif (US-7.20, ADR-080)
- [x] CRM-6 Devis et factures à l'image de l'entreprise : trois modèles français, préfixes et premiers numéros (contrats compris), valeurs de départ, acompte (US-7.21, ADR-090)
- [x] CRM-7 Envoi des e-mails : le serveur SMTP réglé et essayé dans l'administration (US-6.26), la boîte de chaque entreprise (US-7.22, ADR-091)

## Assistant vocal

Une bulle dans l'application : on parle, l'assistant répond, ouvre la bonne page ou prépare un brouillon ; il n'envoie et ne supprime rien sans un « oui » (ADR-077). Fenêtre presque comme celle de ChatGPT, demandée par l'exploitant le 22/12.

- [x] VOC-1 Le droit « Voit les prix », la recherche du CRM, les filtres dans l'adresse (US-1.7, US-7.19, ADR-066)
- [x] VOC-2 Les outils de l'assistant côté serveur (lire, ouvrir, préparer un devis ou une facture en brouillon), la question écrite et le journal ; module « Assistant » éteint au départ (US-8.1 à US-8.3, ADR-069)
- [x] VOC-3a La bulle et la fenêtre, à l'écrit : conversation à côté de la page, brouillons à relire ou à supprimer, téléphone, pannes (US-8.4, US-8.5, ADR-070)
- [ ] Essai avec un vrai modèle : l'exploitant active l'assistant pour sa seule entreprise et pose de vraies questions ; corrections avant de l'ouvrir à un client
- [x] VOC-3b La voix : micro dans la barre, question écrite, réponse lue, « Écouter », « Essayer la voix » dans l'administration (US-8.6, US-8.7, ADR-071). Éteinte au départ ; premier essai réel par l'exploitant
- [x] VOC-3c La conversation directe : un seul toucher, la fin de la phrase trouvée par la page, la réponse lue, puis de nouveau l'écoute (US-8.6, ADR-072)
- [x] VOC-3d La conversation en temps réel : ElevenLabs écoute et parle, Pilao répond ; on lui coupe la parole en parlant ; la voix directe en secours (US-8.8, US-8.9, ADR-073). Éteinte au départ, à essayer avec une vraie clé
- [x] VOC-3e L'assistant lit tout le dossier et cherche dans les pièces du DCE, avec la page (US-8.1 bis, ADR-075)
- [x] VOC-3f La voix en temps réel choisie dans l'administration (voix, langue, vitesse, réactivité), l'écran dit laquelle parle, second chemin quand un réseau bloque (US-8.8, US-8.9, ADR-076)
- [x] VOC-3g L'assistant agit : commentaire sur un point et sa validation, analyse relancée et ce qui a changé, client créé, devis, facture et commande envoyés après « oui », fichiers ouverts dans Pilao, actions du CRM et des dossiers (US-8.10, ADR-077). À essayer avec un vrai modèle
- [x] VOC-3h L'assistant explique et remplit ce qui manque dans DC1, DC2 et le mémoire, corrige un passage du mémoire (US-8.10, ADR-078) ; plus rapide : plusieurs outils en un tour, un ordre simple dit fait par Pilao, consignes plus courtes et gardées par le fournisseur, « Réponses rapides » dans l'administration (ADR-079). Le gain se lit dans l'administration, « Coûts IA », avec de vraies questions
- [x] VOC-3i Un ancien devis donné à l'assistant, en fichier ou en photo (« + », glisser, coller, voix) : lu, enregistré avec son client, envoyé après « oui » (US-8.11, ADR-081). À essayer avec le vrai modèle
- [x] VOC-3j Le « + » ouvre un menu : ajouter un fichier, ajouter une photo, prendre une photo (US-8.11)
- [x] LECT-1 Lecteur de fichiers dans Pilao : PDF (zoom, pages, recherche, plein écran), Excel et CSV en feuilles, Word, photos ; « Voir » à côté de « Télécharger » (US-9.1, US-9.2, ADR-082)
- [x] VOC-3k L'assistant change les lignes, la remise et le total d'un brouillon, et remplit l'étape Prix (US-8.12, ADR-083, ADR-084)
- [x] VOC-3l Tous les fichiers donnés à l'assistant, rangés au bon endroit ou seulement lus (US-8.13, ADR-085)
- [x] VOC-3m Le point du jour, les rappels, ce qu'il faut retenir, les anciennes conversations (US-8.14, US-8.15, ADR-086, ADR-087)
- [x] VOC-3n L'assistant cherche sur Internet ce que Pilao n'a pas, avec ses sites ; « Essayer la recherche » dans l'administration (US-8.16, US-6.25, ADR-088). Essayé avec le vrai service, modèle choisi en comparant (`docs/11`)
- [x] VIT-1 Tout le système plus rapide : pages lues en une fois, plusieurs travaux à la fois, réponses compressées, API sans arrêt, l'assistant dit ce qu'il fait (ADR-089)
- [x] VOC-3o « Ouvre le devis », « ouvre la facture » : le PDF ; « modifie-le » ou « la page » : sa page (US-8.1, ADR-092)
- [x] VOC-3p L'assistant fait tout ce qui se fait à l'écran, après validation : devis signé, fournisseurs, bons de commande, reste du CRM, dossiers, profil, utilisateurs, réglages ; un test compare le site et l'assistant (US-8.17, ADR-097). À essayer avec le vrai modèle
- [ ] VOC-4 Trente questions types, limite de minutes

### Suite choisie par l'exploitant (25 décembre 2026), à concevoir avant de construire

- [x] SUI-1 Le client accepte le devis depuis son téléphone (lien dans l'e-mail, par SMS ou WhatsApp ; signature au doigt, refus, question), le devis passe à « Accepté », les deux reçoivent la copie signée (US-7.23, ADR-093)
- [x] SUI-2 Sur une annonce ou dans un dossier, qui a gagné avant, à quel montant et jusqu'à quand (marchés signés du ministère et avis d'attribution du BOAMP), et l'assistant répond à la question (US-2.6, ADR-096)
- [ ] SUI-3 Application de téléphone, avec des notifications : **plus tard** (décidé le 26 décembre 2026), une fois Pilao complet et la société créée, publiée directement sur Google Play et l'App Store
- [ ] SUI-4 Voix en temps réel, en trois temps : ElevenLabs aujourd'hui ; puis LiveKit Cloud, seulement pour essayer (**code fait**, ADR-094, à essayer avec un vrai projet) ; puis LiveKit sur notre serveur (même code, autre adresse et autres clés). Les voix restent celles d'ElevenLabs, achetées à l'usage. Décidé le 26 décembre 2026 : LiveKit est un second choix dans l'administration ; s'il échoue, la conversation repasse par ElevenLabs, puis par la voix de secours. Calcul du 25 décembre 2026 (Pilao parle 40 % du temps, hors IA) : 0,08 $ la minute aujourd'hui, environ 0,018 $ sur notre serveur ; LiveKit Cloud devient moins cher vers 800 minutes par mois. Prix de LiveKit Cloud à vérifier sur leur site
- [x] SUI-5 Place de marché : un client décrit son besoin, les entreprises de Pilao qui conviennent valident un devis préparé avec leurs propres prix, le client compare les devis classés selon ce qui compte pour lui (US-7.24, US-7.25, US-6.27, ADR-095). Le nettoyage d'abord. **Fermée au public** : à essayer avec un vrai modèle et de vraies entreprises, puis Q33 et Q34 avant de l'ouvrir
- [ ] SUI-6 Place de marché, la suite : plomberie, électricité, peinture ; avis des clients après le travail ; l'assistant qui prépare la réponse à une demande

## V2 (après validation)

Téléchargement automatique des DCE par plateforme, DECP (statistiques sur les concurrents, alertes sur les marchés qui se terminent), APProch, aide au chiffrage, marchés privés, autres métiers du BTP, Stripe, application mobile.
