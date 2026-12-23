# Un dossier à jour, un assistant qui lit tout, une voix au choix

Date : 2026-12-23. Décisions : ADR-075 et ADR-076. Demandes de l'exploitant, après ses essais sur un marché d'hôpital et avec sa clé ElevenLabs.

## Ce qui n'allait pas

1. Date limite au 24 décembre dans le dossier, reportée au 15 janvier dans une pièce du DCE. L'analyse le voyait, le dossier ne changeait pas : la date venait de l'annonce et rien ne la relisait.
2. Un commentaire corrigeait l'analyse, jamais le dossier ni la rédaction du mémoire.
3. L'assistant ouvert dans un dossier ne savait lire que son titre, son étape et sa date.
4. La voix de secours prenait la place du temps réel sans le dire. Impossible de choisir la voix.

## Les règles du dossier (`app/domain/deadlines.py`, `app/services/bid_facts.py`)

| Qui le dit | Date plus lointaine | Date plus proche |
|---|---|---|
| Une pièce du DCE, avec sa page | appliquée, l'ancienne en un clic | proposée |
| Un commentaire de l'entreprise | appliquée | appliquée |
| La plateforme de l'acheteur | appliquée | appliquée |
| L'annonce corrigée (avis rectificatif) | appliquée | seulement si le dossier avait encore l'ancienne date de l'annonce |

Une date saisie à la main, ou montrée par la plateforme, n'est jamais changée par une lecture du DCE. L'acheteur et l'objet suivent un commentaire, et se remplissent quand ils sont vides. `facts_sources` garde qui, la page et la valeur d'avant.

## L'assistant dans un dossier

Six outils : `read_tender` (l'analyse par parties, commentaires, mémoire, chiffrage), `read_chapter`, `search_tender` (mots cherchés dans les pièces du DCE, pièce et page), `note_on_tender` (un commentaire pour plus tard), `notices`, `company`. Droits, montants vérifiés et journal : ceux de l'ADR-069. Rien qui coûte un crédit.

## La voix

- Administration : langue, voix (compte puis bibliothèque, extrait à écouter), vitesse, réactivité. « Essayer la conversation » essaie ce qui est à l'écran ; gardé si l'essai réussit.
- Fenêtre : « En temps réel… » ou « Voix de secours… ». Ordre des essais : WebRTC (8 s), WebSocket (8 s), voix directe. La raison est gardée dans `ai_calls.error` et montrée dans la carte.
- Par écrit, l'assistant reste en français, quelle que soit la langue de la voix.

## Hors périmètre

Une langue par entreprise ou par personne ; des voix clonées ; lancer une analyse ou une rédaction depuis l'assistant.
