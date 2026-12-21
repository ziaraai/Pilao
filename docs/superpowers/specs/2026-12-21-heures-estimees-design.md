# Heures estimées : surfaces × cadences (P4-14, ADR-062) — conception

**Statut** : principe validé par Faycal le 21/12 (« Go » sur la proposition en cinq points). Suite de
l'ADR-049 (onglet « Prix »).

## 1. Pourquoi

Dans l'onglet « Prix », l'entreprise tape les heures de chaque ligne du fichier de l'acheteur. Pour les
trouver, elle relève à la main les surfaces et les fréquences du CCTP, les divise par ses cadences (m² par
heure), puis additionne zone par zone. C'est la partie la plus longue du chiffrage, et la plus sujette aux
erreurs. Pilao fait ce calcul et **propose** ; l'entreprise décide.

**Réussi si** : sur un marché du type Rillieux (un bâtiment par rubrique, une ligne par fréquence),
l'entreprise obtient en quelques minutes une proposition par ligne, avec le calcul visible, et ne corrige que
les écarts.

**Raté si** : une heure entre dans le fichier sans que l'entreprise l'ait voulu ; une proposition est fausse
sans que rien ne le montre (zone oubliée, cadence manquante, surface comptée deux fois) ; un chiffre de
l'entreprise vient de Pilao.

## 2. Règles

1. **Pilao ne propose aucune cadence.** L'entreprise saisit les siennes. Pilao suggère seulement des **noms**
   de types de locaux (« Bureaux », « Sanitaires »…).
2. **Rien n'est écrit sans un clic** (« Reprendre », « Reprendre toutes les heures »).
3. **Tout ou rien par ligne** : une ligne n'a de proposition que si **toutes** ses zones ont une surface, une
   cadence et, quand le calcul en a besoin, un nombre de passages. Sinon la ligne dit ce qui manque. Une
   proposition partielle ferait un prix trop bas.
4. Chaque zone lue garde sa **source** (fichier et page). Une surface qui n'est pas écrite à la page citée est
   écartée, et le nombre de zones écartées est dit.
5. Le mémoire ne reçoit que les heures reprises (déjà le cas : heures saisies), **jamais un prix**.
6. `org_id` partout ; les cadences d'une entreprise ne servent qu'à elle.

## 3. Façons de faire étudiées

- **A. Lire les surfaces du DCE, cadences de l'entreprise, rapprochement avec les lignes (retenue).** Une
  lecture par l'IA (1 crédit), un tableau corrigeable, un calcul fait par le serveur.
- B. Tout saisir à la main. Pas d'IA, mais le relevé des surfaces reste, et c'est lui qui prend le temps. Repris
  en complément : une zone s'ajoute à la main, sans crédit.
- C. Appliquer les cadences aux seules lignes au m². Simple, mais la plupart des DQE se chiffrent au jour, au
  mois ou au forfait, sans surface sur la ligne.
- Écartée d'office : laisser l'IA estimer les heures (règle 1 du projet).

## 4. Mes cadences (Profil → onglet des taux, sous « Taux horaires pour le chiffrage »)

- Une liste : **type de local** (texte, 80 caractères au plus) et **m² par heure** (0,1 à 100 000, deux décimales
  au plus), **60** lignes au plus. Pas deux fois le même nom (accents, majuscules et espaces ignorés).
- Le nom propose, à la frappe, les types courants : Bureaux, Circulations et halls, Escaliers, Sanitaires,
  Vestiaires et douches, Salles de classe, Salles de sport, Cuisines et réfectoires, Locaux techniques et
  réserves, Parkings, Vitrerie, Abords extérieurs. Un travail différent sur le même local est un autre type
  (« Salles de sport – lavage mécanisé »).
- « Enregistrer les cadences » remplace toute la liste. Visible avec le module « Réponse ».

## 5. Lire les surfaces (onglet « Prix »)

Carte **« Heures estimées »**, entre « Vos taux » et les fichiers de prix, dès qu'un fichier de prix est lu
(les zones se rattachent à ses lignes). Même chose dans une consultation : l'onglet est le même.

**Avant la lecture** : une phrase d'explication, « Lire les surfaces » (action payante `surface_read`, 1 crédit
par défaut, réglable dans l'admin comme les autres) et « Ajouter une zone à la main ».

