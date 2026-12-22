# « Tous les DCE » : la bibliothèque des DCE dans l'administration

Demande du 22/12 : « un robot qui nous ramène directement les DCE de toutes les annonces », dans l'administration
(« la page sera l'accès à partir de l'admin »), pour les télécharger et les analyser à la main. On commence par le
nettoyage ; d'autres sites et métiers s'ajoutent selon ce que cela donne.

## 1. But, et ce que ce n'est pas

- **But** : l'administrateur a, chaque matin, le DCE de chaque annonce ouverte de son métier : pris par le robot quand
  c'est permis, sinon pris par lui en quelques secondes ; et il les télécharge tous d'un coup.
- **Réussi quand** : en nettoyage (environ 6 annonces ouvertes par jour ouvré), l'administrateur ne fait à la main que
  les sites à captcha, sans chercher ni la page, ni la référence, ni où ranger le fichier.
- **Ce que ce n'est pas** : pas de captcha contourné, ni de robot sur un site qui l'interdit ; pas de DCE donné aux
  entreprises clientes (Q17 : à faire vérifier par un juriste) ; pas d'analyse automatique ; aucun crédit.

## 2. Ce que disent les annonces (mesuré le 22/12, BOAMP, 31 jours, avis encore ouverts)

| Site du DCE | Nettoyage (136) | BTP (1 343) | Toutes (5 331) |
|---|---|---|---|
| PLACE et Atexo | 44 (dont 22 avec lien direct) | 330 (200) | 1 552 (867) |
| AWS | 52 (51 liens directs) | 547 | 1 864 |
| achatpublic | 10 | 131 | 509 |
| e-marchespublics | 10 | 101 | 362 |
| marches-securises | 9 (accueil seulement) | 83 | 348 |
| Autres, ou sans lien | 11 | 151 | 696 |

Recompté le même jour avec la règle de Pilao (`trades_of`), sans les doublons : **194 avis de nettoyage ouverts** au BOAMP,
toute la France et l'outre-mer (179 parus en 31 jours, 15 plus anciens), et 31 autres seulement au TED, soit environ 225.
Le tableau ci-dessus, fait avant cette règle, est donc trop bas. En un an, 2 833 avis ont « nettoyage » dans l'objet,
résultats compris.

Les avis eForms portent la référence de l'acheteur (`cac:ProcurementProject/cbc:ID`, « DAF_2026_000598 ») : elle
permet de chercher la consultation quand l'avis ne donne que l'accueil du site. 386 avis n'ont pas de code CPV.

## 3. Approches

1. **Page d'administration, robot sur le serveur** (retenue par l'utilisateur) : rien à installer, le robot travaille la
   nuit ; les fichiers des sites à captcha se déposent à la main.
2. Programme sur l'ordinateur : range seul le fichier téléchargé, mais à installer, et ordinateur allumé. Écartée par
   l'utilisateur.
3. Acheter les DCE à un agrégateur : couverture plus large, coût, contrat. À revoir si la part à la main gêne.

## 4. Ce que fait l'administrateur

Page `/admin/dce`, « Tous les DCE », dans le menu après « Plateformes des DCE ».

- **Filtres** : métier (Nettoyage, BTP, Autres métiers) et période de publication (7, 30, 90 jours ; 30 au départ).
- **Trois chiffres** : « À prendre à la main », « Récupérés » (nombre et taille), « En attente du robot ».
- **« Le robot prend »** : un interrupteur par métier (Nettoyage activé au départ, les deux autres non).
  « Lancer le robot maintenant ».
- **À prendre à la main**, la date limite la plus proche d'abord. La première est ouverte : objet, acheteur, référence
  (à copier), date limite, site, l'aide-mémoire du site (le même que dans un dossier), « Ouvrir la page », la zone de
  dépôt, « Passer ». Un fichier déposé est enregistré aussitôt et la suivante s'ouvre. Un échec du robot arrive ici avec
  sa raison.
