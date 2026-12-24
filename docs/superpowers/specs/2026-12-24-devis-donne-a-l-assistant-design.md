# Donner un devis à l'assistant (fichier ou photo)

Demande du 24/12 : « il parle avec l'assistant, il lui donne le devis en photo ou en fichier, et il lui dit : enregistre ce devis et envoie-le au client ». Suite de « Importer un devis » (ADR-080), avec les règles de l'assistant qui agit (ADR-077).

## But

Sans ouvrir la page Devis : joindre un Excel, un PDF, un Word ou des photos dans la conversation, dire ce qu'on veut, répondre « oui ».

Hors lot : donner autre chose qu'un devis (pièce d'un DCE, attestation, facture) ; corriger les lignes d'un devis en parlant.

## Façons étudiées

1. **Attendre la lecture dans la réponse** : la personne regarde un point qui clignote 20 à 60 secondes, et une coupure perd tout. Écartée.
2. **Lire, puis attendre que la personne redemande** : deux ordres pour un seul. Écartée.
3. **Garder l'ordre et le reprendre à la fin de la lecture** : retenue. L'assistant répond tout de suite « Je lis… », puis Pilao écrit la suite dans la conversation : c'est enregistré, ou ce qu'il faut confirmer.

## Ce que voit la personne

- Un bouton « + » dans la barre : choisir un fichier, ou prendre une photo sur un téléphone. On peut aussi glisser un fichier dans la fenêtre ou coller une image. Le fichier s'affiche au-dessus de la barre avec une croix ; rien n'est envoyé ni payé avant « Envoyer ».
- Plusieurs photos ensemble : les pages d'un même devis. Plusieurs autres fichiers : autant de devis (5 au plus).
- Sans un mot, le fichier part avec « Lis ce devis. » : Pilao dit ce qu'il a lu et demande s'il l'enregistre.
- « Enregistre-le et envoie-le au client » : une seule question avant l'envoi, avec le numéro, le client, le montant et l'adresse.

## Règles

- **Rien d'enregistré sur un doute.** Tout est écrit dans le fichier et les calculs tombent juste : enregistré dès l'ordre. Une photo, un nom proche d'un client existant, un numéro déjà pris, un taux de TVA pas lu : une question, avec ce qui a été lu. Un montant qui ne tombe pas juste : rien, la relecture s'ouvre à l'écran.
- **Rien ne part sans « oui »** (ADR-077), même quand l'ordre l'a demandé d'avance.
- Le client, la date, l'objet ou le numéro manquants sont demandés ; la réponse suffit, l'ordre de départ tient toujours.
- Un devis dont la validité est passée : dit avant l'envoi, et l'e-mail n'annonce pas une date passée.
- Droits : module CRM et « Voit les prix », comme la page. 1 crédit par devis lu, rendu si la lecture échoue.

## Construction

- `POST /assistant/messages` prend `files` : les imports créés par `POST /crm/quote-imports`. Ils restent sur la question, dans le journal.
- Outil `import_quote` (`app/services/assistant/quote_files.py`) : même outil pour lire, enregistrer, envoyer ; ce qui a été demandé avant pour ce fichier reste vrai.
- `talk.resume` : une lecture finie reprend l'outil qui l'attendait, avec les droits du moment.