**Ce qui est lu** : les pages du dernier DCE prêt, sauf RC, CCAP et acte d'engagement (CCTP, annexes, autres, et
les fichiers de prix, qui portent parfois les surfaces) ; tous les documents si ceux-là n'ont aucune surface (petit
marché en un seul document, « RC valant CCTP »). Seules partent les pages où une surface est écrite
(« m² », « m2 », « surface », « superficie »), la page qui suit chacune (un tableau continue), et celles où une
fréquence est écrite (« fois par », « quotidien », « hebdomadaire », « mensuel », « passage »…). **Un seul appel**, pour
que l'IA voie ensemble les surfaces d'une annexe et les fréquences du CCTP : **120 000** caractères au plus, les
pages de surfaces d'abord. Au-delà : « DCE très long : une partie n'a pas été lue. Vérifiez qu'aucune zone ne
manque. » Aucune surface écrite nulle part : refus **avant** de prendre le crédit (« Pilao n'a trouvé aucune surface
écrite dans ce DCE : ajoutez les zones à la main. »).

**Ce que l'IA rend**, par zone (un local, ou un groupe de locaux, pour **un** travail à **une** fréquence) : site,
local, type, surface telle qu'écrite, fréquence telle qu'écrite, la même en nombres (`times` fois par
`week`/`month`/`quarter`/`half`/`year`/`once`, `weeks` semaines par an si c'est écrit), ligne de prix, fichier et
page. Le type reprend mot pour mot une cadence de l'entreprise quand elle convient, sinon un nom court de la
liste du § 4. Une fréquence sans nombre écrit (« quotidien » sans dire combien de jours) reste sans nombre.

**Ce que le serveur vérifie** : fichier et page existent ; la surface est écrite sur la page ; le local y est
(70 % des mots, comme pour les lignes d'un document) ; une ligne « total » ou « sous-total » est écartée ; la
même zone (site, local, type, surface, fréquence) dans un **autre** fichier n'est comptée qu'une fois (deux
bureaux de 12 m² du même fichier restent deux) ; la ligne de prix existe. Une zone sans surface écrite est gardée,
« surface à saisir ». **400** zones au plus.

Échec, interruption, file d'attente : crédit rendu, message, « Relancer la lecture » (comme les autres lectures).
**Relire** remplace les zones lues, corrections comprises, après confirmation ; les zones ajoutées à la main
restent. Pas de lecture nouvelle tant qu'une lecture est en cours (un double clic ne paie qu'une fois). Un DCE
complété ou remplacé après la lecture : « Le DCE a changé depuis cette lecture : relisez les surfaces. »

## 6. Le tableau des zones

Rangé par site (chaque site se déplie ; ouvert s'il est seul). Par zone : local, type (liste : cadences de
l'entreprise et types déjà vus), surface, fréquence, passages par an, ligne de prix (liste ou « Aucune »), source
(« CCTP.pdf, p. 12 » ou « ajoutée à la main »), « Retirer ». Chaque changement est enregistré aussitôt.

- **Passages par an** = `times` × semaines (52 si rien n'est écrit), × 12, × 4, × 2, × 1 ; « une fois » = 1. Modifiable.
- **Cadences à saisir** : au-dessus du tableau, les types sans cadence, chacun avec sa case m²/h. « Enregistrer »
  les ajoute au Profil. C'est le chemin normal la première fois.
- En tête : « 38 zones · 12 450 m² · environ 1 620 h par an » (heures des zones complètes seulement ; « N zones à
  compléter » sinon). Les m² sont ceux des zones, un local à deux travaux compte deux fois : le mot est « m² à
  traiter ».

## 7. Le calcul

Pour une zone : `h = surface ÷ cadence` (un passage). Pour une ligne et ses zones :

| Unité de la ligne | Heures par unité |
|---|---|
| jour, nuit, passage, intervention, visite | Σ h × (passages de la zone ÷ passages de la zone la plus fréquente) |
| semaine, mois, trimestre, semestre | Σ h × passages par an ÷ 52, 12, 4, 2 |
| an | Σ h × passages par an |
| forfait, ensemble, global | en quantité 1 ou absente : l'année ; en quantité 12 : le mois ; sinon non reconnu |
| m² (et « m²/mois », « m²/an ») | le résultat de la période (un passage si rien n'est dit) ÷ total des m² de ses zones |
| « u », vide, toute autre | pas de proposition : la ligne montre les heures par passage et par an, à saisir soi-même |

L'unité comprise est toujours écrite avec la proposition (« 3,2 h par jour », « 27 h par mois »).

- Exemple : une ligne « par jour » qui couvre les sols chaque jour (5/semaine) et les vitres chaque mois compte
  les vitres pour 12/260 par jour.
- Sur une ligne au passage, si toutes ses zones ont la même fréquence écrite, le nombre de passages n'est pas
  nécessaire.
- Arrondi : 2 décimales, 4 sur une ligne au m² ou sous 0,05 h. Au-delà de 10 000 h, ou à 0 : pas de proposition.
- Lignes à l'heure, rubriques mises de côté : ni zone ni proposition. Une option se propose comme une ligne.

## 8. Sur les lignes du fichier de prix

Sous la case des heures : **« Proposé : 3,2 h »**, « Reprendre », et « Voir le calcul » (« Salle 900 m² ÷ 600 m²/h
= 1,5 h · Sanitaires 80 m² ÷ 80 m²/h = 1 h »). Proposition égale à l'heure tapée : « Égal à l'estimation ». Il
manque quelque chose : « Estimation : cadence « Sanitaires » à saisir ». Une ligne sans zone ne montre rien.

- « Reprendre » remplace ce qui est tapé sur cette ligne (heures ou prix). La même ligne d'un autre fichier du
  dossier suit (BPU et DQE), comme pour une heure tapée.
- **« Reprendre toutes les heures (12 lignes) »**, dans la carte : remplit seulement les lignes **vides**. Jamais une
  heure tapée, un prix tapé ou un prix de « Ma liste de prix ».
- Après une reprise, un changement de surface ou de cadence ne change **pas** l'heure de la ligne ; la nouvelle
  proposition s'affiche à côté.

## 9. Construction

- **Données** (migration 0042) : `productivity_rates` (org, nom, m² par heure, position) ; `surface_reads` (une par
  dossier : statut `reading`/`ready`/`error`, erreur, avertissements, `rows` JSONB, auteur). Une zone garde la
  **référence** de sa ligne : la clé rubrique + désignation déjà partagée entre fichiers jumeaux, suivie de
  « #2 », « #3 » quand plusieurs lignes d'un même fichier ont la même clé.
- **Règles pures** : `domain/surface_hours.py` (vérification, passages, calcul, références).
- **IA** : tâche `surface_read` (modèle d'extraction par défaut, réglable dans l'admin), prompt
  `prompts/lecture_surfaces.md`, réponse validée par Pydantic, journalisée, remboursée en cas d'échec, balayée
  si elle reste bloquée.
- **API** (module « Réponse ») : `GET`/`PUT /profile/cadences` (toute la liste), `POST /profile/cadences`
  (ajoute ou corrige quelques cadences, depuis le dossier) ; `POST /bids/{id}/surfaces/read` ;
  `PUT /bids/{id}/surfaces` (toutes les zones) ; `POST /bids/{id}/surfaces/apply`. Les trois dernières rendent la
  réponse de `GET /bids/{id}/prices`, qui gagne `cadences`, `surfaces` et, par ligne, `estimate`.
- **Écran** : `components/dossier/surfaces.tsx`, `components/profile/cadences.tsx`, `lib/surfaces.ts`. Les heures
  acceptent 4 décimales (lignes au m²).

## 10. Hors de ce lot

Cadences lues dans un fichier de l'entreprise ; cadences proposées par Pilao ; déplacements, encadrement et temps
non productifs (à mettre dans le taux ou à la main) ; planning des agents tiré des surfaces ; surfaces données au
mémoire ; lecture des plans.

## 11. Vérifications

Tests des règles pures (chaque unité, fréquences mêlées, zone incomplète, doublons entre fichiers, totaux) ; tests
des routes (crédit pris et rendu, double clic, autre entreprise, module coupé, jumeaux, « Reprendre » qui n'écrase
rien) ; un test du prompt ; parcours navigateur : cadences manquantes saisies, proposition reprise, fichier rempli.
