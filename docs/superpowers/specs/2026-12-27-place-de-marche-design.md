# Place de marché : une demande, des devis (SUI-5)

Date : 27/12/2026. Demandé par l'exploitant le 26/12 : « le client ne voit pas l'entreprise », il écrit
sa demande ; elle est analysée puis va aux entreprises de Pilao qui conviennent ; l'IA propose à
chacune un devis préparé avec ce qu'elle a déjà fait ; l'entreprise valide ou change ; le client
retrouve les devis, classés selon ce qui compte pour lui. Le nettoyage d'abord, puis la plomberie,
l'électricité et la peinture. La maquette à trois pages sert de base.

## Ce que chacun voit

**Le client** (`/demande`, sans compte)
1. Il écrit son besoin comme il parle, ajoute des photos ou un PDF (cinq au plus).
2. Pilao montre ce qu'il a compris : métier, lieu, surface, rythme, début, prestations. Le client
   corrige. Une seule question, la plus utile, quand il manque quelque chose.
3. Il touche dans l'ordre ce qui compte (trois choix au plus), donne son nom et son e-mail, et
   recopie le code à six chiffres reçu : la demande part.
4. Sa page (`/demande/{jeton}`, le lien est dans ses e-mails) : les devis reçus, classés, la raison
   de chaque rang écrite. Il ouvre un devis sur la page déjà faite (`/d/{jeton}`, ADR-093) : il
   l'accepte et le signe, le refuse, pose une question. Accepter un devis ferme la demande.
   Il peut changer ses choix, arrêter ou effacer sa demande.

**L'entreprise** (« Demandes » dans l'espace CRM)
1. Un e-mail et une ligne dans « À traiter » : « Une demande : nettoyage d'une école à
   Saint-Étienne, à 4 km ».
2. La demande et le devis déjà préparé : chaque prix avec d'où il vient (sa cadence et son taux
   horaire, sa liste de prix, un de ses anciens devis), ou « À vous de le donner ».
3. Elle change ce qu'elle veut, dit quand elle peut commencer, puis « Valider et envoyer », ou « Ne
   pas répondre ». Rien ne part sans elle.
4. Le devis est un devis normal de son CRM, avec son numéro et son modèle.

**L'exploitant** (`/admin/demandes`) : les demandes et où elles en sont, en arrêter une, ouvrir ou
fermer la page au public. Tant qu'elle est fermée, une adresse d'essai permet de tout essayer.

## Règles

- **Rien d'inventé.** L'IA lit la demande et rapproche les prestations de ce que l'entreprise a
  déjà ; elle ne donne jamais un prix. Une surface lue est gardée seulement si le nombre est écrit
  dans la demande ou un fichier. Les prix sont calculés par Pilao.
- **Chacun chez soi.** Le devis d'une entreprise est préparé avec ses données seulement. Une
  entreprise ne voit ni les autres, ni leurs prix.
- **Les coordonnées du client** ne sont données qu'à l'entreprise dont il accepte le devis (ou
  qu'il interroge). Avant : la ville, pas l'adresse ; un téléphone ou un e-mail écrit dans la
  demande est masqué. Son nom est sur le devis.
- **Qui reçoit la demande** : le module « Demandes de clients » et le CRM actifs, le métier dans le
  profil, à moins de N km du siège (30 au départ, réglé par l'entreprise), pas en pause. Les plus
  proches et celles qui ont déjà fait ce genre de travail d'abord.
- **Cinq devis au plus, et jamais de travail pour rien** : cinq entreprises à la fois, trois jours
  pour répondre ; celle qui refuse ou ne répond pas laisse sa place à la suivante.
- **Le classement est calculé** (prix, travaux semblables, date, distance, attestations), sur des
  données réelles. La raison est écrite. L'abonnement ne change rien au rang. Une entreprise sans
  travaux dans Pilao est dite « Nouvelle », jamais mise de côté. Après le choix, l'entreprise
  voit sa place sur chaque critère, jamais le nom ni le prix des autres.
- **Comparable** : un travail régulier est chiffré sur douze mois (« 12 mois », « 2 passages ») ; la
  page montre le prix par mois et par an.
- **Pas d'abus** : code par e-mail avant tout envoi, nombre de demandes limité par adresse et par
  jour, fichiers passés à l'antivirus.
- **Effacement** : une demande non confirmée au bout d'un jour ; les autres 90 jours après leur fin,
  ou dès que le client le demande. Le devis reste chez l'entreprise qui l'a fait.
- **Particuliers** : une case de l'administration, éteinte au départ (délai de rétractation, Q33).

## Comment c'est fait

- Tables sans entreprise (comme `tenders`) : `client_requests`, `client_request_files`. Table de
  l'entreprise (`org_id`) : `request_offers` (une par entreprise invitée : état, date limite,
  lignes préparées, faits du classement, devis), `request_settings` (distance, pause).
- États d'une demande : `reading`, `draft`, `open`, `chosen`, `closed`. D'une offre : `invited`,
  `sending`, `sent`, `declined`, `expired`, `chosen`, `not_chosen`, `refused`.
- `app/domain/client_request.py` (lecture vérifiée, lignes, masque), `request_fit.py` (qui convient,
  prix préparés), `request_ranking.py` (classement et raisons) ; règles pures, testées seules.
- `app/services/requests/` : `intake` (la demande, le code), `reading`, `dispatch` (invitations,
  relève), `offers` (côté entreprise), `client_page`, `closing`.
- Deux prompts : `lecture_demande.md` (lire la demande) et `rapprochement_demande.md` (rapprocher
  les prestations de la liste de prix, des cadences et des anciens devis de l'entreprise).
- Distance : la liste des communes avec leur point (données ouvertes) dans le dépôt, aucun service
  extérieur appelé.
- Accepter : la demande est tenue (`FOR UPDATE`) dans l'accord même, donc un seul devis accepté ;
  les autres entreprises sont prévenues ensuite par l'ouvrier.

## Écarté

- Un annuaire d'entreprises à parcourir : l'exploitant ne le veut pas.
- Envoyer la demande à toutes les entreprises : du travail pour rien, et trop de devis.
- Laisser l'IA noter les devis : une note sans calcul ne s'explique pas.

## Pas dans ce lot

Avis des clients, paiement en ligne, commission ou prix d'une demande (Q34), messagerie, autres
métiers, l'assistant sur les demandes.

## Lots

1. La demande : tables, lecture, code, pages publiques côté serveur.
2. Les entreprises : distance, choix, devis préparé, envoi, relève.
3. Les devis reçus : classement, accord, fin de la demande, e-mails.
4. Les écrans : client, entreprise, administration.
5. Documentation, confidentialité, parcours complet, vérifications.
