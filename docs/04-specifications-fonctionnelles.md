# 04 — Spécifications fonctionnelles (V1)

Format : user stories avec critères d'acceptation (CA). Identifiants stables à citer dans les commits et PR.

## Rôles

| Rôle | Code | Droits |
|---|---|---|
| Administrateur de l'entreprise | `org_admin` | Tout sur son entreprise : profil, documents, utilisateurs, abonnement |
| Collaborateur | `org_member` | Annonces, dossiers, analyses, génération, édition, export. Pas de gestion des utilisateurs. Sans la case « Voit les prix » : ni prix, ni coût, ni marge (US-1.7) |
| Administrateur plateforme | `platform_admin` | Comptes clients, coûts IA, supervision. **N'accède pas** au contenu des mémoires sauf demande de support tracée |

---

## Module 1 — Compte et profil

**US-1.1 Inscription**
En tant que dirigeant, je crée un compte avec mon e-mail et le SIRET de mon entreprise.
- CA1 : vérification de l'e-mail par lien.
- CA2 : à la saisie du SIRET, les champs identité se remplissent via l'API Recherche d'entreprises (nom, adresse, NAF, forme juridique, effectif).
- CA3 : si l'API ne répond pas, saisie manuelle possible.
- CA4 : un SIRET ne peut appartenir qu'à une seule organisation.

**US-1.2 Paramètres de veille**
Je règle mes métiers, codes CPV, mots-clés, départements, distance maximale et montants min/max.
- CA1 : liste de métiers proposée (nettoyage de locaux, vitrerie, remise en état après chantier…) qui pré-sélectionne les CPV (`data/cpv-nettoyage.md`).
- CA2 : mots-clés positifs et négatifs (ex. exclure « désamiantage »).
- CA3 : sélection multiple de départements.
- CA4 : une modification relance le calcul des scores sur les annonces encore ouvertes.

**US-1.3 Moyens et références**
Je saisis mes moyens humains, matériels, certifications et références de chantiers.
- CA1 : formulaires simples + import Excel (modèle téléchargeable) pour les références, les moyens humains (qualification, nombre, précisions) et le matériel (matériel, type de matériel, quantité). Une ligne déjà présente dans le profil (même qualification, même matériel) n'est pas ajoutée une seconde fois : elle est signalée « en double » dans le compte rendu.
- CA1 bis : le « type de matériel » (autolaveuse, monobrosse, aspirateur…) sert à regrouper le matériel par type dans la liste des moyens matériels du dossier ; un exemple et une aide sont affichés sous le champ.
- CA2 : une référence = client, type de client (public/privé), objet, lieu, montant, année, durée, description, photos.
- CA3 : indicateur de complétude du profil (en %), avec la liste de ce qui manque.

**US-1.4 Base documentaire**
Je dépose mon mémoire modèle, mes anciens mémoires et mes documents qualité / sécurité / environnement.
- CA1 : formats acceptés : PDF, Word (DOCX, DOC), LibreOffice (ODT). Taille max 50 Mo par fichier.
- CA2 : chaque document est découpé et indexé (voir `docs/08-pipeline-ia.md`). Statut visible : en cours / prêt / erreur.
- CA3 : je peux supprimer un document, ce qui supprime aussi son index.

**US-1.6 Pré-remplir le profil depuis mes documents**
Pilao lit les documents de ma base documentaire et me propose mes moyens humains, mon matériel, mes certifications et mes références ; je valide.
- CA1 : un bouton « Lire mes documents » dans le Profil ; la lecture se fait en arrière-plan, je peux quitter la page.
- CA2 : chaque proposition montre sa source (document, page ou partie, phrase recopiée) ; une valeur non écrite dans la phrase (effectif, quantité, année, montant) reste vide, en orange, à compléter.
- CA3 : rien n'entre dans le profil sans que je coche et ajoute la ligne ; une ligne incomplète est refusée avec son message, les autres passent.
- CA4 : ce qui est déjà dans le profil, déjà ajouté ou ignoré n'est pas reproposé ; les noms de personnes ne sont pas repris (fonctions seulement).

**US-1.5 Utilisateurs**
L'administrateur invite des collaborateurs par e-mail.
- CA1 : l'invité reçoit un lien valable 7 jours ; il choisit son nom et son mot de passe, accepte les conditions, et arrive dans l'espace de l'entreprise.
- CA2 : l'administrateur voit chaque utilisateur et son statut (actif, invitation envoyée, invitation expirée), renvoie une invitation, change un rôle, retire un accès.
- CA3 : l'entreprise garde toujours au moins un administrateur ; personne ne retire son propre accès.
- CA4 : retirer un collaborateur ferme ses sessions ; son travail reste dans les dossiers.

**US-1.7 « Voit les prix »** (ADR-066)
En tant que gérant, je donne un compte à une personne du bureau ou à un chef d'équipe sans lui montrer mes prix, mes coûts ni mes marges.
- CA1 : une case « Voit les prix » par collaborateur et sur l'invitation, cochée au départ ; un administrateur les voit toujours ; le changement s'applique tout de suite et est noté dans le journal.
- CA2 : sans la case, « Devis », « Commandes », « Factures » et « Statistiques » quittent le menu ; leur adresse affiche « Réservé aux comptes qui voient les prix. Demandez à un administrateur de votre entreprise. ».
- CA3 : clients, contrats, chantiers, planning, équipe, heures et stock restent ouverts, sans aucun montant ; un agent ou un article modifié garde son coût.
- CA4 : le dossier d'appel d'offres n'a pas d'étape « Prix » ; la dernière étape dit si le bordereau n'est pas rempli. Une consultation montre les documents reçus.
- CA5 : c'est le serveur qui décide : appelée à la main, l'API ne donne ni montant ni fichier de prix.
- CA6 : le chiffre d'affaires et les montants des références sont cachés eux aussi, avec les fichiers qui les contiennent (DC2, liste des références, ADR-099) ; restent visibles les montants publiés par un acheteur et le texte des mémoires. L'écran « Utilisateurs » le dit.

**US-1.8 Une information donnée une seule fois** (ADR-099)
En tant que chef d'entreprise, je donne une information une fois, à un seul endroit, et Pilao la reprend dans mes mémoires, mes listes et mes formulaires.
- CA1 : en haut du profil, « Ces 8 informations servent dans presque tous les appels d'offres » : ce qui est rempli, ce qui manque, un lien vers l'endroit à remplir ; « Plus tard » replie la carte.
- CA2 : onglet Moyens : « Encadrement » (responsable, suppléant, chef d'équipe : expérience, diplômes, chantiers, CV), moyens humains avec leur statut, matériel (marque, modèle, bruit, dernière vérification, propriété ou location), « Produits d'entretien » (marque, référence, usage, norme, fiche de sécurité). Onglet « Engagements » : cinq engagements habituels, d'autres au choix, puis « Autres informations ».
- CA3 : une référence porte aussi la surface, le secteur, un contact et l'accord du client pour être cité ; le chiffre d'affaires porte la part de l'activité, demandée par le DC2.
- CA4 : coffre-fort : « Attestation d'une personne » (SST, CACES, travail en hauteur…) avec son nom et sa formation ; expirée, elle n'est plus comptée et l'entreprise est prévenue.
- CA5 : avec le CRM, « Déjà dans votre CRM » propose les machines, les produits, l'équipe, les contrats et les chantiers qui manquent au profil ; rien n'y entre sans un clic, « Ne pas reprendre » s'en souvient. Une ligne reprise dit d'où elle vient, suit le CRM et ne se change que là.
- CA6 : dans l'autre sens, le stock propose de reprendre les machines et les produits du profil qu'il n'a pas.
- CA7 : sans CRM, tout se saisit dans le profil, et les mêmes documents se remplissent.
- CA8 : une personne n'est nommée, et son CV joint, qu'avec son accord ; un client qui refuse d'être cité ne l'est nulle part.
- CA9 : un document déjà fait ne change pas ; le suivant prend les nouvelles valeurs. Ce qui manque reste `[À COMPLÉTER : …]`.

**US-1.9 Remplir sans taper** (ADR-101)
En tant que chef d'entreprise, je photographie, je dépose un fichier ou je demande à quelqu'un, et Pilao propose les lignes de mon profil.
- CA1 : onglet Moyens : « Photographier la plaque » (matériel), « Lire une fiche ou une étiquette » (produits, plusieurs à la fois), « Lire un CV » (encadrement). La lecture continue si on quitte la page.
- CA2 : le formulaire habituel s'ouvre rempli, avec un lien vers le fichier. Ce qui est à vérifier est en jaune, avec la raison. Rien n'est enregistré sans « Enregistrer » ; « Ne pas garder » efface la lecture et son fichier.
- CA3 : une donnée absente du texte du fichier n'est pas proposée. Sur une photo, Pilao demande de vérifier chaque case.
- CA4 : une machine, un produit ou une personne déjà dans le profil : « compléter sa ligne » ou « c'est un autre ». Compléter remplit les vides et n'efface rien ; si le fichier dit autre chose, Pilao le montre.
- CA5 : un CV donne le nom, le poste, l'expérience, les diplômes et trois chantiers, jamais une adresse, un téléphone, un e-mail ni une date de naissance. Le rôle et l'accord d'être nommé sont choisis par l'entreprise.
- CA6 : la fiche de sécurité et le CV restent joints à leur ligne ; la photo d'une plaque ou d'une étiquette est effacée. Une lecture jamais enregistrée est effacée après 7 jours.
- CA7 : les mêmes boutons sont dans l'article du stock (CRM) et dans l'étape « À remplir » d'un dossier.
- CA8 : « Faire remplir par quelqu'un », en haut du profil : le Word de l'US-4.14, avec les vides du profil.
- CA9 : l'assistant lit une photo, une fiche ou un CV joint à la conversation et l'enregistre après un « oui ».

**US-1.10 Dire une fois combien on est** (ADR-107)
En tant que chef d'entreprise, je donne l'effectif de mon entreprise une seule fois, et c'est ce nombre qui va dans le DC2 et le mémoire.
- CA1 : onglet Moyens, « Effectif total de l'entreprise », au-dessus des moyens humains. Pilao dit à côté ce que font les lignes ajoutées et la tranche officielle du registre ; il ne choisit jamais le nombre lui-même.
- CA2 : deux lignes du même métier qui comptent sans doute les mêmes personnes sont signalées : « Ce sont les mêmes » (une question avant, une ligne reste) ou « Ce sont d'autres personnes » (plus jamais demandé). Deux lignes venues du CRM ne sont jamais signalées entre elles.
- CA3 : le DC2 écrit l'effectif donné. Sans lui, et si les lignes sont douteuses, il ne les ajoute pas : il laisse la case à compléter.
- CA4 : l'étape « À remplir » demande ce total et le garde dans le profil ; l'assistant l'enregistre quand on le lui dit.

**US-1.6 Mot de passe oublié**
Un utilisateur qui a oublié son mot de passe le change seul.
- CA1 : « Mot de passe oublié ? » sous le champ de la page de connexion ; l'adresse saisie reçoit toujours la même réponse (« Si un compte existe pour cette adresse, un e-mail vient de partir. Le lien est valable 1 heure. »), que le compte existe ou non.
- CA2 : le lien vaut 1 heure et sert une fois ; 5 envois par heure au plus pour une adresse. Un compte invité qui n'a jamais créé son accès reçoit une nouvelle invitation ; une entreprise suspendue ne reçoit rien.
- CA3 : le nouveau mot de passe (12 caractères, deux saisies) ferme toutes les autres sessions, confirme l'adresse et connecte l'utilisateur.

---

## Module 2 — Veille des appels d'offres

**US-2.1 Import des annonces**
Le système importe les nouvelles annonces BOAMP et TED au moins 2 fois par jour.
- CA1 : déduplication par identifiant source ; une annonce TED et BOAMP du même marché sont rapprochées si possible (même acheteur + objet proche + même date limite).
- CA2 : les avis rectificatifs mettent à jour l'annonce existante (date limite notamment) et notifient les entreprises qui la suivent.
- CA3 : seules les annonces d'avis de marché (pas les avis d'attribution) alimentent la veille ; les avis d'attribution servent à « Qui a gagné avant » (US-2.6), lus à la demande.

**US-2.2 Filtrage et score**
Je vois uniquement les annonces qui correspondent à mon profil, avec un score sur 100 et une phrase d'explication.
- CA1 : pré-filtre déterministe : CPV OU mots-clés, ET département, ET date limite future, ET montant dans la fourchette (si connu).
- CA2 : score IA sur les annonces pré-filtrées (`prompts/scoring_annonce.md`).
- CA3 : tri par défaut : score décroissant, puis date limite la plus proche.
- CA4 : filtres : secteur, département, date limite, montant, score minimum, procédure.

**US-2.3 Actions sur une annonce**
Ouvrir l'annonce d'origine, ouvrir le lien du DCE, ajouter au suivi (crée un `bid` en `to_review`), écarter avec une raison.

**US-2.4 Alerte quotidienne**
Je reçois chaque matin un e-mail avec les nouvelles annonces au-dessus de mon seuil de score (par défaut 60).

**US-2.6 Qui a gagné avant (ADR-096)**
Sur une annonce ou dans un dossier, je vois qui tient le marché aujourd'hui, à quel montant et jusqu'à quand.
- CA1 : « Qui a gagné avant ? » sur chaque annonce, et une partie repliée dans le dossier d'un appel d'offres (jamais dans une consultation). La recherche part au clic, sans crédit ; « Pilao cherche dans les marchés publiés… » jusqu'au résultat.
- CA2 : « Sans doute le marché d'avant » : pour chaque lot, l'entreprise, le montant HT (« Jusqu'à » pour un accord-cadre) et par an quand le contrat dépasse un an, la date de signature (« Avis publié le » quand elle n'est pas donnée), la fin (« Finit bientôt » dans les 13 mois), le nombre d'offres reçues, et un lien vers la source publique.
- CA3 : « Autres marchés de cet acheteur » : trois, puis tous au clic.
- CA4 : ce qui n'est pas publié est dit « non publié » ; un résultat écrit en phrases est montré tel quel ; une entreprise sans nom connu est donnée par son SIRET.
- CA5 : rien trouvé, acheteur pas reconnu avec certitude, une source qui n'a pas répondu, aucune réponse (« Réessayer »), acheteur absent du dossier : chaque cas est dit en une phrase.
- CA6 : visible aussi par un compte sans « Voit les prix ».
- CA7 : l'assistant répond à la même question, à l'écrit et à la voix, d'après les mêmes données.

---

## Module 3 — DCE et analyse

**US-3.1 Dépôt du DCE**
Je dépose le ZIP ou les fichiers du DCE dans un dossier.
- CA1 : décompression automatique (ZIP, y compris ZIP imbriqués).
- CA2 : chaque fichier est typé automatiquement (RC, CCAP, CCTP, BPU, DPGF, DQE, AE, annexe, autre), modifiable par l'utilisateur.
- CA3 : extraction du texte page par page ; reconnaissance de texte (OCR) pour les PDF scannés.
- CA5 : pièces acceptées : PDF, Word (DOCX, DOC), Excel (XLSX, XLS), LibreOffice (ODT, ODS), images ; les documents texte non PDF gardent leurs numéros de page (ADR-034).
- CA4 : un nouveau dépôt (DCE modifié) crée une nouvelle version et signale les différences.
- CA6 (ADR-054) : on peut glisser des **dossiers entiers** (sous-dossiers et ZIP dans les ZIP compris) et jusqu'à 200 fichiers à la fois ; les fichiers choisis un par un s'ajoutent à la liste avant l'envoi. Un fichier que Pilao ne sait pas lire (plan .dwg, .txt…) est listé « format non lu par Pilao » au lieu de faire refuser tout le dépôt.
- CA7 : une fois un DCE lu, ajouter des fichiers demande ce qu'ils sont : **« des pièces oubliées »** (par défaut) complètent la version en cours — seules les nouvelles sont lues, les autres gardent leur identité (les sources de l'analyse restent valables), un doublon est signalé — ou **« une nouvelle version publiée par l'acheteur »** (CA4).
- CA8 : un DCE déposé à la main **n'est pas analysé tout seul** : « Le DCE est lu : N pièces — il en manque une ? ajoutez-la ; tout est là ? Lancer l'analyse (N pièces) » ; la carte « Prochaine étape » dit « Lancer l'analyse du DCE ». Des pièces ajoutées après l'analyse proposent « Mettre à jour l'analyse ». Le DCE rapporté par le robot reste analysé tout seul.
- CA9 (ADR-065) : jusqu'à **1 Go par dépôt**, plans compris. Les fichiers partent en petits morceaux avec leur avancement (« 45 % de 177 Mo ») et la liste des fichiers. Une coupure ne fait rien perdre (ADR-067) : la page dit « connexion coupée, Pilao réessaie » et reprend seule ; les mêmes fichiers redéposés après avoir fermé la page repartent où ils s'étaient arrêtés (24 heures). Ensuite « vérification en cours », et la page peut être fermée. Un refus (virus, fichier illisible, place) s'affiche dans l'étape DCE jusqu'à « Fermer ». « Nouvelle consultation » et « Tous les DCE » (US-6.21) font de même.
- CA10 (ADR-065) : une page de PDF plus grande que l'A3 (un plan) est lue par son texte, sans reconnaissance d'image.

