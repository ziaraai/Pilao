# Devis accepté depuis le téléphone (SUI-1)

**Demande** (26 décembre 2026) : le client reçoit un lien, ouvre le devis sur son téléphone sans compte, l'accepte et le signe avec le doigt, ou le refuse, ou pose une question. Le devis passe tout seul à « Accepté », l'entreprise est prévenue, les deux ont la copie signée. Un devis changé après l'envoi ferme l'ancien lien : un client ne signe jamais un ancien prix.

## Ce que voit le client (`/d/{jeton}`)

1. L'entreprise (logo, nom, téléphone, e-mail), le numéro, l'objet, le montant TTC et HT, l'acompte, la date de validité.
2. Le devis lui-même, page par page (images dessinées par le serveur : même rendu sur tous les téléphones), et « Télécharger le PDF ».
3. Trois gestes : « J'accepte » (nom, fonction si c'est une société, case « Bon pour accord », signature au doigt), « Je refuse » (raison au choix, un mot), « Poser une question » (et où répondre).
4. Après l'accord : « Devis accepté le … », la copie signée à télécharger, tant que le lien existe.

## Règles

- **Un lien par version** : table `quote_links`, liée au PDF exact (`quotes.file_id`). Le PDF refait → le lien est fermé et le dit (« Ce devis a changé »). Fermé aussi : devis remis en brouillon ou perdu, prix changés dans un dossier, date de validité passée (la question reste possible).
- **Réponse unique** : ligne du devis verrouillée ; un second appui rend la même page.
- **Un devis signé ne se modifie plus** : « Remettre en brouillon » d'abord, ou « Copier ». La copie signée reste, dans son propre fichier.
- **Preuve** : nom, fonction, date et heure, adresse IP, navigateur, empreinte SHA-256 du PDF vu, tracé de la signature (des points, jamais une image envoyée). Signature électronique simple.
- **Copie signée** : le PDF du devis, la signature dans le cadre « Le client », et une page « Accord du client » ; faite dans le worker, puis envoyée au client (par la boîte de l'entreprise) et à l'entreprise. Un e-mail qui ne part pas n'annule jamais l'accord ; il est retenté, puis dit.
- **Lien** : 256 bits, seule sa trace sert à le retrouver ; gardé chiffré pour pouvoir être recopié (SMS, WhatsApp). Même réponse neutre pour un lien inconnu, une entreprise suspendue ou sans CRM. Jamais un coût, jamais une marge.
- **E-mail** : le texte proposé contient `[lien du devis]`, remplacé à l'envoi ; effacé par la personne, aucun lien ne part.
- **« À traiter »** : accepté, refusé (jusqu'à l'ouverture du devis), question (jusqu'à « J'ai répondu »).

## Écarté

- Un service de signature payant (Yousign, DocuSign) : utile pour une signature avancée, trop cher et trop long pour un devis courant.
- Une réponse de l'entreprise dans la page du client : l'e-mail et le téléphone suffisent ; à revoir avec la place de marché.
- « Vu par le client » : les messageries ouvrent les liens toutes seules, l'information serait fausse.

## À faire vérifier (Q33)

Client particulier : délai de rétractation de 14 jours pour un contrat à distance, et mention « commande avec obligation de paiement ».
