# Mémoire et analyse plus calmes — plan

**Conception :** `docs/superpowers/specs/2026-12-29-memoire-et-analyse-calmes-design.md`. Exécution en ligne, sans sous-agent, branche locale `wip/memoire-ux`. Rien n'est poussé sans un nouveau « go ».

**Règles :** test d'abord ; pas de crédit ni d'IA en plus ; `org_id` partout ; grilles `@container/page` ; mouvements coupés avec `prefers-reduced-motion`.

- [ ] **T1 Serveur.** Migration 0072 : `memoir_sections.read_revision` (int, vide), `memoir_comments.kept` (bool ; vrai pour l'existant). `POST /memoir-sections/{id}/read {revision}` ; `POST /memoir-sections/{id}/confirm {terms}` (retire les signalements « number » et « name », aussi dans la version en cours) ; `POST /memoir-comments/{id}/keep`. `SectionOut.read`, `MemoirCommentOut.old_text` et `kept`, `flags[].key` (repère ou promesse, la clé de « À remplir »). Outil de l'assistant ou raison écrite.
- [ ] **T2 Serveur, assistant.** `MessageIn.about` ; page avec `?chapitre=` : chapitre ouvert et son texte dans la fiche de l'écran ; `change_memoir` sans chapitre ni passage : le passage touché, sinon le chapitre ouvert ; le sujet gardé dans le journal ; prompt 0.19.0 (document joint → `read_file` puis `change_memoir`).
- [ ] **T3 Règles du site** (`lib/chapters.ts`, `lib/essentials.ts`, `lib/desk.ts`, avec leurs tests) : points à voir d'un chapitre, première phrase, changement montré, prochain chapitre ; avis et cinq groupes de l'analyse ; ce que la page dit à l'assistant.
- [ ] **T4 Haut du dossier** : ligne fine, pastilles, suite au pied de l'étape.
- [ ] **T5 Mémoire** : bandeau, chapitres, points, changement montré, plan, « ⋯ ».
- [ ] **T6 Assistant à côté** : ouverture, sujet, idées, barre du téléphone.
- [ ] **T7 Analyse** : avis, cinq lignes, toucher une ligne.
- [ ] **T8** Docs (ADR-106, US-4.16, `docs/05`, `06`, `08`, `10`, `CLAUDE.md`), parcours, vérifications, images regardées, relecture, demander le « go ».

**À ne pas oublier :** ancienne version du mémoire (lecture seule, sans points) ; chapitre en erreur ou en cours ; passage retiré par l'assistant ; deux corrections à la fois ; compte sans les prix ; module Assistant éteint ; texte changé par un collègue ; tableau et liste dans un passage ; lien `?commentaire=` ; rappels qui ouvrent un bloc de l'analyse.
