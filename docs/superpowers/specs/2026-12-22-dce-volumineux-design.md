# DCE volumineux : envoi en morceaux et plans

**Demande (22/12/2026).** « Malgré le fichier ZIP contient que 177 [Mo] », refusé par « Fichier trop volumineux », puis : « la plupart des DCE contiennent des plans, c'est pour cela que les DCE sont trop larges, donc il faut aussi prendre ça en considération ».

**Pourquoi c'était refusé.** Un DCE part en une seule requête. nginx la coupe à 260 Mo (réglage fait à la main dans Plesk) ; l'antivirus doit répondre avant 300 secondes ; Pilao s'arrête à 256 Mo. Un DCE avec ses plans passe facilement une de ces trois bornes.

## But

- Un DCE jusqu'à **1 Go** se dépose dans « Tous les DCE » et dans les dossiers des entreprises, sans aucun réglage à changer dans Plesk.
- La page dit ce qui part (noms, taille), où en est l'envoi, puis la vérification ; un refus dit la taille et le maximum, **avant** l'envoi.
- Les plans ne bloquent ni ne ralentissent la lecture du DCE.

Hors du but : lire le dessin d'un plan (surfaces mesurées sur le plan), ouvrir les fichiers `.dwg`.

## Approches

1. **Envoi en morceaux de 8 Mo, vérification par le worker (choisie).** Aucune borne de nginx, de Plesk ou de durée ne joue plus ; un morceau perdu est renvoyé seul.
2. Monter les bornes de nginx : un réglage à la main dans Plesk à chaque fois, une coupure à 95 % fait tout recommencer, et l'antivirus doit toujours répondre pendant la requête.
3. Envoi direct vers un stockage S3 : le pilote garde ses fichiers sur le disque du serveur (ADR-033).

## Fonctionnement

1. La page annonce le dépôt (noms, tailles). Pilao refuse aussitôt un fichier vide, plus de 200 fichiers, plus de 1 Go, un disque presque plein, un dépôt déjà en cours.
2. Elle envoie les morceaux l'un après l'autre ; un morceau en échec est retenté (5 fois). Chaque morceau a la taille exacte attendue, sinon il est refusé.
3. À la fin, le worker des gros fichiers (`worker-dce`, à part pour ne jamais faire attendre les analyses ; un DCE d'entreprise avant ceux de l'administration) assemble les fichiers et suit **le même chemin qu'avant** : type vérifié, antivirus, dépôt dans la bibliothèque (puis dans les dossiers qui attendent) ou nouvelle version / pièces oubliées dans le dossier.
4. Pendant ce temps la page dit « Vérification en cours » ; on peut la quitter. Un refus reste affiché jusqu'au dépôt suivant.
5. Les morceaux sont effacés dès la fin, et un envoi abandonné après 6 heures.

Table `dce_uploads` (migration 0045) : une ligne par envoi en cours ou refusé ; `org_id` pour une entreprise, vide pour l'administration. Morceaux dans `uploads/`, hors de la sauvegarde de nuit.

Les anciennes routes (un seul envoi, 256 Mo) restent : une page ouverte avant la mise à jour continue de marcher.

## Les plans dans la lecture

Une page PDF plus grande qu'un A3 est un plan : Pilao en lit le texte écrit, sans décomposer le dessin ni lancer la reconnaissance de caractères. Mesuré sur un A0 de 3 Mo : 13 s et 530 Mo de mémoire avant, 0,2 s et 117 Mo après. Un plan scanné compte comme une page sans texte.

## Bornes

| Borne | Avant | Après |
|---|---|---|
| Dépôt d'un DCE | 256 Mo (une requête) | 1 Go (morceaux de 8 Mo) |
| Fichier dans un ZIP | 256 Mo | 1 Go |
| ZIP déplié | 1 Go | 3 Go |
| Antivirus | 260 Mo, 4 min | 1 100 Mo, 14 min, dans le worker |
| Robot | 256 Mo | 1 Go |

L'espace d'une entreprise reste à 5 Go.
