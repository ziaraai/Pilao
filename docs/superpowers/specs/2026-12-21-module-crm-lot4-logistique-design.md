# Module CRM, lot 4 : Logistique (stock du dépôt, commandes aux fournisseurs, listes « à emporter »)

Date : 21/12/2026. Statut : conception validée par l'utilisateur (« Ok go », 21/12).
S'appuie sur les lots 1 (ADR-058), 2 (ADR-059) et 3 (ADR-060), en ligne. Référence : les écrans
« Commandes », « À emporter » et « Dépôt » de la démo Paperfix (page privée « Démo Paperfix : captures
d'écran »). On s'en inspire, on ne copie ni le code, ni les textes, ni le dessin.

## 1. Intention

Une PME de nettoyage perd du temps et de l'argent sur trois choses : tomber à court (plus de sacs, plus de
papier chez le client), commander trop tard ou deux fois, et revenir au dépôt pour un oubli. Le lot 4 sert à :

- savoir ce qu'il y a au dépôt et ce qu'il faut commander ;
- commander aux fournisseurs et suivre la livraison (même partielle) ;
- que chaque agent parte chaque matin avec ce qu'il faut pour ses passages, sans liste à recopier.

**Mieux que Paperfix.**
- Les listes « à emporter » se font **toutes seules depuis le planning** : chaque contrat et chaque chantier a
  sa liste type ; Paperfix fait créer une liste à la main chaque jour.
- L'agent voit sa liste **sur son téléphone** (page `/a/{jeton}` du lot 2) et coche ce qu'il charge.
- Chez le client, l'agent signale « **Il manque…** » (papier, savon) : la ligne arrive d'elle-même sur la
  liste du prochain passage chez ce client.
- « **Préparer les commandes** » propose un brouillon par fournisseur, avec ce qu'il faudra pour les 7 jours
  qui viennent, ce qui reste au dépôt et ce qui est déjà commandé (jamais commandé deux fois).
- Une commande livrée **sur un chantier** compte dans sa marge réelle (lot 2).

**À ne jamais faire (anti-objectifs).**
- Envoyer une commande à un fournisseur sans un clic de l'utilisateur.
- Montrer un prix, un fournisseur ou une commande à un agent.
- Bloquer un agent parce que le stock affiché est à zéro : ce qu'il a chargé existait (le stock peut passer
  sous zéro, il est alors signalé « à compter »).
- Changer en silence le coût d'un produit : à la réception, un prix différent est proposé, l'utilisateur choisit.

## 2. Approches étudiées

| Approche | Ce qu'elle donne | Ce qu'elle coûte |
|---|---|---|
| **A. Listes faites depuis le planning, stock du dépôt seul** (retenue) | rien à préparer chaque jour ; un seul stock à tenir juste ; l'agent coche sur son téléphone | une liste type à remplir une fois par contrat ou chantier |
| B. Listes créées à la main chaque jour (comme Paperfix) | simple à construire | du travail tous les matins pour le bureau, oublis possibles, rien de relié au planning |
| C. Stock en plusieurs lieux (dépôt, véhicules, locaux chez les clients) | savoir ce qu'il reste chez chaque client | chaque agent doit tout compter partout ; trop lourd pour une PME ; « Il manque… » donne l'essentiel sans comptage |

Choix : **A**, proposée par Claude et validée par l'utilisateur.

## 3. Ce qui existe et ce qui manque

- **Produits** (lot 2, Équipe → Produits) : nom, unité, coût, prix de vente (lot 3). Manque : sorte
  (produit ou matériel), fournisseur, référence, rayon, quantité au dépôt, seuil d'alerte, quantité habituelle
  à commander.
- **Produits utilisés** (lot 2) : notés par l'agent ou le bureau sur un passage, ils font le coût de la marge
  réelle. Ils restent tels quels : **utilisé ≠ chargé** (voir § 12).
- **Planning** (lot 2) : chaque passage (contrat ou chantier) a son jour, son heure, ses agents.
- **Page de l'agent** (lot 2) : passages du jour, « J'arrive », « Je pars », note, produits utilisés ; aucun prix.
- **Envoi d'un document par e-mail sur un clic** (lot 3, factures) : « {entreprise} via Pilao », réponse à
  l'entreprise, copie cachée. → la commande réutilise ce chemin.
