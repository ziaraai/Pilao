# L'étape « À remplir » (P2-06 quinquies, lot 3)

Troisième lot des « informations réutilisables pour chaque appel d'offres » (plan et maquette
validés par l'utilisateur le 27 décembre 2026). Un seul tableau, entre l'analyse et le mémoire,
dit ce que Pilao a déjà, ce qui manque et ce qui reste à confirmer.

## Ce que l'entreprise voit

- Une étape de plus dans le dossier : DCE, Analyse, **À remplir**, Mémoire, Prix, Documents, Envoi.
- Un tableau groupé par thème : équipe, attestations, références, produits et matériel,
  engagements, entreprise, ce marché. En haut, trois nombres qui filtrent : « Déjà rempli »,
  « À compléter », « À confirmer ».
  1. **Déjà rempli** : la valeur, son origine (profil, stock, équipe, coffre-fort, ce dossier) et
     « Changer ».
  2. **À compléter** : une case jaune, où trouver l'information, un exemple ; quand le DCE le
     demande, la phrase du DCE et sa page.
  3. **À confirmer** : les promesses chiffrées du mémoire, avec « J'accepte » ou un autre texte ;
     « J'accepte tout » quand il y en a plusieurs.
- Après une réponse, une seule question : « Garder pour les prochains dossiers ? ». Oui : dans le
  profil, au bon endroit. Non : ce dossier seulement. Elle n'est pas posée pour ce qui ne vaut que
  pour ce marché (les agents sur ce chantier, une date).
- On peut passer : « Rédiger le mémoire sans attendre ». Ce qui manque reste `[À COMPLÉTER : …]`,
  et l'étape redevient la prochaine à faire une fois le mémoire rédigé.

## D'où viennent les lignes

1. **Ce qui revient dans presque tous les dossiers** : responsable, suppléant, personnel, agents sur
   ce marché, trois références et leurs contacts, matériel, délais de reprise et de remplacement,
   identité et chiffre d'affaires.
2. **Ce que ce DCE demande**, reconnu dans les exigences de l'analyse par des règles, sans IA ni
   crédit : SST, CACES, travail en hauteur, habilitation électrique, produits, bruit des machines,
   astreinte, contrôle qualité, équipe locale, insertion, déchets, renfort.
3. **Ce que le mémoire rédigé demande encore** : ses `[À COMPLÉTER : …]` (l'ancien bloc « Ce qu'il
   manque », ADR-048, qui quitte l'onglet Mémoire). Un repère qui parle d'une ligne déjà dans le
   tableau s'y range : jamais deux fois la même question.
4. **Les promesses chiffrées du mémoire** que ni le profil ni ce dossier n'ont déjà acceptées.

Une fois le mémoire rédigé, une ligne de 1 ou 2 restée vide que le mémoire ne demande pas
disparaît : elle ne bloque plus rien. Ce que DC1 et DC2 demandent d'autre (cases à cocher, dates)
reste dans l'étape Documents.

## Où va une réponse

- Dans le dossier (`bid_answers`), donnée à la rédaction : elle l'emporte sur le profil pour ce
  marché.
- Dans le mémoire déjà rédigé : le repère est remplacé, le reste du chapitre ne bouge pas. Si la
  réponse change, elle est remplacée là où elle avait été écrite, sauf si le texte a été retouché :
  Pilao le dit et nomme le chapitre.
- Dans DC1, DC2 et les listes : refaits aussitôt quand ils demandent la même chose.
- Gardée : engagements, identité, encadrement (fenêtre du profil déjà remplie, avec l'accord de la
  personne) ou « Autres informations ». Le contact d'une référence et le bruit d'une machine
  s'enregistrent directement sur leur ligne (le stock si elle vient du CRM).

## Règles

- Rien d'inventé : l'exemple reste en gris, une proposition vient toujours du profil.
- Une attestation expirée n'est pas proposée ; la ligne le dit, avec la date.
- Une promesse confirmée ne revient plus ; changée, le nouveau texte remplace l'ancien.
- Sans « Voit les prix » : ni chiffre d'affaires, ni son nombre dans les compteurs.
- L'assistant lit ce tableau et le remplit (`read_tender`, `fill_missing`) ; il n'accepte une
  promesse qu'après un « oui ».

## Données (migration 0067)

`bid_answers` : `org_id`, `bid_id`, `key`, `label`, `value`, `kept` (null : question pas encore
répondue), `written` (chapitres où la réponse a été écrite), unique par dossier et par clé.

## Hors de ce lot

Photo d'une plaque, fiche de sécurité, CV, Word à cases jaunes (lot 4). Questions trouvées par
l'IA dans le DCE : seulement si les règles ne suffisent pas.
