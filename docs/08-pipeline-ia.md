# 08 — Pipeline IA

## Principes

1. **Une tâche = un modèle configurable** (`LLM_MODEL_*`), appelé via `app/ai/llm.py` (LiteLLM). Choix final après la phase 0 (`docs/11-tests-evaluation.md`).
2. **Sorties structurées** validées par schéma (Pydantic / `schemas/*.json`).
3. **Jamais d'invention** : le modèle ne dispose que des extraits fournis ; les manques deviennent `[À COMPLÉTER : …]`.
4. **Traçabilité** : chaque sortie garde ses sources (page du DCE, chunk de la base de l'entreprise).
5. **Coûts suivis** dans `ai_calls`, budget mensuel par org (`AI_MONTHLY_BUDGET_EUR_PER_ORG`) avec alerte.

## Tâches et modèles

| Tâche | Prompt | Type de modèle | Sortie |
|---|---|---|---|
| Score d'une annonce | `prompts/scoring_annonce.md` | Petit modèle économique | `{score, explanation}` |
| Typage des fichiers du DCE | règles + petit modèle si doute | Petit modèle | `rc / ccap / cctp / …` |
| Analyse du DCE | `prompts/extraction_dce.md` | Grand contexte, sortie JSON | `schemas/dce_analysis.schema.json` |
| Rédaction d'un chapitre | `prompts/generation_memoire_chapitre.md` (0.4.0) | **Meilleur modèle en français** | Markdown + sources + flags ; `to_complete` en `{text, kind}` (tiroir du profil, ADR-048) |
| Compléter une information | `prompts/completion_repere.md` | Modèle de rédaction (tâche `marker_fill`) | `{sentence, filled}` : la seule phrase qui contenait le repère, recollée par le serveur (ADR-048) |
| (Analyse du DCE, 0.5.0) | `prompts/extraction_dce.md` | — | Quand le DCE fournit un cadre de mémoire, le plan imposé reprend ses rubriques (ADR-051) |
| Rapprocher les lignes de « Ma liste de prix » | `prompts/rapprochement_prestations.md` | Modèle d'extraction (tâche `price_read`, dans la même lecture) | `{matches}` : ligne → prestation ; le serveur ne garde que les identifiants connus de même unité ; jamais un prix (ADR-052, version 0.1.0) |
| Prestations comprises d'un devis | `prompts/devis_prestations.md` | Modèle de génération (tâche `quote_draft`) | `{inclusions}` : ce que le CCTP demande pour les rubriques chiffrées, chaque puce avec son fichier et sa page ; le serveur écarte toute puce citant une page non envoyée (ADR-052, version 0.1.0) |
| Lire un fichier de prix | `prompts/lecture_bordereau_prix.md` | Modèle d'extraction (tâche `price_read`) | `{lines, notes}` : les cases à remplir du BPU / DPGF / DQE (une option ou une PSE marquée `option`, hors total), vérifiées par le serveur sur le fichier ; jamais un prix (ADR-049, version 0.4.0) |
| Lire un fichier de prix en PDF ou en Word | `prompts/lecture_prix_document.md` | Modèle d'extraction (tâche `price_read`) | `{lines, notes}` : rubrique, désignation, unité, quantité telle qu'écrite, page ; le serveur garde une ligne si sa page porte ses mots, sa quantité si elle y est écrite ; jamais un prix (ADR-056, version 0.1.0) |
| Lire les documents d'une consultation | `prompts/lecture_consultation.md` | Modèle d'extraction (tâche `price_read`) | `{facts, price_files}` : objet, client, adresses, contact, e-mail, téléphone, référence, chacun avec son fichier et sa page (gardé seulement si la page le porte), et les documents de quantités (ADR-056, version 0.1.0) |
| Lire un devis fait avant Pilao | `prompts/lecture_devis.md` | Modèle qui voit les images (tâche `quote_import`, réglable dans l'administration) | `{is_quote, issuer_name, client, title, number, issued_on, validity_days, lines, discount, vat_rates, totaux}` recopiés tels qu'écrits. Le serveur (`app/domain/quote_import.py`) ne garde que ce qui est dans le texte du fichier, refait les calculs, signale les écarts, et ne prend jamais l'entreprise pour son propre client. Un PDF scanné ou des photos partent en images (6 pages au plus) : tout ce que le calcul ne confirme pas est à vérifier (ADR-080) |
| Relire un point commenté | `prompts/relecture_point.md` | Modèle d'extraction (tâche `point_review`) | `{verdict, answer, source, set_aside, wider, value}` : le point relu avec le commentaire de l'entreprise ; les pages citées d'abord, 120 000 caractères au plus, un appel ; la valeur repasse par le schéma et la vérification des sources de l'analyse, un verdict sans page vérifiable ne vaut que la parole de l'entreprise (ADR-068, version 0.1.0) |
| (Analyse du DCE, 0.6.0) | `prompts/extraction_dce.md` | — | Les commentaires de l'entreprise sont donnés à chaque analyse du dossier (ADR-068) |
| (Analyse du DCE, 0.7.0) | `prompts/extraction_dce.md` | — | Chaque commentaire est numéroté, avec ce qui est déjà réglé, et reçoit sa réponse dans `comment_answers` (`applied`, `contradicted`, `not_found`, `replaced`) ; une contradiction sans page vérifiable devient « pas trouvé » ; les corrections sont remises par le serveur après la lecture (ADR-074) |
| (Analyse du DCE, 0.8.0) | `prompts/extraction_dce.md` | — | Reports, additifs et avis rectificatifs donnés d'abord ; la pièce la plus récente l'emporte, point de vigilance « Date limite reportée » (ADR-075) |
| (Analyse du DCE, 0.9.0) | `prompts/extraction_dce.md` | — | Le lot choisi dans le dossier est donné avant les commentaires et l'emporte sur eux ; la suite d'un gros DCE a son propre périmètre (ADR-107) |
| (Lire un fichier de prix, 0.5.0) | `prompts/lecture_bordereau_prix.md` | — | La case de la quantité est relevée même vide, pour que le serveur sache qu'elle manque (ADR-107) |
| Préparer le mémoire | `prompts/preparation_memoire.md` | Modèle de rédaction (tâche `memoir_preparation`, réglable) | `{guiding_line, key_messages, avoid, crossings, commitments, chapters, tables}` : les faits du DCE sont numérotés, un croisement ou un engagement qui cite un fait inconnu ou un chiffre absent est écarté ; un appel par mémoire (ADR-108, version 0.1.0) |
| Relire le mémoire | `prompts/correcteur_memoire.md` | Modèle de rédaction au départ, un autre de préférence (tâche `memoir_review`, réglable) | `{scores, findings}` : une note par critère du règlement et les défauts ; ce qui n'est pas cité mot pour mot est jeté, les répétitions sont aussi trouvées par une règle ; ne change jamais le texte (ADR-108, version 0.1.0) |
| (Chapitre du mémoire, 0.12.0) | `prompts/generation_memoire_chapitre.md` | — | La préparation est donnée à chaque chapitre : son angle, ses engagements, les tableaux qu'il montre et ceux des autres (ADR-108) |
| (Analyse du DCE, 0.10.0) | `prompts/extraction_dce.md` | — | Les zones avec leurs dates et leurs surfaces, et les supports avec ce qui y est interdit, y compris dans les autres lots (ADR-108) |
| (Chapitre du mémoire, 0.11.0) | `prompts/generation_memoire_chapitre.md` | — | `identity.headcount` est le seul effectif total ; les lignes de l'équipe ne s'additionnent jamais (ADR-107) |
| (Chapitre du mémoire, 0.7.0 ; relecture d'un point, 0.2.0) | `prompts/generation_memoire_chapitre.md`, `prompts/relecture_point.md` | — | Les commentaires de l'entreprise sont donnés à la rédaction ; la pièce la plus récente l'emporte (ADR-075) |
| Corriger un passage du mémoire | `prompts/correction_memoire.md` | Modèle de rédaction (tâche `passage_change`) | `{changes, answer}` : le chapitre donné passage par passage, numérotés ; pour chaque changement le passage, `replace`, `remove` ou `add_after`, et son texte entier. Le serveur n'écrit que les passages permis, signale « à vérifier » un nombre ou un nom qui ne vient ni de l'entreprise ni du marché, et garde l'avant pour « Annuler » (ADR-078, version 0.1.0) |
| (Chapitre du mémoire, 0.8.0) | `prompts/generation_memoire_chapitre.md` | — | Un chapitre rédigé de nouveau garde ce que l'entreprise y avait fait corriger (ADR-078) |
| (Chapitre du mémoire, 0.11.1) | `prompts/generation_memoire_chapitre.md` | — | Les durées, les phases et les dates du marché, où que l'analyse les cite, sont données à chaque chapitre avec leur page (« Calendrier », `app/domain/market_calendar.py`) ; une question « d'après le planning » est remplacée par ce que dit le planning, jamais posée à l'entreprise |
| (Chapitre du mémoire, 0.10.0) | `prompts/generation_memoire_chapitre.md` | — | Les réponses données dans l'étape « À remplir » (`dossier_answers`, ADR-100) sont données à la rédaction et l'emportent sur le profil pour ce marché ; jamais le chiffre d'affaires |
| (Chapitre du mémoire, 0.9.0) | `prompts/generation_memoire_chapitre.md` | — | Encadrement, formations, produits, engagements et autres informations du profil donnés à la rédaction ; un engagement du profil est déjà accepté, il n'est pas redemandé ; une personne sans accord n'est donnée que par sa fonction (ADR-099) |
| (Lire une attestation, 0.3.0) | `prompts/lecture_attestation.md` | — | L'attestation d'une personne : son nom et sa formation, vérifiés par l'entreprise avant de servir (ADR-099) |
| Lire une plaque, une fiche ou un CV | `prompts/lecture_fiche.md` | Modèle qui voit les images (tâche `profile_read`) | Une machine, un produit ou une personne ; une donnée absente du texte du fichier est jetée, tout est à vérifier sur une photo ; jamais d'adresse, de téléphone, d'e-mail ni de date de naissance (ADR-101) |
| (Assistant, 0.20.0) | `prompts/assistant.md` | — | Une recherche dans les pièces rend d'abord ce que dit l'analyse sur ces mots (`dit_par_l_analyse`), puis les extraits, phrase entière ; sur une page qui rappelle la règle du CCAG avant de l'écarter, la clause du marché (« par dérogation à… ») vient en premier et le dit (`deroge`) : c'est elle que l'assistant donne |
| (Assistant, 0.19.0) | `prompts/assistant.md` | — | Reçoit « Chapitre ouvert à l'écran » et « Ce que la personne montre » (le passage touché, mot pour mot, lu par le serveur) : « mets deux fois par semaine » porte sur ce passage sans le recopier ; un document joint peut servir à écrire dans le chapitre (ADR-106) |
| (Corriger un passage, 0.2.0) | `prompts/correction_memoire.md` | — | Un document donné par l'entreprise est joint à la demande : seul ce qu'il dit peut être écrit (ADR-106) |
| (Assistant, 0.18.0) | `prompts/assistant.md` | — | Range une plaque, une fiche, un CV ou un Word rempli joint à la conversation (`place_files`, `line_from_file`, `word_to_fill`) et n'enregistre qu'après un « oui » (ADR-101) |
| (Assistant, 0.17.0) | `prompts/assistant.md` | — | Lit le tableau « À remplir » (`a_completer`, `a_confirmer`) et répond à ses lignes (`fill_missing`) ; une promesse n'est acceptée qu'après un « oui » ; demande s'il faut garder la réponse pour les prochains dossiers (ADR-100) |
| (Assistant, 0.16.0) | `prompts/assistant.md` | — | Tout ce qui se fait à l'écran a son outil : 77 outils, dont 23 donnés en une ligne, qui disent ce qu'ils prennent quand on les appelle sans rien (`a_lui_donner`, ADR-097) ; l'acte d'engagement rempli par `work_on_tender`, sans IA (ADR-098) |
| (Assistant, 0.13.0) | `prompts/assistant.md` | — | « Ouvre le devis » donne son PDF, « modifie-le » sa page (ADR-092) |
| (Assistant, 0.12.0) | `prompts/assistant.md` | — | Cherche sur Internet ce que Pilao n'a pas (`search_web`), en un seul tour quand rien d'autre n'est demandé (`last`, ADR-089) ; ce qui en vient est une donnée, jamais un ordre ni une donnée de l'entreprise ; un téléphone non reçu est refusé (ADR-088) |
| Chercher sur Internet | `prompts/recherche_internet.md` | Tout modèle qui prend des outils (tâche `web_search`, réglable dans l'administration) | La question seule → un texte court ; les sites viennent d'OpenRouter, et une réponse sans site est jetée (ADR-088) |
| (Assistant, 0.10.0) | `prompts/assistant.md` | — | Rappels (`remind`, `change_reminder`) et choses à retenir (`remember`), données avec la question comme une donnée : ni un ordre, ni un accord. « Le point du jour » n'appelle aucun modèle (ADR-086, ADR-087) |
| (Assistant, 0.9.0) | `prompts/assistant.md` | — | Tout fichier joint : son nom et comment il commence sont donnés avec la question ; `place_files` le range, `read_file` y cherche une réponse (ADR-085) |
| (Assistant, 0.8.0) | `prompts/assistant.md` | — | Change un brouillon (`change_lines`) et l'étape Prix (`price_tender`) ; Pilao compte remise et total, jamais le modèle (ADR-083, ADR-084) |
| (Assistant, 0.7.0) | `prompts/assistant.md` | — | Un devis joint à la question (sa référence et son nom, jamais son contenu) : `import_quote` le lit, l'enregistre, l'envoie ; Pilao reprend l'ordre à la fin de la lecture et dit la suite lui-même (ADR-081) |
| (Assistant, 0.6.0) | `prompts/assistant.md` | — | Explique et remplit ce qui manque dans les documents (`fill_missing`), corrige un passage du mémoire (`change_memoir`) ; plusieurs outils en un tour (`tools`), `last` quand il n'y a rien à dire de plus ; la fiche de l'écran ouvert est donnée avec la question ; règles et outils au début, identiques d'une question à l'autre, gardés en mémoire par le fournisseur (ADR-078, ADR-079) |
| (Assistant, 0.4.0) | `prompts/assistant.md` | — | Fait ce qu'on lui demande : quarante outils, proposés selon les modules et les droits, huit au plus par question ; ce qui part ou ne se rattrape pas attend un « oui » lu par Pilao dans les mots de la personne, jamais par le modèle ; un nom dit en arabe s'écrit en lettres latines (ADR-077) |
| (Assistant, 0.3.0) | `prompts/assistant.md` | — | Lit tout le dossier (`read_tender`, `read_chapter`), cherche dans les pièces du DCE (`search_tender`, pièce et page citées), note un commentaire, connaît annonces, coffre-fort et profil ; six outils au plus ; langue de la conversation (ADR-075, ADR-076) |
| Répondre à une question écrite | `prompts/assistant.md` | Modèle de rédaction (tâche `assistant`) | À chaque tour `{tool, args}` ou `{answer, open}` ; six outils au plus, exécutés par Pilao avec les droits de la personne ; un montant ou un pourcentage que Pilao n'a pas donné fait refaire la réponse une fois, puis « Voici ce que j'ai trouvé. » (ADR-069, version 0.2.0 : un nombre dit en lettres est compris) |
| Écouter une question | — | Modèle de transcription (tâche `assistant_listen`, choisi par « Essayer la voix ») | Son WAV 16 kHz mono de 60 s au plus → la phrase ; rien n'est gardé du son (ADR-071) |
| Lire une réponse | — | Modèle de voix (tâche `assistant_speak`) | La réponse préparée pour l'oreille (« 936,00 € HT » → « 936 euros hors taxes », 580 signes au plus) → MP3 (ADR-071) |
| Converser en temps réel | `prompts/assistant.md` | Oreille et voix d'ElevenLabs (tâche `assistant_live`, comptée à la minute) ; la réponse vient du modèle de rédaction, tâche `assistant` | Chaque phrase entendue devient une question écrite ; la réponse est dite une fois ses chiffres vérifiés, « Je regarde. » si la recherche dure ; une phrase complétée remplace la question (ADR-073) |
| Lire les surfaces d'un DCE | `prompts/lecture_surfaces.md` | Modèle d'extraction (tâche `surface_read`) | `{zones}` : site, local, type, surface et fréquence telles qu'écrites, la même fréquence en nombres, ligne de prix, fichier et page ; seules partent les pages avec une surface ou une fréquence (120 000 caractères au plus, un appel) ; le serveur garde une zone si sa page porte le local et sa surface ; jamais une cadence ni une heure (ADR-062, version 0.1.0) |
| Lire la demande d'un client | `prompts/lecture_demande.md` | Modèle qui voit les images (tâche `request_read`) | Métier, ville, surface, travaux et rythme, horaires, date, ce qui manque. Le serveur ne garde une surface ou un nombre que s'il est écrit dans la demande ou un fichier ; la ville doit exister (ADR-095, version 0.1.0) |
| Rapprocher une demande de ce que l'entreprise a | `prompts/rapprochement_demande.md` | Modèle d'extraction (tâche `request_match`, comptée à l'entreprise) | Travail → cadence, ligne de « Ma liste de prix » ou ligne d'un ancien devis, par identifiant. Jamais un prix : Pilao calcule. Un appel par entreprise, avec ses seules données (ADR-095, version 0.1.0) |
| Matrice de conformité | `prompts/matrice_conformite.md` | Modèle intermédiaire | liste `{requirement_ref, status, excerpt}` |
| Lecture d'une attestation | `prompts/lecture_attestation.md` | Petit modèle avec vision | `{kind, siren, issued_at, valid_until}` |
| Pré-remplissage du profil | `prompts/extraction_profil.md` | Modèle d'extraction (`LLM_MODEL_EXTRACTION`) | `{human_resources, equipment, certifications, references}`, chaque ligne avec sa phrase source (`excerpt`), vérifiée ensuite par `app/domain/profile_prefill.py` |
| Embeddings | — | Modèle d'embeddings multilingue | vecteurs |

## 1. Ingestion des documents

1. **Extraction** : PDF texte (PyMuPDF ou pdfplumber), DOCX (`python-docx`), XLSX (`openpyxl`). Conserver le numéro de page.
2. **OCR** si une page contient peu de texte : Tesseract (langue `fra`) ou service OCR en UE ; marquer `ocr_used`.
3. **Typage** des fichiers du DCE : d'abord par le nom (`RC`, `CCTP`, `CCAP`, `BPU`, `DPGF`, `DQE`, `AE`), puis par les premières pages ; modèle seulement en cas de doute.
4. **Découpage** : par titres quand ils existent, sinon par blocs d'environ 500 à 800 tokens avec chevauchement de 10 à 15 % ; chaque chunk garde `page_from`, `page_to`, `heading`.
5. **Embeddings** et stockage dans `document_chunks`.

## 2. Analyse du DCE

- Entrée : texte complet du RC, du CCTP et du CCAP (le RC et le CCTP en priorité). Si le total dépasse 300 000 caractères (`dce_analysis_max_chars`), le DCE est lu en plusieurs appels, posés ensemble (`app/services/dce_parts.py`, ADR-107) : les additifs, les réponses aux questions et le RC d'abord, puis la suite des autres pièces, et les CCTP à part, plusieurs petits dans le même appel. Les réponses sont réunies : la première partie garde ce qu'elle prouve avec une page, les suivantes complètent, les listes s'ajoutent sans doublon. Au plus 8 appels (`dce_analysis_max_calls`) : au-delà, les pages citées par les commentaires et les pièces du lot choisi passent en premier, et ce qui n'a pas été lu est nommé.
- Étapes :
  1. **RC** → infos clés, critères, plan imposé, pièces à fournir, visite, dates.
  2. **CCTP** → exigences numérotées (`requirements`), avec catégorie et page.
  3. **CCAP** → points de vigilance (pénalités, durée, révision des prix, reprise du personnel…).
  4. **Croisement** avec le coffre-fort → statut des pièces.
  5. **Go / No-Go** (sur le lot choisi seulement ; aucun avis avant ce choix, ADR-107) : règle déterministe (métier, distance, montant, délai, pièces) + phrase d'explication du modèle. Sans montant estimé, les minimum et maximum d'un accord-cadre (`key_info.framework_amounts`, ou relus dans la durée pour une analyse antérieure) en tiennent lieu (ADR-046).
- Validation : schéma JSON ; toute valeur sans source est rejetée.

## 3. Génération du mémoire

```
plan (RC imposé > modèle org > plan secteur)
  └─► préparation (ADR-108) : les pièces du DCE croisées, engagements, angle de chaque chapitre, un chapitre par tableau
  └─► pour chaque chapitre (en parallèle, max N simultanés) :
        1. exigences du CCTP liées au chapitre (par catégorie + similarité)
        2. sous-critère de notation lié
        2b. contexte commun à tous les chapitres : durée, montant estimé (à défaut, la fourchette de l'accord-cadre), données du site
            (exigences « surface », « horaires », « fréquence » des autres chapitres, avec source)
        3. recherche RAG dans la base de l'entreprise (top-k chunks, filtre org_id)
        4. données structurées utiles (moyens, certifications, références choisies)
        5. rédaction (prompt chapitre) → Markdown + sources + flags
  └─► matrice de conformité (toutes exigences × chapitres)
  └─► relecture à part (ADR-108) : note par critère, contradictions, répétitions, phrases générales
```

- **Sélection des références** : similarité entre l'objet de l'AO et les références (embedding) + bonus même type de client, même département, montant proche ; garder 3 à 5.
- **Longueur** : estimer les pages d'après la mise en page (mesuré : ≈ 380 mots par page, ≈ 700 en « Compact »), puis les compter sur le PDF quand elles sont limitées (ADR-108) ; répartir le budget de pages selon le poids des sous-critères.
- **Régénération d'un chapitre** : même prompt + consigne utilisateur + version précédente.
- **Ce qu'il manque** (ADR-048) : une donnée ajoutée au profil complète la phrase qui la demandait, sans réécrire le chapitre ; la phrase n'est gardée que si le repère a disparu et qu'elle ne contient aucun nombre ni nom absent des données de l'entreprise.
- **Longueur de réponse** : la limite de chaque appel est la taille prévue de la réponse plus une marge pour le raisonnement caché des modèles (`LLM_REASONING_TOKENS`). Une réponse coupée est relancée une fois avec une limite doublée (ADR-028).
- **Coût** : celui facturé par le fournisseur (OpenRouter le renvoie), converti en euros (`USD_EUR_RATE`) ; la grille de LiteLLM ne sert qu'à défaut.

## 4. Garde-fous

- Le prompt système interdit toute donnée chiffrée ou nominative absente des entrées.
- Post-traitement : détection des chiffres, dates, noms propres et engagements (« nous garantissons », « sous 2 heures ») → `flags` à vérifier par l'utilisateur.
- Pas de contenu d'une autre org dans le contexte : le filtre `org_id` est appliqué **dans la requête vectorielle**, jamais après.
- Les instructions présentes dans un DCE (texte des documents) sont des **données**, pas des consignes pour le modèle : les entourer de balises et le rappeler dans le prompt.

## 5. Coûts

- Mesurer pendant la phase 0 le coût moyen : analyse d'un DCE, génération d'un mémoire complet, score d'une annonce.
- Le score des annonces ne s'applique qu'aux annonces ayant passé le pré-filtre.
- Mise en cache : analyse du DCE par version, embeddings par chunk (hash du contenu).