- **Fichiers Word et PDF faits par le worker** (devis, factures). → le bon de commande aussi.
- Les numéros existants : contrats C-AAAA-NNNN, devis D-AAAA-NNNN, factures F-AAAA-NNNN. → les commandes
  prennent **BC-AAAA-NNNN** (C- est déjà pris par les contrats).

## 4. Le menu du CRM

Tableau de bord, Planning, Clients, Devis, Contrats, Chantiers, **À emporter**, **Stock**, **Commandes**,
Factures, Statistiques, Équipe. L'onglet « Produits » d'Équipe passe dans Stock (l'adresse
`/crm/equipe?onglet=produits` mène à `/crm/stock`). Équipe garde Agents et Heures.

## 5. Stock (`/crm/stock`)

### 5.1 Un article

Un article est un produit du lot 2 avec, en plus :
- **sorte** : « Produit » (se consomme : sacs, papier, nettoyant) ou « Matériel » (part et revient :
  autolaveuse, aspirateur, chariot) ;
- **fournisseur** (facultatif) et **référence chez le fournisseur** ;
- **rangement** : texte libre (« A1 », « Rayon B2 », « Camionnette 1 ») ; les listes sont rangées dans
  l'ordre naturel des rangements (A1, A2, A10, B1…) ;
- **au dépôt** : la quantité (décimales permises, comme les quantités utilisées) ;
- **seuil d'alerte** (facultatif) et **quantité habituelle à commander** (facultative) ; produits seulement.

