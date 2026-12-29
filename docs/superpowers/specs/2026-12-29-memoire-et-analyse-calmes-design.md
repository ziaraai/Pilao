# Mémoire et analyse plus calmes, l'assistant à côté — conception

Demande de l'exploitant (29/12/2026) : la page du mémoire fait peur (trop de textes, trop de boutons). La découper, ouvrir et fermer, et travailler avec l'assistant à côté : le document est ouvert, on lui dit quoi changer ou on lui donne un document, et on voit le texte changer. Maquette montrée et acceptée le 29/12 (« go »), **sans mise en ligne** : celle-ci attend un nouveau « go ».

## Pourquoi

Mesuré le 29/12 sur un dossier de 81 mots : l'étape Mémoire fait 3 100 px de haut, dont 750 avant le premier mot du mémoire. Un vrai mémoire de 14 pages est une page sans fin, où le plan, les repères techniques et le texte ont le même poids.

## Ce qui change

**Le haut du dossier.** Une étape ouverte, le haut tient en une ligne (titre, acheteur, jours restants, menu « ⋯ ») et les étapes en pastilles. Le titre ramène à la vue d'ensemble, qui garde tout (chiffres clés, prochaine étape, « Qui a gagné avant ? »). La suite à faire se lit au pied de l'étape ; pour la dernière étape (dépôt, résultat), elle reste au-dessus.

**Le mémoire.**
- Un bandeau : « 4 points à voir avec vous », « Voir le premier » ; rien à voir : « Votre mémoire est prêt », « Télécharger ».
- Les chapitres fermés, une ligne chacun : numéro, titre, première phrase, « 2 à voir » ou « relu ». **Un seul ouvert à la fois** ; l'adresse le dit (`?chapitre=`).
- Un chapitre ouvert : son texte seul. Un point à voir est surligné, sa question juste dessous. Trois sortes : une information qui manque (réponse), une promesse chiffrée (« C'est vrai ? »), un chiffre ou un nom qui n'est ni dans le DCE ni dans le profil (« C'est juste ? »).
- Au pied : « C'est bon, chapitre suivant » (relu, jusqu'à ce que le texte change), « Écrire moi-même », et « Plus sur ce chapitre » (exigences, sources, commentaires, régénérer, historique).
- « Exigences du CCTP » : une ligne fermée après les chapitres. « ⋯ » : plan, références, anciennes versions, nouvelle version.
- Avant la rédaction : le plan, une ligne par chapitre, et « Rédiger le mémoire ».

**L'analyse.** L'avis d'abord, en une phrase avec la note, puis cinq lignes fermées : « Ce qu'il faut faire », « Comment on vous note », « Ce qu'il faut envoyer », « Les dates », « À surveiller ». Ouverte, une ligne donne des phrases courtes, chacune avec sa page. « Voir l'analyse complète » reste.

**L'assistant à côté.**
- Sur un grand écran, il s'ouvre avec ces deux étapes ; fermé par la personne, il reste fermé dans cet onglet.
- Sur un téléphone, une barre au pied de l'écran : écrire, parler, joindre ; sa dernière réponse, « Voir la conversation ».
- Il sait quel chapitre est ouvert. Toucher un passage (ou une ligne de l'analyse) en fait le sujet, montré au-dessus de la barre, avec une croix.
- Ses idées suivent le chapitre ouvert.
- Ce qu'il change s'écrit dans le texte : l'ancien barré, le nouveau en vert, puis « Garder » ou « Annuler ». C'est vrai aussi après avoir quitté la page.
- Un document joint (« sers-toi de cette fiche ») : lu, puis écrit dans le chapitre.

## Ce qui ne change pas

Rien n'est retiré : tout ce que les deux pages savaient faire reste, une action plus loin. L'IA n'invente rien ; toute information du DCE garde sa page ; une promesse n'est acceptée que par la personne ; les crédits ne changent pas. Sans le module « Assistant », toucher un passage ouvre la même correction qu'avant.

## Choix

- **Les points à voir viennent de l'existant** (repères, promesses de « À remplir », contrôles des chiffres et des noms), par des règles, sans IA ni crédit. Écarté : un nouveau contrôle par l'IA.
- **« C'est juste »** retire le signalement du chapitre : l'entreprise l'a dit. Un chapitre rédigé de nouveau est contrôlé de nouveau.
- **« Relu »** vaut pour un texte précis : il tombe quand le texte change.
- **La ligne sous un titre** est la première phrase du chapitre, prise par une règle. Écarté : un résumé par l'IA (coût, erreur possible).
- **Le chapitre ouvert est dans l'adresse** : l'assistant, un lien et un rechargement disent la même chose.
- **Le passage touché est connu du serveur mot pour mot** : l'IA ne le recopie pas.

## Hors du lot

Écrire à plusieurs en même temps, un éditeur comme Word, les autres étapes du dossier.
