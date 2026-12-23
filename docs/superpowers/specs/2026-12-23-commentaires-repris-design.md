# Les commentaires repris dans une nouvelle analyse

- **Date** : 2026-12-23
- **Demande** : « lorsqu'on fait des notes et des commentaires, ils doivent être pris en charge si on relance une nouvelle analyse, bien optimiser le maximum »
- **Décision liée** : ADR-074, suite de l'ADR-068 (`2026-12-23-commenter-analyse-design.md`)

## Ce qui se perdait

Vérifié par des tests avant de coder (`tests/api/test_comments_carried.py`) :

- une exigence, une pièce ou un point de vigilance corrigé ou mis de côté revenait comme avant ;
- un oubli ajouté disparaissait si l'IA ne le relevait pas de nouveau ;
- une rubrique corrigée **avec sa page** était relue, et la même erreur pouvait revenir ;
- un commentaire dont la relecture avait échoué, ou que le DCE contredisait, n'était jamais donné à l'IA ;
- rien ne disait ce qu'un commentaire était devenu ;
- sur un très gros DCE, la page citée par un commentaire pouvait ne pas être relue.

## Ce que fait Pilao

1. **Tout est donné à l'IA.** Chaque commentaire a un numéro (`C1`, `C2`…), le point dont il parle et ce qui est déjà réglé. L'IA répond à chacun (`comment_answers`).
2. **Une correction ne dépend pas de l'IA.** Le serveur retrouve la ligne dans la nouvelle fiche (par ce que l'IA en dit, sinon par son texte) et remet la correction, la mise de côté ou l'ajout. Dans le doute, il ajoute une ligne : il n'en remplace jamais une autre.
3. **Le DCE peut changer.** Une page arrivée depuis le commentaire l'emporte sur une correction lue dans l'ancien DCE, et « Garder ma version » reste proposé. La parole de l'entreprise, elle, reste, avec un avertissement et la page.
4. **L'entreprise peut changer d'avis.** Le commentaire le plus récent l'emporte, même sur un point déjà réglé. L'IA seule ne défait jamais une correction : il faut un commentaire plus récent.
5. **Chaque commentaire dit ce qu'il est devenu.**

| `follow_up` | À l'écran | Quand |
|---|---|---|
| `carried` | Corrigé, Mis de côté, D'après votre commentaire | la correction est dans la nouvelle analyse |
| `conflict` | Le DCE a changé : vérifiez | gardée, mais une page nouvelle dit autre chose |
| `newer` | Le DCE a changé | la page nouvelle l'emporte, « Garder ma version » |
| `gone` | N'est plus dans le DCE | sa page a quitté le DCE et l'analyse n'en parle plus |
| `applied` | Pris en compte | la fiche en tient compte |
| `contradicted` | Le DCE ne le confirme pas | une page dit le contraire |
| `not_found` | Pas trouvé dans le DCE | aucune page n'en parle |
| `replaced` | Remplacé | un commentaire plus récent dit autre chose |
| `silent` | À vérifier | l'IA n'a pas répondu à ce commentaire |

## Les écrans

- Dans la case d'un commentaire : « Valider · 1 crédit » (l'IA relit ce point maintenant) ou « Noter pour plus tard » (gratuit, pour la prochaine analyse). Pareil sous « Commenter toute l'analyse ».
- Un commentaire qui attend, ou qui touche d'autres points : « 2 commentaires attendent la prochaine analyse », avec « Relancer avec mes commentaires ».
- Pendant l'analyse : « Elle tient compte de vos 3 commentaires. »
- Après : « Vos 3 commentaires sont repris dans cette analyse », ou « … : 1 est à vérifier », les commentaires à vérifier en premier.

## Où c'est

- `app/domain/analysis_carry.py` : retrouver une ligne, comparer deux lectures (sans IA ni base).
- `app/services/comment_carry.py` : ce que la nouvelle analyse fait de chaque commentaire.
- `app/services/company_word.py` : les commentaires tels que l'IA les lit.
- `prompts/extraction_dce.md` 0.7.0, règles 8 et 9 ; migration `0051`.