Le matériel n'est jamais décompté : sa quantité est le nombre que l'entreprise possède (changée seulement
par l'inventaire) ; il n'a pas de seuil.

### 5.2 La page

- En haut, trois chiffres : articles, **à commander** (produits dont la quantité au dépôt, moins le besoin
  des 7 jours, plus ce qui est déjà commandé, passe sous le seuil), **à compter** (quantité sous zéro).
- Recherche, filtre « Tout / À commander / Matériel / Archivés ».
- La liste : nom, rangement, au dépôt (unité), seuil, **besoin sur 7 jours** (tiré des listes « à
  emporter » des passages prévus), **en commande** (commandé, pas encore reçu), état
  (« À commander », « À compter », rien sinon).
- Actions d'un article : Modifier, Compter, Mouvements, Archiver.
- **Compter** : on tape la quantité comptée ; l'écart devient un mouvement « Inventaire ».
- **Faire l'inventaire** : tous les articles dans l'ordre des rangements, une case par article ; seules les
  cases remplies changent quelque chose ; un mouvement par article changé.
- **Mouvements** d'un article : date, sorte (Reçu, Chargé, Rapporté, Inventaire, Correction), quantité (+/−),
  d'où (commande BC-…, passage du jour X chez Y, inventaire), qui ; les 50 derniers, puis « Voir plus ».
- **Corriger** : une entrée ou une sortie à la main avec un motif (« cassé », « prêté »), produits seulement.

### 5.3 Le besoin et la quantité proposée

- **Besoin sur 7 jours** d'un produit = la somme de ses lignes sur les listes « à emporter » des passages
  prévus d'aujourd'hui à J+6 (Paris), lignes déjà chargées exclues.
- **À commander** quand : au dépôt − besoin 7 jours + en commande < seuil (un produit sans seuil n'est à
  commander que si au dépôt − besoin + en commande < 0).
- **Quantité proposée** = besoin + seuil − au dépôt − en commande, arrondie à l'entier supérieur, au moins
  la quantité habituelle à commander quand elle est remplie.

## 6. Fournisseurs et commandes (`/crm/commandes`)

### 6.1 Fournisseurs

Onglet « Fournisseurs » de la page Commandes : nom, contact, e-mail, téléphone, délai de livraison habituel
(jours), note ; nombre de commandes. Créer, modifier, archiver (jamais supprimé s'il a des commandes).

### 6.2 Une commande

- **Brouillon** (sans numéro) : un fournisseur, une destination (**Dépôt** ou un **chantier**), une adresse de
  livraison, une date souhaitée, une note pour le fournisseur, des lignes.
- **Lignes** : un article du stock (référence, nom, unité et coût repris de l'article, modifiables sur la
  ligne) ou une ligne libre (libellé, unité, quantité, prix) pour un achat hors catalogue ; quantité > 0 ;
  prix unitaire HT en centimes ; total HT de la commande. 100 lignes au plus.
- **Adresse de livraison** proposée : pour un chantier, l'adresse d'intervention du chantier ; sinon celle
  de la dernière commande livrée au dépôt, sinon l'adresse de l'entreprise (Profil). Modifiable.
- **Date souhaitée** proposée : aujourd'hui + délai du fournisseur.
- **Passer la commande** : la commande prend son numéro **BC-AAAA-NNNN** (suite par entreprise et par année,
  donnée sous le verrou de l'entreprise, jamais réutilisée), la date de commande, et le worker fait le bon de
  commande (Word et PDF). Ses lignes ne changent plus ; la date souhaitée et la note restent modifiables.
- **Envoyer par e-mail** (quand le PDF est prêt) : fenêtre avec destinataire (e-mail du fournisseur), objet et
  message proposés, modifiables ; le PDF joint ; part sur le clic seulement, comme une facture (lot 3).
  « Commandée autrement » (téléphone, site du fournisseur) note seulement la façon.
- **Réception** : « Tout reçu » ou « Réception » ligne par ligne (« reçu aujourd'hui », jusqu'au reste à
  recevoir). Pour une commande au dépôt, chaque ligne d'article reçue fait un mouvement « Reçu » (+). Une
  ligne libre ou une commande sur chantier ne touche pas le stock. Si le prix d'une ligne d'article diffère
  du coût de l'article, la fenêtre propose « Mettre à jour le coût de l'article (18,60 € → 19,20 €) »,
  coché par défaut, décochable.
- **Corriger la quantité reçue** d'une ligne (erreur de saisie) : le mouvement de différence est fait.
- **États** : Brouillon → Commandée → Livrée en partie → Livrée ; « Clore » une commande livrée en partie
  (le reste ne viendra pas) la met à Livrée avec « reste non livré » ; Annulée (seulement si rien n'est
  reçu). Un brouillon se supprime.
- **En retard** : commandée ou livrée en partie, date souhaitée passée.

### 6.3 La liste

Bandeau « N commandes en retard » ; filtres Tout, Brouillons, Commandées, Livrées en partie, Livrées,
Annulées ; colonnes Numéro (ou « Brouillon »), Fournisseur, Destination (Dépôt ou chantier), Commandée le,
Attendue (« dans 3 jours », « 2 jours de retard » en rouge, « livrée le … »), Lignes reçues (« 1 sur 2 » et
barre), Montant HT, État. Bouton **Préparer les commandes** : pour chaque fournisseur ayant des articles « à
commander », un brouillon avec ces articles et la quantité proposée (§ 5.3) ; un brouillon déjà ouvert pour ce
fournisseur est complété (les lignes déjà présentes gardent leur quantité) ; les articles sans fournisseur sont
listés à part (« sans fournisseur : … »).

### 6.4 Le bon de commande

Word et PDF faits par le worker (comme le devis) : en-tête de l'entreprise (logo, nom, adresse, SIRET,
téléphone, e-mail), « Bon de commande BC-… », date, fournisseur (nom, contact), adresse de livraison, date
souhaitée, tableau (Référence, Désignation, Unité, Quantité, Prix unitaire HT, Total HT), total HT, note,
« Merci de rappeler ce numéro sur le bon de livraison et la facture. » Aucun prix d'achat n'est montré ailleurs
qu'au bureau.

## 7. À emporter

### 7.1 La liste type d'un contrat ou d'un chantier

Sur la fiche d'un contrat et d'un chantier, une carte **« À emporter »** : des lignes article + quantité +
rythme : « à chaque passage », « au 1er passage de la semaine », « au 1er passage du mois ». 50 lignes au plus.
« Reprendre la liste d'un autre contrat » copie les lignes d'un autre contrat ou chantier.

### 7.2 La liste d'un passage

Les lignes d'un passage prévu (non annulé) sont :
- les lignes de la liste type de son contrat ou chantier qui tombent sur ce passage (rythme : « semaine » →
  le premier passage prévu, non annulé, de la semaine ISO de ce contrat ou chantier ; « mois » → le premier du
  mois) ;
- les lignes ajoutées par le bureau sur ce passage (panneau du passage dans le Planning) ;
- les **manques signalés** pour ce contrat ou chantier et pas encore chargés : ils vont au **premier passage
  prévu à partir d'aujourd'hui**.

Un même article sur plusieurs lignes d'un passage se lit sur une ligne (quantités ajoutées). La liste est
calculée à la lecture : changer la liste type change les passages à venir, pas ce qui est déjà chargé.

### 7.3 Charger

- Cocher « chargé » une ligne d'un passage note la quantité chargée, l'heure et qui (agent ou utilisateur).
  Pour un **produit**, un mouvement « Chargé » (−) sort la quantité du dépôt. Le matériel n'est jamais décompté.
- Décocher (le jour même) défait la note et le mouvement.
- « Rapporté au dépôt » sur une ligne chargée du jour : une quantité rapportée revient au dépôt (+), produits
  seulement.
- Un manque signalé chargé est soldé.

### 7.4 La page `/crm/a-emporter`

- Sélecteur des 7 jours (aujourd'hui en premier, avec le nombre de lignes à charger), « Toute l'équipe » ou un
  agent.
- Une liste par agent du jour (les passages où il est), plus « Sans agent » : nom, passages (« 3 passages :
  Résidence Les Pins 7 h, … »), avancement « 4 sur 9 chargés » et barre.
- Ouvrir une liste : les lignes regroupées en **Matériel** puis **Produits**, chacune rangée dans l'ordre des
  rangements ; pour chaque article la quantité totale de la journée, le rangement, de quels passages elle vient
  (« 2 pour Les Pins, 1 pour Mairie »), « manque signalé » le cas échéant ; cocher charge toutes ses lignes
  du jour pour cet agent. Imprimer (la page s'imprime proprement).
- Deux agents sur le même passage voient les mêmes lignes ; ce que l'un charge est chargé pour l'autre.

## 8. La page de l'agent (`/a/{jeton}`)

- En haut, **« À emporter »** : « Aujourd'hui » et « Demain », la liste de ses passages, rangée comme au
  bureau (§ 7.4) ; une case « chargé » par article. Cocher demande le réseau (pas de file hors ligne pour
  ce geste) ; sans réseau : « Pas de réseau : cochez à nouveau dans un instant. »
- Sur chaque passage, **« Il manque… »** : un article de la liste des produits et une quantité (1 par
  défaut), une note facultative ; la ligne « Signalé : Papier toilette × 4 » s'affiche sous le passage et peut
  être retirée tant qu'elle n'est pas chargée. Permis comme une note : une fois arrivé, le jour du passage ou
  le lendemain.
- Jamais un prix, un fournisseur, une commande.

## 9. Ce qui change ailleurs

- **Planning, panneau d'un passage** : « À emporter » avec ses lignes (d'où elles viennent : liste type,
  ajoutée, manque signalé), chargé ou non, « Ajouter une ligne ».
- **Chantier** : la marge réelle compte les achats livrés sur ce chantier (lignes reçues × prix) dans le coût ;
  la fiche liste ses commandes. Les Statistiques (rentabilité des chantiers) font de même.
- **Tableau de bord, « À traiter »** : « N articles à commander » (lien vers Stock filtré), chaque commande en
  retard, chaque manque signalé sans passage prévu (« Il manque Papier toilette chez Résidence Les Pins :
  aucun passage prévu »), « N articles à compter » (quantité sous zéro).
- **Équipe** : l'onglet Produits part dans Stock.

## 10. Données (nouvelles tables, toutes avec `org_id`, migration 0041)

- `crm_suppliers` : `name`, `contact_name`, `email`, `phone`, `delay_days` (0–365, null), `note`,
  `archived_at`.
- `crm_products` + `kind` (`product` | `equipment`, défaut `product`), `supplier_id` (null, SET NULL),
  `supplier_ref`, `storage` (rangement), `stock_qty` numeric(10,2) défaut 0, `alert_qty` numeric(10,2) null,
  `reorder_qty` numeric(10,2) null.
- `crm_stock_moves` : `product_id`, `kind` (`received` | `loaded` | `returned` | `count` | `adjust`),
  `quantity` numeric(10,2) signée (≠ 0), `order_line_id` null, `visit_id` null, `note`, `user_id` null,
  `agent_id` null, `created_at`. Index (`org_id`, `product_id`, `created_at`).
- `crm_orders` : `supplier_id`, `destination` (`depot` | `project`), `project_id` null (chantier), `status` (`draft` | `ordered` | `partial` |
  `received` | `cancelled`), `year`, `seq`, `number` (null en brouillon ; unique `org_id`, `year`, `seq`),
  `ordered_on`, `expected_on`, `delivery_address`, `note`, `closed_short` bool, `sent_at`, `sent_to`,
  `sent_how` (`email` | `other`), `docx_file_id`, `pdf_file_id`, `file_status` (`none` | `making` |
  `ready` | `error`, comme les factures), `file_error`, `total_ht_cents`, `created_by`.
- `crm_order_lines` : `order_id` (CASCADE), `position`, `product_id` null, `label`, `supplier_ref`, `unit`,
  `quantity` numeric(10,2) > 0, `unit_cost_cents` ≥ 0, `received_qty` numeric(10,2) ≥ 0 défaut 0.
- `crm_pick_items` (liste type) : `contract_id` ou `project_id` (un des deux), `product_id`, `quantity`,
  `rhythm` (`each` | `week` | `month`), `position`.
- `crm_pick_extras` : `visit_id` (ligne ajoutée à un passage) **ou** `contract_id`/`project_id` (manque
  signalé), `product_id`, `quantity`, `kind` (`added` | `missing`), `note`, `reported_visit_id` null,
  `agent_id` null, `user_id` null, `loaded_visit_id` null (manque soldé).
- `crm_pick_loads` : `visit_id` (CASCADE), `product_id`, `quantity` chargée, `agent_id` null, `user_id` null,
  `created_at`; unique (`visit_id`, `product_id`) ; le mouvement « Chargé » lié porte le même `visit_id`.

## 11. Règles de sécurité

- Tout est filtré par `org_id` (session délimitée) ; les routes du bureau demandent le module « crm ».
- La page de l'agent ne lit que les passages où l'agent est, ne montre ni prix ni fournisseur ; elle ne peut
  cocher que les lignes de ses passages d'aujourd'hui ou de demain, et signaler un manque que sur ses passages.
- Les numéros BC- sont donnés sous `credits.lock_org` ; les quantités au dépôt changent sous verrou de la
  ligne de l'article (`SELECT … FOR UPDATE`).
- Un e-mail au fournisseur ne part que sur le clic « Envoyer ».
- Journal (`audit_logs`) : commande passée, envoyée, reçue, close, annulée ; inventaire ; correction.

## 12. Décisions prises par Claude (à revoir si besoin)

1. **Chargé ≠ utilisé.** Le stock suit ce qui sort du dépôt (coché « chargé ») ; la marge suit ce que l'agent
   ou le bureau note « utilisé » (lot 2). Les deux ne s'additionnent jamais.
2. Un seul dépôt par entreprise ; pas de stock par véhicule ni chez le client (« Il manque… » à la place).
3. Le rangement est un texte libre trié dans l'ordre naturel, pas une table d'emplacements à ordonner.
4. Le stock peut passer sous zéro ; il est alors « à compter ».
5. Numéro **BC-AAAA-NNNN** (C- est aux contrats). Pas de reprise de numérotation (pas d'obligation légale).
6. Le prix différent à la réception met à jour le coût de l'article si la case reste cochée (défaut) ; la
   marge passée suit ce coût, comme aujourd'hui.
7. « Liste du lendemain pas prête » n'est pas une alerte (une liste se charge le matin même ; l'alerte
   sonnerait tous les jours) ; « manque signalé sans passage prévu » la remplace.
8. Cocher « chargé » depuis le téléphone demande le réseau (pas de file hors ligne, contrairement aux
   pointages).
9. Montants HT seulement sur les commandes (pas de TVA d'achat, pas de facture fournisseur dans ce lot).
10. Pas d'IA, pas de crédit dans ce lot.

## 13. Hors du lot 4

Import Excel des articles, code-barres, plusieurs dépôts, stock par véhicule ou chez le client, factures et
avoirs fournisseurs (rapprochement), commande envoyée automatiquement, prix d'achat négociés par fournisseur,
refacturation au client des consommables livrés.

## 14. Tests et réussite

- Chaque route a ses tests (pytest), dont l'isolement entre entreprises et la page de l'agent sans prix.
- Fonctions pures testées : ordre naturel des rangements, besoin et quantité proposée, rythme semaine/mois,
  état d'une commande d'après ses lignes.
- Parcours navigateur (e2e) : article avec seuil → liste type d'un contrat → l'agent voit sa liste et coche →
  le stock baisse → « Préparer les commandes » → passer, PDF, envoyer → réception partielle puis totale → le
  stock monte ; « Il manque… » depuis le téléphone → la ligne est sur le passage suivant ; aucun prix côté agent.
- Réussi quand : un agent voit sa liste du jour sans que le bureau ait rien préparé, et une commande va du
  brouillon proposé à la réception sans ressaisie.
