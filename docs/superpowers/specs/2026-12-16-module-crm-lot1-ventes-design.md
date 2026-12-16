# Module CRM, lot 1 : Ventes (clients, devis, contrats) et choix du module

Date : 16/12/2026. Statut : conception à valider.

## 1. Intention

Pilao devient une plateforme à plusieurs modules, vendus en SaaS aux entreprises clientes de Pilao.
Aujourd'hui, Pilao a l'espace **Appels d'offres** (modules « Veille des annonces » et « Réponse aux appels
d'offres », ADR-041). On ajoute un second espace : le **CRM**, l'outil de gestion de tous les jours d'une PME
de services (nettoyage d'abord, BTP ensuite).

Modèle d'inspiration : la démonstration Paperfix reçue le 15/12, un outil de gestion pour entreprise de
services avec un menu en cinq parties : Aperçu, Ventes, Exécution, Logistique, Chiffres. On reprend l'idée
générale, pas le code, les textes ni le dessin. **On fait mieux** sur un point que Paperfix ne peut pas offrir :
le CRM et les appels d'offres se parlent. Un marché gagné devient un contrat, un acheteur public devient un
client, et les devis d'une consultation rejoignent la liste des devis.

Le CRM se construit en quatre lots, chacun utile seul :

| Lot | Contenu | Cette conception |
|---|---|---|
| **1. Ventes** | choix du module dans le menu, tableau de bord du CRM, clients, devis, contrats d'entretien | **oui** |
| 2. Exécution | chantiers, passages et interventions, agenda, « Aujourd'hui », heures saisies sur téléphone (lien sans application), matériaux | non |
| 3. Chiffres | factures numérotées en PDF, encaissements, statistiques, exports Excel ; facture électronique par une plateforme agréée plus tard | non |
| 4. Logistique | commandes aux fournisseurs, listes « à emporter », dépôt | non |

## 2. Le choix du module dans le menu

**Ce que voit l'utilisateur.** La colonne de gauche montre un bloc par espace : **Appels d'offres** et **CRM**.
Un seul bloc est ouvert à la fois :

```
┌──────────────────────────┐
│ PILAO                    │
│                          │
│ ▸ Appels d'offres        │   ← replié : une seule ligne
│ ▾ CRM                    │   ← ouvert
│     Tableau de bord      │
│     Clients              │
│     Devis                │
│     Contrats             │
│ ──────────────────────── │
│   Profil                 │   ← commun, toujours visible
└──────────────────────────┘
```

- Un clic sur « Appels d'offres » ouvre ce bloc, replie le CRM et mène à l'accueil des appels d'offres
  (`/tableau-de-bord`). Un clic sur « CRM » fait l'inverse et mène à `/crm`.
- Le bloc ouvert suit l'adresse de la page : une page `/crm/...` ouvre le CRM, les autres pages ouvrent les
  appels d'offres. Le bloc ne s'ouvre donc jamais sur un espace qui ne correspond pas à la page affichée.
- Le dernier espace utilisé est retenu sur cet appareil. Après la connexion, l'utilisateur arrive sur
  l'accueil de cet espace.
- Une entreprise qui n'a qu'un seul espace garde le menu à plat d'aujourd'hui, sans bloc ni titre.
- Sur téléphone, le menu qui s'ouvre par le bouton « Menu » montre les mêmes blocs.

**Ce qui change dans le menu.** « Tableau de bord » n'est plus une entrée commune. Il entre dans le bloc
Appels d'offres, dont il est l'accueil. Le CRM a son propre tableau de bord. « Profil » reste commun.
Une entreprise qui n'a que le CRM arrive sur `/crm`.

**Côté code.** Un **espace** (`workspace`) regroupe des modules pour le menu :
`appels-offres` = `veille` + `reponse`, `crm` = `crm`. L'espace ne sert qu'à l'affichage. Les droits restent
ceux des modules (`require_module` côté API, `module_disabled` côté écran).

## 3. Le module « crm » dans Pilao

- Une entrée `crm` (« CRM ») dans `MODULES` (`apps/api/app/modules.py`), sans action payante au lot 1.
  Le registre l'annonçait déjà : « Adding a module later (a CRM, stock) means … one entry to MODULES ».
- Côté écran : `ModuleKey` reçoit `"crm"`, ainsi que les entrées du menu et `MODULE_KEYS` / `moduleName`.
  L'admin (lots 3 et 4) le montre de lui-même dans les modules d'une entreprise et d'une formule.
- Le CRM **n'est pas** dans les modules par défaut. Il s'active par formule ou entreprise par entreprise dans
  l'admin.
- Toutes les routes de l'API sont sous `/crm/...` et gardées par `require_module("crm")`. Toutes les tables
  portent `org_id`, et toutes les requêtes filtrent par `org_id`.
- Aucun appel d'IA au lot 1, donc aucun crédit dépensé.
- Profil d'une entreprise qui n'a que le CRM : il montre l'identité, le logo, les taux et « Ma liste de prix ».
  Les tiroirs qui ne servent qu'au mémoire (moyens humains, matériel, références, certifications) restent
  cachés sans le module « reponse ».

## 4. Clients

**Liste (`/crm/clients`).**
- Filtres : Tous · Entreprises · Acheteurs publics · Particuliers · Avec contrat. Une recherche porte sur le
  nom, la ville, le contact et le SIRET.
- Colonnes : nom (avec son type), ville, téléphone, devis en cours, contrats actifs, signé HT (devis acceptés
  plus contrats actifs sur un an).
- Boutons : « Nouveau client » et « Importer mes clients ».

**Fiche (`/crm/clients/[id]`).**
- En-tête : nom, type, SIRET, adresse, téléphone, e-mail, notes.
- Contacts : plusieurs personnes, avec nom, fonction, e-mail et téléphone (par exemple le gestionnaire et le
  comptable).
- Adresses d'intervention : les bâtiments ou sites du client, avec un nom et une adresse. Les contrats y sont
  rattachés, et les chantiers du lot 2 aussi.
- Historique : une seule liste, du plus récent au plus ancien, qui réunit les devis, les contrats, les
  dossiers d'appels d'offres reliés et les notes datées.
- Boutons « Nouveau devis » et « Nouveau contrat », préremplis avec ce client.

**Mieux que le modèle.**
- Création par le SIRET ou le nom de l'entreprise : Pilao interroge l'annuaire des entreprises
  (`recherche-entreprises.api.gouv.fr`, déjà branché pour l'inscription) et remplit la raison sociale,
  l'adresse et le SIRET. Pour un particulier, la saisie est libre.
- « Importer mes clients » : l'utilisateur dépose un fichier Excel ou CSV. Pilao reconnaît les colonnes
  usuelles (Nom, SIRET, Contact, E-mail, Téléphone, Adresse, Code postal, Ville), montre un aperçu, puis
  ajoute les clients. Il signale les doublons (même SIRET, ou même nom dans la même ville) au lieu de les
  créer deux fois.

**Type de client** : `company` (entreprise), `public` (acheteur public), `individual` (particulier).

## 5. Devis

**Un seul registre de devis.** Un devis du CRM et un devis de consultation (ADR-052, 056, 057) sont la même
chose : un `Quote`. Ils partagent la même numérotation (D-AAAA-NNNN, ou le numéro de l'entreprise qui suit
son dernier numéro saisi), le même Word / PDF et les mêmes lignes. Ce qui change :

- Un devis peut exister **sans dossier**. `quotes.bid_id` devient facultatif, et `quotes.client_id` relie le
  devis au client. Un devis sans dossier a ses lignes dans `added_lines` (le devis forfaitaire d'ADR-057). Son
  document prend le client, le contact et l'objet du devis lui-même, plus ceux du dossier.
- Un devis a désormais une **étape commerciale** (`stage`), distincte de l'état de fabrication du document
  (`status` : drafting / ready / error). Les étapes : Brouillon · Envoyé · Accepté · Perdu. On note la date
  d'envoi, la date de décision et, pour un devis perdu, la raison (prix, délai, concurrent, sans suite,
  autre).
- Les devis des consultations apparaissent dans la liste du CRM. Leur client est trouvé, ou créé, à partir
  de l'acheteur du dossier : même SIRET, sinon même nom. Le devis garde son lien vers le dossier.

**Liste (`/crm/devis`).**
- Chiffres en haut : en attente (nombre et montant HT), acceptés cette année (HT), taux de réussite sur
  12 mois (acceptés ÷ (acceptés + perdus)), marge moyenne des devis acceptés qui ont leurs coûts.
- Filtres par étape. Colonnes : numéro, client, objet, date, valable jusqu'au, montant HT, marge %, étape.
- Un devis envoyé reste « Envoyé ». La liste le signale « À relancer » quand il attend depuis plus de
  7 jours, et « Expiré » quand sa date de validité est passée.

**Écran d'un devis (`/crm/devis/[id]`).**
- Choix du client et d'une adresse d'intervention, objet, validité, TVA.
- Lignes : saisies à la main, reprises de « Ma liste de prix », ou en heures au taux horaire du profil.
  « Garder dans ma liste de prix » reste possible (ADR-057).
- Boutons : « Télécharger » (Word, PDF), « Marquer comme envoyé », « Accepté », « Perdu ».
- « Accepté » sur un devis d'entretien régulier propose « Créer le contrat », prérempli avec le client,
  l'adresse et le montant.

**Marge, mieux que le modèle.**
- Chaque ligne peut avoir un **coût de revient** unitaire.
- Une ligne en heures le calcule seule avec le **coût horaire chargé** du profil (nouveau champ à côté du
  taux horaire, dans `pricing_rates`).
- « Ma liste de prix » reçoit un coût facultatif par prestation.
- La marge s'affiche seulement si toutes les lignes ont leur coût. Sinon, Pilao affiche « coûts à compléter »
  et jamais un chiffre inventé.
- La marge n'apparaît jamais sur le document remis au client.

**Envoi.** Au lot 1, l'utilisateur télécharge le PDF et l'envoie lui-même, puis clique « Marquer comme
envoyé ». L'envoi par e-mail depuis Pilao viendra plus tard, avec le service d'e-mails.

## 6. Contrats d'entretien

Un contrat représente une prestation récurrente vendue pour une durée : le nettoyage de bureaux trois fois
par semaine, la vitrerie une fois par mois.

- Champs : numéro (C-AAAA-NNNN, modifiable comme celui des devis), client, adresse d'intervention, objet,
  fréquence (n passages par semaine, mois ou an, et un texte libre), prix HT par an, facturation (mensuelle,
  trimestrielle ou annuelle), début, durée ou date de fin, reconduction tacite et préavis en jours, devis
  d'origine ou dossier d'appel d'offres d'origine, notes.
- États : Actif · En pause · Arrêté.
- Liste (`/crm/contrats`) : chiffres en haut (contrats actifs, total récurrent par an, à renouveler dans les
  90 jours), filtres par état, colonnes numéro, client, site, fréquence, prix par an, échéance, état.
- **Mieux que le modèle.** Pilao calcule la **date limite de résiliation** (échéance − préavis). Le tableau
  de bord prévient 30 jours avant cette date : c'est le moment de revoir le prix ou de relancer le client.
- Les passages réalisés et prévus, et leur suivi, appartiennent au lot 2 (Exécution).

## 7. Tableau de bord du CRM (`/crm`)

Il comporte quatre cartes chiffrées, puis une liste « À traiter » où chaque ligne mène à l'écran où agir :

- **Cartes** : devis en attente (nombre et HT), acceptés ce mois (HT), contrats actifs (total par an), taux
  de réussite sur 12 mois.
- **À traiter** :
  - les devis à relancer (envoyés depuis plus de 7 jours) ;
  - les devis qui expirent dans les 7 jours ;
  - les contrats dont la date limite de résiliation tombe dans les 30 jours ;
  - les marchés gagnés sans contrat (avec le module « reponse »).
- Un tableau de bord vide montre trois premiers pas : « Ajouter un client », « Importer mes clients »,
  « Faire un devis ».

## 8. Le lien avec les appels d'offres

C'est ce qui rend Pilao meilleur qu'un CRM seul. Chaque point ne s'affiche que si l'entreprise a les deux
modules.

- **Marché gagné → contrat.** Quand un dossier passe à « Gagné », sa carte « Prochaine étape » (ADR-053)
  propose « Créer le contrat dans le CRM ». Le contrat est prérempli avec l'acheteur devenu client, l'objet,
  le montant déposé (`submitted_amount_cents`) et l'adresse d'exécution.
- **Acheteur → client.** L'acheteur d'un dossier est retrouvé ou créé comme client du type « Acheteur
  public » (ou « Entreprise » pour une consultation), avec le contact du dossier. Le dossier apparaît dans
  l'historique du client.
- **Devis de consultation.** Il est dans la liste des devis (voir §5).
- Les données restent celles de l'entreprise (`org_id`). Rien ne passe d'une entreprise à l'autre.

## 9. Données (nouvelles tables et changements)

Toutes les tables portent `org_id`, `created_at` et `updated_at`. Une migration Alembic par changement.

| Table | Rôle et champs principaux |
|---|---|
| `crm_clients` | `kind` (company / public / individual), `name`, `siret`, `address_line`, `postal_code`, `city`, `phone`, `email`, `notes`, `archived_at`, `created_by` |
| `crm_contacts` | `client_id`, `name`, `role`, `email`, `phone` |
| `crm_sites` | `client_id`, `name`, `address_line`, `postal_code`, `city` |
| `crm_notes` | `client_id`, `body`, `author_id` (notes datées de l'historique) |
| `crm_contracts` | `client_id`, `site_id`, `year`, `seq`, `custom_number`, `title`, `frequency_count`, `frequency_period` (week / month / year), `frequency_note`, `annual_price_cents`, `billing` (monthly / quarterly / yearly), `starts_on`, `ends_on`, `tacit_renewal`, `notice_days`, `status` (active / paused / stopped), `quote_id`, `bid_id`, `notes` |
| `quotes` (modifiée) | `bid_id` facultatif ; `client_id`, `site_id`, `title`, `stage` (draft / sent / accepted / lost), `sent_at`, `decided_at`, `lost_reason` ; dans les lignes, `cost_cents` facultatif |
| `bids` (modifiée) | `client_id` facultatif (le client du CRM relié au dossier) |
| `pricing_rates` (modifiée) | `labour_cost_cents` (coût horaire chargé) |
| `price_services` (modifiée) | `cost_cents` facultatif |

Montants en centimes HT, dates en UTC, affichage à l'heure de Paris.

## 10. Écrans et API

- **Écrans** : `/crm`, `/crm/clients`, `/crm/clients/[id]`, `/crm/devis`, `/crm/devis/[id]`,
  `/crm/contrats`, `/crm/contrats/[id]`. On reprend les briques de Pilao (cartes, tableaux, onglets, blocs à
  déplier) et ses couleurs, sans rien reprendre du dessin de Paperfix.
- **API** : `/crm/dashboard`, `/crm/clients` (avec la recherche SIRET et l'import),
  `/crm/clients/{id}/contacts|sites|notes`, `/crm/quotes`, `/crm/contracts`. Chaque route a son test `pytest`,
  qui vérifie aussi qu'une entreprise sans le module reçoit `module_disabled` et qu'une entreprise ne voit
  jamais les données d'une autre.
- **Documentation** : ADR-058 dans `docs/12-decisions.md`, une partie « Module 7 — CRM » dans `docs/04` (US-7.1 et suivantes), ticket dans
  `docs/10` (le suivi des devis prévu par P4-16 y est couvert), section 6 du `CLAUDE.md`.

## 11. Choix faits sans demander (à corriger si besoin)

1. Le CRM est un **module de Pilao** : même compte, même base, mêmes formules. On écarte une copie d'un
   autre CRM installée à côté et un CRM externe relié.
2. Les devis du CRM et ceux des consultations forment **un seul registre**, avec une seule numérotation.
3. Les montants des listes sont affichés **HT**. Le document du devis donne HT, TVA et TTC.
4. Au lot 1, le devis est **envoyé par l'utilisateur**, pas par Pilao.
5. Les **passages** des contrats sont reportés au lot 2.
6. Seuils : relance après **7 jours**, contrats à renouveler sur **90 jours**, alerte de préavis **30 jours**
   avant.
7. Le CRM n'est pas activé par défaut. On l'active dans l'admin, par formule ou par entreprise.

## 12. Hors du lot 1

Chantiers, passages, agenda, heures sur téléphone, matériaux (lot 2). Factures, encaissements,
statistiques, exports, facture électronique (lot 3). Commandes, listes à emporter, dépôt (lot 4). Envoi
d'e-mails depuis Pilao, signature en ligne du devis, application mobile, données d'exemple.

## 13. Tests et réussite

- Tests `pytest` pour chaque route : cas nominal, `module_disabled`, cloisonnement par `org_id`, numérotation
  partagée entre devis du CRM et devis de consultation, marge absente quand un coût manque, import avec
  doublons.
- Tests du front pour le menu :
  - un seul bloc ouvert à la fois, celui de la page affichée ;
  - avec un seul espace, menu à plat ;
  - une entreprise qui n'a que le CRM arrive sur `/crm`.
- Le lot est réussi quand une entreprise de nettoyage peut, sans quitter Pilao :
  - ajouter un client par son SIRET ;
  - lui faire un devis depuis sa liste de prix et voir la marge ;
  - le marquer envoyé, puis accepté ;
  - en tirer un contrat d'entretien ;
  - voir sur le tableau de bord ce qu'elle doit relancer.