**US-3.4 Récupérer le DCE** (ADR-045)
Dans le dossier, je récupère le DCE sans le chercher.
- CA1 : sur PLACE et une plateforme Atexo (lien de consultation avec son numéro et le code de l'acheteur), « Récupérer le DCE » : Pilao télécharge le ZIP et le dépose comme un dépôt (pièces typées, version, analyse qui coûte ses crédits habituels).
- CA2 : au premier clic, je choisis « Au nom de [entreprise] » (recommandé : raison sociale, SIRET et contact transmis, conditions d'utilisation de la plateforme acceptées en mon nom) ou « Anonymement », et je peux retenir ce choix ; modifiable dans le profil (« Récupération des DCE »).
- CA3 : ailleurs (AWS, achatpublic, e-marchespublics, marches-securises…) : « Ouvrir la page du DCE », un aide-mémoire de 3 lignes propre au site, la zone de dépôt ; sans lien ou avec un lien vers l'accueil d'une plateforme, je colle le lien de la consultation.
- CA4 : un refus est expliqué (consultation close ou réservée, page non comprise, identification refusée → « Récupérer anonymement pour ce dossier », DCE de plus de 1 Go, vérification humaine demandée, robots refusés, plateforme sans réponse → « Réessayer ») et le dépôt à la main reste possible.
- CA5 : jamais de captcha contourné ; robots.txt respecté ; une page toutes les 10 s au plus par site ; rien n'est téléchargé quand je clique « Suivre » une annonce.

**US-3.5 Surveillance du DCE** (ADR-045)
Chaque matin jusqu'à la date limite, Pilao relit la page de la consultation des DCE qu'il a récupérés.
- CA1 : taille du dossier changée → nouvelle version récupérée, différences montrées, e-mail « Le DCE de « … » a changé », bandeau « Le DCE a changé » avec « Analyser la nouvelle version » (jamais d'analyse sans clic).
- CA2 : date limite changée → la date du dossier suit la plateforme, e-mail « La date limite de « … » a changé ».
- CA3 : « Surveillé par Pilao — dernière vérification : … » ; après 3 échecs de suite, « Surveillance interrompue » ; une récupération réussie la relance.

**US-3.6 Recevoir le DCE par e-mail** (ADR-055)
Je transfère l'e-mail de la plateforme ou de l'acheteur à l'adresse des DCE de mon entreprise, et les pièces arrivent dans le bon dossier.
- CA1 : mon adresse `dce+code@pilao.pro` est dans le Profil (« Copier ») et sous la zone de dépôt du DCE, seulement quand la boîte est mise en service par Pilao.
- CA2 : un dossier ouvert reconnu (référence, sinon tous les mots de l'intitulé) et sans DCE reçoit les pièces comme version 1 « Reçu par e-mail » ; rien n'est analysé sans « Lancer l'analyse ».
- CA3 : sinon l'e-mail attend « À classer » sur la page Dossiers (date, expéditeur, pièces, pièces non gardées et pourquoi) : « Ranger dans… » (pièces du DCE, ou nouvelle version), « Créer le dossier » (nommé d'après l'objet), « Ignorer » (pièces effacées). Pilao propose le dossier qu'il croit reconnaître, sans le choisir à ma place.
- CA4 : un avis de modification sans pièce jointe d'un dossier reconnu s'affiche dans l'étape DCE avec son lien ; « C'est noté » le retire.
- CA5 : antivirus, formats d'un dépôt, logos de signature écartés ; le même e-mail reçu deux fois n'est rangé qu'une fois ; un e-mail d'un inconnu à l'adresse sans code est effacé ; « À classer » est gardé 30 jours.

**US-3.2 Fiche d'analyse**
Le système produit une fiche d'analyse structurée (`schemas/dce_analysis.schema.json`).
- CA1 : infos clés : acheteur, objet, lots, montant estimé, durée, date et heure limite, visite (obligatoire ?, date), date limite des questions.
- CA2 : critères de notation avec pondérations et sous-critères.
- CA3 : plan imposé du mémoire, nombre de pages max, format.
- CA4 : liste numérotée des exigences du CCTP (`requirements`).
- CA5 : pièces à fournir (candidature / offre) avec statut par rapport au coffre-fort.
- CA6 : points de vigilance.
- CA7 : **chaque élément porte sa source** (fichier + page), cliquable.
- CA8 : temps de traitement cible : moins de 5 minutes pour un DCE de 300 pages.
- CA9 (ADR-107) : toutes les pièces sont lues jusqu'à la dernière page, même dans un gros DCE ; les additifs et les réponses aux questions passent en premier. Au-delà de la limite (8 lectures), la fiche nomme les pièces et les pages qui n'ont pas été lues.

**US-3.2 ter La date limite suit le DCE** (ADR-075)
En tant qu'utilisateur, je vois dans mon dossier la date qui compte, même quand elle a été reportée.
- CA1 : une pièce du DCE reporte la date : le dossier prend la nouvelle et le dit (« Date limite reportée au 15 janvier 2027 », la page, l'ancienne date, un bouton pour la reprendre).
- CA2 : le DCE donne une date plus proche : rien ne change, le dossier la propose avec sa page.
- CA3 : une date saisie à la main (à la création du dossier ou ensuite) ou donnée par la plateforme de l'acheteur n'est jamais changée par une lecture du DCE ; un commentaire de l'entreprise sur la date l'emporte toujours.
- CA4 : les alertes, « À traiter », le tableau de bord et l'assistant suivent la même date.

**US-3.2 bis Commenter l'analyse** (ADR-068)
En tant qu'utilisateur, quand un point de l'analyse est faux ou ne me concerne pas, j'écris un commentaire dessous et l'IA le relit.
- CA1 : « Commenter » sous chaque note et chaque point de l'analyse complète ; « Valider » (1 crédit) envoie ce point à l'IA, qui relit le DCE ; le point est corrigé sur place, sans relancer l'analyse.
- CA2 : corrigé avec sa page quand le DCE le confirme ; « D'après votre commentaire », sans page, quand il n'en dit rien ; inchangé avec la page citée et « Garder ma version » quand il dit le contraire.
- CA3 : une visite, une exigence, une pièce ou un point de vigilance qui ne concerne pas l'entreprise est mis de côté et reste dans « Vos autres commentaires » ; la note Visite affiche « Ne vous concerne pas ».
- CA4 : « Annuler la correction » remet le point comme avant.
- CA5 : « Commenter toute l'analyse » (« nous répondons seulement au lot 2 », un bouton par lot) relance l'analyse avec le commentaire ; les commentaires sont donnés à toutes les analyses suivantes du dossier.
- CA6 : « Signaler un oubli » ajoute un point de vigilance, avec sa page, si le DCE le porte.
- CA7 : relecture qui échoue : le point ne change pas, le crédit est rendu, le commentaire peut être renvoyé.
- CA8 (ADR-074) : « Noter pour plus tard » garde le commentaire sans frais pour la prochaine analyse ; tant qu'il attend, « Relancer avec mes commentaires » est proposé.
- CA9 (ADR-074) : une nouvelle analyse reprend **tous** les commentaires : ce qui était corrigé, mis de côté ou ajouté le reste, même si l'IA l'oublie ; « Annuler la correction » marche encore.
- CA10 (ADR-074) : chaque commentaire dit ce qu'il est devenu (pris en compte, pas trouvé dans le DCE, contredit avec la page, remplacé par un plus récent, à vérifier), et l'analyse le résume : « Cette analyse a relu vos 3 commentaires : 1 est à vérifier. »
- CA11 (ADR-074) : si une page arrivée depuis dit autre chose, la correction lue dans l'ancien DCE cède (« Garder ma version » reste proposé) ; la parole de l'entreprise reste, avec un avertissement et la page.
- CA12 (ADR-075) : un commentaire qui corrige la date limite, l'acheteur ou l'objet change aussi le dossier (en-tête, listes, alertes) ; « Annuler la correction » remet l'ancien. Le mémoire est rédigé en tenant compte des commentaires.

**Page du dossier — le dossier guidé** (ADR-053, remplace la page en onglets de l'ADR-047)

En haut : les quatre cases (avis Go / No-Go, montant, date limite, visite), puis la barre des étapes — DCE · Analyse · Mémoire · [Prix] · Documents · Envoi — avec « N étapes sur M terminées », une coche par étape faite, l'étape en cours en couleur et quelques mots sous chacune (« 3 informations à compléter », « 2 points bloquants », « à déposer »). L'étape « Prix » n'apparaît que si le DCE contient un bordereau (BPU, DPGF, DQE). Une consultation a ses trois étapes : Documents reçus · Prix · Devis, sous la carte « La consultation ».

Sous la barre : la carte **« Prochaine étape »**, une seule chose à faire et un seul bouton (« Récupérer le DCE », « Compléter 1 information pour le mémoire », « Remplir le bordereau de prix », « Télécharger le dossier complet »…), avec au plus trois rappels tirés de l'analyse (« À ne pas oublier » : bloquants, visite obligatoire, pièces manquantes ou qui expirent, cadre de l'acheteur, date des questions), chacun menant au bon bloc. Une fois le dossier exporté : « Déposer votre offre » (sur la plateforme et avant la date limite lues dans l'analyse) et le bouton « J'ai déposé mon offre » ; Pilao ne dépose jamais à la place de l'entreprise. Une fois déposée : « Noter le résultat » (« Marché gagné » / « Marché perdu »).

**Aucune étape n'est ouverte par défaut** : son détail s'ouvre au clic. Une étape ouverte a toute la page (ADR-106) : le haut tient en une ligne (titre, acheteur, jours restants, menu « ⋯ ») et les étapes en pastilles ; la flèche ramène à la vue d'ensemble, et la suite à faire se lit au pied de l'étape. `?onglet=analyse` (liens, e-mails) ouvre une étape. Le résultat et le temps passé sont dans la dernière étape.

L'**Analyse se lit en cinq lignes** (US-4.16) : l'avis d'abord, puis « Ce qu'il faut faire », « Comment on vous note », « Ce qu'il faut envoyer », « Les dates », « À surveiller », fermées, une ouverte à la fois ; dedans, une phrase courte par chose à savoir, chacune avec sa source cliquable ; « Voir l'analyse complète » ouvre les blocs détaillés (tableaux, exigences du CCTP, points à vérifier).

- CA1 : un dossier neuf n'ouvre aucune étape ; la carte demande le DCE et son bouton ouvre l'étape DCE.
- CA2 : la carte et la barre suivent le travail fait (l'étape en cours change sans recharger la page).
- CA3 : un dossier sans bordereau n'a pas d'étape « Prix ».
- CA4 : chaque note de l'analyse tirée du DCE garde sa source (fichier + page) ; un rappel ouvre la bonne ligne de l'analyse.
- CA5 : sur téléphone, les étapes passent sur deux lignes, sans élargir la page.

**US-3.3 Avis Go / No-Go**
Score + explication (adéquation métier, distance, taille, délai restant, pièces manquantes). Indicatif uniquement.
- Sans montant estimé, un accord-cadre est jugé sur son minimum et son maximum (annuels ou pour toute la durée), comparés à la fourchette du profil ; la fiche les montre (« Accord-cadre : de 80 000 € à 170 000 € HT par an ») avec leur source. Une analyse faite avant les lit dans le texte de la durée (ADR-046).
- CA1 (ADR-107) : un marché de plusieurs lots n'a **aucun avis** tant que l'entreprise n'a pas dit à quel lot elle répond. L'analyse s'ouvre sur « À quel lot répondez-vous ? » : les lots de son métier en premier, un clic suffit ; « Plusieurs lots » et « Tous les lots » sont dessous. Choisir est gratuit.
- CA2 : l'avis porte ensuite sur ce lot : son métier, son montant, et rien de ce qui ne parle que des autres lots (visite, pièces, points de vigilance). « Votre lot » reste affiché, avec « Changer ».
- CA3 : si le DCE a été lu avant ce choix, « Relire le DCE pour ce lot » le propose avec son prix ; rien n'est relancé tout seul.
- CA4 : le lot choisi est donné à l'analyse, à la rédaction du mémoire et aux documents (« Lot visé »). « Nous répondons au lot 2 » écrit dans un commentaire ou dit à l'assistant vaut un choix. La case du lot dans le DC1 reste cochée par l'entreprise.

---

## Module 4 — Mémoire technique et documents

**US-4.1 Génération du plan**
- CA1 : si le RC impose un plan → on le reprend à l'identique (titres et ordre).
- CA2 : sinon → plan modèle de l'entreprise, réorganisé selon les sous-critères de notation.
- CA3 : à défaut de plan modèle → plan par défaut du secteur (voir `docs/03-processus-metier.md`).
- CA4 : l'utilisateur peut modifier le plan avant la rédaction.

**US-4.2 Rédaction**
- CA1 : rédaction chapitre par chapitre (`prompts/generation_memoire_chapitre.md`), en parallèle quand c'est possible.
- CA2 : chaque chapitre cite les exigences du CCTP qu'il couvre et les sources de la base de l'entreprise utilisées.
- CA3 : aucune donnée inventée ; les manques sont marqués `[À COMPLÉTER : …]`.
- CA4 : sélection automatique des 3 à 5 références les plus proches.
- CA5 : respect du nombre de pages max (estimation, avertissement si dépassement).

**US-4.3 Matrice de conformité**
- CA1 : chaque exigence → statut `covered` / `partial` / `missing` + passage du mémoire.
- CA2 : les exigences `missing` sont affichées en tête, avec un bouton « compléter ce point ».

**US-4.4 Éditeur**
- CA1 : édition du texte de chaque chapitre (éditeur riche simple).
- CA2 : régénération d'un chapitre avec une consigne libre.
- CA3 : passages à vérifier surlignés (chiffres, noms propres, engagements, `[À COMPLÉTER]`).
- CA4 : historique des versions du mémoire.

**US-4.4 bis Dire quoi changer dans le mémoire** (ADR-078 ; depuis l'ADR-106, on touche le passage et on le dit à l'assistant à côté, US-4.16 ; sans le module « Assistant », la case « Corriger ce passage » reste)
- CA1 : on touche un passage (phrase, liste, tableau, titre), on écrit ce qu'il faut changer, « Corriger ce passage ». L'IA corrige ce passage et lui seul ; le reste du chapitre ne bouge pas d'une lettre.
- CA2 : « Commenter ce chapitre » : elle change les passages concernés, et eux seuls.
- CA3 : sous le passage, ce que l'entreprise a demandé, ce que l'IA a répondu, et « Annuler la correction ». Le texte d'avant revient mot pour mot ; l'historique du chapitre garde les deux versions.
- CA4 : ce qui manque pour corriger s'écrit `[À COMPLÉTER : …]`, jamais une invention ; un chiffre ou un nom qui ne vient ni de l'entreprise ni du marché est surligné « à vérifier ».
- CA5 : pendant la correction, on peut lire et commenter la suite ; un chapitre modifié à la main entre-temps n'est pas écrasé.
- CA6 : un chapitre rédigé de nouveau garde ce que l'entreprise y avait fait corriger.
- CA7 : corriger un passage est une action réglable dans l'administration, à 0 crédit par défaut.
- CA8 : à l'assistant : « dans le chapitre Moyens, mets 1 heure au lieu de 2 heures », « remplace partout M. Durand par Mme Petit », « annule la correction ».

**US-4.5 Documents pré-remplis**
DC1, DC2 (ou données DUME), liste des moyens humains et matériels, liste des références, trame de planning.
- CA1 (ADR-078) : sous un document généré, « Ce qui manque » donne une ligne par information absente, avec une phrase qui dit ce que c'est et un exemple en gris. La personne répond sur place ; « Écrire mes N réponses dans les documents » les écrit d'un coup, et chaque document qui demande la même chose est refait aussitôt. C'est gratuit.
- CA2 : un choix à cocher (le candidat se présente seul, les capacités, les prestations…) se coche ; le document garde les autres cases vides.
- CA3 : une réponse qui vaut pour tous les dossiers (adresse, signataire, chiffre d'affaires…) peut être gardée dans le profil ; sinon elle reste dans ce dossier. Une réponse mal écrite pour le profil est refusée avec un exemple, rien n'est écrit à moitié.
- CA4 : « Corriger une ligne déjà remplie » change une ligne que Pilao a remplie, ou reprend la réponse d'avant.
- CA5 : la même information manque dans le mémoire : la réponse y est écrite aussi.
- CA6 : la déclaration sur l'honneur et la signature restent à la personne (ADR-021) : Pilao le dit, et ne les remplit jamais.
- CA7 : « Demander à l'assistant » ouvre la conversation sur ce qui manque ; il explique, et écrit les réponses données, plusieurs dans la même phrase.

**US-4.6 Export**
- CA1 : Word (.docx) avec logo, couleurs, page de garde, sommaire automatique, en-têtes/pieds de page.
- CA2 : PDF.
- CA3 : export ZIP du dossier complet (mémoire + documents + attestations valides).
- CA4 : avertissement avant export si des `[À COMPLÉTER]` ou des exigences `missing` restent.
- CA5 : la police et la taille imposées par le RC (« Times New Roman, taille 11 ») s'appliquent au Word et au PDF du mémoire ; le nombre de pages estimé et le nombre de mots par chapitre en tiennent compte (ADR-046).

**US-4.7 Ce qu'il manque** (ADR-048 ; depuis l'ADR-100, ces lignes sont dans l'étape « À remplir », US-4.13, et non plus dans l'onglet Mémoire ; CA7 est remplacé par cette étape)
- CA1 : dans l'onglet Mémoire, un bloc « Ce qu'il manque » regroupe les repères `[À COMPLÉTER : …]` du mémoire et les manques des documents pré-remplis que le profil peut combler ; un même manque présent dans plusieurs chapitres n'apparaît qu'une fois (« dans N chapitres ») ; l'Aperçu affiche « N informations à compléter », qui mène au bloc.
- CA2 : chaque manque a son tiroir (moyens humains, matériel, certifications, références, identité, ou détail de l'appel d'offres), donné par l'IA à la rédaction, des mots-clés en secours.
- CA3 : donnée de l'entreprise : une fenêtre ouvre le formulaire du profil sans quitter le dossier ; l'ajout est enregistré dans le profil, puis l'IA complète **seulement la phrase** concernée dans chaque chapitre (le serveur recolle la phrase, le reste du texte ne bouge pas) ; une phrase qui garde le repère ou contient un nombre ou un nom absent des données est refusée ; un chapitre modifié pendant ce temps n'est pas touché.
- CA4 : détail de l'appel d'offres : la réponse remplace le repère mot pour mot, dans tous les chapitres, sans IA ; « Répondre directement » existe sur toutes les lignes.
- CA5 : « Retirer cette phrase » supprime la phrase (ou la ligne de liste, ou vide la cellule) qui contient le repère, dans tous les chapitres, après confirmation.
- CA6 : chaque changement crée une révision (« modifié » pour une réponse ou une suppression, « rédigé » avec la consigne « Complété : … » pour une complétion) et rend la matrice « à revoir ».
- CA7 : avant la rédaction, si le profil n'a ni moyens humains, ni matériel, ni références, une carte « Avant la rédaction » le dit et ouvre le même formulaire.
- CA8 : compléter une information est une action payante réglable dans l'administration, à 0 crédit par défaut, remboursée si elle échoue.
- CA9 (complément du 2026-11-23) : un manque qui parle de **ce marché** (« ce marché », « du marché », « chaque bâtiment », « par site », « affecté », « désigné », « volume horaire », « planning »…) se répond **dans le dossier** : la case de réponse est ouverte d'office, le tiroir du profil reste un lien (« Ajouter dans Moyens humains (pour tous vos dossiers) ») ; le formulaire du profil ne sait pas porter « Mairie : 2 agents, 15 h / semaine ».
- CA10 : la case de réponse montre en gris un exemple adapté à la question (effectif et heures par bâtiment, chef d'équipe, santé au travail, vitrerie, matériel par bâtiment, produits, planning…), jamais écrit dans le mémoire ; les formulaires du profil (moyens humains, matériel, certifications, références, veille) montrent aussi un exemple dans chaque case où l'on peut hésiter (« Précisions : ex. CQP, temps partiel », avec une ligne qui dit à quoi elle sert).

**US-4.8 Chiffrage : remplir le fichier de prix de l'acheteur** (ADR-049)
En tant qu'entreprise, je veux que Pilao remplisse le BPU, le DPGF ou le DQE de l'acheteur avec mes prix, pour ne plus le faire à la main dans Excel.
- CA1 : dans le Profil (onglet « Chiffre d'affaires »), je saisis une fois mon taux horaire de vente HT et mes majorations en % (nuit, dimanche, jours fériés) ; un champ vide laisse les prix qui en dépendent à compléter.
- CA2 : l'onglet « Prix » du dossier liste les fichiers de prix du dernier DCE ; un PDF qui a son jumeau Excel est masqué ; un PDF seul est signalé « non remplissable » (demander la version Excel).
- CA3 : « Lire le fichier » (action payante, 1 crédit par défaut, remboursée en cas d'échec) : l'IA repère chaque ligne à chiffrer (désignation, unité, quantité, case du prix, cases « heures » et « taux » s'il y en a, prix à l'heure et sa majoration) ; le serveur écarte toute case qui est une formule ou un libellé et lit lui-même les quantités ; les consignes du fichier sont affichées.
- CA4 : pour chaque ligne, je saisis des heures (prix = heures × taux) ou un prix ; les prix à l'heure (nuit, dimanche, férié) se calculent avec mes majorations ; un taux propre au dossier peut remplacer le mien ; le total HT et le nombre de prix manquants sont affichés. Pilao ne devine jamais une heure ni un prix.
- CA5 : « Télécharger le fichier rempli » rend le fichier de l'acheteur lui-même, rempli case par case (mise en forme, dessins, formules et zone d'impression intacts ; totaux recalculés à l'ouverture) ; un prix manquant laisse la case telle quelle.
- CA6 : une case qui devait reprendre le prix mais contient une valeur fixe (lien rompu dans le fichier de l'acheteur) reçoit aussi le prix, et c'est signalé.
- CA7 : les heures saisies (par ligne, quantité, total annuel) servent à la rédaction du mémoire et à « Ce qu'il manque » ; aucun prix n'entre jamais dans le mémoire.
- CA8 : le BPM (bordereau des prix mixtes) est un fichier de prix ; une heure ou un prix saisi dans un fichier est repris sur la même ligne (même rubrique, même libellé) des autres fichiers de prix du dossier.
- CA9 : une ligne en option, une PSE (prestation supplémentaire éventuelle) ou une variante (« OPTION : Shampouinage moquette », rubrique « PSE n°1 ») est marquée « Option » : son prix est saisi et écrit dans le fichier comme les autres, mais le total HT affiché est celui de l'offre de base, et les options ont leur propre total, à part. Une option non chiffrée compte dans les prix manquants ; ses heures ne vont pas au mémoire.
- CA10 (ADR-107) : une quantité laissée vide par l'acheteur se voit : un forfait compte pour 1 et le 1 est écrit dans sa case ; pour une autre unité (m², heure…), la quantité est demandée. Une ligne sans total n'est jamais « Prête », et le total du fichier n'est affiché complet que si toutes les lignes en ont un.

**US-4.9 Le mémoire dans le cadre de l'acheteur** (ADR-051)
En tant qu'entreprise, quand le DCE fournit un cadre de mémoire à compléter (« le cadre doit être complété, sinon l'offre est irrecevable »), je veux récupérer ce fichier rempli avec mon mémoire.
- CA1 : un Word du DCE nommé comme un cadre (« Cadre de mémoire technique », « Mémoire technique et environnemental », « Cadre de réponse »), qui n'est ni le RC, ni le CCTP, ni l'AE, ni un fichier de prix, est le cadre ; l'onglet Export le signale et propose « Mémoire dans le cadre de l'acheteur (.docx) » en premier.
- CA2 : le fichier rendu est celui de l'acheteur (mise en page, logo, en-têtes, pieds de page gardés) ; « Nom du candidat : ……… » reçoit le nom de l'entreprise ; chaque chapitre est placé sous l'encadré ou l'intertitre qu'il traite, sans répéter son titre, dans la police imposée par le RC ; le texte de l'acheteur n'est jamais modifié.
- CA3 : un chapitre rapproché d'un encadré par l'ordre ou par une famille de mots (« développement durable » / « environnement ») est signalé « à vérifier » ; un chapitre sans encadré est ajouté à la fin et signalé.
- CA4 : le dossier complet (.zip) contient le mémoire rempli dans le cadre quand le DCE en fournit un.
- CA5 : pour un nouveau dossier, l'analyse reprend les rubriques du cadre comme plan imposé, mot pour mot.

**US-4.10 Consultation d'une entreprise : le devis** (ADR-052)
En tant qu'entreprise consultée par une entreprise générale (CCTP et DPGF de tout un lot reçus par e-mail), je veux chiffrer seulement ma partie avec mes prix et envoyer un devis propre en quelques minutes.
- CA1 : « Nouveau dossier » propose « Appel d'offres public » ou « Consultation d'une entreprise (devis) » ; une consultation garde le client, le contact (nom, e-mail), le lot et la date de remise ; la liste des dossiers la marque « Consultation (devis) ».
- CA2 : une consultation a les onglets Aperçu (client, contact, trois étapes), Documents reçus (pièces déposées à la main, une par une ou en ZIP, sans robot), Prix et Devis ; elle n'est jamais analysée (aucun crédit d'analyse).
- CA3 : Profil > Chiffre d'affaires : « Ma liste de prix » (prestation, unité, prix HT, description), enregistrée en entier, 100 prestations au plus.
- CA4 : à la lecture d'un fichier de prix, une ligne qui fait le même travail qu'une prestation de la liste, **dans la même unité**, reçoit son prix (« prix de votre liste : … »), toujours modifiable ; jamais un prix d'une autre unité. C'est vrai aussi dans un appel d'offres.
- CA5 : dans une consultation, une rubrique sans ligne rapprochée est mise de côté : ni remplie ni comptée. En haut du tableau, la liste déroulante « Rubriques que vous chiffrez » (choix multiples, « Tout cocher » / « Tout décocher ») reprend ou écarte les rubriques ; **seules les rubriques cochées s'affichent**, les autres sont résumées en une phrase. Dans un appel d'offres rien n'est mis de côté d'office.
- CA5 bis : la colonne s'appelle « Heures par unité » (« h/m² » dans la case) ; des heures d'une ligne au m², au ml ou au m³ supérieures ou égales à 1 sont signalées (« 4 h par m² : est-ce bien le temps pour un seul m² ? »).
- CA6 : « Préparer le devis » attend que tous les prix des rubriques retenues soient saisis ; avec un CCTP, il coûte 1 crédit (remboursé en cas d'échec) : l'IA lit les pages du CCTP qui nomment les rubriques chiffrées et écrit « Prestations comprises », chaque point avec son fichier et sa page ; sans CCTP, il est gratuit et sans ces points.
- CA7 : le devis (Word et PDF) porte le logo, l'entreprise (adresse, SIRET), le client et le contact, l'objet et le lot, un numéro par entreprise et par année (« D-2026-0001 »), la date et la validité (30 jours par défaut), le tableau des lignes retenues par rubrique, le total HT, la TVA (20 % par défaut) et le TTC, les options à part et « Bon pour accord » ; une donnée de l'entreprise qui manque est écrite « [À COMPLÉTER : …] ».
- CA8 : validité, TVA et points de « Prestations comprises » se modifient (un point ajouté est marqué « ajoutée par vous ») ; le devis est refait sans frais ; quand les prix changent, l'onglet le signale ; « Devis et fichier du client (ZIP) » donne le devis et le DPGF rempli des seules lignes retenues.
- CA9 (ADR-056) : « Nouvelle consultation » commence par le dépôt des documents reçus (« Créer et lire les documents », ou « Créer sans documents ») ; Pilao lit les documents (1 crédit, celui de la lecture d'un fichier de prix) et remplit la fiche : objet, client qui demande le devis et son adresse, adresse du chantier, contact, e-mail, téléphone, référence du client, chacun avec « lu dans FICHIER, p. N ». Une information que la page citée ne porte pas est écartée ; une case vide est jaune (« À compléter ») ; ce que l'utilisateur a saisi n'est jamais remplacé, même par « Relire les documents ».
- CA10 : le fichier de prix est trouvé par son contenu (lignes et quantités), quel que soit son nom ; un seul : il est lu tout de suite, sans crédit de plus ; plusieurs : « lisez celui qui sert à votre devis » ; l'étape Prix propose « C'est le fichier de prix » pour un autre document et « Ce n'est pas le fichier de prix ».
- CA11 : un fichier de prix en PDF ou en Word se lit page par page (le texte en image compris) ; une ligne n'est gardée que si sa page la porte, sa quantité que si elle y est écrite (« saisissez-la » sinon) ; « Télécharger le DPGF (Excel) » donne un DPGF avec les prix, les montants et totaux en formules, la TVA à choisir, les options à part et les prix manquants en jaune.
- CA12 : le numéro du devis se modifie (avant la préparation ou dans le devis prêt) ; vide, c'est celui de Pilao ; un numéro déjà pris est refusé. La ligne de signature ne répète jamais le nom de l'entreprise : sans signataire nommé, elle reste à remplir à la main.
- CA13 (ADR-057) : dans l'étape Devis, « Ajouter une ligne » (désignation, unité, quantité, prix HT, option) ou « Depuis ma liste de prix » ; les lignes s'ajoutent sous « Prestations complémentaires » et comptent dans les totaux ; « Garder dans ma liste de prix » les ajoute à « Ma liste de prix ». Sans fichier de prix, elles font un devis forfaitaire.
- CA14 : « Afficher seulement le prix global » : le devis liste les prestations sans prix unitaires, avec un « Prix global et forfaitaire HT ».
- CA15 : le numéro proposé suit le dernier numéro saisi par l'entreprise (EG-2026-118 → EG-2026-119) ; nouvelle année : l'année du numéro change et le compteur repart à 1 ; toujours modifiable.

**US-4.11 Les heures estimées depuis les surfaces** (ADR-062)
En tant qu'entreprise de nettoyage, je veux que Pilao relève les surfaces et les fréquences du DCE et me propose des heures avec mes cadences, au lieu de les relever à la main pièce par pièce.
- CA1 : Profil > Chiffre d'affaires, « Mes cadences » : type de local et m² par heure (60 lignes, 0,1 à 100 000 m²/h, deux décimales, jamais deux fois le même type). Pilao propose des **noms** de locaux, **jamais** une cadence.
- CA2 : dans l'étape Prix, dès qu'un fichier de prix est lu, la carte « Heures estimées » propose « Lire les surfaces » (1 crédit, rendu si la lecture échoue) et « Ajouter une zone à la main » (gratuit). Même chose dans une consultation. Un DCE sans aucune surface écrite est refusé avant de prendre le crédit.
- CA3 : chaque zone lue garde son fichier et sa page ; une surface qui n'est pas écrite sur la page citée est écartée et signalée ; les totaux et sous-totaux ne sont pas comptés ; 400 zones au plus.
- CA4 : le tableau, par site, se corrige (type, surface, passages par an, ligne de prix), une zone se retire ou s'ajoute ; chaque correction est enregistrée aussitôt. « Relire les surfaces » demande confirmation : les zones lues sont remplacées, celles ajoutées à la main restent. Si le DCE a changé depuis, la carte le dit.
- CA5 : les types de locaux sans cadence sont demandés au-dessus du tableau ; ce qui est saisi est gardé dans le Profil.
- CA6 : sous la case des heures de chaque ligne : « Proposé : 2,5 h par jour », « Reprendre » et « Voir le calcul » ; l'unité comprise est toujours écrite ; s'il manque quelque chose, c'est dit (« cadence « Sanitaires » à saisir ») et rien n'est proposé ; une unité non reconnue donne les deux chiffres (par passage, par an) sans proposition.
- CA7 : « Reprendre toutes les heures (n lignes) » remplit seulement les lignes vides, jamais une heure ou un prix saisi. Une cadence ou une surface changée ensuite ne change pas une heure déjà reprise. La même ligne d'un autre fichier du dossier (BPU et DQE) suit.
- CA8 : le mémoire reçoit les heures reprises, comme celles tapées ; jamais un prix.

---

**US-4.12 L'acte d'engagement et l'état de chaque pièce** (ADR-098)
En tant que chef d'entreprise, je vois ce que l'acheteur demande, où en est chaque pièce, et Pilao remplit son acte d'engagement.
- CA1 En haut de l'étape Documents, « Pièces demandées par le règlement » : une ligne par pièce, avec son état (Pilao peut le remplir, à compléter, à remplir à la main, à joindre, en cours, à relire et à signer, selon votre cas, prête, à vérifier) et un bouton pour continuer. « Remplir les N documents » fait d'un coup tout ce que Pilao peut écrire. L'analyse montre les mêmes états.
- CA2 Pilao trouve l'acte d'engagement dans le DCE (Word, RTF ou PDF) et remplit **le document de l'acheteur**, sans changer son texte : identité, signataire, lot, montant. « Voir l'original » reste à côté.
- CA3 Le montant est celui du fichier de prix, une fois toutes les lignes chiffrées. Un écart est affiché en rouge, avec « Reprendre le montant du fichier de prix ».
- CA4 Coordonnées bancaires, date, lieu et signature ne sont jamais écrits : ils sont listés dans « Il vous reste à faire ». Une case n'est cochée que sur une réponse. Un intitulé inconnu devient une question.
- CA5 Un acte par lot : seuls ceux des lots du dossier sont montrés, les autres au clic.
- CA6 Un PDF à champs, scanné ou de plus de 60 pages est laissé à l'entreprise, et c'est dit.
- CA7 Sans « Voit les prix », l'acte qui porte un montant ne s'ouvre pas et n'est pas dans le ZIP.
- CA8 « Attestations fiscales et sociales » demande deux papiers du coffre-fort : la pièce n'est prête qu'avec les deux.
- CA9 L'assistant remplit l'acte, dit ce qui manque et l'ouvre.

**US-4.13 L'étape « À remplir »** (ADR-100)
En tant que chef d'entreprise, je réponds une seule fois, au même endroit, à tout ce que le dossier demande, et je n'y reviens pas au dossier suivant.
- CA1 Une étape entre « Analyse » et « Mémoire » montre un seul tableau, un onglet par thème : équipe, attestations, références, produits et matériel, engagements, entreprise, ce marché. En haut, trois nombres qui filtrent : « Déjà rempli », « À compléter », « À confirmer ».
- CA1 bis Un seul onglet est ouvert, le premier où il reste quelque chose à faire. Chaque onglet a son icône, sa couleur claire et, en petit, son avancement : « 11 à faire », « 3/14 » et une barre ; « complet » quand tout est rempli. Répondre à la dernière question d'un onglet n'en ouvre pas un autre : « Suite : Références, 2 à faire » y mène, au pied de l'onglet.
- CA2 « Déjà rempli » : la valeur, son origine (profil, stock, équipe, coffre-fort, ce dossier) et « Changer ».
- CA3 « À compléter » : une case jaune, une phrase d'aide, un exemple en gris ; quand le DCE le demande, sa phrase et sa page. Une attestation expirée n'est pas proposée : la ligne le dit, avec la date.
- CA4 « À confirmer » : chaque promesse chiffrée du mémoire, avec « J'accepte » ou un autre texte ; « J'accepte les N engagements » quand il y en a plusieurs. Une promesse acceptée ne revient plus.
- CA5 Après une réponse : « Garder pour les prochains dossiers ? ». Oui : elle va dans le profil, au bon endroit. Non : ce dossier seulement. La question n'est pas posée pour ce qui ne vaut que pour ce marché. Pour une personne, Pilao demande aussi si elle accepte d'être nommée.
- CA6 Une réponse gardée apparaît dans le dossier suivant sans être redemandée.
- CA7 La réponse est écrite dans le mémoire et dans les documents qui la demandent ; le reste du texte ne bouge pas. Un chapitre retouché à la main n'est pas changé : Pilao le nomme.
- CA8 On peut passer : « Rédiger le mémoire sans attendre ». Ce qui manque reste `[À COMPLÉTER : …]`, et l'étape redevient la prochaine à faire après la rédaction.
- CA9 Sans « Voit les prix », ni le chiffre d'affaires, ni son nombre dans les compteurs.
- CA10 L'assistant lit ce tableau et le remplit ; il n'accepte une promesse qu'après un « oui ».

**US-4.14 Faire remplir par quelqu'un** (ADR-101)
En tant que chef d'entreprise, je donne à la personne qui sait un Word avec seulement ce qui manque, et je le redépose une fois rempli.
- CA1 « Faire remplir par quelqu'un », dans l'étape « À remplir » : un Word aux couleurs de l'entreprise, une case jaune par réponse, un exemple, et la liste des papiers à envoyer avec. Rien ne manque : le bouton n'est pas proposé.
- CA2 Le Word ne demande jamais une signature, une déclaration sur l'honneur ni un RIB. Fait par un compte sans « Voit les prix », il ne demande ni chiffre d'affaires ni montant.
- CA3 Le Word rempli est déposé au même endroit : chaque réponse lue est montrée, avec l'ancienne quand elle change ; on décoche ce qu'on ne veut pas, puis on enregistre. Une case vide reste à compléter.
- CA4 Une machine, un produit, une personne ou une référence du Word va dans le profil ; une ligne qui existait est complétée. Ce qui n'est pas compris est dit, avec sa ligne, et n'empêche pas le reste.
- CA5 « Garder pour les prochains dossiers » : une case, pour les réponses qui peuvent resservir.
- CA6 Le Word d'un autre dossier est signalé avant d'enregistrer.
- CA7 L'assistant donne ce Word et enregistre celui qu'on lui rend, après un « oui ».

**US-4.15 Ranger ses dossiers** (ADR-102)
En tant que chef d'entreprise, je retrouve un dossier en quelques secondes, et je le reporte, l'archive ou le supprime sans l'ouvrir.
- CA1 Page Dossiers : quatre onglets avec leur nombre, « En cours », « Déposés », « Terminés » (gagné, perdu, abandonné) et « Archivés ». L'onglet est dans l'adresse. Le formulaire « Nouveau dossier » ne s'ouvre qu'au clic, ou tant qu'il n'y a aucun dossier.
- CA2 Chaque ligne dit l'acheteur, l'avancement (DCE, analyse, mémoire, offre déposée), ce qu'il reste à faire, la date limite et les jours restants. Les dossiers en cours dont la date limite est passée sont à part, sous les autres, avec ce qu'il faut faire (offre envoyée, date reportée, ou archiver).
- CA3 La recherche (intitulé, acheteur, référence ; sans accents ni majuscules) dit aussi ce qu'elle trouve dans les autres onglets, d'un clic.
- CA4 Menu « ⋯ » sur la ligne et dans le dossier : reporter la date limite, changer le statut, renommer (intitulé et acheteur), archiver, supprimer. Un changement de statut ou un archivage s'annule pendant 12 secondes.
- CA5 Archivé : le dossier quitte le tableau de bord, les rappels, la surveillance et la réception automatique d'un DCE ; il se lit toujours, et « Remettre » le ramène où il était. Un résultat archivé compte toujours dans les statistiques.
- CA6 Supprimer demande toujours confirmation, avec « Archiver plutôt ». Un dossier dont le devis a été envoyé, signé, ou a donné un contrat, un chantier ou une facture ne se supprime pas : Pilao dit pourquoi et propose l'archive.
- CA7 Le statut suit le travail : un dossier « À étudier » passe « En cours » dès qu'on prépare son mémoire, un document, ses prix, son devis ou une réponse « À remplir » (lire l'analyse ne suffit pas). Un statut choisi à la main ne bouge pas.
- CA8 Partout ailleurs : supprimer une attestation, un document ou une ligne du profil demande confirmation ; un client, un agent, un article ou un fournisseur archivé se retrouve sous « Archivés » avec « Remettre ».
- CA9 L'assistant archive, remet, reporte et supprime un dossier, et remet ce qui est archivé dans le CRM, après un « oui » pour ce qui ne se rattrape pas.

**US-4.16 Un mémoire et une analyse qui ne font pas peur, avec l'assistant à côté** (ADR-106)
En tant que chef d'entreprise, j'ouvre mon mémoire sans voir un mur de texte, je sais ce qu'on attend de moi, et je dis à l'assistant quoi changer en voyant le texte changer.
- CA1 Le mémoire s'ouvre fermé : un bandeau (« 4 points à voir avec vous », « Voir le premier », ou « Votre mémoire est prêt », « Télécharger »), puis une ligne par chapitre avec son numéro, son titre, sa première phrase et « 1 à voir », « changé » ou « relu ». Un seul chapitre est ouvert à la fois, et l'adresse le dit.
- CA2 Un chapitre ouvert montre son texte seul. Un point à voir est surligné, sa question juste dessous : une information qui manque (on répond), une promesse chiffrée (« C'est vrai ? »), un chiffre ou un nom que ni le DCE ni le profil ne donnent (« C'est juste »). La réponse s'écrit dans le texte, et Pilao dit combien il en reste. Un même doute se demande une seule fois, dans le premier chapitre qui le contient, et « C'est juste » vaut pour tous (ADR-109).
- CA3 « C'est bon, chapitre suivant » marque le chapitre « relu » et ouvre le suivant à lire. « Relu » tombe dès que le texte change. Tous relus : « Vous avez tout relu. »
- CA4 Le reste est une action plus loin, rien n'est retiré : « Plus sur ce chapitre » (exigences, sources, commentaires, régénérer, historique), « Exigences du CCTP » sous les chapitres, menu « ⋯ » (plan et chantiers cités, anciennes versions, tout rédiger de nouveau).
- CA5 Sur un ordinateur, l'assistant s'ouvre à côté de l'analyse et du mémoire ; fermé, il reste fermé dans cet onglet du navigateur. Sur un téléphone, c'est une barre au pied de l'écran : écrire, parler, joindre un fichier, avec sa dernière réponse.
- CA6 L'assistant sait quel chapitre est ouvert. Toucher un passage, ou une ligne de l'analyse, le montre au-dessus de la case : « mets deux fois par semaine » suffit alors. Une croix l'enlève.
- CA7 Ce que l'assistant change s'écrit dans le document ouvert : l'ancien barré, le nouveau en vert, « Garder » ou « Annuler » (les autres questions sur ce passage viennent après). C'est encore là quand on revient plus tard ; « C'est bon » garde tout le chapitre.
- CA8 On peut lui donner un document (« ajoute la fiche de notre machine ») : il le lit et l'écrit dans le chapitre.
- CA9 L'analyse donne l'avis en une phrase avec la note, puis cinq lignes fermées ; toucher une ligne propose « Commenter » et en fait le sujet de l'assistant. Un commentaire écrit par l'assistant ouvre sa ligne et s'y montre. « L'analyse se trompe ? » réunit les commentaires. Après une relance, « Ce qui a changé depuis l'analyse précédente » est une ligne fermée de plus, en tête. « Voir l'analyse complète » et « Relancer l'analyse » (avec son prix, après une question) sont dans le menu « ⋯ ».
- CA10 Avant la rédaction, le mémoire est un plan : une ligne par chapitre et un bouton, « Rédiger le mémoire ». On peut changer le plan.

**US-4.17 Un mémoire propre à ce chantier, relu et bien présenté** (ADR-108)
En tant que chef d'entreprise, je veux un mémoire qui parle de ce chantier, qui ne se contredit pas et qui se présente bien, pour gagner des points.
- CA1 Avant d'écrire, Pilao compare les pièces du DCE. « Ce que Pilao a remarqué dans le DCE », sous les chapitres, donne les questions à poser à l'acheteur, ce qu'il faut prévoir dans le prix, ce qui est déjà traité, chaque fait avec sa page qui s'ouvre, puis les engagements du mémoire et comment l'acheteur les vérifie.
- CA2 Ce qui est écrit dans le DCE n'est jamais signalé comme un doute. Une même promesse, dite dans plusieurs chapitres, se confirme une fois.
- CA3 Chaque tableau (équipe, références, matériel, produits, planning, contrôles) est dans un seul chapitre. Quand le DCE donne des zones et des dates, le planning est calculé : début, fin, jours ouvrés, surface.
- CA4 « Relecture » : une note sur 10 par critère du règlement, avec la raison et ce qui ferait gagner des points ; puis les défauts, chacun avec le passage cité. « Corriger ici » change ce passage et lui seul, et le changement se garde ou s'annule dans le chapitre. Un défaut corrigé quitte la liste. « Relire de nouveau » quand le texte a changé.
- CA5 « Mise en page », dans l'étape Envoi : quatre modèles montrés en images, page de garde, sommaire et tableau des exigences à cocher. Le choix s'enregistre aussitôt et vaut pour le mémoire suivant ; le texte ne change pas. Quand le règlement limite les pages, « Compact » est proposé et Pilao dit pourquoi.
- CA6 À côté de chaque fichier, son nombre de pages quand elles sont limitées, et « 24 pages, pour 20 autorisées » en cas de dépassement.
- CA7 À l'assistant : « relis mon mémoire », « corrige les défauts », « quelles questions poser à l'acheteur ? », « mets le modèle Moderne, sans sommaire ».

## Module 5 — Coffre-fort et tableau de bord

**US-5.1 Dépôt d'une attestation**
- CA1 : l'IA lit le document (`prompts/lecture_attestation.md`) : type, SIREN concerné, date de délivrance, date de fin.
- CA2 : l'utilisateur confirme ou corrige.
- CA3 : si le SIREN ne correspond pas à l'entreprise → alerte.
- CA4 : liens d'aide pour obtenir chaque document (URSSAF, impots.gouv, INPI, Infogreffe).

**US-5.2 Alertes d'expiration**
E-mail à J-30 et J-7, et bandeau dans l'application. Les documents expirés sont exclus des exports.

**US-5.3 Tableau de bord**
Pour un chef d'entreprise : d'abord ce qu'il y a à faire, ensuite les occasions, puis le suivi.
- CA0 En haut, quatre compteurs cliquables : urgences, nouvelles annonces, dossiers en cours, attestations à renouveler. Chaque bloc a sa couleur, la même que son compteur (ADR-038).
- CA1 « À faire » : une liste triée par urgence, avec un bouton par ligne. Rouge : date limite à 3 jours ou moins, attestation expirée ou au nom d'un autre SIREN. Orange : date limite à 10 jours ou moins, attestation qui expire dans les 30 jours. Gris : prochaine étape d'un dossier, attestation à vérifier, date limite passée, résultat à indiquer 30 jours après la date limite. 6 lignes, puis « Voir tout ».
- CA2 « Pour bien démarrer » (tant que tout n'est pas fait) : profil complet à 80 %, attestations recommandées présentes, un ancien mémoire déposé, un premier dossier. Chaque étape se coche toute seule.
- CA3 Nouvelles annonces : les 3 meilleures de la semaine (score, acheteur, département, montant, source, date limite), avec « Voir » et « Suivre ». Tant qu'aucune annonce n'a jamais été chargée, le bloc le dit au lieu d'une liste vide.
- CA4 Dossiers en cours (en préparation, puis en attente du résultat) : J-x, étapes DCE › Analyse › Mémoire › Déposé, prochaine étape calculée. Le statut se change dans le dossier.
- CA5 Résultats (dès la première offre déposée) : offres déposées, gagnées, taux de réussite et montant des marchés gagnés une fois un résultat connu, temps gagné.

**US-5.4 Résultat d'un dossier**
L'utilisateur indique gagné / perdu, le montant proposé, le classement et les notes obtenues si connus.

---

## Module 6 — Administration de la plateforme

Le back-office de l'exploitant de Pilao, en cinq lots (ADR-040) : 1. accès et supervision en lecture seule (**fait**) ; 2. gestion des comptes (**fait**, ADR-042) ; 3. socle des modules (**fait**, ADR-041) ; 4. formules et crédits (**fait**, ADR-043) ; 5. réglages de la plateforme (**fait**, ADR-044). Conceptions : `docs/superpowers/specs/2026-11-10-administration-lot1-supervision-design.md`, `docs/superpowers/specs/2026-11-11-administration-lot2-comptes-design.md`, `docs/superpowers/specs/2026-11-11-administration-lot3-modules-design.md`, `docs/superpowers/specs/2026-11-12-administration-lot4-formules-credits-design.md`, `docs/superpowers/specs/2026-11-12-administration-lot5-reglages-design.md`.

**US-6.1 Accès du super admin**
L'exploitant a un compte à lui, séparé de tout compte d'entreprise, sur `app.pilao.pro/admin`.
- CA1 Création et réinitialisation seulement depuis le serveur : `python -m app.cli admin-access EMAIL [--name NOM]` affiche un lien d'activation à usage unique, valable 30 minutes. `--disable` ferme le compte et ses sessions. Aucun écran ne crée un super admin.
- CA2 Activation en trois étapes : mot de passe (12 caractères au moins, deux saisies), QR code à scanner avec une application d'authentification et premier code à 6 chiffres, puis 8 codes de secours affichés une seule fois.
- CA3 Connexion : e-mail, mot de passe et code (de l'application ou de secours). Une seule réponse en cas d'échec : « Identifiants ou code incorrects. » Un code de l'application ne sert qu'une fois ; un code de secours aussi.
- CA4 Après 5 échecs pour une adresse en 15 minutes : « Trop de tentatives. Réessayez dans quelques minutes. »
- CA5 Session de 12 heures, sans prolongation, sur son propre cookie : une session d'entreprise n'ouvre rien sous `/admin`, une session d'administration rien dans l'espace des entreprises.
- CA6 La vue d'ensemble rappelle la date de la connexion précédente, et le nombre de codes de secours restants quand il en manque.

**US-6.2 Supervision (lecture seule)**
Cinq écrans de lecture, avec la pastille « Lecture seule » : vue d'ensemble (compteurs, « À surveiller », activité des 7 jours, imports, temps gagné), entreprises et fiche d'une entreprise, coûts de l'IA par mois (par entreprise, tâche et modèle), technique (imports, tâches en erreur ou bloquées), avis des testeurs (7, 30 ou 90 jours).
- CA1 « À surveiller » : en rouge, un import en erreur ou sans réussite depuis 6 heures, une tâche en erreur sur 24 heures ou bloquée depuis 30 minutes, plus de 20 % d'appels à l'IA en échec sur 24 heures (10 appels au moins) ; en orange, une entreprise inscrite depuis plus de 10 jours et sans activité depuis 10 jours.
- CA2 La base refuse toute écriture depuis ces écrans (transaction en lecture seule).
- CA3 Jamais affiché ni renvoyé : le texte d'un mémoire, d'un DCE ou d'un document, un fichier, le titre d'un dossier, les lignes du profil (moyens, références, chiffre d'affaires).
- CA4 Jours et mois en heure de Paris ; un appel à l'IA sans entreprise est rangé sous « Plateforme ».

**US-6.3 Journal de l'administration**
Chaque création ou réinitialisation d'accès, activation, connexion (réussie ou non), code de secours utilisé, déconnexion, fermeture de compte et ouverture de la fiche d'une entreprise est enregistrée (`platform_audit_logs`), et gardée 12 mois. Depuis le lot 2, chaque action sur un compte aussi (US-6.4 à US-6.7), et l'écran **Journal** (`/admin/journal`) les montre, les plus récentes en premier, 100 lignes par page, filtrées par type (connexions, comptes) et par entreprise ; une entreprise supprimée reste nommée « Entreprise supprimée ». Jamais de contenu : l'utilisateur concerné, une raison, un mode.

**US-6.4 Créer une entreprise**
L'exploitant ouvre lui-même l'espace d'une entreprise (après une démo, par exemple) ; l'inscription libre reste ouverte.
- CA1 SIRET (cherché dans l'annuaire, saisie à la main s'il est injoignable), nom de l'entreprise, nom et e-mail du responsable.
- CA2 Le responsable, administrateur sans mot de passe, reçoit « Pilao a ouvert l'espace de {entreprise} » avec un lien de 7 jours vers la page d'invitation : mot de passe, conditions, puis son espace.
- CA3 SIRET déjà inscrit : « Ce SIRET a déjà un compte : {nom}. » avec un lien vers sa fiche ; e-mail déjà utilisé refusé.

**US-6.5 Suspendre et réactiver**
- CA1 « Suspendre » demande une raison (visible seulement dans l'administration) ; les sessions de l'entreprise sont fermées tout de suite ; rien n'est effacé.
- CA2 Une entreprise suspendue : connexion refusée après le bon mot de passe avec « L'accès de votre entreprise à Pilao est suspendu. Contactez Pilao[ : SUPPORT_EMAIL]. » ; une page ouverte renvoie à la connexion avec ce message ; liens d'invitation, de confirmation et de mot de passe refusés ; aucun e-mail ne part ; la veille ne lui crée ni correspondance ni score, pas d'alerte, pas de rappel.
- CA3 « Réactiver » rend l'accès et la veille rattrape les annonces ouvertes. Refusé tant qu'une suppression programmée par Pilao est en cours (l'annuler d'abord).

**US-6.6 Supprimer**
- CA1 Le nom recopié et le code de l'application d'authentification sont demandés ; la fenêtre annonce le mode.
- CA2 Personne de l'entreprise ne s'est jamais connecté : effacement immédiat (fichiers, puis données ; preuve dans `purge_logs`), sans e-mail.
- CA3 Sinon : suspension, e-mail aux utilisateurs, effacement dans 30 jours par la purge horaire ; « Annuler la suppression » d'ici là (aussi pour une suppression demandée par le client), l'entreprise restant suspendue jusqu'à « Réactiver ».

**US-6.7 Les utilisateurs d'une entreprise**
- CA1 Sur la fiche : état de chacun (actif, e-mail non confirmé, invitation envoyée, invitation expirée), dernière connexion, sessions ouvertes.
- CA2 Ajouter un utilisateur (invitation de « L'équipe Pilao »), renvoyer l'invitation ou l'e-mail de confirmation, envoyer un lien « nouveau mot de passe », changer le rôle, déconnecter partout, retirer (code de l'application demandé). Jamais le dernier administrateur ; 5 envois par heure et par utilisateur.
- CA3 Pour une entreprise suspendue, rien n'est envoyé : seuls le rôle, la déconnexion et le retrait restent possibles.
- CA4 L'exploitant ne choisit jamais un mot de passe, ne se connecte jamais à la place d'un utilisateur et ne lit jamais le contenu d'une entreprise ; dans l'historique de l'entreprise, ses actions sont au nom de Pilao.

**US-6.8 Code redemandé**
Avant l'irréversible (supprimer une entreprise, retirer un utilisateur), le code à 6 chiffres de l'application ou un code de secours est redemandé. Un code faux : « Code incorrect. » ; au 5ᵉ en 15 minutes, la session d'administration est fermée.

**US-6.9 Les modules d'une entreprise**
Pilao est fait de modules : « Veille des annonces » (menu Annonces) et « Réponse aux appels d'offres » (menus Dossiers, Coffre-fort, Base documentaire). Le Tableau de bord et le Profil sont communs. Par défaut, toute entreprise a les deux.
- CA1 Sur la fiche d'une entreprise, carte « Modules » : pour chacun, son état (« Activé », « Désactivé ») et un bouton. « Désactiver » demande confirmation (« Ses utilisateurs ne verront plus ce module. Rien n'est effacé : vous pourrez le réactiver. ») ; « Activer » agit tout de suite, et activer la Veille relance la recherche des annonces ouvertes pour l'entreprise. Chaque changement est au journal (« Module activé », « Module désactivé »).
- CA2 La liste des entreprises a une colonne « Modules » (« Veille », « Réponse », ou « Aucun »).
- CA3 Côté entreprise, un module désactivé disparaît du menu et du tableau de bord. Ses pages, ouvertes par un lien ou un favori, affichent « Ce module n'est pas activé pour votre entreprise. Contactez Pilao[ : SUPPORT_EMAIL]. » ; une page déjà ouverte se recharge pour l'afficher. Le serveur refuse ses routes (403 `module_disabled`), après la règle de suspension.
- CA4 Sans Veille : pas de correspondance, pas de note d'IA, pas d'e-mail du matin, pas d'avis rectificatif, sauf pour une annonce dont un dossier est ouvert (le rectificatif change la réponse : date limite, pièces) ; dans le Profil, l'onglet « Métiers » ne garde que les métiers, et le profil ne demande plus les réglages de veille pour être complet. Sans Réponse : « Suivre » une annonce la marque comme suivie sans créer de dossier, pas de rappel d'attestation, pas de « Pré-remplir depuis vos documents » ; « Nouveau dossier » reste possible avec Réponse seule.
- CA5 Rien n'est effacé : réactiver un module rend tout tel quel.

**US-6.10 Le catalogue des modules**
Écran « Modules » (`/admin/modules`, lecture seule) : chaque module, ce qu'il contient, ses entrées de menu et le nombre d'entreprises qui l'ont activé. Ajouter un module plus tard (CRM, stock) = son code et une entrée du registre (`app/modules.py`).

**US-6.11 Les formules**
Une formule donne des modules et des crédits. Écran « Formules » (`/admin/formules`).
- CA1 Nom (unique), phrase vue par le client, modules, crédits par mois, crédits offerts (une seule fois, à la première attribution), prix pour l'exploitant (jamais montré au client).
- CA2 Modifier les modules ou les crédits par mois d'une formule s'applique tout de suite à ses entreprises, après confirmation (« Ces changements s'appliquent aux N entreprises qui ont cette formule. ») ; seuls les modules changés sont ajoutés ou retirés chez elles (leurs exceptions restent).
- CA3 Une seule formule par défaut, donnée aux nouvelles inscriptions ; une formule s'archive (plus proposée, ses entreprises la gardent), jamais supprimée ; la formule par défaut ne s'archive pas.
- CA4 Au départ : « Découverte » (par défaut : les deux modules, 7 crédits offerts une fois) et « Pilote » (les deux modules, 100 crédits par mois, donnée aux entreprises existantes).

**US-6.12 Le prix des actions**
Chaque action payante a un prix en crédits, réglé dans l'admin (0 à 1000 ; 0 = gratuite). Au départ : analyse du DCE 2, rédaction du mémoire 5, régénérer un chapitre 1, pré-remplir le profil depuis ses documents 1. À côté, pour l'exploitant seul : le nombre d'utilisations et le coût réel moyen d'IA sur 30 jours, en euros. La veille, la lecture des attestations, l'indexation, le DC1/DC2 et les exports sont gratuits.

**US-6.13 La formule et les crédits d'une entreprise**
Sur sa fiche, carte « Formule et crédits » : la formule et « Changer de formule » (les modules deviennent ceux de la formule, l'allocation du mois aussi ; les crédits supplémentaires restent ; les crédits offerts ne sont jamais donnés deux fois), les crédits du mois et supplémentaires, « Ajouter des crédits » (nombre et raison, au journal), l'historique. La liste a les colonnes « Formule » et « Crédits » ; « À surveiller » signale les entreprises à 0 crédit qui ont un module payant (dix par leur nom, puis « … et N autres entreprises sans crédits ») ; la création d'une entreprise demande sa formule. La raison d'un ajout reste dans l'admin : le client voit « Crédits ajoutés par Pilao ». Un champ de prix ou de crédits vidé ne s'enregistre pas (jamais lu comme 0).

**US-6.14 Les crédits côté client**
- CA1 Le client ne voit jamais d'euros : un compteur « N crédits restants », un onglet Profil « Formule et crédits » (formule, crédits du mois renouvelés le 1er, crédits supplémentaires, prix, historique), le prix sur chaque bouton payant (« Lancer l'analyse · 2 crédits »).
- CA2 Les crédits du mois sont pris d'abord, puis les supplémentaires (recharges, crédits offerts), qui n'expirent pas.
- CA3 Sans assez de crédits, le bouton est grisé (« Il faut 5 crédits, il vous en reste 3. Contactez Pilao… ») et le serveur refuse (402 `credits_exhausted`) ; tout le reste marche. L'analyse automatique d'un DCE déposé sans crédits attend (« Analyse non lancée : crédits insuffisants. »).
- CA4 Bandeau orange sous 20 % des crédits reçus, rouge à 0. Une entreprise dont aucun module n'a d'action payante (la veille seule) ne voit ni solde ni bandeau.
- CA5 Un échec rend ses crédits : relancer un chapitre en échec est gratuit tant que l'échec ne les a pas rendus, payant sinon (le bouton l'indique). Un mémoire dont tous les chapitres échouent est remboursé. Un travail bloqué (analyse, chapitre, lecture) est fermé en erreur et remboursé au plus tard une heure après son dernier signe de vie.

**US-6.15 Les modèles d'IA par tâche**
Écran « Réglages » (`/admin/reglages`), carte « Modèles d'IA » : une ligne par tâche (lecture du DCE, rédaction du mémoire, régénération d'un chapitre, pré-remplissage du profil, note des annonces, lecture des attestations) avec le modèle, son prix en euros par million de jetons, son origine (« réglé ici » ou « valeur du serveur ») et le coût réel sur 30 jours.
- CA1 « Changer » ouvre le catalogue d'OpenRouter (recherche) ; seuls les modèles qui répondent en JSON, à prix connu, ni « :free » (ils gardent les textes) ni alias « ~ », et pour la lecture des attestations qui lisent les images.
- CA2 Un essai réel précède l'enregistrement (« Essai d'un modèle » dans les coûts de l'IA, ligne « Plateforme ») ; raté → « Le modèle n'a pas répondu correctement : … », rien de changé.
- CA3 « Revenir à la valeur du serveur » (refusé si le serveur n'a pas de modèle) ; un modèle retiré du catalogue est signalé en orange et dans « À surveiller ». Le modèle d'indexation reste réglé sur le serveur.

**US-6.16 La clé OpenRouter**
- CA1 La clé collée est vérifiée auprès d'OpenRouter, puis le code de l'application d'authentification est redemandé (la clé voit tous les textes envoyés à l'IA), puis elle est enregistrée chiffrée, jamais réaffichée (seuls ses 4 derniers caractères) ; le crédit du compte OpenRouter est affiché en dollars.
- CA2 Clé refusée → « Clé refusée par OpenRouter. » ; OpenRouter injoignable → « OpenRouter ne répond pas : la clé n'est pas vérifiée, rien n'est changé. »
- CA3 « Revenir à la clé du serveur » (refusé sans clé du serveur) ; une clé devenue illisible (clé secrète du serveur changée) laisse la clé du serveur prendre le relais, bandeau rouge et ligne rouge dans « À surveiller ».

**US-6.17 Les imports d'annonces**
Pour TED et BOAMP : « Actif » (le planificateur n'importe que les sources actives), le dernier passage, « Importer maintenant » (refusé si la source est coupée ou si un passage de moins d'une heure tourne encore).

**US-6.18 Les réglages généraux**
Budget d'IA maximum par entreprise et par mois (1 à 10 000 €), « Assistant : réponses rapides » (allumé au départ : l'assistant réfléchit moins longtemps avant de répondre, ADR-079), adresse de support (« Contactez Pilao : … »), adresse des avis des testeurs ; chacun avec sa valeur du serveur et « Revenir à la valeur du serveur ». Un réglage compte partout en moins d'une minute et va au journal (avant → après).

**US-6.19 Le robot de récupération des DCE** (ADR-045)
Dans « Réglages », un interrupteur coupe le robot pour tous les clients (bouton « Récupérer » remplacé par le mode guidé, surveillance arrêtée) ; réussites et échecs sur 24 h ; au journal. « À surveiller » signale les pages que le robot ne comprend plus et les plateformes sans réponse.

**US-6.20 Les plateformes des DCE** (24/11)
L'exploitant voit où sont les DCE, pour savoir où le robot ou l'adresse e-mail rapporteront le plus.
- CA1 : « Plateformes des DCE » (menu de l'administration, lecture seule) : pour chaque plateforme (PLACE et chaque plateforme Atexo connue, AWS, achatpublic, e-marchespublics, Marchés Sécurisés, les autres sites par leur domaine, « Sans lien vers le DCE »), les annonces publiées, celles retenues pour les entreprises et les dossiers créés, sur 30, 90 ou 365 jours ; la récupération : « Robot », « Guidé » ou « Pas de lien ».
- CA2 : le lien d'un dossier est celui collé dans le dossier, sinon celui de l'annonce ; une entreprise choisie limite les annonces retenues et les dossiers aux siens ; au-delà de 20 lignes, les autres sites sont additionnés sur « Autres sites » ; en tête, « N dossiers sur M récupérables par le robot ».

**US-6.21 Tous les DCE** (ADR-063)
En tant qu'exploitant, je veux le DCE de chaque annonce encore ouverte, pour les télécharger et les analyser à la main.
- CA1 : « Tous les DCE » (`/admin/dce`) : métier (Nettoyage, BTP, Autres métiers) et période de publication (7, 30 ou 90 jours) ; trois chiffres, « À prendre à la main », « En attente du robot », « Récupérés » avec leur taille. Seules les annonces ouvertes comptent (date limite à venir ou inconnue), une seule fois quand elles sont dans BOAMP et TED, jamais un avis d'attribution.
- CA2 : chaque soir, le robot prend seul les DCE de PLACE et des sites Atexo connus pour les métiers cochés, sans compte ; quand l'annonce ne donne que l'accueil du site, il cherche la consultation par la référence et ne la retient que si elle est seule à porter cette référence et le même objet. « Lancer le robot maintenant » le fait travailler deux heures au plus. Coupé dans les Réglages, tout passe à la main.
- CA3 : « À prendre à la main » montre la première annonce de la liste (ordre : US-6.22) : acheteur, référence à copier, date limite, site, aide-mémoire, « Ouvrir la page » (ou « Voir l'annonce » quand l'avis ne donne pas de page). Les fichiers se déposent là, et l'annonce reste ouverte jusqu'à « DCE complet » (US-6.23). « Passer cette annonce » la met de côté.
- CA4 : un échec du robot (consultation introuvable ou close, captcha, fichier illisible) arrive dans cette liste avec sa raison ; un site indisponible est réessayé, trois soirs au plus.
- CA5 : « Récupérés » : « Voir les fichiers » (US-6.23), « Télécharger » un DCE, « Retirer » (le fichier est effacé, l'annonce revient), « Télécharger N DCE » : un ZIP, un dossier par annonce (date limite, acheteur, objet) et `liste.xlsx` avec toutes les annonces du filtre. « Seulement les nouveaux », coché au départ, laisse ceux déjà téléchargés ; un téléchargement interrompu ne marque rien.
- CA6 : quand la place manque sur le serveur, le robot attend et la page le dit ; « Libérer la place » efface du serveur les DCE déjà téléchargés, dont les annonces passent dans « Passées ». Rien n'est effacé sans ce clic avant 30 jours après la date limite.
- CA7 : la page montre 200 annonces au plus par liste et le dit ; le ZIP et la liste Excel les ont toutes. Aucun crédit, aucun appel d'IA.

**US-6.22 Les DCE à prendre d'abord, et pour tout le monde** (ADR-064)
En tant qu'exploitant, je veux savoir quels DCE prendre d'abord et être prévenu quand un client en attend un ; en tant qu'entreprise, je veux trouver le DCE déjà prêt.
- CA1 : la liste va dans cet ordre : « Urgent » (dans un dossier client ouvert sans DCE), « Demandé » (ouverte ou suivie par une entreprise, les plus demandées d'abord), « Proposé » (score au moins égal au seuil d'alerte de l'entreprise), « Avec le temps », « Trop tard » (moins de 3 jours, sauf Urgent) ; puis la date limite la plus proche. La raison est écrite (« Dans 2 dossiers clients », « Consultée par 5 entreprises », « Proposée à 3 entreprises », « Ferme bientôt »), jamais le nom d'une entreprise. Un bouton par rang avec son nombre. Le robot suit le même ordre.
- CA2 : une annonce Urgente reste dans la liste même publiée avant la période choisie ; une annonce « passée » y revient si une entreprise la suit ensuite.
- CA3 : une cloche sur chaque page de l'administration, relue chaque minute, et le même nombre à côté de « Tous les DCE » : « Un client attend ce DCE depuis 2 h », objet, acheteur, date limite, « Le robot le prendra ce soir ». Un clic ouvre l'annonce, prête au dépôt. La ligne part seule quand le DCE est là ou l'annonce passée.
- CA4 : un DCE déposé ou pris par le robot est disponible pour toutes les entreprises : « DCE disponible » et « Télécharger le DCE » sur l'annonce ; dans chaque dossier ouvert sur cette annonce qui n'a aucun DCE, et dans chaque nouveau dossier, il arrive tout seul (« Fourni par Pilao le 22/12 »). Un dossier qui a déjà un DCE n'est jamais touché.
- CA5 : l'analyse attend « Lancer l'analyse ». Recevoir le DCE ne coûte aucun crédit.
- CA6 : si la copie échoue (place de l'entreprise, format `.rar` ou `.7z`…), l'étape DCE dit pourquoi, avec « Télécharger le DCE » et, si le format se lit, « Mettre dans le dossier ».
- CA7 : un DCE retiré ou effacé du serveur n'est plus proposé ; il reste dans les dossiers où il est déjà.

**US-6.23 Le DCE d'une annonce, fichier par fichier** (ADR-067)
En tant qu'exploitant, je veux voir chaque fichier partir, retrouver tous les fichiers d'une annonce rangés par type, en ajouter et en supprimer, pour être sûr que le DCE est complet avant de le donner à mes clients.
- CA1 : on glisse des fichiers, des ZIP ou un dossier entier, en une ou plusieurs fois. Chaque fichier a sa ligne : nom, taille, barre, « Envoyé : 12,3 Mo sur 77 Mo (16 %) », puis « Arrivé, vérification en cours ». « Annuler » arrête un fichier. Deux partent à la fois : une petite pièce n'attend pas les plans.
- CA2 : un fichier refusé (vide, virus, page web enregistrée à la place du fichier, ZIP abîmé) dit pourquoi, sur sa ligne, et n'arrête pas les autres.
- CA3 : une coupure ne perd rien : « Connexion coupée : l'envoi reprendra tout seul ». Page fermée ou rechargée : « Envoi interrompu à 51 % […]. Redéposez ce fichier : il reprendra où il s'est arrêté. »
- CA4 : l'annonce reste ouverte pendant tout le dépôt ; on peut passer à une autre annonce ou à un autre écran de l'administration sans arrêter l'envoi (une ligne le rappelle, avec « Ouvrir »).
- CA5 : les ZIP sont ouverts. Les fichiers sont rangés par type (RC, CCTP, CCAP, acte d'engagement, BPU, DPGF, DQE, annexes, plans, autres) avec leur dossier et leur taille ; le type vient du nom, sinon du dossier ou de la première page. « Pas reconnu : CCTP, fichier de prix » prévient quand une pièce habituelle ne se voit pas. Un fichier protégé par un mot de passe est listé « Pas reçu ».
- CA6 : « Télécharger » et « Supprimer » sur chaque fichier, « Tout télécharger » (un ZIP), « Tout effacer ». Le même fichier déposé deux fois n'est gardé qu'une fois ; deux fichiers différents du même nom sont gardés tous les deux.
- CA7 : rien n'est donné aux entreprises avant « DCE complet : mettre à disposition » ; l'annonce suivante s'ouvre alors. Une annonce commencée reste dans la liste (« Commencé, 3 fichiers », « Reprendre »), et le robot ne la touche pas.
- CA8 : « Voir les fichiers » rouvre un DCE récupéré, celui du robot compris. Un fichier ajouté part aussi dans les dossiers clients qui ont reçu ce DCE ; un fichier supprimé y reste (l'écran le dit).

**US-6.24 Ce qu'il reste chez OpenRouter et ElevenLabs** (24/12)
- CA1 : « Coûts de l'IA » montre « Ce qu'il vous reste » : le crédit OpenRouter en dollars, les crédits ElevenLabs du forfait et le jour où il repart. Le solde ElevenLabs est aussi dans « Réglages », « Conversation en temps réel ».
- CA2 : demandé au service à l'ouverture de la page et par « Actualiser », jamais gardé. Un service qui ne répond pas n'empêche pas de voir l'autre.
- CA3 : en rouge quand il reste moins de 5 $ ou moins d'un dixième du forfait ; un dépassement ou une facture ElevenLabs à payer est dit. « Recharger chez … » ouvre le bon compte.
- CA4 : une clé ElevenLabs sans l'accès « User » en lecture : la carte dit comment le donner.

**US-6.25 La recherche sur Internet de l'assistant** (ADR-088)
- CA1 : Réglages, « Recherche sur Internet de l'assistant » : un interrupteur, pour toutes les entreprises.
- CA2 : « Essayer la recherche » fait une vraie recherche et montre la question, la réponse, les sites et le prix ; un échec dit pourquoi (clé, modèle, aucune page trouvée).
- CA3 : le modèle se choisit avec les autres ; il n'est enregistré que s'il a trouvé une page. Chaque recherche est dans « Coûts de l'IA ».

**US-6.26 Le serveur d'envoi des e-mails** (ADR-091)
- CA1 : Réglages, « Envoi des e-mails (SMTP) » : l'adresse d'envoi et le serveur en service, et d'où vient ce réglage (« réglé ici » ou « valeur du serveur »).
- CA2 : « Changer de serveur » : adresse d'envoi, nom affiché, serveur, sécurité (SSL ou STARTTLS), port, identifiant, mot de passe, code de l'application. Un vrai e-mail part à l'administrateur d'abord ; refusé, rien n'est gardé et la raison est dite.
- CA3 : le mot de passe n'est jamais remontré ; il n'est redemandé que pour un autre serveur ou un autre identifiant.
- CA4 : « Envoyer un e-mail d'essai » dit si l'e-mail est parti, sinon pourquoi. « Revenir au serveur d'origine » efface le réglage.

## Module 7 — CRM

Un second espace de Pilao, vendu en module (ADR-058) : la gestion commerciale de tous les jours d'une PME de services. En quatre lots : 1. Ventes (**fait**) ; 2. Exécution (**fait**, ADR-059) ; 3. Chiffres (**fait**, ADR-060) ; 4. Logistique (**fait**, ADR-061) (`docs/10-roadmap-taches.md`). Conception : `docs/superpowers/specs/2026-12-16-module-crm-lot1-ventes-design.md`. Le module « CRM » n'est jamais donné par défaut : il s'active par formule ou entreprise par entreprise dans l'admin. Aucun appel d'IA, aucun crédit.

**US-7.1 Choisir son espace dans le menu**
En tant qu'utilisateur d'une entreprise qui a les deux espaces, je choisis « Appels d'offres » ou « CRM » dans le menu, et l'espace ouvert replie l'autre.
- CA1 La colonne de gauche montre un bloc par espace, « Appels d'offres » et « CRM » ; un seul est ouvert à la fois, celui de la page affichée (une page `/crm/...` ouvre le CRM). « Profil » reste commun, sous un trait.
- CA2 Un clic sur le bloc fermé l'ouvre, replie l'autre et mène à son accueil (`/tableau-de-bord` ou `/crm`). Le dernier espace utilisé est retenu sur l'appareil ; après la connexion, l'utilisateur arrive sur l'accueil de cet espace.
- CA3 Une entreprise qui n'a qu'un espace garde le menu à plat ; une entreprise qui n'a que le CRM arrive sur `/crm`, jamais sur le tableau de bord des appels d'offres. Sur téléphone, le menu ouvert par « Menu » montre les mêmes blocs.
- CA4 Une entreprise qui n'a que le CRM garde dans son profil l'identité, le logo, les taux et « Ma liste de prix » ; les tiroirs du mémoire (moyens humains, matériel, références, certifications) sont cachés.

**US-7.2 Les clients**
- CA1 Liste (`/crm/clients`) : filtres Tous · Entreprises · Acheteurs publics · Particuliers · Avec contrat, recherche sur le nom, la ville, le contact et le SIRET ; colonnes nom et type, ville, téléphone, devis en cours, contrats actifs, signé HT (devis acceptés et contrats actifs sur un an).
- CA2 « Nouveau client » : le SIRET ou le nom de l'entreprise cherché dans l'annuaire des entreprises remplit la raison sociale, l'adresse et le SIRET ; annuaire injoignable : « L'annuaire ne répond pas : saisissez les informations. » ; un particulier se saisit librement.
- CA3 « Importer mes clients » : un fichier Excel (modèle téléchargeable) ou CSV (séparé par « ; » ou « , », en UTF-8 ou Windows-1252) ; un SIRET déjà présent, ou deux lignes au même nom dans la même ville, ne créent qu'un client ; le compte rendu dit ce qui est ajouté, déjà là, ou refusé et pourquoi.
- CA4 Fiche : coordonnées (« Modifier »), contacts (nom, fonction, e-mail, téléphone), adresses d'intervention, notes datées, et un historique unique du plus récent au plus ancien (devis, contrats, dossiers d'appels d'offres, notes) dont chaque ligne mène à son écran ; « Nouveau devis » et « Nouveau contrat » préremplis avec ce client.
- CA5 « Archiver ce client » : il quitte la liste ; ses devis et contrats restent consultables ; on ne lui fait plus de nouveau devis (« Ce client est archivé. »).

**US-7.3 Les devis et leur marge**
- CA1 Un devis du CRM et un devis de consultation forment un seul registre (même numérotation D-AAAA-NNNN ou celle de l'entreprise, même Word et PDF). Un devis de consultation est dans la liste (« Consultation », lien vers son dossier) et se modifie dans son dossier.
- CA2 Nouveau devis : client (prérempli par la fiche), adresse d'intervention, objet, lignes saisies ou reprises de « Ma liste de prix » (le coût suit la prestation), une ligne en heures propose le taux horaire du profil comme prix, « Afficher seulement le prix global », validité, TVA, numéro ; « Enregistrer et préparer le document », puis « Télécharger le PDF » ou « le Word ».
- CA3 Étapes : « Marquer comme envoyé » (document prêt), « Accepté », « Perdu » avec sa raison (prix, délai, un concurrent, sans suite, autre), « Remettre en brouillon ». Un devis envoyé depuis plus de 7 jours est « À relancer » ; sa validité dans les 7 jours, « Expire bientôt » ; passée, « Expiré ».
- CA4 Marge : un coût de revient par ligne (le coût de la prestation de « Ma liste de prix », sinon saisi) ; une ligne en heures laissée vide prend le coût horaire chargé du profil (« Coût horaire chargé (salaire + charges) », aide « Sert à calculer la marge de vos devis. Il n'apparaît jamais sur un document. »). La marge s'affiche à côté du total seulement quand toutes les lignes ont leur coût, sinon « coûts à compléter » ; jamais sur le document ; aucune marge pour un devis à fichier de prix.
- CA5 Liste (`/crm/devis`) : en attente (nombre et HT), acceptés cette année (HT), taux de réussite sur 12 mois (acceptés ÷ (acceptés + perdus)), marge moyenne des devis acceptés qui ont leurs coûts ; filtres par étape ; colonnes numéro, client et objet, date, valable jusqu'au, montant HT, marge, étape et ses alertes.

**US-7.4 Les contrats d'entretien**
- CA1 Un contrat (C-AAAA-NNNN au départ, préfixe et premier numéro réglables : US-7.21 ; modifiable) : client, adresse d'intervention, prestation, fréquence (n passages par semaine, mois ou an, et une précision), prix par an HT, facturation (mensuelle, trimestrielle, annuelle), début, échéance, reconduction tacite et préavis en jours, état (actif, en pause, arrêté), remarques.
- CA2 Pilao calcule l'échéance en cours (un contrat reconduit avance d'un an tant qu'elle est passée ; un 29 février devient le 28) et la date limite de résiliation (échéance − préavis), dite en clair sur la fiche : « Pour arrêter (ou renégocier), la résiliation doit partir au plus tard le … ».
- CA3 Liste (`/crm/contrats`) : contrats actifs, chiffre d'affaires récurrent par an, à renouveler (échéance dans les 90 jours) ; filtres Actifs · En pause · Arrêtés · Tous ; alertes « Préavis proche » (date limite dans les 30 jours) et « Échéance proche ».
- CA4 « Créer le contrat » sur un devis accepté : client, adresse, objet et montant repris, reconduction tacite ; un second clic ouvre le même contrat.

**US-7.5 Le tableau de bord du CRM et le lien avec les appels d'offres**
- CA1 `/crm` : quatre chiffres (devis en attente, signé ce mois, contrats actifs par an, taux de réussite), puis « À traiter » : préavis dans les 30 jours, devis à relancer (le plus ancien d'abord), devis qui expirent, marchés gagnés sans contrat ; chaque ligne mène à l'écran où agir. Rien à traiter : « Rien à traiter aujourd'hui ».
- CA2 CRM vide (ni client, ni devis, ni contrat) : trois premiers pas, « Ajouter un client », « Importer mes clients », « Faire un devis ».
- CA3 Avec les deux modules, un dossier gagné propose « Créer le contrat dans le CRM » dans sa carte « Prochaine étape » : l'acheteur devenu client (« Acheteur public », ou « Entreprise » pour une consultation), l'objet, le montant déposé, le lieu d'exécution comme adresse d'intervention, sans reconduction tacite ; un second clic ouvre le même contrat.
- CA4 L'acheteur d'un dossier gagné ou d'une consultation chiffrée est retrouvé (même SIRET, sinon même nom) ou créé comme client, et le dossier rejoint son historique. Rien ne passe d'une entreprise à l'autre.

**US-7.6 L'équipe et le lien de l'agent**
En tant que responsable, j'enregistre mes agents et les produits qu'ils utilisent, et je donne à chaque agent un lien qui ouvre sa page sur son téléphone.
- CA1 `/crm/equipe`, onglet « Agents » : nom, qualification, téléphone, coût horaire (vide : « coût chargé », celui du profil), lien « Actif » ou « Aucun » ; « Ajouter un agent », « Modifier », « Archiver » (confirmation : son lien est coupé et ses passages à venir n'ont plus d'agent).
- CA2 « Lien » : « Créer le lien » le montre une seule fois avec « Copier », « Envoyer par SMS », « Envoyer par WhatsApp » ; « Nouveau lien » (confirmation) rend l'ancien inutilisable ; « Couper le lien ».
- CA3 Les produits sont dans Stock depuis le lot 4 (US-7.15) ; l'ancienne adresse `?onglet=produits` mène à `/crm/stock`.
- CA4 500 agents et 500 produits au plus ; un agent ou un produit d'une autre entreprise n'existe pas (404).

**US-7.7 Le rythme d'un contrat et ses passages**
- CA1 Fiche contrat, carte « Passages » : le rythme en une ligne (« Lun. et jeu. à 07:00, 2 h », « Toutes les 2 semaines : … »), les heures par mois, les jours fériés, les agents de chaque plage (« sans agent » en orange) ; les 10 prochains passages.
- CA2 « Modifier le rythme » : plages (jour, heure, durée de 15 min à 24 h, agents en cases à cocher), 14 au plus ; « Toutes les … semaines » (1 à 52) ; jours fériés « Pas de passage » ou « Passage maintenu » ; « Enregistrer » recrée les passages des 8 semaines à venir, sauf ceux déplacés à la main, pointés, annotés ou avec des produits.
- CA3 Les passages sont créés chaque nuit 8 semaines à l'avance pour les contrats actifs, jamais après la fin d'un contrat sans reconduction tacite ; un contrat en pause ou arrêté n'en reçoit plus (« Le contrat n'est pas actif… »).
- CA4 « Ajouter un passage » : jour, heure, durée, agents, consigne pour les agents.
- CA5 Carte « Suivi » : heures prévues par mois, pointées ce mois-ci et sur la période (365 jours au plus jusqu'à hier), prix de la période, coût réel, marge réelle « pour vous seulement », marge prévue au devis, heures du chiffrage d'un marché gagné ; un coût manquant : « Coûts à compléter » avec les liens vers Équipe et le Profil ; sans heure pointée sur la période, la marge réelle affiche « — » ; la carte se recharge après un changement de rythme ou un passage ajouté.

**US-7.8 Le planning et les chantiers**
- CA1 `/crm/planning`, « Aujourd'hui » : passages, faits, en cours, en retard (plus de 15 min sans arrivée, heure de Paris), la liste du jour avec l'état de chaque passage.
- CA2 « Semaine » (`?vue=semaine&semaine=AAAA-MM-JJ`) : grille agents × 7 jours sur ordinateur avec une ligne « Sans agent », liste par jour sur téléphone ; « Semaine précédente », « Cette semaine », « Semaine suivante » ; filtre par agent.
- CA3 Un passage (`?passage=…`) s'ouvre dans un panneau : « Modifier le passage » (jour, heure, durée, agents, consigne), « Marquer comme fait », « Annuler ce passage », « Rétablir » ; les pointages de chaque agent en heure de Paris avec « Corriger » (« corrigé » affiché ensuite) ; la note de l'agent ; les produits utilisés (ajout, retrait).
- CA4 `/crm/chantiers` : filtres Tous, À venir, En cours, Terminés, Annulés ; client, objet, prochaine date, heures pointées, état ; « Nouveau chantier » (client, adresse, objet, notes) ; « Planifier le chantier » sur un devis accepté.
- CA5 Fiche chantier : dates (« Ajouter une date »), chiffres (heures vendues au devis, pointées, coût réel, marge réelle), « Terminer le chantier » (dates pointées faites, les autres annulées), « Annuler le chantier », lien vers le devis d'origine.
- CA6 Tableau de bord : carte « Aujourd'hui » (n passages, dont n faits) ; « À traiter » : « Passage non pointé » (7 derniers jours) et « Passage sans agent » (7 prochains jours), chacun mène au panneau du passage.

**US-7.9 La page de l'agent**
En tant qu'agent, j'ouvre le lien reçu par SMS et je vois mes passages, je pointe mon arrivée et mon départ, sans application ni mot de passe.
- CA1 « Bonjour {prénom} » ; un bloc par jour (« Aujourd'hui · jeudi 17 décembre », « Demain · … »), aujourd'hui et les 6 jours suivants ; une carte par passage : heures, client, objet, adresse avec « Itinéraire », collègues, consigne du bureau.
- CA2 « J'arrive » le jour du passage, puis « Je pars » ; « Arrivé à 07:02 · Parti à 09:01 » ; un double appui garde la première heure ; tous les agents partis, le passage est fait.
- CA3 Après l'arrivée (le jour même ou le lendemain) : « Ajouter une note » et « Produits utilisés » (produit, quantité, « Retirer » pour ses propres lignes) ; jamais un matériel, qui part et revient (lot 4).
- CA4 Sans réseau, l'appui est gardé sur le téléphone avec son heure (« en attente d'envoi ») et envoyé au retour du réseau ; l'heure de l'appui est gardée si elle tombe le jour du passage, n'est pas dans le futur et date de moins de 24 h.
- CA5 Jamais un prix, un coût, une marge, ni les coordonnées du client ; page jamais indexée ; aucun cookie. Un lien coupé, d'un agent archivé ou d'une entreprise suspendue ou sans CRM : « Ce lien ne fonctionne plus. Demandez un nouveau lien à votre responsable. », rien d'autre.

**US-7.10 Facturer**
En tant que gérant, je facture un contrat, un devis accepté, un chantier ou une prestation libre, sans ressaisir.
- CA1 Chaque nuit, un brouillon pour chaque période de contrat due (31 jours au plus en arrière), jamais émis ni envoyé seul ; « Facturer une période » sur la fiche du contrat ; un brouillon supprimé n'est pas recréé.
- CA2 Devis accepté : « Facturer » → « Acompte » (pourcentage ou montant), « Situation » (avancement global en %), « Solde » ; aperçu du montant ; « Convenu · Déjà facturé · Reste à facturer » toujours visible ; jamais plus que le reste.
- CA3 Chantier : « Au temps passé » (heures pointées, taux, produits, dates modifiables) ; une ligne sans prix est en jaune, sans bloquer.
- CA4 « Nouvelle facture » : lignes (désignation, unité, quantité, prix HT, TVA, « Reprendre de ma liste de prix »), totaux par taux en direct, période, note, n° d'engagement et code service, autoliquidation.

**US-7.11 Émettre et envoyer**
En tant que gérant, j'émets une facture conforme et je l'envoie en un clic.
- CA1 « À compléter avant d'émettre » liste les mentions qui manquent (avec le lien pour les remplir) ; tant qu'il en manque, l'émission est refusée.
- CA2 « Émettre la facture » (« Une fois émise, la facture ne se modifie plus. ») donne le numéro suivant (F-AAAA-NNNN) ; le PDF Factur-X et le Word se préparent (« Le fichier se prépare… »), « Refaire le fichier » en cas d'erreur.
- CA3 « Envoyer par e-mail » : destinataire, objet et message proposés et modifiables, « Le PDF est joint. Vous recevez une copie. » ; rien ne part sans ce clic. « Marquer comme envoyée » ; acheteur public : « Déposer sur Chorus Pro ».
- CA4 Une facture émise ne se modifie ni ne se supprime ; « Annuler par un avoir » (AV-AAAA-NNNN) puis « Copier en brouillon » ; l'avoir est refusé tant qu'un paiement existe.

**US-7.12 Encaisser et relancer**
En tant que gérant, je sais ce qu'on me doit, j'enregistre les paiements et je relance les retards.
- CA1 Liste : « À facturer » HT, « À encaisser » TTC, « En retard » TTC et nombre, « Encaissé ce mois-ci » ; filtres Brouillons, À encaisser, En retard, Payées, Toutes ; recherche ; « Exporter » et « Export comptable » (Excel, ventes CSV, encaissements CSV).
- CA2 « Enregistrer un paiement » (date, montant prérempli du reste, moyen, note) ; la facture passe « Payée en partie » puis « Payée » ; un paiement se supprime.
- CA3 Après l'échéance, « En retard » en rouge ; relance proposée à +7 puis +21 jours dans « À traiter » ; « Relancer » ouvre l'e-mail prérempli (niveau 1 ou 2) ; historique des relances.
- CA4 Tableau de bord : À facturer, À encaisser dont en retard, Encaissé ce mois, CA de l'année et l'écart avec l'an dernier à la même date ; « Facture prête », « Facture en retard », « À facturer » (chantier terminé) dans « À traiter ».

**US-7.13 Statistiques**
En tant que gérant, je vois ce que je facture, ce que cela me coûte et ce qui me rapporte.
- CA1 Choix de l'année ; « CA facturé » (factures émises, avoirs déduits), « Coût réel », « Marge réelle », « Encaissé ».
- CA2 « CA par mois » en barres empilées (contrats, devis et chantiers, factures libres), avec les chiffres en tableau ; « D'où vient l'argent » et les 10 premiers clients.
- CA3 « Rentabilité » par contrat et chantier, triable, chaque ligne mène à sa fiche ; un coût manquant s'affiche « À compléter », jamais deviné.
- CA4 Heures par agent, devis (réussite, délai, gagnés, perdus, marge moyenne pondérée), contrats (récurrent, passages faits / prévus) ; « Tout exporter vers Excel ».

**US-7.14 Heures pour la paie**
En tant que gérant, je donne chaque mois les heures de mes agents à mon gestionnaire de paie.
- CA1 Équipe → « Heures » : choix du mois ; Agent · Heures · dont nuit · dont dimanche · dont fériés · Jours · Coût · À corriger.
- CA2 Nuit de 21 h à 6 h, dimanche et jours fériés lus à l'heure de Paris, même pour un pointage à cheval sur minuit ; « Pilao ne calcule ni salaire ni majoration. »
- CA3 Un clic sur un agent montre ses passages (corrigé marqué, « à corriger » en jaune avec le lien vers le passage).
- CA4 « Exporter pour la paie » : un Excel (totaux et détail).

**US-7.15 Le stock du dépôt**
En tant que responsable, je sais ce qu'il y a au dépôt et ce qu'il faut commander.
- CA1 `/crm/stock` : « Articles », « À commander », « À compter » ; recherche ; filtres Tout, À commander, Matériel, Archivés ; colonnes nom et rangement, au dépôt, seuil, besoin sur 7 jours, en commande, état.
- CA2 « Nouvel article » : nom, unité, sorte (produit ou matériel), fournisseur et référence, rangement, au dépôt, seuil et quantité habituelle à commander (produits seulement), coût et prix de vente. Le matériel n'est jamais décompté.
- CA3 « À commander » quand au dépôt − besoin des 7 jours + en commande passe sous le seuil (sous zéro sans seuil) ; sous zéro, l'article est « À compter », jamais bloquant.
- CA4 « Compter » (l'écart devient un mouvement « Inventaire »), « Faire l'inventaire » (seules les cases remplies comptent), « Corriger » avec un motif, « Mouvements » (les 50 derniers, puis « Voir plus »), « Archiver ».

**US-7.16 Commander aux fournisseurs**
En tant que responsable, je commande ce qu'il faut sans ressaisir et je suis la livraison.
- CA1 Commandes → « Fournisseurs » : nom, contact, e-mail, téléphone, délai de livraison, note ; archiver.
- CA2 « Préparer les commandes » : un brouillon par fournisseur avec les articles à commander et la quantité proposée ; un brouillon ouvert est complété, rien n'est commandé deux fois ; les articles sans fournisseur sont nommés à part.
- CA3 « Passer la commande » donne BC-AAAA-NNNN et prépare le bon de commande (Word, PDF) ; « Envoyer par e-mail » (destinataire, objet et message modifiables, PDF joint) ne part que sur ce clic ; « Commandée autrement » note la façon.
- CA4 « Réception » ligne par ligne ou « Tout reçu » : jamais plus que le reste (« Il reste N à recevoir sur cette ligne. ») ; Livrée en partie puis Livrée ; un prix différent propose de mettre à jour le coût de l'article ; « Clore », « Annuler » (rien de reçu), « En retard » après la date souhaitée.
- CA5 Une commande livrée sur un chantier ne touche pas le stock et compte dans la marge du chantier (« dont achats »), listée sur sa fiche.

**US-7.17 À emporter**
En tant que responsable, je n'ai aucune liste à préparer : chaque agent sait ce qu'il charge.
- CA1 Fiche contrat et chantier, carte « À emporter » : article, quantité, rythme (à chaque passage, au 1er passage de la semaine, au 1er passage du mois), 50 lignes au plus, « Reprendre la liste d'un autre contrat ».
- CA2 Panneau d'un passage : ses lignes et leur source (liste type, ajoutée, manque signalé), « chargé », « Rapporté au dépôt », « Ajouter une ligne ».
- CA3 `/crm/a-emporter` : 7 jours avec le nombre de lignes à charger, « Toute l'équipe » ou un agent ; une carte par agent (passages, « 4 sur 9 chargés ») ; Matériel puis Produits dans l'ordre des rangements, « 2 pour Les Pins, 1 pour Mairie » ; cocher sort un produit du dépôt, décocher le rend ; « Imprimer ».
- CA4 Téléphone de l'agent : « À emporter » d'aujourd'hui et de demain, une case par article ; sans réseau : « Pas de réseau : cochez à nouveau dans un instant. » ; jamais un prix, un fournisseur ni une commande.

**US-7.18 Il manque…**
En tant qu'agent, je signale ce qui manque chez le client pour que ce soit apporté au passage suivant.
- CA1 Après « J'arrive » (le jour même ou le lendemain) : « Il manque… » (article, quantité 1 par défaut, note) ; « Signalé : Savon 5 l × 2 » sous le passage, « Retirer » tant que ce n'est pas chargé ; 20 au plus par passage.
- CA2 Le manque va au premier passage prévu après celui où il est signalé (jamais ce passage-là : l'agent y est encore) de ce contrat ou chantier ; chargé, il est soldé ; un passage annulé le passe au suivant.
- CA3 Sans passage prévu : « Manque » dans « À traiter » du tableau de bord, avec « N articles à commander », « N articles à compter » et chaque commande en retard.

**US-7.19 Retrouver une fiche** (ADR-066)
En tant qu'utilisateur du CRM, je retrouve un devis, un contrat ou un chantier par un nom, un mot ou une date.
- CA1 « Rechercher » en haut du tableau de bord du CRM : clients, contrats, chantiers, devis, factures, commandes, dossiers, agents et articles ; 5 par sorte, puis « Voir les devis »… ; sans accent ni majuscule, les mots dans n'importe quel ordre.
- CA2 Un champ « Rechercher » sur chaque liste, et des dates sur les devis, chantiers, commandes et factures ; « Effacer la recherche ».
- CA3 Le filtre, les mots et les dates sont dans l'adresse : recharger, revenir en arrière ou partager le lien garde la liste.
- CA4 Un compte sans « Voit les prix » ne trouve ni devis, ni facture, ni commande.

**US-7.20 Importer un devis fait avant Pilao** (ADR-080)
En tant que chef d'entreprise, je dépose un ancien devis (Excel, PDF, Word ou photo) et je le retrouve dans « Devis », avec son client dans « Clients », sans rien retaper.
- CA1 « Importer un devis » dans la liste des devis et dans « Nouveau devis ». On glisse un fichier, on le choisit, ou, sur un téléphone, « Prendre une photo » puis « Prendre la page suivante ». Des photos déposées ensemble (6 au plus) sont les pages d'un même devis ; plusieurs Excel, PDF ou Word sont des devis différents. Le prix en crédits est sur le bouton « Lire le devis ».
- CA2 La lecture se fait en arrière-plan : on peut partir, le devis attend dans « À relire », et la liste des devis le rappelle. Une lecture qui échoue rend le crédit : « Relancer la lecture » ou « Saisir à la main ».
- CA3 La relecture montre le fichier déposé à côté du formulaire (ses pages, ou le texte d'un Excel et d'un Word). En jaune : ce qui n'a pas été lu, ce qui n'est pas écrit dans le fichier, ce qui ne tombe pas juste (quantité × prix, somme des lignes, total écrit). « Total juste : 400,00 € HT » quand tout tombe juste. Un devis lu sur une photo le dit en haut.
- CA4 Le client : « Déjà dans mes clients » quand le SIRET, sinon le nom, sinon l'e-mail est connu ; sa fiche n'est complétée que dans ses cases vides. Sinon « Nouveau client », avec ce qui a été lu, modifiable.
- CA5 Le devis garde son numéro et sa date d'origine ; sans numéro, Pilao donne le sien. Un numéro déjà pris est dit à la relecture et refusé à l'enregistrement. Une date à venir est refusée. Le numéro proposé ensuite suit le devis le plus récent par sa date, jamais un ancien devis importé après coup.
- CA6 Une remise s'écrit en ligne à prix négatif ; elle ne dépasse jamais le montant du devis, n'est pas une option et ne va pas dans « Ma liste de prix ». Vrai aussi pour un devis fait dans Pilao.
- CA7 « Où en est ce devis ? » : brouillon, envoyé, accepté ou perdu. Un ancien devis accepté compte au jour de sa date, pas dans le mois de l'import. Pilao fait son Word et son PDF comme pour tout devis ; « voir le fichier d'origine » reste sur sa page.
- CA8 « Ne pas importer » efface le fichier. Un import jamais enregistré est effacé avec son fichier au bout de 30 jours. Supprimer le devis supprime son fichier d'origine.
- CA9 Réservé au module CRM et aux comptes qui voient les prix.

**US-7.21 Mes devis et factures à mon image** (ADR-090)
En tant que chef d'entreprise, je choisis à quoi ressemblent mes devis et factures, et comment ils sont numérotés.
- CA1 « Réglages » dans le menu du CRM, et onglet « Devis et factures » du Profil ; réservé aux comptes qui voient les prix.
- CA2 Trois modèles à voir avant de choisir : Classique, Moderne, Épuré. « Voir un devis avec vos données » et « Voir une facture » montrent la première page, sans rien enregistrer. Lignes numérotées et sous-totaux au choix.
- CA3 Pour les devis, factures, avoirs, bons de commande et contrats : un préfixe et « Commencer à » (le premier numéro) ; le prochain numéro s'affiche pendant la saisie. L'écriture (année sur quatre ou deux chiffres, ou sans année, nombre de chiffres) est la même pour tous.
- CA4 Les factures ne reviennent jamais en arrière : un premier numéro déjà dépassé est refusé, avec le dernier numéro émis.
- CA5 « Un nouveau devis commence avec » : validité, TVA, acompte à la commande, conditions de règlement, moyens de paiement. Tout reste modifiable sur chaque devis.
- CA6 L'acompte s'écrit sur le devis (« Acompte 30 % ») et il est proposé quand on facture ce devis.
- CA7 Changer de modèle refait les devis en brouillon ; un devis envoyé, une facture émise et une commande passée ne changent pas.

**US-7.22 Mes e-mails partent de mon adresse** (ADR-091)
En tant que chef d'entreprise, je veux que mes clients reçoivent mes devis et factures de mon adresse, pas de celle de Pilao.
- CA1 « Envoi des e-mails », dans les Réglages : de quelle adresse partent les documents. « Relier ma boîte e-mail » demande l'adresse ; Pilao trouve le serveur (OVHcloud, IONOS, Gandi, Infomaniak, Google, Microsoft, Orange…) et dit quel mot de passe donner. Sinon, le serveur se saisit à la main.
- CA2 Un e-mail d'essai arrive d'abord à la personne qui règle ; refusé, rien n'est gardé et la raison est dite.
- CA3 Devis, factures, relances et bons de commande partent ensuite de cette adresse, au nom choisi, avec une copie dans cette boîte. La fenêtre d'envoi montre « De : … ».
- CA4 La boîte refuse un envoi (mot de passe changé…) : rien ne part, la raison est dite sur place et dans les Réglages, jusqu'à ce qu'un envoi réussisse.
- CA5 « Repasser par l'adresse de Pilao » efface le mot de passe. Administrateurs de l'entreprise seulement ; les autres voient l'adresse.

**US-7.23 Mon client accepte le devis de son téléphone** (ADR-093)
En tant que chef d'entreprise, je veux que mon client accepte et signe mon devis sans l'imprimer, et le savoir aussitôt.
- CA1 L'e-mail du devis contient un lien (à la place de `[lien du devis]` ; effacé, aucun lien ne part). « Envoyer par SMS ou WhatsApp » donne le même lien ; un brouillon devient « Envoyé ».
- CA2 Le client ouvre le devis sans compte ni application : l'entreprise et ses coordonnées, le montant, l'acompte, la validité, chaque page du devis, « Télécharger le PDF ».
- CA3 « Accepter et signer » : son nom (sa fonction si c'est une société), sa signature au doigt ou à la souris, la case « Bon pour accord » qui dit le numéro et le montant. Sans l'un des trois, rien n'est accepté.
- CA4 « Refuser » (la raison, un mot) et « Poser une question » (où lui répondre).
- CA5 Le devis passe à « Accepté » (ou « Perdu », avec la raison), l'entreprise reçoit un e-mail, « À traiter » le montre. Une question y reste jusqu'à « J'ai répondu ».
- CA6 La copie signée (le devis, la signature dans le cadre du client, la page « Accord du client ») part au client et à l'entreprise ; elle s'ouvre depuis le devis et se télécharge depuis le lien.
- CA7 Un devis modifié, remis en brouillon, perdu ou qui n'est plus valable ne s'accepte plus avec l'ancien lien : la page le dit au client, la page du devis dit à l'entreprise de le renvoyer.
- CA8 Un devis signé ne se modifie plus : on le remet en brouillon (le client signera de nouveau, l'ancienne copie est gardée) ou on le copie.
- CA9 Sans « Voit les prix », ni lien, ni réponse, ni copie signée.

**US-7.24 Je reçois des demandes de clients, avec mon devis déjà préparé** (ADR-095, module « Demandes de clients »)
En tant que chef d'entreprise, je veux recevoir les demandes de mon métier près de chez moi, et n'avoir qu'à relire mon devis.
- CA1 Une demande qui me convient (métier du profil, distance) m'arrive par e-mail et dans « À traiter ». « Demandes », dans le CRM, liste celles à répondre et les autres.
- CA2 La demande : métier, ville, surface, travaux et leur rythme, horaires, photos ; « Pourquoi vous ». Ni téléphone, ni e-mail, ni adresse du client.
- CA3 Le devis est déjà là : sous chaque prix, d'où il vient (ma cadence et mon taux horaire, ma liste de prix, un ancien devis). Un prix que Pilao n'a pas reste vide, en jaune.
- CA4 Je change ce que je veux, je dis quand je peux commencer (obligatoire), j'ajoute un mot, puis « Valider et envoyer » : le devis prend mon numéro, mon modèle, et entre dans mes devis. Rien ne part sans moi.
- CA5 J'ai trois jours. « Ne pas répondre » (la raison si je veux) ou le silence donne ma place à une autre entreprise.
- CA6 Le client accepte : ses coordonnées s'affichent et entrent dans mon annuaire. Il en choisit une autre : je vois ma place sur chaque critère, jamais le nom ni le prix des autres.
- CA7 Je règle la distance (1 à 300 km) et je peux me mettre en pause. Sans « Voit les prix », la page est fermée.

**US-7.25 J'écris mon besoin et je compare les devis** (ADR-095, page publique `/demande`)
En tant que client (entreprise, administration, plus tard particulier), je veux des devis comparables sans chercher ni appeler.
- CA1 J'écris comme je parle (6 000 caractères au plus), j'ajoute cinq photos ou fichiers au plus. Pilao montre ce qu'il a compris ; une case vide en jaune quand il manque quelque chose. Une surface que je n'ai pas écrite n'est jamais inventée. Si la lecture échoue, je remplis les cases.
- CA2 Je touche dans l'ordre ce qui compte : prix, travaux similaires, date, distance, attestations (trois au plus).
- CA3 Un code à six chiffres reçu par e-mail (20 minutes) : sans lui, rien ne part.
- CA4 Un e-mail à chaque devis. Ma page les classe selon mes choix, avec la raison ; je change mes choix, le classement se refait. Un travail régulier se compare sur douze mois, avec son prix par mois.
- CA5 J'ouvre un devis pour l'accepter et le signer, le refuser ou poser une question (US-7.23). En accepter un termine la demande.
- CA6 « Arrêter ma demande » et « Effacer ma demande », à tout moment. Sans choix, elle se ferme après 30 jours.

**US-7.26 J'agis depuis mes listes** (ADR-103)
En tant que chef d'entreprise, je fais ce qu'il y a à faire sur un devis, une facture ou un contrat sans ouvrir sa fiche.
- CA1 Un menu « ⋯ » au bout de chaque ligne : devis, factures, clients, contrats, chantiers, commandes, fournisseurs, stock, équipe. Il ne propose que ce que l'état permet. Le même menu est sur la fiche d'un client, d'un contrat et d'un chantier.
- CA2 Devis : voir le PDF, envoyer ou renvoyer, marquer comme envoyé, accepté, perdu (avec la raison), créer ou voir le contrat, planifier le chantier, copier, remettre en brouillon, supprimer un brouillon. Facture : voir, relire et émettre un brouillon, envoyer, relancer, enregistrer un paiement, copier, annuler par un avoir.
- CA3 Contrat : modifier, mettre en pause, reprendre, arrêter, supprimer s'il n'a jamais servi. Chantier : modifier, terminer, annuler, rouvrir (ses dates à venir reviennent), supprimer s'il n'a jamais servi. Sinon Pilao dit pourquoi, et rien n'est effacé.
- CA4 Ce qui se rattrape se fait tout de suite, avec « Annuler » pendant 12 secondes. Ce qui efface, engage ou part chez le client demande confirmation dans une fenêtre de Pilao, jamais celle du navigateur.
- CA5 Les listes s'ouvrent sur « En cours » (« Actifs » pour les contrats). Une recherche sans résultat propose « Chercher partout ».
- CA6 Un client ou un article archivé se remet d'un clic sur sa ligne.
- CA7 Sans « Voit les prix », ni menu de contrat, ni devis, ni facture, ni commande.

**US-7.27 Je travaille depuis mon téléphone** (ADR-104)
En tant que chef d'entreprise sur un chantier, je retrouve un devis, une facture ou une annonce sans défiler longtemps.
- CA1 La première ligne d'une liste se voit sans défiler. Chaque ligne dit le nom, l'état, le client, puis les chiffres avec leur nom.
- CA2 Le bouton « Assistant » est dans la barre du haut, à côté de « Menu ». Sur un ordinateur, il est dans la marge. Il ne couvre jamais un bouton de la page.
- CA3 « Dates » ouvre les dates d'une liste ; « Filtres » ouvre les filtres des annonces et dit combien sont actifs. La recherche des annonces est toujours visible.
- CA4 Une annonce montre un bouton principal ; voir l'avis, « Qui a gagné avant ? » et télécharger le DCE sont dans « ⋯ ».
- CA5 Aucune page ne dépasse de l'écran, et les lignes d'une facture se lisent sans faire glisser le tableau.

**US-6.27 Les demandes de clients, côté administration** (ADR-095, `/admin/demandes`)
- CA1 : deux interrupteurs, éteints au départ : « Ouverte à tout le monde » et « Ouverte aussi aux particuliers » ; une adresse d'essai à copier, qui marche même fermée.
- CA2 : la liste des demandes envoyées (métier, ville, date, état, entreprises et leur réponse), sans le nom ni les coordonnées du client ; « Arrêter » une demande, noté dans le journal.

**US-6.28 Le programme pour Windows** (ADR-105, carte « Programme pour Windows » de `/admin/dce`)
En tant qu'exploitant, je veux seulement taper le code des sites à captcha, et que le reste se fasse seul.
- CA1 : la carte donne le programme à télécharger et la clé : créée d'un clic, montrée une seule fois avec « Copier la clé », remplacée ou fermée après une question ; la date de création et de dernière utilisation.
- CA2 : le programme montre les annonces à prendre à la main, dans l'ordre de la page, par métier et par site. « Commencer » ouvre la première, va seul jusqu'au code (AWS, e-marchespublics) et met le curseur dans la case. Il ne lit ni ne tape jamais le code.
- CA3 : dès que le code est validé, il télécharge tous les fichiers, les range dans `Documents\Pilao DCE`, les envoie à Pilao, donne le DCE aux entreprises et ouvre l'annonce suivante, deux minutes plus tard sur le même site ; une notification de Windows prévient quand c'est à la personne. « Attendre » arrête la suite. Un code refusé se retape.
- CA4 : un marché en lots : tous les lots sont cochés et validés seuls. Ce que la page nomme est comparé à ce qui est arrivé (ZIP ouverts) : un fichier qui ne vient pas, un RC ou un CCTP absent est nommé, et « Garder en brouillon » passe devant « C'est complet ».
- CA5 : sur un site inconnu, ou qui refuse les programmes, il ne clique sur rien : tout ce que la personne télécharge est gardé et envoyé de la même façon. « Plus tard », « Mettre de côté » et « Arrêter » restent possibles à tout moment.
- CA6 : une coupure d'Internet ou une fermeture ne perd rien : l'envoi reprend seul. Un fichier refusé par l'antivirus est dit, et le DCE n'est pas donné.
- CA7 : la clé fermée, remplacée ou celle d'un administrateur désactivé ne marche plus aussitôt ; elle n'ouvre rien d'autre que la liste et le dépôt des DCE. Création et fermeture sont au journal.
- CA8 : « Pris » garde tout ce qui a été pris sur ce PC : date, nombre de documents et leur liste, ce qui n'a pas été vu, envoyé ou non. Un bouton par grand site (AWS, PLACE…), les petits ensemble.
- CA9 : un site qui ferme la porte n'est plus ouvert, même après un redémarrage, avant « Le site a donné son accord ».

---

## Module 8 — Assistant (ADR-069 à ADR-087)

L'assistant répond à une demande écrite ou dite en français, dans une fenêtre ouverte depuis toutes les pages.

**US-8.1 Demander une fiche ou un chiffre**
En tant qu'utilisateur, je demande « je veux voir le devis Dupont » et la bonne fiche s'ouvre.
- CA1 Une seule fiche correspond : elle s'ouvre. Plusieurs : l'assistant en donne la liste et demande laquelle, rien ne s'ouvre. Aucune : il propose les noms proches, sans choisir.
- CA2 Les montants, les dates et les totaux viennent de Pilao, déjà écrits en français. Un montant ou un pourcentage que Pilao n'a pas donné n'est jamais affiché.
- CA3 « ce chantier », « ce devis » : la fiche de l'écran ouvert.
- CA4 Un compte sans « Voit les prix » n'obtient aucun prix, ni devis, ni facture, ni commande, quelle que soit la question.
- CA5 L'IA est indisponible ou le budget du mois est atteint : c'est dit ; ce que Pilao a déjà trouvé reste affiché.
- CA6 (ADR-092) « Ouvre le devis », « montre la facture », « ouvre la commande » : le **PDF** s'ouvre. « Je veux le modifier », « on va le mettre à jour », « la page du devis » : sa page s'ouvre. Sans PDF (facture en brouillon, PDF en préparation), la page s'ouvre et l'assistant dit pourquoi.
- CA7 Devant le PDF, « ce devis » est le devis affiché, et « Page du devis » mène à sa page en un clic.

**US-8.1 bis Interroger un dossier d'appel d'offres** (ADR-075)
En tant qu'utilisateur, je demande dans mon dossier « qu'est-ce qu'il y a dans l'analyse ? », « quelle est la date limite ? », « que dit le CCTP sur les vitres ? », et j'ai la réponse.
- CA1 « Ce dossier », ou une question sans nom depuis la page d'un dossier : c'est celui de l'écran.
- CA2 L'assistant lit l'analyse, les critères, les pièces à fournir, les points de vigilance, les commentaires, le mémoire et ses chapitres, les manques et le chiffrage (avec « Voit les prix »).
- CA3 Ce que l'analyse ne dit pas est cherché dans les pièces du DCE ; la réponse cite la pièce et la page. Rien trouvé : c'est dit.
- CA4 « Mets un commentaire sur les pénalités : pas de problème » : le commentaire est écrit sur ce point, gratuitement, et se voit aussitôt à l'écran. « Valide-le » : l'IA relit le point (1 crédit). « Garde ma version », « Efface-le » aussi (ADR-077).
- CA4 bis « Relance l'analyse » : elle repart avec tous les commentaires ; à la fin, la conversation dit ce qui a changé, et la page a la carte « Ce qui a changé depuis l'analyse précédente » (ADR-077).
- CA5 Il connaît aussi les annonces de la veille, les échéances, les documents du coffre-fort et le profil. Sur la page d'un dossier, ses quatre idées parlent de ce dossier.

**US-8.2 Faire préparer un devis ou une facture**
- CA1 Devis : un client qui existe, des prestations et leurs quantités ; les prix viennent de « Ma liste de prix ». Un prix dicté est accepté et signalé « prix dicté : à vérifier ». Un prix que la personne n'a pas écrit est redemandé.
- CA2 Il manque quelque chose (client, quantité, unité, prix) : tout est demandé d'un coup et **rien n'est créé**.
- CA3 Facture : d'un chantier (heures pointées et produits, ou son devis : l'assistant demande), d'un devis accepté (acompte, situation, solde), d'un contrat (la période du jour). Un brouillon existe déjà : il s'ouvre.
- CA4 La page du devis ou de la facture dit « Brouillon créé par l'assistant » tant que c'est un brouillon ; le journal de l'entreprise le garde.
- CA5 L'assistant ne signe rien et ne dépose jamais une offre. Ce qu'il envoie, émet, annule ou supprime attend un « oui » (US-8.10).

**US-8.3 Mes conversations**
- CA1 Une conversation n'est lue que par la personne qui l'a eue ; elle est effacée après 90 jours.
- CA2 Un compte qui a perdu les prix ne relit plus les réponses qui en donnaient.
- CA3 Le module « Assistant » s'active entreprise par entreprise dans l'administration ; il est éteint au départ.

**US-8.4 La fenêtre de l'assistant**
En tant qu'utilisateur, j'ouvre l'assistant d'un clic et je lui écris comme dans ChatGPT, sans quitter ma page.
- CA1 Un bouton « Assistant » sur chaque page, seulement avec le module : dans la barre du haut sur un téléphone, dans la marge de droite sur un ordinateur (ADR-104). Elle s'ouvre d'elle-même à côté d'une analyse ou d'un mémoire (US-4.16). La fenêtre vide dit « Que puis-je faire pour vous ? » et propose quatre demandes, selon les modules et le droit « Voit les prix ».
- CA2 Sur un ordinateur, la conversation est à côté de la page : la fiche demandée s'ouvre à gauche et la conversation reste. « Agrandir » lui donne toute la place. Les tableaux suivent la place qui reste à la page.
- CA3 Sur un téléphone, la conversation prend tout l'écran ; quand une fiche s'ouvre, la réponse reste en bas de l'écran, avec « Continuer la conversation ».
- CA4 « Entrée » envoie, « Maj + Entrée » va à la ligne, « Échap » ferme. « Je cherche… » pendant la recherche, « Copier » sous chaque réponse, « Nouvelle conversation ».
- CA5 La conversation reste d'une page à l'autre et après un rechargement de l'onglet ; elle est oubliée à la déconnexion.
- CA6 Fenêtre fermée ou page changée pendant la recherche : aucune page ne s'ouvre toute seule.

**US-8.5 Un brouillon et une panne dans la conversation**
- CA1 Un brouillon préparé a sa carte : « Relire » ouvre sa page, « Supprimer » l'efface après confirmation. Envoyer un devis ou émettre une facture se fait sur leur page, ou en le demandant (US-8.10).
- CA2 L'IA ne répond pas : le message le dit, « Réessayer » repose la question, écrite une seule fois.
- CA3 La connexion est coupée pendant la réponse : Pilao cherche d'abord si la réponse existe déjà, et ne prépare jamais deux fois le même brouillon.
- CA4 Un devis en brouillon se supprime aussi sur sa page, sauf s'il est dans un dossier, ou si un contrat, un chantier ou une facture en vient.

**US-8.6 Parler à l'assistant**
En tant qu'utilisateur, je touche le micro une fois, et je parle avec Pilao comme au téléphone.
- CA1 Le micro est dans la barre, à côté d'« Envoyer », seulement si la voix est activée dans l'administration et si l'appareil sait enregistrer.
- CA2 Un seul toucher ouvre la conversation. Pilao comprend seul que la personne a fini (1,2 seconde de silence après des mots), écrit la question, répond à voix haute, puis réécoute sans qu'on touche rien.
- CA3 La barre dit à qui est le tour : « Je vous écoute » avec l'onde, « J'écris votre question… », « Je cherche… », « Je vous réponds… ». La croix (ou « Échap ») termine. La flèche envoie tout de suite, pour un lieu bruyant ; 60 secondes au plus par question.
- CA4 Pendant la réponse, « Interrompre Pilao » rend la parole. « Couper la voix » (retenu sur l'appareil) garde les réponses écrites, et la conversation continue. Une question écrite n'a jamais de réponse lue toute seule ; « Écouter » est sous chaque réponse.
- CA5 Sur téléphone, quand une fiche s'ouvre, la conversation continue dans la note en bas de l'écran, avec la même barre.
- CA6 Jamais d'écoute permanente : la conversation se termine sur « merci », « stop », « au revoir » ou « c'est tout », après 8 secondes sans personne (c'est dit), quand la fenêtre se ferme, la page est quittée ou le téléphone verrouillé, et après 15 minutes.
- CA7 Mal entendu : « Vous pouvez répéter ? », une fois ; la deuxième, la conversation s'arrête. Le service ne répond pas : « Réessayer » renvoie le même son, sans redire la question, et la conversation reprend.
- CA8 Un prix dit en lettres (« quinze euros ») vaut un prix écrit. Le son n'est gardé nulle part ; la phrase est dans la conversation (90 jours).

**US-8.7 Activer la voix** (administration, Réglages, carte « Voix de l'assistant »)
- CA1 « Essayer la voix » fait dire une phrase, la fait réécrire et la compare : l'exploitant entend la voix et lit la phrase comprise. Les premiers modèles qui réussissent sont gardés.
- CA2 L'interrupteur ne s'allume qu'après un essai réussi ; il est éteint au départ et vaut pour toutes les entreprises qui ont le module « Assistant ».
- CA3 Un essai raté dit pourquoi, et garde le réglage d'avant.

**US-8.8 Parler avec Pilao en temps réel** (ADR-073)
En tant qu'utilisateur, je touche le micro une fois et je parle avec Pilao comme au téléphone, sans attendre mon tour.
- CA1 Le même micro, au même endroit. Je parle quand je veux ; si je parle pendant la réponse, Pilao se tait et m'écoute. « Interrompre Pilao » fait de même.
- CA2 Pilao répond comme à l'écrit : mêmes fiches ouvertes, mêmes brouillons, mêmes chiffres vérifiés, mêmes droits. L'écran montre la réponse exacte de Pilao.
- CA3 Une recherche longue : Pilao dit « Je regarde. », une fois. Je complète ma phrase pendant qu'il cherche : il répond à la phrase entière, et rien n'est préparé deux fois.
- CA4 « Merci », « au revoir », la croix, « Échap », la page quittée ou cachée, 20 secondes sans personne ou 15 minutes terminent la conversation ; le micro est rendu aussitôt.
- CA5 Sur téléphone, elle continue dans la note quand une fiche s'ouvre. « Couper la voix » garde les réponses écrites.
- CA6 Elle ne s'ouvre pas : un second chemin est essayé, puis la voix directe (US-8.6) répond dans le même geste, et l'écran dit que c'est la voix de secours (ADR-076) ; si elle n'est pas activée, c'est dit. Coupée en route : c'est dit, et une question restée sans réponse a « Réessayer ».

**US-8.9 Activer la conversation en temps réel** (administration, Réglages, carte « Conversation en temps réel »)
- CA1 La clé ElevenLabs est vérifiée, demande le code de l'application d'authentification et la confirmation que l'entraînement des modèles est coupé dans le compte ; elle n'est jamais réaffichée (4 derniers caractères). « Retirer la clé » coupe la conversation.
- CA2 « Essayer la conversation » pose une vraie question par ElevenLabs et fait entendre la réponse de Pilao. L'interrupteur ne s'allume qu'après un essai réussi ; il est éteint au départ.
- CA3 Un essai raté dit pourquoi (clé refusée, droit manquant, Pilao non joint). Une nouvelle version qui change les réglages demande un nouvel essai.
- CA4 Le coût de la minute est affiché ; les conversations sont dans les coûts d'IA de chaque entreprise.
- CA5 (ADR-076) La langue, la voix (femme ou homme, recherche, extrait à écouter), la vitesse et la réactivité se choisissent dans la carte. Elles sont gardées quand l'essai réussit ; sinon la voix d'avant reste.
- CA6 (ADR-076) La carte dit quand la dernière conversation s'est ouverte, ou pourquoi elle ne s'est pas ouverte, sans nommer l'entreprise.

**US-8.9 bis Essayer LiveKit** (administration, Réglages, carte « LiveKit (second choix) », ADR-094)
- CA1 La carte apparaît quand la conversation avec ElevenLabs a été essayée. L'adresse, la clé et le secret du projet sont vérifiés chez LiveKit, avec le code de l'application d'authentification ; le secret n'est jamais réaffiché.
- CA2 « Essayer LiveKit » tient une vraie conversation d'une phrase et la fait entendre. Un échec dit ce qui manque (projet refusé, service arrêté, droit manquant sur la clé ElevenLabs, voix muette, phrase mal comprise).
- CA3 « Passer par LiveKit » ne s'allume qu'après un essai réussi ; éteint au départ. Une autre clé demande un nouvel essai, et ElevenLabs répond en attendant.
- CA4 LiveKit ne s'ouvre pas, coupe, ou le service est arrêté : ElevenLabs prend la suite sans rien demander, dans la même conversation ; puis la voix de secours.
- CA5 La carte dit qui répond aujourd'hui, le prix de la minute, et comment s'est passée la dernière conversation par LiveKit.

**US-8.10 Donner un ordre à l'assistant** (ADR-077)
En tant qu'utilisateur, je dis ce qu'il faut faire, et c'est fait, sans chercher l'écran.
- CA1 « Ajoute le client X » : un nom ou un SIRET, dit ou écrit. Pilao cherche l'entreprise dans le registre officiel et crée la fiche ; plusieurs entreprises, ou un client du même nom : il demande laquelle. Un consulat, une mairie ou un particulier se crée sans SIRET.
- CA2 « Envoie ce devis », « Envoie la facture à claire@… » : l'assistant demande « J'envoie le devis D-… de 936,00 € HT à claire@… ? ». Rien ne part avant « oui » ; « oui, mais à Paul » ne vaut pas un oui. Le PDF est joint, une copie va à la personne. Le même envoi se fait sur la page du devis (« Envoyer par e-mail »).
- CA3 Émettre, annuler ou supprimer une facture, supprimer un devis, annuler un chantier, arrêter un contrat : la même question d'abord. Le reste (devis accepté, paiement reçu, passage déplacé, stock, chantier, contrat, agent, article, dossier, annonce suivie) se fait tout de suite.
- CA4 « Ouvre le CCTP à la page 12 », « Montre-moi la facture » : le fichier s'ouvre dans Pilao, à la bonne page (`/fichier/…`). Les pièces du DCE, le coffre-fort et le mémoire en PDF ont aussi leur lien « Ouvrir ».
- CA5 La page ouverte à côté se met à jour toute seule. Un travail qui dure (analyse, rédaction, export) : la conversation donne la suite quand il finit ; un fichier attendu s'ouvre si la personne n'a pas changé de page.
- CA6 Un compte sans « Voit les prix » n'envoie, n'ouvre et ne change ni devis, ni facture, ni commande.
- CA7 Ce qui reste à l'écran (mots de passe, fermeture du compte, export de toutes les données, imports de grands tableaux) : il le dit et ouvre l'écran. Tout le reste : US-8.17.
- CA8 (ADR-078) « Qu'est-ce qu'il manque dans le DC1 ? » : il l'explique ligne par ligne. « Lyon, le 5 janvier, et on se présente seuls » : les deux réponses sont écrites dans le DC1 et le DC2. « Dans le mémoire, mets 1 heure au lieu de 2 » : le passage est corrigé ; deux passages possibles, il demande lequel.
- CA9 (ADR-079) Un ordre simple (« ouvre le CCTP », « note de rappeler Dupont ») est dit fait dès qu'il l'est, sans attendre une seconde réponse du modèle ; une question sur la fiche ouverte a sa réponse sans autre recherche.

**US-8.11 Donner un devis à l'assistant** (ADR-081)
En tant que chef d'entreprise, je donne un ancien devis à l'assistant, en fichier ou en photo, et je lui dis « enregistre-le et envoie-le au client ».
- CA1 « + » dans la barre, avec le module CRM et le droit « Voit les prix ». Il ouvre un menu : « Ajouter un fichier », « Ajouter une photo » et, sur un téléphone, « Prendre une photo ». On peut aussi glisser un fichier dans la fenêtre ou coller une image. Excel, PDF, Word, photos ; les photos ensemble sont les pages d'un même devis ; 5 devis au plus par question.
- CA2 Ce qui est joint s'affiche au-dessus de la question, avec le prix de la lecture en crédits et une croix pour le retirer. Rien n'est envoyé ni payé avant « Envoyer ». Sans un mot, la question est « Lis ce devis. ».
- CA3 L'assistant dit « Je lis… » aussitôt ; la suite arrive toute seule dans la conversation, page quittée ou non.
- CA4 Tout est écrit et tombe juste, et la personne a dit de l'enregistrer : c'est fait, avec le client (retrouvé, ou créé), et la carte du devis. Sinon une seule question, avec le client, le numéro, la date, l'objet, le total et ce qu'il y a à vérifier.
- CA5 Il manque le client ou la date : c'est demandé, la réponse suffit. Un nom proche d'un client connu : « c'est ce client, ou un nouveau ? ». Un numéro déjà pris : c'est dit, et le devis peut prendre un numéro de Pilao.
- CA6 Un montant qui ne tombe pas juste, un prix pas lu, un fichier qui n'est pas un devis : rien n'est enregistré, la raison est dite, la carte ouvre la relecture.
- CA7 « Envoie-le au client » : rien ne part avant « oui », avec l'adresse. Un devis dont la validité est passée : c'est dit dans la question.
- CA8 La lecture échoue : le crédit est rendu, « Je recommence ? ». « Laisse tomber » supprime le fichier, après un « oui ».
- CA9 À la voix : on joint, on touche le micro, on parle.

**US-8.12 Corriger un brouillon et chiffrer en parlant** (ADR-083, ADR-084)
En tant que chef d'entreprise, je dis ce qu'il faut changer dans un devis, une facture ou l'étape Prix, sans toucher aux cases.
- CA1 « Mets 150 m² », « ajoute les vitres à 3 € », « enlève la dernière ligne », « 5 % de remise », « fais-lui un total de 1 200 € » : le brouillon est changé en une fois, le nouveau total est dit. Deux lignes possibles : il demande laquelle, et rien n'est changé.
- CA2 « Annule » remet le brouillon comme avant. Un devis déjà envoyé : le nouveau total est dit et rien ne change avant « oui », puis l'assistant rappelle de le renvoyer. Une facture émise ne change pas : l'assistant dit quoi faire.
- CA3 « 2 h 30 par jour au gymnase B », « reprends les heures proposées », « baisse mes prix de 3 % », « remplis le bordereau » : l'étape Prix est remplie. Une durée dite pour une autre période que la ligne est demandée.
- CA4 L'assistant ne propose jamais un prix. Une lecture payante est demandée d'abord, avec son prix en crédits.

**US-8.13 Donner n'importe quel fichier à l'assistant** (ADR-085)
En tant qu'utilisateur, je joins un papier et je dis où il va, ou je le laisse deviner.
- CA1 Un Kbis ou une attestation va au coffre-fort (dates lues, à confirmer), les pièces d'un marché dans leur dossier, un ancien mémoire dans la base documentaire, un devis dans les devis (1 crédit). Plusieurs fichiers se rangent en une phrase.
- CA2 Ce que la personne dit passe avant ce que Pilao devine ; sans ordre et sans certitude, il demande.
- CA3 « Qu'est-ce qu'ils demandent dans ce courrier ? » : il lit et répond, sans rien ranger.
- CA4 Un fichier jamais rangé est effacé après 30 jours. Seule la personne qui l'a donné le retrouve.

**US-8.14 Le point du jour** (ADR-086)
En tant qu'utilisateur, je vois ce qui m'attend dès que j'ouvre l'assistant.
- CA1 La fenêtre vide montre la date et cinq lignes au plus : rappels du jour, dates limites proches, passages d'aujourd'hui, passage sans agent, factures en retard, puis le reste. Une ligne ouvre sa page. « Encore 8 choses à voir » ouvre le tableau de bord ; « Rien d'urgent aujourd'hui. » sinon.
- CA2 Aucun crédit, aucune attente d'IA. Un compte sans « Voit les prix » n'y voit ni facture, ni devis.
- CA3 Un nouveau jour s'ouvre sur le point du jour, même dans un onglet resté ouvert ; la conversation d'hier est dans l'historique.

**US-8.15 Rappels, mémoire et anciennes conversations** (ADR-087)
En tant qu'utilisateur, je demande à l'assistant de me rappeler une chose, ou de la retenir.
- CA1 « Rappelle-moi lundi à 9 h d'appeler Dupont » : l'assistant dit le jour et l'heure retenus. Sans heure : 8 h 30. Une date passée est demandée.
- CA2 À l'heure dite : un point rouge sur le bouton « Assistant », une carte avec « C'est fait », « Plus tard » et la fiche concernée, et un e-mail à la personne. « Reporte-le à mardi » le déplace.
- CA3 « Retiens que Dupont veut ses factures le 25 » : l'assistant en tient compte à chaque question. Il ne retient rien de lui-même, ni mot de passe, ni numéro de carte. « Oublie que… » l'efface.
- CA4 « Rappels et historique », en haut de la fenêtre : les rappels, ce qui est retenu, les conversations des 90 derniers jours ; rouvrir, supprimer. Chacun ne voit que les siens.

**US-8.16 Chercher sur Internet** (ADR-088)
En tant qu'utilisateur, je demande à l'assistant ce que Pilao n'a pas : l'adresse d'un consulat, les horaires d'une mairie, une règle.
- CA1 L'assistant regarde d'abord dans Pilao, puis cherche sur Internet sans qu'on lui dise où. Il ne répond pas « je ne peux pas » à une information publique.
- CA1 bis Une question sans rapport avec Pilao (un trajet, un résultat, un mot à expliquer) est cherchée aussi.
- CA2 Sous la réponse, les sites où il l'a trouvée ; ils s'ouvrent dans un autre onglet. Deux sites qui se contredisent : il le dit.
- CA3 « Ajoute-le comme client » : la fiche est créée avec l'adresse et le téléphone trouvés, à relire.
- CA4 Rien de trouvé : il le dit, sans rien inventer. Il ne cherche pas l'adresse ni la vie d'un particulier.
- CA5 Ce qui vient d'Internet n'entre jamais dans un mémoire, un document ou un prix.
- CA6 Pendant l'attente, la fenêtre dit « Je cherche sur Internet… ». Une question qui ne demande que cette information est répondue aussitôt, avec le site : « … D'après annuaire.fr, à vérifier. » (ADR-089).
- CA6 À la voix aussi. Au plus 50 recherches par jour et par entreprise ; aucun crédit.

**US-8.17 L'assistant fait tout ce qui se fait à l'écran** (ADR-097)
En tant que chef d'entreprise, je demande n'importe quelle action de Pilao à l'assistant, et il la fait après ma validation.
- CA1 « Montre-moi le devis signé de Dupont » : le PDF signé par le client s'ouvre. Pas encore signé : il le dit, et où en est le devis.
- CA2 « Crée le fournisseur Orapi » : la fiche est créée après « oui » ; un fournisseur du même nom : il le dit. « Commande 10 bidons de savon chez Orapi » : le bon de commande est écrit en brouillon ; il part au fournisseur après « oui », avec l'adresse dans la question.
- CA3 Le CRM entier : contacts et adresses d'un client, agents et leur lien, articles, contrats, rythme, chantiers, passages (heures, produits, matériel chargé), factures libres, acompte et numéro d'un devis, demandes de clients.
- CA4 Le dossier entier : date limite, lot, contact, type d'un fichier, zones, plan du mémoire et ses versions, documents d'une consultation relus, e-mails de DCE à classer, contrat d'un marché gagné, suppression après « oui ».
- CA5 L'entreprise : identité, recherche d'annonces, effectif, matériel, certifications, références, prestations et prix, cadences, taux, papiers du coffre-fort, utilisateurs, réglages des devis et des factures, robot des DCE.
- CA6 Ce qui part, efface, engage ou dépense des crédits attend un « oui », avec tous les détails dans la question. Il manque une information : il la demande. Un prix n'est jamais inventé.
- CA7 Les droits restent ceux du compte : sans « Voit les prix », ni commandes, ni fournisseurs, ni prix ; seuls les administrateurs gèrent les utilisateurs.

## Module 9 — Lecteur de fichiers (ADR-082)

**US-9.1 Lire un fichier dans Pilao**
En tant qu'utilisateur, j'ouvre un PDF, un Excel, un Word ou une photo sans quitter Pilao ni installer un logiciel.
- CA1 PDF : agrandir et réduire (boutons, liste des tailles, deux doigts), page suivante et précédente, « Aller à la page », petites pages sur le côté quand il y a la place, tourner, plein écran.
- CA2 « Chercher dans le fichier » (bouton ou Ctrl+F) : les mots trouvés sont surlignés, « 3 sur 12 », suivant et précédent. Un PDF scanné n'a pas de texte à chercher.
- CA3 Excel et CSV : les feuilles en onglets, les couleurs, les bordures, les cases fusionnées et les largeurs du fichier ; la case touchée montre sa valeur entière et sa formule ; plusieurs cases choisies donnent leur somme ; « Copier » ; la recherche passe d'une feuille à l'autre.
- CA4 Une feuille très longue est montrée jusqu'à 3 000 lignes, et c'est dit ; les feuilles cachées sont comptées, jamais montrées.
- CA5 Word : montré en pages, comme son PDF. Photo : agrandir, tourner.
- CA6 Le fichier s'ouvre à la page ou à la feuille citée (`/fichier/{id}?page=`), depuis une source de l'analyse ou un ordre à l'assistant.
- CA7 Un fichier que le navigateur ne sait pas ouvrir : ses pages dessinées par le serveur, sinon son texte, sinon « Télécharger ».
- CA8 Lire ne change jamais le fichier. Sans « Voit les prix », un fichier de prix ne s'ouvre pas.

**US-9.2 « Voir » à côté de « Télécharger »**
- CA1 Devis, facture, bon de commande, fichier de prix rempli, DC1, DC2, listes, planning et exports du mémoire ont un bouton « Voir » qui ouvre le lecteur ; « ← Retour » ramène à la page.
- CA2 À la relecture d'un devis importé, le lecteur est à côté de ce que Pilao a lu.

## Hors périmètre V1

Téléchargement automatique des DCE hors PLACE et plateformes Atexo (sites à captcha : récupération guidée), heures d'un marché décidées sans l'entreprise (Pilao les propose depuis les surfaces et ses cadences, US-4.11), cadences proposées par Pilao, surfaces relevées sur les plans, dépôt de l'offre, marchés privés, application mobile, statistiques sur les concurrents (au-delà de « Qui a gagné avant », US-2.6), facturation Stripe (prévoir l'emplacement, ne pas coder).
