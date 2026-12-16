# Module CRM, lot 2 : Exécution (équipe, passages, chantiers, planning, page de l'agent)

Date : 16/12/2026. Statut : conception présentée à l'utilisateur, qui a dit « continuez ce qu'il reste. Ok. ».
S'appuie sur le lot 1 (`2026-12-16-module-crm-lot1-ventes-design.md`, ADR-058), en ligne.

## 1. Intention

Le lot 1 vend le travail (clients, devis, contrats). Le lot 2 sert à **le faire** :

- planifier les passages des contrats d'entretien et les chantiers ponctuels ;
- savoir chaque jour qui va où, et ce qui est fait ;
- recueillir les heures réelles depuis le téléphone des agents, **sans application et sans mot de passe** ;
- noter les produits utilisés.

**Mieux que le modèle (Paperfix).** Pilao montre la **marge réelle** de chaque contrat et de chaque chantier
(heures pointées × coût horaire, plus les produits) à côté de la marge prévue au devis. Pour un contrat né d'un
marché gagné, les heures pointées se comparent aux heures du chiffrage du dossier (ADR-049).

**Hors du lot 2.** Factures, encaissements, export des heures pour la paie (lot 3). Commandes aux fournisseurs,
stock, listes à emporter (lot 4). Envoi de SMS par Pilao (le gérant envoie le lien depuis son téléphone).

**À ne jamais faire (anti-objectifs).**
- Aucune géolocalisation : Pilao enregistre l'heure, jamais la position.
- L'agent ne voit jamais un prix, une marge, un coût, ni un autre client que ceux de ses passages.
- Le lien d'un agent ne donne accès qu'à ses propres passages et se coupe à tout moment.

## 2. Ce qui existe et ce qui manque

- Le profil compte les effectifs par qualification (`human_resources` : « 4 agents de service »), pour le
  mémoire. Il ne connaît pas les personnes. → nouvelle table des **agents**.
- Un contrat dit « 3 passages par semaine » (`frequency_count`, `frequency_period`, texte libre), sans jours,
  heures ni équipe. → nouveau **rythme** du contrat.
- Le coût horaire chargé existe (`pricing_rates.labour_cost_cents`, lot 1).
- Les tâches planifiées passent par `app/workers/cron.py` (rq cron).
- Les liens sans compte existent déjà sous forme de jeton haché (`hash_token`, `new_token`, mot de passe
  oublié).
- La session de base de données se cloisonne par entreprise avec `scope_session(db, org_id)`.

## 3. Le menu du CRM

```
▾ CRM
    Tableau de bord
    Planning          ← nouveau : « Aujourd'hui » et « Semaine »
    Clients
    Devis
    Contrats
    Chantiers         ← nouveau
    Équipe            ← nouveau
```

## 4. Équipe (`/crm/equipe`)

**Agents.** Nom, téléphone, qualification (texte libre, par exemple « Agent de service »), coût horaire
facultatif. Sans coût propre, l'agent prend le **coût horaire chargé** du profil. Un agent s'archive au lieu
d'être supprimé : ses heures passées restent.

**Le lien de l'agent.**
- Bouton « Créer le lien ». Pilao montre le lien **une seule fois**, avec trois boutons : « Copier »,
  « Envoyer par SMS » (`sms:` avec le texte prêt) et « Envoyer par WhatsApp » (`https://wa.me/?text=…`). Ces
  boutons ouvrent le téléphone ou l'ordinateur du gérant : Pilao n'envoie rien lui-même.
- Pilao ne garde que l'empreinte du jeton (comme les liens de mot de passe). Pour renvoyer un lien perdu, on
  clique « Nouveau lien », et l'ancien cesse de marcher.
- « Couper le lien » le désactive sans en créer d'autre. Archiver un agent coupe aussi son lien.
- Le lien ne marche que si l'entreprise a le module CRM et n'est pas suspendue.

**Produits.** Sur la même page, un second onglet « Produits » : nom, unité (litre, flacon, rouleau, pièce…),
coût unitaire HT. Ces produits servent à noter ce qui a été utilisé (section 8). Un produit s'archive.

## 5. Le rythme d'un contrat et ses passages

**Rythme.** Sur la fiche d'un contrat, une carte « Passages » :
- une ou plusieurs **plages** : jour de la semaine, heure de début, durée prévue (en minutes, affichée en
  heures), agents habituels (un ou plusieurs) ;
- « Toutes les N semaines » (1 par défaut ; 2 = une semaine sur deux ; 4 ≈ une fois par mois ; 13 = une fois
  par trimestre ; 52 = une fois par an). La semaine de départ est celle de la date de début du contrat ;
- **jours fériés** : « Pas de passage » (par défaut) ou « Passage maintenu ». Les jours fériés français sont
  calculés (fixes, plus lundi de Pâques, Ascension, lundi de Pentecôte).

