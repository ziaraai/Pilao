# « Pilao DCE » : le programme Windows qui prend les DCE après le captcha

Date : 28/12/2026. Demande de l'exploitant : « on ne contourne pas le captcha, je le tape moi-même ; dès que je l'ai tapé, le programme télécharge directement ».

## Pourquoi

Dans « Tous les DCE » (ADR-063), les annonces des sites à captcha se prennent à la main : ouvrir la page, cliquer sur le retrait anonyme, taper le code, enregistrer chaque fichier, revenir dans Pilao, glisser les fichiers, « DCE complet », annonce suivante. AWS (marches-publics.info) fait à lui seul 78 des 100 derniers liens de nettoyage relevés le 28/12. Seul le code demande une personne ; tout le reste est répétitif.

## Ce que voit l'exploitant

1. Dans l'administration, « Tous les DCE » : la carte « Programme pour Windows » (télécharger, créer la clé, la fermer, dernière utilisation).
2. Il lance `Pilao-DCE.exe`, colle la clé une fois. La liste de Pilao s'affiche, dans le même ordre que la page (urgent d'abord), avec le métier et le site au choix.
3. « Commencer » ouvre la première annonce dans une fenêtre Edge. Le programme va seul jusqu'au code et met le curseur dans la case. Une barre en haut de la page dit où l'on en est.
4. L'exploitant tape le code et valide. Le programme télécharge tous les fichiers, les range dans `Documents\Pilao DCE\<date limite> <acheteur> - <objet>\`, les envoie à Pilao et passe à l'annonce suivante après cinq secondes (« Attendre » l'arrête).
5. Une annonce sans fichier reconnu, avec un échec, ou sur un site inconnu : le programme attend. L'exploitant clique lui-même sur les fichiers (tout téléchargement est pris) ou sur « Prendre les fichiers de cette page », puis « C'est complet » ou « Garder en brouillon ». « Plus tard » passe à la suivante, « Mettre de côté » retire l'annonce de la liste, « Arrêter » revient à la liste.

## Règles

- **Le captcha est tapé par la personne.** Le programme ne le lit pas, ne le remplit pas, n'appelle aucun service, ne le contourne pas. Il ne se déguise pas en navigateur ordinaire.
- **robots.txt lu en direct** pour chaque site. S'il interdit la page (achatpublic.com), ou s'il ne répond pas, le programme ne clique sur rien : il garde seulement ce que la personne télécharge.
- Une seule page à la fois ; dix secondes entre deux pages d'un site, deux minutes entre deux DCE (depuis la 1.1).
- Il ne clique jamais sur : s'identifier, s'inscrire, déposer un pli, poser une question, payer, ni sur un bouton d'envoi de formulaire, sauf celui qui s'appelle lui-même « Télécharger ». Il ne remplit aucun champ. Il ne coche que les cases des lots ou des fichiers, toutes, puis leur bouton s'il n'y en a qu'un (depuis la 1.1, demande de l'exploitant) ; jamais une case qui accepte, atteste ou abonne.
- Une annonce n'est donnée aux entreprises (« DCE complet ») toute seule que si le programme connaît le site, a trouvé des fichiers, les a tous pris, y voit le RC et le CCTP et tout ce que la page nomme. Sinon, c'est la personne qui le dit.
- La clé ne sert qu'à la liste et au dépôt des DCE : jamais aux entreprises, aux réglages ou aux comptes. Une par administrateur, montrée une fois, gardée en empreinte, fermée d'un clic, journalisée.

## Choix

| Voie | Pour | Contre |
|---|---|---|
| **Programme Windows avec le navigateur Edge du PC** (retenue) | téléchargements directs, plusieurs fichiers, reprise, rien à installer d'autre | à télécharger, Windows avertit (programme non signé) |
| Extension de navigateur | légère | magasin d'extensions ou mode développeur, fichiers volumineux difficiles |
| Navigateur sur le serveur, montré dans l'administration | rien à installer | le site voit l'adresse du serveur ; lourd ; c'est la personne qui doit être devant le captcha |

L'ADR-063 avait écarté un programme sur l'ordinateur de l'exploitant ; l'ADR-105 revient dessus à sa demande.

## Côté serveur

- Migration 0071 : `platform_admins.desk_key_hash` (unique), `desk_key_created_at`, `desk_key_used_at`.
- `/admin/dce-desk-key` : `GET` (existe, depuis quand, dernière utilisation), `POST` (crée, remplace la précédente, rend la clé une fois), `DELETE`.
- `/dce-desk/…` avec `Authorization: Bearer …` : la liste à prendre à la main d'un métier, ce qui est déjà reçu pour une annonce, l'envoi par morceaux (mêmes services que la page), « DCE complet », « Passer ».
- Un administrateur désactivé perd sa clé.

## Le programme (`tools/dce-desk/`)

Python 3.13, Playwright (pilote Edge, sinon Chrome, déjà présents sur le PC), httpx. PyInstaller en fait un seul fichier.

- `files.py` : nom de dossier, vraie extension d'après les premiers octets, page d'erreur reçue à la place d'un fichier.
- `links.py` : parmi les éléments d'une page, ceux qui sont des fichiers du DCE ; le ZIP complet passe avant les fichiers séparés.
- `robots.py` : robots.txt, lu en direct.
- `browser.py` : le navigateur du PC, sans rien cacher de ce qu'il est.
- `visit.py`, `scan.js` : une annonce, du chemin jusqu'au code (AWS, e-marchespublics) au dernier fichier.
- `pilao.py` : les appels à Pilao, morceaux de 2 Mo, reprise.
- `outbox.py` : ce qui reste à envoyer, gardé sur le disque ; une coupure ou une fermeture ne perd rien.
- `desk.py` : l'enchaînement des annonces ; `bar.js` et `panel.html` : ce que voit la personne.

## Ce qui n'est pas vérifié

Le chemin jusqu'au code d'AWS a été suivi sur le vrai site le 28/12 (la case est prête, rien n'y est écrit). La page d'AWS **après** le code n'a jamais été vue d'ici (personne n'a résolu de captcha pour l'essai). La reconnaissance des fichiers est donc générale, essayée sur de faux sites ; quand aucun fichier n'est reconnu, la page est gardée à côté des fichiers pour corriger. Le premier essai réel de l'exploitant tranchera. Sur e-marchespublics, le captcha est celui de Google : il peut être plus exigeant dans un navigateur piloté par un programme, et le programme ne le cachera pas.