- **Récupérés** : objet, acheteur, date limite, site, « Robot » ou « À la main », date, taille, « Télécharger ».
- **En attente du robot** et **Passées** (« Remettre dans la liste »).
- **« Tout télécharger »** : un ZIP, un dossier par annonce (« 2027-01-21 - Ville de Lyon - Nettoyage des locaux »), et
  `liste.xlsx` avec toutes les annonces du filtre, récupérées ou non. « Seulement les nouveaux » (coché) : ceux qui
  n'ont pas encore été téléchargés ainsi ; un téléchargement interrompu ne les marque pas.

## 5. Le robot

- **Quoi** : les avis ouverts (date limite à venir ou inconnue), pas les doublons BOAMP / TED ni les attributions, des
  métiers activés, sur un site Atexo connu ; lien direct, ou référence cherchée sur le site (§ 6).
- **Quand** : chaque soir à 20 h 10 UTC, jusqu'à 5 h UTC au plus ; « Lancer maintenant » : deux heures au plus.
- **Un à la fois** : une tâche prend un DCE puis se remet dans la file. Le serveur n'a qu'un travailleur : l'analyse d'un
  client attend donc au plus un téléchargement. Une seule chaîne à la fois. Un site occupé par un dossier client passe
  après lui.
- **Comment** : le robot de l'ADR-045, **anonymement**, avec ses règles (robots.txt, 10 s entre deux pages, pas de
  captcha, il se présente, 250 Mo au plus). L'interrupteur général du robot l'arrête aussi.
- **Échec** : site indisponible, trois soirs au plus ; close, captcha, trop gros, illisible : à la main avec la raison.
- **Fichiers** : antivirus, stockage de Pilao sous `library/dce/`, jamais ouverts ni dépliés ; supprimés 30 jours après
  la date limite (ou 90 jours après la récupération sans date limite).

- **Place** (ajouté pendant la construction) : la base et les fichiers partagent le disque du serveur. Le robot s'arrête à
  20 Go de DCE ou quand il reste moins de 5 Go libres ; « Libérer la place » efface ceux déjà téléchargés. La
  bibliothèque n'est pas dans la sauvegarde de nuit.

## 6. Trouver la consultation sans lien direct

Sur un site Atexo connu, quand l'avis ne donne que l'accueil : recherche publique par la référence (forme de la page :
`docs/07-integrations-api.md` § 8). La consultation est retenue seulement si elle est seule à porter cette référence
(ponctuation à part) et le même objet (la moitié au moins des mots utiles de l'intitulé le plus court, et deux mots au
moins) ; sinon, à la main, « Ouvrir la page » menant droit à cette recherche.

Quatorze sites Atexo s'ajoutent, un vrai DCE récupéré sur chacun le 22/12. Marchés Sécurisés reste à la main : ses
données viennent d'un autre serveur, pas encore étudié.

## 7. Métiers

- Nettoyage : un code CPV commençant par 909, 9061 ou 9069 ; sans code CPV, un titre avec « nettoyage », « propreté »,
  « entretien des locaux », « vitrerie », « bionettoyage ».
- BTP : un code CPV commençant par 45. Autres métiers : le reste. Un avis des deux est dans les deux.

## 8. Données

- `tenders.buyer_reference` (texte, nul) : lue dans BOAMP et TED ; complétée pour les avis déjà enregistrés au début
  d'une collecte.
- `tender_dces`, une ligne par avis : état (`running`, `done`, `error`, `skipped`), origine (`robot`, `manual`), raison,
  message, site, essais, fichier (clé, nom, taille, empreinte), dates de récupération et de téléchargement, administrateur
  qui a déposé. **Sans `org_id`**, comme `tenders` : des pièces publiques, d'aucune entreprise ; aucune route
  d'entreprise ne les lit.
- Dépôt, passage, remise, lancement, réglage des métiers : dans le journal de l'administration.
