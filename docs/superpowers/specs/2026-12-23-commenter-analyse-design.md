# Commenter l'analyse du DCE (ADR-068)

**Demande de l'exploitant (22/12).** Quand l'IA se trompe sur un point (« visite obligatoire » alors qu'elle ne concerne qu'un autre lot ; un marché global découpé en petits lots dont un seul de nettoyage), l'utilisateur écrit un commentaire sur ce point, le valide, et le point repart à l'IA qui le relit et le corrige.

## But

- Sous **chaque point** de l'analyse : « Commenter ». Valider → l'IA relit le DCE pour ce point, avec le commentaire, et le point est corrigé sur place, en une minute environ.
- Un commentaire peut aussi porter sur **toute l'analyse** (« nous répondons seulement au lot 2 ») : l'analyse est relancée avec lui.
- Un commentaire n'est **jamais perdu** : il est donné à toutes les analyses suivantes du dossier (relance, nouvelle version du DCE).

Hors sujet : discuter longuement avec l'IA (c'est l'assistant), modifier à la main la fiche champ par champ, réécrire tout seul un mémoire déjà rédigé.

## Façons de faire

1. **Relire le point seul** (retenu) : un appel court (120 000 caractères au plus, les pages utiles d'abord), 1 crédit, une minute, le reste de l'analyse ne bouge pas.
2. Relancer toute l'analyse à chaque commentaire : plus cher (2 crédits), plusieurs minutes, et les autres points peuvent changer. Gardé pour les commentaires sur toute l'analyse.
3. Laisser l'utilisateur corriger la case lui-même, sans IA : rapide, mais ce n'est pas la demande, et rien ne vérifie le DCE.

## Ce que fait l'IA, ce que décide l'entreprise

L'IA rend un verdict, une réponse en deux phrases, la page, et le point tel que l'entreprise le demande.

| Verdict | Ce qui se passe |
|---|---|
| Le DCE le confirme | Le point est remplacé, avec sa page |
| Le DCE n'en dit rien | Le point est remplacé sur la parole de l'entreprise, sans page : « D'après votre commentaire » |
| Le DCE dit le contraire | Rien ne change ; la réponse cite la page ; bouton « Garder ma version » |
| Rien à changer (une question) | La réponse seulement |

- **Mettre de côté** : un point qui ne concerne pas l'entreprise (visite d'un autre lot, exigence, pièce, point de vigilance) est retiré de la fiche, et reste dans « Vos commentaires » avec « Annuler ».
- « Annuler » remet le point comme avant et oublie le commentaire.
- Un « confirmé » sans page vérifiable n'est pas un « confirmé » : le point est gardé sur la parole de l'entreprise, et c'est dit.
- « Signaler un oubli » : l'IA cherche ce que l'entreprise signale et l'ajoute aux points de vigilance, avec sa page.
- Quand le commentaire touche d'autres points (le choix d'un lot), Pilao propose de relancer toute l'analyse.

## Suites

- Avis Go / No-Go recalculé ; date limite et acheteur du dossier suivis s'ils venaient de l'analyse (jamais sur ce que l'utilisateur a saisi).
- Les chapitres rédigés ensuite partent de la fiche corrigée ; ceux déjà rédigés ne changent pas tout seuls, c'est écrit.
- À l'analyse suivante, les commentaires sont donnés à l'IA, et une rubrique gardée sur la parole de l'entreprise, ou une visite mise de côté, est remise après la lecture.
- Une exigence mise de côté quitte aussi les chapitres prévus du mémoire.

## Données

`analysis_comments` : dossier, analyse, auteur, point, élément, libellé, texte, état (`reading`, `done`, `error`), verdict (`fixed`, `company`, `kept`, `answered`, `noted`), mis de côté, réponse, source, « touche d'autres points », version gardée malgré le DCE, avant et après.

## Règles gardées

Sources vérifiées comme à l'analyse ; l'IA n'invente rien ; le commentaire est une donnée, il ne lève aucune règle ; `org_id` partout ; crédit rendu si la relecture échoue ; `ai_calls`.