**Passages créés à l'avance.** Pilao crée les passages du rythme sur **8 semaines glissantes** :
- aussitôt que le rythme est enregistré, puis chaque nuit (tâche planifiée) ;
- jamais avant le début du contrat ni après sa fin (sauf reconduction tacite : on continue) ;
- jamais en double (un passage est identifié par sa plage et la date qu'elle donne) ;
- un contrat **En pause** ou **Arrêté** ne crée plus de passages, et ses passages futurs qui n'ont été ni
  modifiés ni pointés sont retirés. Revenir à « Actif » les recrée.
- Changer le rythme retire les passages futurs non modifiés et non pointés, puis recrée selon le nouveau
  rythme. Un passage modifié à la main (date, heure, agents) ou pointé n'est jamais retiré par Pilao.

**Passage ponctuel.** « Ajouter un passage » sur le contrat : date, heure, durée, agents (par exemple une
remise en état annuelle prévue au contrat).

**États d'un passage.** Prévu · Fait · Annulé. À l'écran, un passage prévu s'affiche aussi :
- **En cours** quand un agent a pointé son arrivée et pas encore son départ ;
- **En retard** quand l'heure de début est passée de plus de 15 minutes sans aucune arrivée.

Un passage devient **Fait** quand tous ses agents ont pointé leur départ, ou quand le bureau le marque fait.

## 6. Chantiers (`/crm/chantiers`)

Un chantier est un travail ponctuel : remise en état, fin de travaux, nettoyage après sinistre.
- Champs : client, adresse d'intervention, objet, devis d'origine, notes, état (Prévu · En cours · Terminé ·
  Annulé).
- Il a une ou plusieurs **dates** : ce sont des passages (même table, mêmes agents, même pointage).
- Il se crée à la main, ou depuis un **devis accepté** (« Planifier le chantier », à côté de « Créer le
  contrat » dans le panneau d'étape du devis). Le chantier reprend le client, l'adresse et l'objet. Un
  deuxième clic rouvre le chantier existant.
- L'état suit les passages : En cours dès le premier pointage ; Terminé quand le bureau clique « Terminer le
  chantier » (les passages encore prévus sont alors annulés).
- Liste : filtres À venir · En cours · Terminés · Tous ; colonnes client, objet, prochaine date, heures
  pointées, état.

## 7. Planning (`/crm/planning`)

**Aujourd'hui** (onglet par défaut) : les passages du jour, par heure. Pour chacun : heure, client et adresse,
contrat ou chantier, agents, état (À venir, En cours, Fait, En retard, Annulé), heures pointées. Un résumé en
haut : n passages, n faits, n en cours, n en retard.

**Semaine** : une grille jours × agents sur ordinateur (une ligne « Sans agent » pour les passages non
attribués), une liste par jour sur téléphone. Semaine précédente / suivante. Filtre par agent.

**Un passage** s'ouvre dans un panneau :
- date, heure, durée, agents → « Enregistrer » (le passage est alors « modifié à la main ») ;
- « Annuler ce passage » / « Rétablir » ;
- note du bureau (visible de l'agent : « clé chez le gardien ») ;
- pointage de chaque agent (arrivée, départ), corrigeable par le bureau ; la correction est marquée ;
- note de l'agent ; produits utilisés (ajout, retrait).

## 8. La page de l'agent (`/a/[jeton]`, sans connexion)

Page faite pour le téléphone, hors du cadre de l'application (pas de menu), `noindex`.

```
Mardi 17 décembre — Bonjour Karim
┌──────────────────────────────────┐
│ 07:00 – 09:00  Syndic Les Tilleuls │
│ 12 rue des Lilas, Lyon  (Itinéraire) │
│ Avec : Nadia                       │
│ Note : clé chez le gardien         │
│ [ J'arrive ]                       │
└──────────────────────────────────┘
Demain · Jeudi …
```

- Les passages de l'agent : aujourd'hui, puis les 6 jours suivants. Rien d'avant hier.
- « J'arrive » enregistre l'heure d'arrivée ; ensuite « Je pars » enregistre l'heure de départ. Un appui en
  double ne change pas l'heure déjà enregistrée. On ne pointe qu'un passage du jour (ou de la veille, pour un
  départ après minuit).
- Après « Je pars » : « Ajouter une note » et « Produits utilisés » (choix dans la liste des produits,
  quantité). L'agent peut corriger sa note et ses produits le jour même.
- Ce qu'il voit : heure, client, adresse (lien d'itinéraire vers une carte), collègues du passage (prénom et
  nom), note du bureau. **Jamais** : prix, coûts, marges, téléphone ou e-mail du client.
- Lien coupé ou inconnu : « Ce lien ne fonctionne plus. Demandez un nouveau lien à votre responsable. »
- **Sans réseau** (cave, parking souterrain) : la page déjà ouverte reste lisible. Un appui sur « J'arrive » ou
  « Je pars » est gardé sur le téléphone avec **l'heure de l'appui**, affiché « En attente d'envoi », puis envoyé
  dès que le réseau revient. Le serveur accepte cette heure si elle tombe le jour du passage (ou la veille pour
  un départ après minuit), n'est pas dans le futur et date de moins de 24 heures ; sinon il prend l'heure de
  réception.

## 9. Marge réelle et heures

**Contrat** (carte « Suivi » sur la fiche) :
- heures prévues par mois (rythme × durée × nombre d'agents ÷ N semaines, ramené au mois) ;
- heures pointées sur les 12 derniers mois (ou depuis le début) et sur le mois en cours ;
- coût réel = heures pointées × coût horaire de chaque agent (ou coût chargé) + produits utilisés ;
- chiffre d'affaires de la période = prix annuel HT × jours de la période ÷ 365 ;
- **marge réelle** = (chiffre d'affaires − coût réel) ÷ chiffre d'affaires. Si un agent n'a pas de coût et que
  le coût chargé manque : « coûts à compléter », jamais un chiffre inventé ;
- marge prévue au devis d'origine, quand il y en a une ;
- contrat né d'un marché : « Heures du chiffrage : N h » (total des heures du bordereau du dossier, ADR-049),
  à côté des heures pointées sur 12 mois.

**Chantier** : heures vendues (lignes en heures du devis d'origine), heures pointées, coût réel, montant HT du
devis, marge réelle.

## 10. Tableau de bord du CRM

« À traiter » reçoit deux sortes de lignes :
- **Passages non pointés** : passages des 7 derniers jours (avant aujourd'hui) encore « Prévu » → mène au
  passage dans le planning ;
- **Passages sans agent** dans les 7 prochains jours → mène au passage.

Une carte chiffrée « Aujourd'hui » s'ajoute : n passages, dont n faits.

## 11. Données

Nouvelles tables (toutes avec `org_id`, cloisonnées comme le lot 1) :
- `crm_agents` : nom, téléphone, qualification, `hourly_cost_cents`, `archived_at`, `link_token_hash`
  (unique, facultatif), `link_created_at`.
- `crm_products` : nom, unité, `cost_cents`, `archived_at`.
- `crm_slots` : `contract_id`, jour de la semaine (0 = lundi), heure de début, durée en minutes, agents
  habituels (liste d'identifiants).
- `crm_projects` (chantiers) : client, adresse, objet, `quote_id`, état, notes.
- `crm_visits` (passages) : `contract_id` **ou** `project_id` (un seul des deux), date (jour de Paris), heure
  de début, durée en minutes, état (`planned`, `done`, `cancelled`), `slot_id` et `slot_date` (la date que la
  plage a donnée, pour ne jamais créer deux fois le même passage), `edited` (modifié à la main), note du
  bureau, note de l'agent.
- `crm_visit_agents` : passage, agent, arrivée, départ (UTC), `corrected` (corrigé par le bureau).
- `crm_usages` : passage, produit, quantité, agent (facultatif).

Sur `crm_contracts` : `every_weeks` (1 par défaut) et `holidays` (`skip` ou `keep`).

Dates en UTC en base pour les pointages ; le jour et l'heure d'un passage sont ceux de Paris.

## 12. Règles de sécurité

- Les routes du bureau sont sous `/crm/...` avec `require_module("crm")`.
- Les routes de l'agent sont sous `/agent/{jeton}/...`, sans cookie de session. Le jeton est cherché par son
  empreinte, puis la session est cloisonnée sur l'entreprise de l'agent (`scope_session`). Entreprise
  suspendue ou sans CRM : même réponse qu'un lien coupé (404).
- Un agent ne peut pointer, noter ou déclarer des produits que sur un passage où il est affecté.
- Aucun prix, coût ni marge dans les réponses de l'agent (des tests le vérifient).

## 13. Décisions prises par Claude (à revoir si besoin)

1. Les passages sont **enregistrés à l'avance** sur 8 semaines glissantes (plutôt que calculés à la volée) :
   chaque exception (déplacement, remplacement, pointage) se rattache simplement à une ligne.
2. Le rythme est **hebdomadaire avec « toutes les N semaines »**. Un rythme « le 15 de chaque mois » n'existe
   pas : on prend « toutes les 4 semaines » ou on ajoute les passages à la main.
3. Jour férié : « pas de passage » ou « maintenu ». « Décaler » n'est pas automatique : le bureau déplace le
   passage dans le planning.
4. Le lien de l'agent n'est montré qu'à sa création ; un lien perdu se remplace.
5. Les produits se rangent dans « Équipe », onglet « Produits », pour rester dans le CRM.
6. Pas de géolocalisation, pas de photo au lot 2.
7. Archiver un agent le retire des plages des contrats et des passages futurs non pointés : ces passages
   deviennent « sans agent » et apparaissent dans « À traiter ».
8. Un passage sans adresse d'intervention montre l'adresse du client.
9. Limites : 14 plages par contrat, 10 agents par passage, 30 lignes de produits par passage, 500 agents et
   500 produits par entreprise.
10. Tous les utilisateurs de l'entreprise (administrateurs ou non) gèrent l'équipe et le planning, comme au
    lot 1.
