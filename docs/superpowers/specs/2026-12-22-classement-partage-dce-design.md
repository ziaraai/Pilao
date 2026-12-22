# Classement, notifications et partage des DCE

- **Date** : 2026-12-22. Suite de « Tous les DCE » (ADR-063). Décision : ADR-064.
- **Demande** (Faycal) : savoir quelles annonces travailler d'abord (celles qui sont dans un dossier client, puis les plus
  consultées) ; une notification dans l'administration quand un dossier client n'a pas son DCE ; « si je mets le DCE sur
  cette annonce, il sera disponible pour tout le monde », pendant la phase de test (Q17 reste ouverte pour la suite).

## 1. Le classement

| Rang | Annonces | Raison affichée |
|---|---|---|
| Urgent (`urgent`) | dans un dossier client ouvert qui n'a aucun DCE | « Dans 2 dossiers clients » |
| Demandé (`asked`) | ouverte ou suivie par une entreprise | « Consultée par 5 entreprises » |
| Proposé (`proposed`) | score au moins égal au seuil d'alerte de l'entreprise, pas encore ouverte | « Proposée à 3 entreprises » |
| Avec le temps (`later`) | les autres | — |
| Trop tard (`late`) | date limite dans moins de 3 jours, sauf Urgent | « Ferme bientôt » |

- Dans un rang : la date limite la plus proche d'abord ; pour « Demandé », le plus d'entreprises d'abord.
- Le robot suit le même ordre. « À prendre à la main » a un bouton par rang avec son nombre (compté sur toute la liste).
- Une annonce Urgente reste dans la liste même publiée avant la période choisie, et même « passée » avant que le client
  la suive. Le ZIP garde l'ordre des dates limites.
- **Consultée** : clic sur « Voir l'annonce », « Dossier de consultation » ou « Télécharger le DCE », ou « Suivre ».
  Gardé dans `tender_matches.viewed_at` (première fois). Une annonce écartée ne compte plus. Entreprises suspendues : non.
- L'administration ne voit que des nombres, jamais quelle entreprise travaille sur quelle annonce.

## 2. Les notifications de l'administration

- Une cloche avec un nombre, visible sur chaque page, relue chaque minute ; le nombre aussi sur « Tous les DCE ».
- Une ligne par annonce Urgente encore ouverte, tous métiers : « Un client attend ce DCE depuis 2 h », l'objet,
  l'acheteur, la date limite, « Le robot le prendra ce soir » si c'est le cas. Un clic ouvre l'annonce, prête au dépôt.
- Déduites, jamais enregistrées : la ligne disparaît quand le DCE est là (dépôt dans l'admin, robot, client) ou quand
  l'annonce est passée.

## 3. Le DCE donné à tous les clients

- Un DCE de la bibliothèque (déposé à la main ou pris par le robot) est disponible pour **toute** entreprise :
  - **Annonces** : « DCE disponible », bouton « Télécharger le DCE » ;
  - **dossiers déjà ouverts** sur cette annonce, sans DCE : mis dedans tout seul, « Fourni par Pilao le 22/12 » ;
  - **nouveau dossier** (« Suivre ») : le DCE y arrive tout seul.
- L'analyse attend « Lancer l'analyse » (elle coûte des crédits). Jamais sur un dossier qui a déjà un DCE.
- Une copie par dossier (le client peut supprimer la sienne), par le même chemin qu'un dépôt : type, antivirus, quota.
  Un travail par dossier (`share_dce`) ; en échec, la raison et « Mettre dans le dossier » dans l'étape DCE.
- Format non lu (`.rar`, `.7z`) : pas mis dans le dossier, « Télécharger » reste.
- « Libérer la place » : les DCE effacés ne sont plus proposés ; ceux déjà dans un dossier y restent.
- Même contrat au BOAMP et au TED : le DCE de l'un sert à l'autre (`duplicate_of`).

## 4. Hors du lot

E-mail à l'administrateur ou au client à l'arrivée d'un DCE ; suivi des modifications du DCE partagé ; interrupteur
« ne plus partager ».

## 5. Plan

1. `domain/dce_library.py` : `Interest`, `rank_of`, `rank_key` (pur).
2. Migration `0044` : `tender_matches.viewed_at`, origine `library` dans `dce_versions`.
3. `services/dce_share.py` : dossiers en attente, DCE disponibles, demande et travail de copie, téléchargement.
4. `services/admin/dce_interest.py` puis `dce_library`, `dce_collect` : rangs, ordre, filtre.
5. `services/admin/notifications.py`, `GET /admin/notifications`.
6. Routes client : `POST /tenders/{id}/view`, `GET /tenders/{id}/dce-url`, `POST /bids/{id}/dce/library`,
   `GET /bids/{id}/dce/library/download-url`, `library` dans `GET /bids/{id}/dce/source`.
7. Écrans, documentation, parcours, vérifications.
